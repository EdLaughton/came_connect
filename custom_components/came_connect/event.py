"""Native Home Assistant event for incoming BPT calls."""
import asyncio
import logging

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from .const import DOMAIN
from .bpt_panels import CONF_BPT_PANELS, parse_panels
from .bpt_state import SIGNAL, initial_state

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
        try:
            panels = parse_panels(entry.options.get(CONF_BPT_PANELS, ""))
        except ValueError:
            panels = ()
        state = hass.data[DOMAIN][entry.entry_id].setdefault("bpt_ring_state", initial_state())
        async_add_entities([BptDoorbell(str(entry.data["device_id"]), entry.entry_id, state, *result, panels)])


class BptDoorbell(EventEntity):
    _attr_name = "Doorbell"
    _attr_has_entity_name = True
    _attr_device_class = EventDeviceClass.DOORBELL
    _attr_event_types = ["ring"]
    _attr_available = False

    def __init__(self, device_id, entry_id, state, config, pin, panels):
        self._attr_unique_id = f"came_{device_id}_doorbell"
        self._attr_device_info = _build_bpt_device_info(device_id, None)
        self.entry_id = entry_id
        self._ring_state = state
        self.active = {}
        self.listener = RingListener(config, pin, self._connection, self._ring, self._end, panels)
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
        self._clear_calls()
        self._ring_state["connected"] = False
        if self.task:
            try:
                await asyncio.wait_for(asyncio.shield(self.task), timeout=20)
            except asyncio.TimeoutError:
                _LOGGER.warning("BPT listener shutdown is still pending")
        await super().async_will_remove_from_hass()

    def _connection(self, available):
        if not self.listener.stop.is_set():
            self.hass.loop.call_soon_threadsafe(self._set_available, available)

    def _ring(self, call_id, details):
        if not self.listener.stop.is_set():
            self.hass.loop.call_soon_threadsafe(self._emit_ring, call_id, details)

    def _end(self, call_id):
        if not self.listener.stop.is_set():
            self.hass.loop.call_soon_threadsafe(self._end_call, call_id)

    @callback
    def _set_available(self, available):
        if not self.listener.stop.is_set():
            self._attr_available = available
            self._ring_state["connected"] = available
            if not available:
                self._clear_calls()
            self.async_write_ha_state()
            self._publish()

    @callback
    def _emit_ring(self, call_id, details):
        if not self.listener.stop.is_set():
            self.active[call_id] = self.hass.loop.call_later(30, self._end_call, call_id)
            self._ring_state["ringing"] = True
            self._trigger_event("ring", details)
            self.async_write_ha_state()
            self._publish()

    @callback
    def _end_call(self, call_id):
        timer = self.active.pop(call_id, None)
        if timer:
            timer.cancel()
        self._ring_state["ringing"] = bool(self.active)
        self._publish()

    @callback
    def _clear_calls(self):
        for timer in self.active.values():
            timer.cancel()
        self.active.clear()
        self._ring_state["ringing"] = False

    @callback
    def _publish(self):
        async_dispatcher_send(self.hass, SIGNAL + self.entry_id)
