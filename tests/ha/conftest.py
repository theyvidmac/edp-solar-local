"""Fixtures for Home Assistant tests: a fake meter streaming real-shaped events."""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

import custom_components.edp_solar_local.config_flow  # noqa: F401 - make it patchable
from custom_components.edp_solar_local.protocol import Snapshot

MAC = '020000000001'
INFO = {'macAddr': '02:00:00:00:00:01', 'model': '4002', 'serialNumber': 'DEMO', 'fwVer': '3.6.0',
        'hwVer': '1.2', 'isThreePhase': True, 'devId': MAC, 'is4G': False, 'isDisplay': False}
CONFIG = {'ti': 60, 'newTi': 60, 'supportedTi': [60, 450], 'endpoints': [
    {'endpoint': 4, 'topology': 'MODULOPRODUCAO', 'polarityInverted': False, 'discovered': True},
    {'endpoint': 3, 'topology': 'MODULOPRODUCAO', 'polarityInverted': False, 'discovered': True},
    {'endpoint': 2, 'topology': 'MODULOPRODUCAO', 'polarityInverted': False, 'discovered': True},
    {'endpoint': 1, 'topology': 'EMPTY', 'polarityInverted': False, 'discovered': True}]}


def _module(ep, phase, voltage, power):
    return {'ep': ep, 'phase': phase, 'power_aplus': 0, 'power_aminus': power, 'energy_aplus': 5678,
            'energy_aminus': 1234567, 'voltage': voltage, 'current': 0.5, 'power_factor': -0.84}


METERING = {'modules': [_module('02', 'R', 0, 0), _module('03', 'S', 0, 0),
                        _module('04', 'T', 240, 100), _module('01', 'RST', 240, 100)]}
WIFI = {'connected': 1, 'signalStrength': 3, 'connectionName': 'home-network', 'passwordRequired': 0, 'ipAddr': '192.168.1.50'}
CLOUD = {'connected': 1, 'endpoint': 'example.iot.amazonaws.com', 'lastComm': '15:16 18/12/2026', 'certDownloadFailed': False}
FIRMWARE = {'state': 'IDLE', 'version': '', 'attempt': 1, 'maxAttempts': 3, 'percentage': -1}
EVENTS = [('info', INFO), ('aws_connection', CLOUD), ('wifi_connection', WIFI), ('device_config', CONFIG),
          ('fw_update', FIRMWARE), ('metering', METERING)]


HOUSE_MAC = '020000000002'
HOUSE_EVENTS = [
    ('info', {**INFO, 'macAddr': '02:00:00:00:00:02', 'devId': HOUSE_MAC, 'serialNumber': 'HOUSE'}),
    ('device_config', {'ti': 60, 'newTi': 60, 'supportedTi': [60, 450], 'endpoints': [
        {'endpoint': 4, 'topology': 'MODULOBI', 'polarityInverted': False, 'discovered': True},
        {'endpoint': 3, 'topology': 'MODULOBI', 'polarityInverted': False, 'discovered': True},
        {'endpoint': 2, 'topology': 'MODULOBI', 'polarityInverted': False, 'discovered': True},
        {'endpoint': 1, 'topology': 'GERALBI', 'contractedPower': 6900, 'polarityInverted': False, 'discovered': True}]}),
    ('wifi_connection', WIFI), ('aws_connection', CLOUD), ('fw_update', FIRMWARE),
    ('metering', {'modules': [_module('02', 'R', 231, 0), _module('03', 'S', 239, 0),
                              _module('04', 'T', 241, 0), _module('01', 'RST', 237, 0)]}),
]


def snapshot(events=EVENTS):
    s = Snapshot()
    for kind, data in events:
        s.update(kind, data)
    return s


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _patch_meter(sequence):
    """Patch the network: probe returns a snapshot, the stream replays the events then idles."""
    async def events(session, host):
        for item in sequence:
            yield item
        await asyncio.Event().wait()

    return (patch('custom_components.edp_solar_local.probe', AsyncMock(return_value=snapshot(sequence))),
            patch('custom_components.edp_solar_local.config_flow.probe', AsyncMock(return_value=snapshot(sequence))),
            patch('custom_components.edp_solar_local.events', events),
            patch('custom_components.edp_solar_local.keepalive', AsyncMock()))


@pytest.fixture
def mock_meter():
    """The solar production meter: 3 production phases, endpoint 01 unconfigured."""
    a, b, c, d = _patch_meter(EVENTS)
    with a, b as probe, c, d:
        yield probe


@pytest.fixture
def house_meter():
    """The house (grid) meter: GERALBI total on 01 and MODULOBI phases on 02-04."""
    a, b, c, d = _patch_meter(HOUSE_EVENTS)
    with a, b as probe, c, d:
        yield probe
