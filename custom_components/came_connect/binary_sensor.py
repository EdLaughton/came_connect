from __future__ import annotations

from typing import Any, Optional

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorDeviceClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .bpt_state import SIGNAL, initial_state
from .bpt_listener import listener_config
from .button import _build_bpt_device_info

from .const import (
    DOMAIN, PHASE_OPEN, PHASE_CLOSED, PHASE_OPENING, PHASE_CLOSING, PHASE_STOPPED,
)

class _BaseBS(CoordinatorEntity, BinarySensorEntity):
    def __init__(self, coordinator, device_id: str, name: str, slug: str):
        super().__init__(coordinator)
        self._device_id = device_id
        self._attr_name = name
        self._attr_unique_id = f"came_gate_{slug}_{device_id}"

    def _raw(self) -> list[int]:
        data = self.coordinator.data or {}
        states = data.get("States") or []
        return (states[2].get("Data") or []) if len(states) >= 3 else []

    def _phase(self) -> Optional[int]:
        raw = self._raw()
        if len(raw) >= 1:
            try:
                return int(raw[0])
            except Exception:
                pass
        return None

    @property
    def device_info(self) -> dict[str, Any]:
        return {"identifiers": {(DOMAIN, self._device_id)}, "name": "Gate", "manufacturer": "CAME", "model": "CAME Connect"}


class CameMovingBinarySensor(_BaseBS):
    """True while the gate is moving."""

    def __init__(self, coordinator, device_id: str):
        super().__init__(coordinator, device_id, "Gate Moving", "moving")
        self._attr_device_class = BinarySensorDeviceClass.MOVING

    @property
    def is_on(self) -> bool | None:
        ph = self._phase()
        if ph in (PHASE_OPENING, PHASE_CLOSING):
            return True
        if ph in (PHASE_OPEN, PHASE_CLOSED, PHASE_STOPPED):
            return False
        # Unknown phase → unknown
        return None

    @property
    def extra_state_attributes(self) -> dict:
        ph = self._phase()
        direction = "opening" if ph == PHASE_OPENING else "closing" if ph == PHASE_CLOSING else None
        return {"phase": ph, "direction": direction, "raw_data": self._raw()}


class CameHubOnlineBinarySensor(_BaseBS):
    """Connectivity status of the cloud hub."""

    def __init__(self, coordinator, device_id: str):
        super().__init__(coordinator, device_id, "Gate Hub Online", "online")
        self._attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self) -> bool | None:
        val = (self.coordinator.data or {}).get("Online")
        return bool(val) if val is not None else None


class BptStatusBinarySensor(BinarySensorEntity):
    _attr_has_entity_name = True

    def __init__(self, entry_id, device_id, state, key):
        self.entry_id = entry_id
        self._ring_state = state
        self.key = key
        self._attr_unique_id = f"came_{device_id}_bpt_{key}"
        self._attr_name = "SIP connected" if key == "connected" else "Ringing"
        self._attr_device_info = _build_bpt_device_info(device_id, None)
        if key == "connected":
            self._attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
        else:
            self._attr_icon = "mdi:bell-ring"

    @property
    def is_on(self):
        return self._ring_state[self.key]

    @property
    def available(self):
        return self.key == "connected" or self._ring_state["connected"]

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, SIGNAL + self.entry_id, self.async_write_ha_state))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    device_id = data["device_id"]
    async_add_entities(
        [
            CameMovingBinarySensor(coordinator, device_id),
            CameHubOnlineBinarySensor(coordinator, device_id),
        ]
    )

    try:
        listener = listener_config(entry.options)
    except ValueError:
        listener = None
    if listener:
        state = data.setdefault("bpt_ring_state", initial_state())
        async_add_entities([
            BptStatusBinarySensor(entry.entry_id, str(device_id), state, key)
            for key in ("connected", "ringing")
        ])
