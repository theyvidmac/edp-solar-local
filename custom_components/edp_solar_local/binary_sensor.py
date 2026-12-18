"""Connectivity diagnostics reported by the meter."""
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription)
from homeassistant.const import EntityCategory

from .entity import MeterEntity


@dataclass(frozen=True, kw_only=True)
class ConnectivityDescription(BinarySensorEntityDescription):
    value_fn: Callable
    attrs_fn: Callable | None = None


CONNECTIVITY = (
    ConnectivityDescription(key='wifi_connected', translation_key='wifi_connected',
                            value_fn=lambda s: s.wifi.get('connected')),
    ConnectivityDescription(key='cloud_connected', translation_key='cloud_connected',
                            value_fn=lambda s: s.cloud.get('connected'),
                            attrs_fn=lambda s: {'certificate_download_failed': s.cloud.get('cert_download_failed')}),
)


async def async_setup_entry(hass, entry, async_add_entities):
    meter = entry.runtime_data
    async_add_entities(ConnectivitySensor(meter, description) for description in CONNECTIVITY)


class ConnectivitySensor(MeterEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, meter, description):
        super().__init__(meter)
        self.entity_description = description
        self._attr_unique_id = f'{meter.mac}_{description.key}'

    @property
    def available(self):
        return self.meter.available and self.entity_description.value_fn(self.meter.snapshot) is not None

    @property
    def is_on(self):
        return self.entity_description.value_fn(self.meter.snapshot) if self.meter.available else None

    @property
    def extra_state_attributes(self):
        attrs_fn = self.entity_description.attrs_fn
        return attrs_fn(self.meter.snapshot) if attrs_fn else None
