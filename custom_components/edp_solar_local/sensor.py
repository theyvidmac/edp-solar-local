"""Expose the configured measuring points only (no duplicate aggregate)."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfEnergy, UnitOfPower, UnitOfElectricPotential, UnitOfElectricCurrent
from homeassistant.helpers.device_registry import DeviceInfo, CONNECTION_NETWORK_MAC, format_mac
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN
from .protocol import meter_role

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


async def async_setup_entry(hass, entry, async_add_entities):
    meter = entry.runtime_data
    # The meter can send an unconfigured aggregate plus individual phases.
    # Only expose endpoints whose topology is explicitly non-empty.
    async_add_entities([MeterSensor(meter, ep, topology, field)
                        for ep, topology in meter.snapshot.topology.items()
                        for field in FIELDS])


class MeterSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, meter, ep, topology, field):
        self.meter, self.ep, self.topology, self.field = meter, ep, topology, field
        self._attr_device_class, self._attr_native_unit_of_measurement, self._attr_state_class = FIELDS[field]
        role = meter_role({ep: topology})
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
        info = meter.snapshot.info
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, meter.mac)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(meter.mac))},
            name=meter.entry.title, manufacturer='EDP', model=str(info.get('model')),
            sw_version=info.get('fwVer'), hw_version=info.get('hwVer'),
            serial_number=info.get('serialNumber'),
        )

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

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, self.meter.signal, self.async_write_ha_state))
