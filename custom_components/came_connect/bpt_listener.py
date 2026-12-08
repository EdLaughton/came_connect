"""Experimental, receive-only BPT SIP listener with a user-supplied TLS pin."""
from dataclasses import replace
import hashlib
import hmac
import logging
import re
import socket
import ssl
import threading
import time
import uuid

from .api import BptDoorConfig, CameConnectClient, _parse_digest_challenge, _build_digest_auth_header

_LOGGER = logging.getLogger(__name__)
CONF_LISTENER_USER = "bpt_listener_user"
CONF_LISTENER_PASSWORD = "bpt_listener_password"
CONF_LISTENER_PIN = "bpt_listener_pin"
LISTENER_KEYS = (CONF_LISTENER_USER, CONF_LISTENER_PASSWORD, CONF_LISTENER_PIN)


def listener_config(options):
    """Require a separate, explicitly configured account and certificate pin."""
    user, password, pin = (str(options.get(k) or "").strip() for k in LISTENER_KEYS)
    if not any((user, password, pin)):
        return None
    base = BptDoorConfig.from_mapping(options)
    if (base is None or base.device_token or not password
            or not re.fullmatch(r"[0-9]{1,32}", user)
            or user == base.sip_user or not re.fullmatch(r"[0-9a-fA-F]{64}", pin)):
        raise ValueError("Separate listener credentials, SHA256 pin and manual direct SIP required")
    return replace(base, sip_user=user, sip_password=password, sip_ha1=None,
                   device_token=""), pin.lower()


def sip_frames(buffer):
    """Return complete SIP frames and retain an incomplete TCP message."""
    frames = []
    while True:
        buffer = buffer.lstrip(b"\r\n")
        end = buffer.find(b"\r\n\r\n")
        if end < 0:
            break
        headers = buffer[:end]
        length = re.search(rb"(?im)^(?:Content-Length|l):[ \t]*(\d+)", headers)
        size = end + 4 + (int(length.group(1)) if length else 0)
        if size > 262144:
            raise ValueError("Oversized SIP frame")
        if len(buffer) < size:
            break
        frames.append(headers.decode("utf-8", errors="replace"))
        buffer = buffer[size:]
    if len(buffer) > 262144:
        raise ValueError("Oversized SIP buffer")
    return frames, buffer


def header(message, name):
    match = re.search(r"(?im)^" + re.escape(name) + r":[ \t]*([^\r\n]+)", message)
    return match.group(1).strip() if match else ""


class RingListener:
    """One dedicated registration; never answers calls or sends door commands."""

    def __init__(self, config, pin, on_connection, on_ring):
        self.config = config
        self.pin = pin
        self.on_connection = on_connection
        self.on_ring = on_ring
        self.stop = threading.Event()
        self.seen = {}

    def run(self):
        delay = 5
        while not self.stop.is_set():
            started = time.monotonic()
            try:
                self.listen()
            except Exception as exc:
                _LOGGER.warning("BPT listener disconnected (%s)", type(exc).__name__)
            finally:
                self.on_connection(False)
            if time.monotonic() - started > 120:
                delay = 5
            self.stop.wait(delay)
            delay = min(delay * 2, 120)

    def listen(self):
        cfg = self.config
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.set_ciphers("AES256-GCM-SHA384:@SECLEVEL=1")
        with socket.create_connection((cfg.proxy_host, cfg.proxy_port), timeout=8) as raw:
            with ctx.wrap_socket(raw, server_hostname=cfg.proxy_host) as sock:
                actual = hashlib.sha256(sock.getpeercert(binary_form=True)).hexdigest()
                if not hmac.compare_digest(actual, self.pin):
                    raise ssl.SSLError("Server certificate fingerprint mismatch")
                self.session(sock)

    def session(self, sock):
        cfg = self.config
        ip, port = sock.getsockname()[:2]
        call_id = uuid.uuid4().hex + "@" + ip
        tag = uuid.uuid4().hex[:8]
        cseq = 0
        pending = 0
        refresh = float("inf")
        challenged = False
        registered = False
        buffer = b""

        def register(auth=""):
            nonlocal cseq, pending
            cseq += 1
            sock.sendall(CameConnectClient._build_register_request(
                cfg, local_ip=ip, local_port=port, call_id=call_id, tag=tag,
                branch="z9hG4bK" + uuid.uuid4().hex[:8], cseq=cseq, auth_header=auth))
            pending = time.monotonic() + 10

        sock.settimeout(1)
        register()
        while not self.stop.is_set():
            now = time.monotonic()
            if pending and now >= pending:
                raise TimeoutError("REGISTER timed out")
            if not pending and now >= refresh:
                challenged = False
                register()
            try:
                chunk = sock.recv(8192)
            except socket.timeout:
                continue
            if not chunk:
                return
            messages, buffer = sip_frames(buffer + chunk)
            for message in messages:
                first = message.split("\r\n", 1)[0]
                if first.startswith("SIP/2.0 "):
                    if (header(message, "Call-ID") or header(message, "i")) != call_id:
                        continue
                    if header(message, "CSeq").split() != [str(cseq), "REGISTER"]:
                        continue
                    status = int(first.split()[1])
                    if status == 200:
                        expiry = header(message, "Expires")
                        if not expiry.isdigit():
                            match = re.search(r"expires=(\d+)", header(message, "Contact"), re.I)
                            expiry = match.group(1) if match else "300"
                        if int(expiry) <= 0:
                            raise ConnectionError("Zero registration expiry")
                        pending = 0
                        refresh = time.monotonic() + max(1, min(120, int(expiry) / 2))
                        registered = True
                        self.on_connection(True)
                    elif status in (401, 407) and not challenged:
                        challenged = True
                        name = "WWW-Authenticate" if status == 401 else "Proxy-Authenticate"
                        challenge = _parse_digest_challenge(name + ": " + header(message, name))
                        register(_build_digest_auth_header(
                            "Authorization" if status == 401 else "Proxy-Authorization",
                            challenge, "REGISTER", "sip:" + cfg.sip_domain,
                            cfg.sip_user, cfg.auth_password, ha1_override=cfg.sip_ha1))
                    elif status >= 300:
                        raise ConnectionError("Registration rejected")
                elif registered and first.startswith("INVITE "):
                    incoming = header(message, "Call-ID") or header(message, "i")
                    now = time.monotonic()
                    self.seen = {k: v for k, v in self.seen.items() if now - v < 600}
                    if incoming and incoming not in self.seen:
                        self.seen[incoming] = now
                        self.on_ring()
