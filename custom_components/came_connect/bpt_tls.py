"""Explicit certificate pinning for CAME SIP TLS."""
import hashlib
import hmac
import re
import socket
import ssl

CONF_BPT_TLS_PIN = "bpt_tls_pin"


def pinned_connection(host, port, pin, timeout=8):
    """Return a TLS connection only after verifying the configured certificate."""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", pin):
        raise ValueError("Invalid SHA256 certificate pin")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("AES256-GCM-SHA384:@SECLEVEL=1")
    raw = socket.create_connection((host, port), timeout=timeout)
    try:
        sock = ctx.wrap_socket(raw, server_hostname=host)
    except BaseException:
        raw.close()
        raise
    try:
        actual = hashlib.sha256(sock.getpeercert(binary_form=True)).hexdigest()
        if not hmac.compare_digest(actual, pin.lower()):
            raise ssl.SSLError("Server certificate fingerprint mismatch")
        return sock
    except BaseException:
        sock.close()
        raise
