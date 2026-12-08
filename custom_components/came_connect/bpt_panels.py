"""Explicit, opt-in BPT panel selection (no automatic access grants)."""
from dataclasses import dataclass
import re

CONF_BPT_PANELS = "bpt_panels"


@dataclass(frozen=True)
class BptPanel:
    name: str
    target_user: str
    panel_addr: str


def parse_panels(value: str) -> tuple[BptPanel, ...]:
    """Parse one label | target SIP user | panel L3 address per line."""
    panels = []
    seen = set()
    for line in value.splitlines():
        if not line.strip():
            continue
        fields = [part.strip() for part in line.split("|")]
        if len(fields) != 3:
            raise ValueError("Expected name | target SIP user | panel L3")
        name, target, address = fields
        if not name or not re.fullmatch(r"[0-9]{1,32}", target):
            raise ValueError("Invalid panel name or SIP user")
        if not re.fullmatch(r"[0-9A-Fa-f]{8}", address):
            raise ValueError("Invalid panel L3 address")
        address = address.upper()
        key = (target, address)
        if key in seen:
            raise ValueError("Duplicate panel address")
        seen.add(key)
        panels.append(BptPanel(name, target, address))
    return tuple(panels)
