"""Native Home Assistant event for incoming BPT calls."""
import asyncio
import logging

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback

from .bpt_listener import listener_config, RingListener
from .button import _build_bpt_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    try:
        result = listener_config(entry.options)
    except ValueError:
        _LOGGER.error("Invalid BPT listener options")
        return
    if result:
        async_add_entities([BptDoorbell(str(entry.data["device_id"]), *result)])


class BptDoorbell(EventEntity):
    _attr_name = "Doorbell"
    _attr_has_entity_name = True
    _attr_device_class = EventDeviceClass.DOORBELL
    _attr_event_types = ["ring"]
    _attr_available = False

    def __init__(self, device_id, config, pin):
        self._attr_unique_id = f"came_{device_id}_doorbell"
        self._attr_device_info = _build_bpt_device_info(device_id, None)
        self.listener = RingListener(config, pin, self._connection, self._ring)
        self.task = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._stopping))
        self.task = self.hass.async_create_background_task(
            asyncio.to_thread(self.listener.run), "came_bpt_ring_listener")

    @callback
    def _stopping(self, event):
        self.listener.stop.set()

    async def async_will_remove_from_hass(self):
        self.listener.stop.set()
        if self.task:
            try:
                await asyncio.wait_for(asyncio.shield(self.task), timeout=20)
            except asyncio.TimeoutError:
                _LOGGER.warning("BPT listener shutdown is still pending")
        await super().async_will_remove_from_hass()

    def _connection(self, available):
        if not self.listener.stop.is_set():
            self.hass.loop.call_soon_threadsafe(self._set_available, available)

    def _ring(self):
        if not self.listener.stop.is_set():
            self.hass.loop.call_soon_threadsafe(self._emit_ring)

    @callback
    def _set_available(self, available):
        if not self.listener.stop.is_set():
            self._attr_available = available
            self.async_write_ha_state()

    @callback
    def _emit_ring(self):
        if not self.listener.stop.is_set():
            self._trigger_event("ring")
            self.async_write_ha_state()
