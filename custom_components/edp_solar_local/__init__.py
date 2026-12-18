"""EDP Solar Local integration."""
import asyncio
import logging

import aiohttp
from homeassistant.const import CONF_HOST, Platform
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, CONF_MAC
from .protocol import Snapshot, events, keepalive, normalize_mac, probe

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR]
EXPECTED_ERRORS = (ValueError, TimeoutError, aiohttp.ClientError, StopAsyncIteration, OSError)


class Meter:
    def __init__(self, hass, entry, snapshot):
        self.hass = hass
        self.entry = entry
        self.session = async_get_clientsession(hass)
        self.host = entry.data[CONF_HOST]
        self.mac = entry.data[CONF_MAC]
        self.snapshot = snapshot
        self.available = True
        self.signal = f'{DOMAIN}_{entry.entry_id}'
        self.task = None

    def notify(self):
        async_dispatcher_send(self.hass, self.signal)

    async def _keepalive_loop(self):
        while True:
            await keepalive(self.session, self.host)
            await asyncio.sleep(30)

    async def _read(self):
        snapshot = Snapshot()
        stream = events(self.session, self.host)
        keep_task = None
        try:
            # Confirm identity and wait for metering before maintaining the interface.
            async with asyncio.timeout(18):
                while not snapshot.ready:
                    kind, data = await anext(stream)
                    snapshot.update(kind, data)
                    if snapshot.info and normalize_mac(snapshot.info['macAddr']) != self.mac:
                        raise ValueError('Meter identity changed')
            self.snapshot = snapshot
            self.available = True
            self.notify()
            keep_task = asyncio.create_task(self._keepalive_loop())
            last_meter = asyncio.get_running_loop().time()
            while True:
                kind, data = await asyncio.wait_for(anext(stream), timeout=40)
                snapshot.update(kind, data)
                if snapshot.info and normalize_mac(snapshot.info['macAddr']) != self.mac:
                    raise ValueError('Meter identity changed')
                if keep_task.done():
                    keep_task.result()
                if kind == 'metering' and snapshot.ready:
                    last_meter = asyncio.get_running_loop().time()
                    self.notify()
                elif asyncio.get_running_loop().time() - last_meter > 40:
                    raise TimeoutError('No recent measurements')
        finally:
            if keep_task:
                keep_task.cancel()
                await asyncio.gather(keep_task, return_exceptions=True)
            await stream.aclose()

    async def run(self):
        """Keep the stream open forever; any failure marks the meter unavailable."""
        delay = 5
        while True:
            try:
                await self._read()
            except EXPECTED_ERRORS:
                if self.available:
                    _LOGGER.warning('EDP meter disconnected; retrying (maintenance mode may be required)')
                    delay = 5
            except Exception:  # noqa: BLE001 - never let the loop die with stale values shown
                _LOGGER.exception('Unexpected error reading EDP meter; retrying')
                if self.available:
                    delay = 5
            self.available = False
            self.notify()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)


async def async_setup_entry(hass, entry):
    try:
        snapshot = await probe(async_get_clientsession(hass), entry.data[CONF_HOST])
        if normalize_mac(snapshot.info['macAddr']) != entry.data[CONF_MAC]:
            raise ValueError('Meter identity changed')
    except (ValueError, TimeoutError, aiohttp.ClientError, OSError) as exc:
        raise ConfigEntryNotReady('EDP local interface unavailable; check maintenance mode') from exc
    meter = Meter(hass, entry, snapshot)
    entry.runtime_data = meter
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    meter.task = entry.async_create_background_task(hass, meter.run(), 'EDP local stream')
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    if entry.runtime_data.task:
        entry.runtime_data.task.cancel()
        await asyncio.gather(entry.runtime_data.task, return_exceptions=True)
    return True
