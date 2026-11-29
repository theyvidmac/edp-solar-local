"""Find EDP meters using HA DHCP cache and a user-initiated local HTTP scan."""
import asyncio
import ipaddress

import aiohttp
from homeassistant.components import dhcp, network
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .protocol import base_url, normalize_mac


async def _has_meter_page(session, host):
    try:
        async with session.get(base_url(host) + '/', allow_redirects=False,
                               timeout=aiohttp.ClientTimeout(total=2)) as response:
            if response.status != 200 or response.content_type != 'text/html':
                return False
            try:
                head = await response.content.readexactly(8192)
            except asyncio.IncompleteReadError as exc:
                head = exc.partial
            return all(marker in head for marker in (b'edp.svg', b'scripts.js', b'loadApp()'))
    except (ValueError, OSError, TimeoutError, aiohttp.ClientError):
        return False


async def discover(hass):
    """Return IP -> (expected MAC or None, human-readable source)."""
    found = {}
    for device in dhcp.async_discovered_service_info(hass):
        if device.hostname.lower().startswith('edp-meter-wifi'):
            try:
                host = str(device.ip)
                base_url(host)
                found[host] = (normalize_mac(device.macaddress), 'DHCP')
            except ValueError:
                continue
    hosts = set()
    for adapter in await network.async_get_adapters(hass):
        if not adapter['enabled']:
            continue
        for info in adapter['ipv4']:
            try:
                local = ipaddress.IPv4Address(info['address'])
                base_url(str(local))
                if local.is_link_local:
                    continue
                # Limit active probing to the local /24 at most, and 512 hosts total.
                prefix = max(24, int(info['network_prefix']))
                subnet = ipaddress.ip_network(f'{local}/{prefix}', strict=False)
                hosts.update(str(ip) for ip in subnet.hosts() if ip != local)
            except (ValueError, KeyError):
                continue
    session = async_get_clientsession(hass)
    semaphore = asyncio.Semaphore(48)

    async def check(host):
        async with semaphore:
            if await _has_meter_page(session, host):
                found.setdefault(host, (None, 'HTTP'))

    targets = sorted(hosts - found.keys(), key=ipaddress.IPv4Address)[:512]
    await asyncio.gather(*(check(host) for host in targets))
    return found
