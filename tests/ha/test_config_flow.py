"""Config flow: manual entry, errors, scan and reconfigure."""
from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.edp_solar_local.const import DOMAIN
from .conftest import MAC


async def _menu(hass, option):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={'source': config_entries.SOURCE_USER})
    assert result['type'] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(result['flow_id'], {'next_step_id': option})


async def test_manual_creates_entry(hass, mock_meter):
    result = await _menu(hass, 'manual')
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': ' 192.168.1.50 '})
    assert result['step_id'] == 'name'
    result = await hass.config_entries.flow.async_configure(
        result['flow_id'], {'name': 'Solar', 'property': 'Casa'})
    assert result['type'] is FlowResultType.CREATE_ENTRY
    assert result['title'] == 'Casa — Solar'
    assert result['data'] == {'host': '192.168.1.50', 'mac': MAC}
    assert result['result'].unique_id == MAC


async def test_manual_invalid_host(hass, mock_meter):
    result = await _menu(hass, 'manual')
    for host in ('8.8.8.8', 'meter.local', '127.0.0.1', '100.100.1.2'):
        result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': host})
        assert result['errors'] == {'base': 'invalid_host'}
    mock_meter.assert_not_called()


async def test_manual_cannot_connect(hass, mock_meter):
    mock_meter.side_effect = TimeoutError
    result = await _menu(hass, 'manual')
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': '192.168.1.50'})
    assert result['errors'] == {'base': 'cannot_connect'}


async def test_already_configured(hass, mock_meter):
    MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={'host': '192.168.1.10', 'mac': MAC}).add_to_hass(hass)
    result = await _menu(hass, 'manual')
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': '192.168.1.50'})
    assert result['type'] is FlowResultType.ABORT
    assert result['reason'] == 'already_configured'


async def test_scan_without_devices(hass, mock_meter):
    with patch('custom_components.edp_solar_local.config_flow.discover', AsyncMock(return_value={})):
        result = await _menu(hass, 'scan')
    assert result['step_id'] == 'scan'
    assert result['errors'] == {'base': 'no_devices'}


async def test_scan_lists_meter(hass, mock_meter):
    found = {'192.168.1.50': (MAC, 'DHCP')}
    with patch('custom_components.edp_solar_local.config_flow.discover', AsyncMock(return_value=found)):
        result = await _menu(hass, 'scan')
        assert result['errors'] == {}
        result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': '192.168.1.50'})
    assert result['step_id'] == 'name'


async def test_reconfigure(hass, mock_meter):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={'host': '192.168.1.10', 'mac': MAC})
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': 'not-an-ip'})
    assert result['errors'] == {'base': 'invalid_host'}
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': '192.168.1.50'})
    assert result['type'] is FlowResultType.ABORT
    assert result['reason'] == 'reconfigure_successful'
    assert entry.data['host'] == '192.168.1.50'
    await hass.async_block_till_done()  # let the scheduled reload finish
    assert await hass.config_entries.async_unload(entry.entry_id)


def _dhcp(hostname='edp-meter-wifi', ip='192.168.1.50'):
    from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
    return DhcpServiceInfo(ip=ip, hostname=hostname, macaddress=MAC)


async def test_dhcp_updates_known_meter(hass, mock_meter):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={'host': '192.168.1.10', 'mac': MAC})
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={'source': config_entries.SOURCE_DHCP}, data=_dhcp())
    assert result['reason'] == 'already_configured'
    assert entry.data['host'] == '192.168.1.50'


async def test_dhcp_new_meter_and_unsupported(hass, mock_meter):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={'source': config_entries.SOURCE_DHCP}, data=_dhcp(hostname='printer'))
    assert result['reason'] == 'not_supported'
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={'source': config_entries.SOURCE_DHCP}, data=_dhcp())
    assert result['step_id'] == 'name'


async def test_options_interval(hass, mock_meter, caplog):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={'host': '192.168.1.50', 'mac': MAC})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result['step_id'] == 'init'
    assert result['description_placeholders'] == {'default': '10', 'recommended': '5'}
    result = await hass.config_entries.options.async_configure(result['flow_id'], {'update_interval': 30})
    assert result['type'] is FlowResultType.CREATE_ENTRY
    assert entry.options == {'update_interval': 30}
    assert 'below the recommended' not in caplog.text


async def test_options_short_interval_needs_confirmation(hass, mock_meter, caplog):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={'host': '192.168.1.50', 'mac': MAC})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result['flow_id'], {'update_interval': 2})
    assert result['step_id'] == 'confirm_short_interval'
    assert result['description_placeholders']['interval'] == '2'
    assert entry.options == {}  # nothing saved until confirmed
    result = await hass.config_entries.options.async_configure(result['flow_id'], {})
    assert result['type'] is FlowResultType.CREATE_ENTRY
    assert entry.options == {'update_interval': 2}
    assert 'EDP update interval is 2 s, below the recommended 5 s' in caplog.text


async def test_options_interval_range(hass, mock_meter):
    import voluptuous as vol
    import pytest
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={'host': '192.168.1.50', 'mac': MAC})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    for bad in (0, 301):
        with pytest.raises(vol.Invalid):
            await hass.config_entries.options.async_configure(result['flow_id'], {'update_interval': bad})


async def test_house_meter_default_name(hass, house_meter):
    result = await _menu(hass, 'manual')
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'host': '192.168.1.51'})
    assert result['step_id'] == 'name'
    assert result['description_placeholders']['role'] == 'House meter (grid)'
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'name': '', 'property': ''})
    assert result['title'] == 'EDP — House meter (grid)'
