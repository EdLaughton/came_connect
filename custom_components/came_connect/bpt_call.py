"""Conservative caller matching and SIP header extraction."""
import hashlib
import re


def header(message, name):
    match = re.search(r"(?im)^" + re.escape(name) + r":[ \t]*([^\r\n]+)", message)
    return match.group(1).strip() if match else ""


def caller_details(message, panels):
    """Match explicit panel hints; ambiguous calls remain unidentified."""
    origin = header(message, "From") or header(message, "f")
    asserted = header(message, "P-Asserted-Identity")
    subject = header(message, "Subject") or header(message, "s")
    caller = re.search(r"sips?:([0-9]+)@", origin, re.I)
    user = caller.group(1) if caller else None
    # Inspect only identity and subject headers, never SDP or recipient headers.
    haystack = " ".join((origin.split(";tag=", 1)[0], asserted, subject))
    addresses = {
        p for p in panels
        if re.search(r"(?<![0-9a-f])" + re.escape(p.panel_addr) + r"(?![0-9a-f])",
                     haystack, re.I)
    }
    # A shared SIP target alone cannot distinguish two panels.
    by_user = {p for p in panels if user == p.target_user}
    by_name = {p for p in panels if subject.casefold() == p.name.casefold()}
    hints = [matches for matches in (addresses, by_user, by_name) if matches]
    candidates = set.intersection(*hints) if hints else set()
    entrance = next(iter(candidates)).name if len(candidates) == 1 else None
    signature = hashlib.sha256(haystack.encode("utf-8")).hexdigest()[:16]
    return {"entrance": entrance, "caller_user": user, "caller_signature": signature,
            "panel_hint": next(iter(addresses)).panel_addr if len(addresses) == 1 else None}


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
