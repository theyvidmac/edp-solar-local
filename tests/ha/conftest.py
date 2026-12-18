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


def snapshot():
    s = Snapshot()
    for kind, data in EVENTS:
        s.update(kind, data)
    return s


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_meter():
    """Patch the network: probe returns a snapshot, the stream replays EVENTS then idles."""
    async def events(session, host):
        for item in EVENTS:
            yield item
        await asyncio.Event().wait()

    with (patch('custom_components.edp_solar_local.probe', AsyncMock(return_value=snapshot())),
          patch('custom_components.edp_solar_local.config_flow.probe', AsyncMock(return_value=snapshot())) as probe,
          patch('custom_components.edp_solar_local.events', events),
          patch('custom_components.edp_solar_local.keepalive', AsyncMock())):
        yield probe
