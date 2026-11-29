"""Independent client for the observed EDP local HTTP/SSE protocol."""
import asyncio
import ipaddress
import json
import math
import re
from dataclasses import dataclass, field

import aiohttp

FIELDS = ('power_aplus', 'power_aminus', 'energy_aplus', 'energy_aminus',
          'voltage', 'current', 'power_factor')


def normalize_mac(value):
    value = re.sub(r'[:-]', '', str(value)).lower()
    if not re.fullmatch(r'[0-9a-f]{12}', value):
        raise ValueError('Invalid MAC address')
    return value


def base_url(host):
    # Only local/private IPv4 addresses: this interface is unencrypted HTTP.
    address = ipaddress.IPv4Address(host)
    if not (address.is_private and not address.is_loopback and not address.is_unspecified
            and not address.is_multicast and not address.is_reserved):
        raise ValueError('Use a private IPv4 address')
    return f'http://{address}'


async def events(session, host):
    """Yield complete JSON SSE events. Never follow redirects."""
    async with session.get(base_url(host) + '/events',
                           headers={'Accept': 'text/event-stream'}, allow_redirects=False,
                           timeout=aiohttp.ClientTimeout(total=None, sock_connect=5, sock_read=40)) as response:
        if response.status != 200 or response.content_type != 'text/event-stream':
            raise ValueError('Not an EDP event stream')
        event, lines = '', []
        async for raw in response.content:
            line = raw.decode('utf-8').rstrip('\r\n')
            if not line:
                if event and lines:
                    try:
                        payload = json.loads('\n'.join(lines))
                    except ValueError:
                        payload = None
                    if isinstance(payload, dict):
                        yield event, payload
                event, lines = '', []
            elif line.startswith('event:'):
                event = line[6:].lstrip(' ')
            elif line.startswith('data:'):
                lines.append(line[5:].lstrip(' '))
                if sum(map(len, lines)) > 262144:
                    raise ValueError('Oversized SSE event')


async def keepalive(session, host):
    async with session.post(base_url(host) + '/keepalive', headers={'language': '0'},
                            data='', allow_redirects=False,
                            timeout=aiohttp.ClientTimeout(total=6)) as response:
        if response.status != 200:
            raise ValueError('Keepalive rejected')
        await response.read()


@dataclass
class Snapshot:
    info: dict = field(default_factory=dict)
    topology: dict = field(default_factory=dict)
    modules: dict = field(default_factory=dict)
    config_seen: bool = False

    def update(self, event, data):
        if event == 'info':
            normalize_mac(data.get('macAddr'))
            if not data.get('model') or not data.get('serialNumber'):
                raise ValueError('Not a recognized meter')
            # Keep only useful device metadata; never retain network credentials.
            self.info = {key: data.get(key) for key in ('macAddr', 'model', 'serialNumber', 'fwVer', 'hwVer', 'isThreePhase')}
        elif event == 'device_config':
            endpoints = data.get('endpoints')
            if not isinstance(endpoints, list):
                return
            self.topology = {str(x['endpoint']).zfill(2): x['topology'] for x in endpoints
                             if isinstance(x, dict) and x.get('endpoint') in (1, 2, 3, 4)
                             and isinstance(x.get('topology'), str) and x['topology'] != 'EMPTY'}
            self.config_seen = True
        elif event == 'metering':
            modules = data.get('modules')
            if not isinstance(modules, list):
                return
            parsed = {}
            for m in modules:
                if not isinstance(m, dict) or str(m.get('ep')) not in ('01', '02', '03', '04'):
                    continue
                values = {k: m[k] for k in FIELDS if isinstance(m.get(k), (int, float))
                          and not isinstance(m[k], bool) and math.isfinite(m[k])}
                if values:
                    parsed[str(m['ep'])] = values
            self.modules = parsed

    @property
    def ready(self):
        return bool(self.info and self.config_seen and any(ep in self.modules for ep in self.topology))


async def probe(session, host, timeout=18):
    """Get a complete initial snapshot and close the stream."""
    snapshot = Snapshot()
    async with asyncio.timeout(timeout):
        # Read identity before making any POST to a newly supplied address.
        stream = events(session, host)
        try:
            async for kind, data in stream:
                snapshot.update(kind, data)
                if snapshot.ready:
                    return snapshot
        finally:
            await stream.aclose()
    raise ValueError('No metering data received')


ROLE_BY_TOPOLOGY = {
    'MODULOPRODUCAO': 'solar', 'GERALPRODUCAO': 'solar',
    'GERALBI': 'grid', 'GERAL': 'home',
    'MODULOCONSUMO': 'load', 'MODULOBI': 'bidirectional',
}

def meter_role(topology):
    """Classify configured points, never guess from IP or power sign."""
    roles = {ROLE_BY_TOPOLOGY.get(value, 'unknown') for value in topology.values() if value != 'EMPTY'}
    if not roles:
        return 'unknown'
    return next(iter(roles)) if len(roles) == 1 else 'mixed'
