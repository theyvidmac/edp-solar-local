"""Measurement sensors for the configured measuring points, plus diagnostics."""
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass)
from homeassistant.const import (
    EntityCategory, UnitOfElectricCurrent, UnitOfElectricPotential, UnitOfEnergy, UnitOfPower)
from homeassistant.util import dt as dt_util

from .entity import MeterEntity
from .protocol import endpoint_role

FIELDS = {
    'power_aplus': (SensorDeviceClass.POWER, UnitOfPower.WATT, SensorStateClass.MEASUREMENT),
    'power_aminus': (SensorDeviceClass.POWER, UnitOfPower.WATT, SensorStateClass.MEASUREMENT),
    'energy_aplus': (SensorDeviceClass.ENERGY, UnitOfEnergy.KILO_WATT_HOUR, SensorStateClass.TOTAL_INCREASING),
    'energy_aminus': (SensorDeviceClass.ENERGY, UnitOfEnergy.KILO_WATT_HOUR, SensorStateClass.TOTAL_INCREASING),
    'voltage': (SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT, SensorStateClass.MEASUREMENT),
    'current': (SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE, SensorStateClass.MEASUREMENT),
    # Signed: the sign shows the direction, so no percentage conversion.
    'power_factor': (SensorDeviceClass.POWER_FACTOR, None, SensorStateClass.MEASUREMENT),
}


def _local_time(value):
    """The meter reports cloud time as naive local time; assume HA's time zone."""
    return value.replace(tzinfo=dt_util.get_default_time_zone()) if value else None


@dataclass(frozen=True, kw_only=True)
class DiagnosticDescription(SensorEntityDescription):
    value_fn: Callable
    attrs_fn: Callable | None = None


DIAGNOSTICS = (
    DiagnosticDescription(
        key='wifi_signal', translation_key='wifi_signal', state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.wifi.get('signal_strength')),
    DiagnosticDescription(
        key='cloud_last_communication', translation_key='cloud_last_communication',
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda s: _local_time(s.cloud.get('last_communication'))),
    DiagnosticDescription(
        key='firmware_update', translation_key='firmware_update',
        value_fn=lambda s: s.firmware.get('state'),
        attrs_fn=lambda s: {k: s.firmware.get(k) for k in ('version', 'percentage', 'attempt', 'max_attempts')}),
    DiagnosticDescription(
        key='ct_rating', translation_key='ct_rating', device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        value_fn=lambda s: s.ct_rating,
        attrs_fn=lambda s: {'pending_rating': s.ct_rating_pending}),
)
# Only created when the meter reports it (house meters); device_config always
# arrives before the first reading, so presence at setup is reliable.
CONTRACTED_POWER = DiagnosticDescription(
    key='contracted_power', translation_key='contracted_power', device_class=SensorDeviceClass.POWER,
    native_unit_of_measurement=UnitOfPower.WATT, value_fn=lambda s: s.contracted_power)


async def async_setup_entry(hass, entry, async_add_entities):
    meter = entry.runtime_data
    # The meter also reports unconfigured endpoints, including endpoint 01, the
    # sum of all phases. Only endpoints with a non-empty topology are exposed,
    # so the same energy is never counted twice (see docs/decisions.md).
    entities = [MeterSensor(meter, ep, topology, field)
                for ep, topology in meter.snapshot.topology.items()
                for field in FIELDS]
    entities += [DiagnosticSensor(meter, description) for description in DIAGNOSTICS]
    if meter.snapshot.contracted_power is not None:
        entities.append(DiagnosticSensor(meter, CONTRACTED_POWER))
    async_add_entities(entities)


class MeterSensor(MeterEntity, SensorEntity):
    def __init__(self, meter, ep, topology, field):
        super().__init__(meter)
        self.ep, self.topology, self.field = ep, topology, field
        self._attr_device_class, self._attr_native_unit_of_measurement, self._attr_state_class = FIELDS[field]
        role = endpoint_role(meter.snapshot.topology, ep)
        if role not in ('solar', 'grid', 'home', 'load', 'bidirectional'):
            role = 'unknown'
        self._attr_translation_key = f'{role}_{field}'
        # Name the phase (as the meter reports it) only when several points are exposed.
        if len(meter.snapshot.topology) > 1:
            phase = meter.snapshot.phase(ep)
            if phase == 'RST':
                self._attr_translation_key += '_total'
            elif phase:
                self._attr_translation_key += '_phase'
                self._attr_translation_placeholders = {'phase': phase}
        self._attr_unique_id = f'{meter.mac}_{ep}_{field}'
        # A phase with no voltage at setup is not wired (for example a single-phase
        # inverter on a three-phase meter): keep its always-zero sensors disabled.
        # This only sets the default for new entities; users can enable them.
        if (meter.snapshot.phase(ep) in ('R', 'S', 'T')
                and meter.snapshot.modules.get(ep, {}).get('voltage') == 0):
            self._attr_entity_registry_enabled_default = False
        # When the meter's total (R+S+T) is exposed, it is the counter to use in
        # the Energy dashboard; per-phase energy counters start disabled so they
        # are not picked by mistake and counted twice.
        snapshot = meter.snapshot
        if (field.startswith('energy_') and snapshot.phase(ep) in ('R', 'S', 'T')
                and any(snapshot.phase(other) == 'RST' for other in snapshot.topology)):
            self._attr_entity_registry_enabled_default = False
        # The meter reports the total's power factor as 0.0 regardless of load
        # (seen on both reference meters), so it carries no information.
        if field == 'power_factor' and snapshot.phase(ep) == 'RST':
            self._attr_entity_registry_enabled_default = False

    @property
    def available(self):
        return (self.meter.available and self.ep in self.meter.snapshot.topology
                and self.field in self.meter.snapshot.modules.get(self.ep, {}))

    @property
    def native_value(self):
        if not self.available:
            return None
        val = self.meter.snapshot.modules[self.ep][self.field]
        return val / 1000 if self.field.startswith('energy_') else val

    @property
    def extra_state_attributes(self):
        snapshot = self.meter.snapshot
        return {'measuring_point': self.ep, 'phase': snapshot.phase(self.ep),
                'topology': snapshot.topology.get(self.ep),
                'polarity_inverted': snapshot.endpoint_config.get(self.ep, {}).get('polarity_inverted')}


class DiagnosticSensor(MeterEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, meter, description):
        super().__init__(meter)
        self.entity_description = description
        self._attr_unique_id = f'{meter.mac}_{description.key}'

    @property
    def available(self):
        return self.meter.available and self.entity_description.value_fn(self.meter.snapshot) is not None

    @property
    def native_value(self):
        return self.entity_description.value_fn(self.meter.snapshot) if self.meter.available else None

    @property
    def extra_state_attributes(self):
        attrs_fn = self.entity_description.attrs_fn
        return attrs_fn(self.meter.snapshot) if attrs_fn else None
