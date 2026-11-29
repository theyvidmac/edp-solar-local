"""Configure independent EDP meters by stable MAC address."""
import asyncio

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import selector

from .const import DOMAIN, CONF_MAC
from .protocol import normalize_mac, probe
from .discovery import discover


class EdpSolarLocalConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _validate(self, host, expected_mac=None):
        snapshot = await probe(async_get_clientsession(self.hass), host)
        mac = normalize_mac(snapshot.info['macAddr'])
        if expected_mac and mac != expected_mac:
            raise ValueError('Different device at address')
        return mac

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id='user', menu_options=['scan', 'manual'])

    async def async_step_scan(self, user_input=None):
        errors = {}
        if user_input is None:
            configured = {entry.data.get(CONF_MAC) for entry in self._async_current_entries()}
            self._candidates = {host: detail for host, detail in (await discover(self.hass)).items()
                                if detail[0] is None or detail[0] not in configured}
            if not self._candidates:
                return self.async_abort(reason='no_devices')
        else:
            host = user_input[CONF_HOST]
            try:
                expected_mac = self._candidates[host][0]
                mac = await self._validate(host, expected_mac)
            except (KeyError, ValueError, TimeoutError, aiohttp.ClientError, OSError):
                errors['base'] = 'cannot_connect'
            else:
                await self.async_set_unique_id(mac)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(title=user_input[CONF_NAME], data={
                    CONF_HOST: host, CONF_MAC: mac, CONF_NAME: user_input[CONF_NAME]})
        options = [{'value': host, 'label': f'EDP Meter — {host} ({detail[1]})'}
                   for host, detail in sorted(self._candidates.items())]
        return self.async_show_form(step_id='scan', data_schema=vol.Schema({
            vol.Required(CONF_HOST): selector.SelectSelector(selector.SelectSelectorConfig(options=options)),
            vol.Required(CONF_NAME, default='EDP Solar'): str,
        }), errors=errors)

    async def async_step_manual(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                host = user_input[CONF_HOST].strip()
                mac = await self._validate(host)
            except (ValueError, asyncio.TimeoutError, aiohttp.ClientError, OSError):
                errors['base'] = 'cannot_connect'
            else:
                await self.async_set_unique_id(mac)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(title=user_input[CONF_NAME], data={
                    CONF_HOST: host, CONF_MAC: mac, CONF_NAME: user_input[CONF_NAME]})
        return self.async_show_form(step_id='manual', data_schema=vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_NAME, default='EDP Solar'): str,
        }), errors=errors)

    async def async_step_dhcp(self, discovery_info):
        try:
            mac = normalize_mac(discovery_info.macaddress)
        except ValueError:
            return self.async_abort(reason='not_supported')
        await self.async_set_unique_id(mac)
        # DHCP identifies the MAC; runtime independently verifies it before accepting data.
        self._abort_if_unique_id_configured(updates={CONF_HOST: str(discovery_info.ip)})
        if not discovery_info.hostname.lower().startswith('edp-meter-wifi'):
            return self.async_abort(reason='not_supported')
        self._discovered_host = str(discovery_info.ip)
        self._discovered_mac = mac
        self.context['title_placeholders'] = {'name': discovery_info.hostname}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                await self._validate(self._discovered_host, self._discovered_mac)
            except (ValueError, asyncio.TimeoutError, aiohttp.ClientError, OSError):
                errors['base'] = 'cannot_connect'
            else:
                return self.async_create_entry(title=user_input[CONF_NAME], data={
                    CONF_HOST: self._discovered_host, CONF_MAC: self._discovered_mac,
                    CONF_NAME: user_input[CONF_NAME]})
        return self.async_show_form(step_id='discovery_confirm', data_schema=vol.Schema({
            vol.Required(CONF_NAME, default='EDP Solar'): str,
        }), errors=errors, description_placeholders={'host': self._discovered_host})

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            try:
                host = user_input[CONF_HOST].strip()
                await self._validate(host, entry.data[CONF_MAC])
            except (ValueError, asyncio.TimeoutError, aiohttp.ClientError, OSError):
                errors['base'] = 'cannot_connect'
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_HOST: host})
        return self.async_show_form(step_id='reconfigure', data_schema=vol.Schema({
            vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
        }), errors=errors)
