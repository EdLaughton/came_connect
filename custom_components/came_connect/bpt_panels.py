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


def discover_panels(device):
    """Read candidates from authenticated plant metadata, not access permissions."""
    panels = []
    seen = set()
    for module in device.get("Modules") or []:
        if not isinstance(module, dict) or module.get("ModuleId") != 1:
            continue
        settings = {item.get("SettingId"): str(item.get("Value") or "")
                    for item in (module.get("Settings") or []) if isinstance(item, dict)}
        target, address = settings.get(3, ""), settings.get(4, "").upper()
        if not re.fullmatch(r"[0-9]{1,32}", target) or not re.fullmatch(r"[0-9A-F]{8}", address):
            continue
        key = (target, address)
        if key in seen:
            continue
        name = str(module.get("AliasName") or module.get("Name") or "Entry panel")
        name = " ".join(name.replace("|", " ").split())
        panels.append(BptPanel(name, target, address))
        seen.add(key)
    return tuple(panels)


def panel_line(panel):
    return f"{panel.name} | {panel.target_user} | {panel.panel_addr}"
