"""Shared base for all EDP meter entities."""
from homeassistant.helpers.device_registry import DeviceInfo, CONNECTION_NETWORK_MAC, format_mac
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN


class MeterEntity(Entity):
    """Push entity bound to one meter device; refreshed by the meter's dispatcher signal."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, meter):
        self.meter = meter
        info = meter.snapshot.info
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, meter.mac)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(meter.mac))},
            name=meter.entry.title, manufacturer='EDP', model=str(info.get('model')),
            sw_version=info.get('fwVer'), hw_version=info.get('hwVer'),
            serial_number=info.get('serialNumber'),
        )

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, self.meter.signal, self.async_write_ha_state))
