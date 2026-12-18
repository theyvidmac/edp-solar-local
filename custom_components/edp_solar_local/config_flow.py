"""Configure independent EDP meters by stable MAC address."""
import asyncio

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    DOMAIN, CONF_MAC, CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL, MIN_UPDATE_INTERVAL,
    MAX_UPDATE_INTERVAL, RECOMMENDED_MIN_UPDATE_INTERVAL)
from .protocol import normalize_mac, probe, meter_role, base_url
from . import warn_short_interval
from .discovery import discover
from .localization import label

ERRORS = (ValueError, KeyError, TimeoutError, aiohttp.ClientError, OSError)


def _valid_host(host):
    try:
        base_url(host)
    except ValueError:
        return False
    return True


class EdpSolarLocalConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EdpSolarLocalOptionsFlow()

    def _text(self, key):
        return label(self.hass.config.language, key)

    def _label(self, snapshot):
        return self._text(meter_role(snapshot.topology))

    def _default_name(self, snapshot):
        return f'EDP — {self._label(snapshot)}'

    async def _validate(self, host, expected_mac=None, timeout=18):
        snapshot = await probe(async_get_clientsession(self.hass), host, timeout=timeout)
        mac = normalize_mac(snapshot.info['macAddr'])
        if expected_mac and mac != expected_mac:
            raise ValueError('Different device at address')
        return snapshot

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id='user', menu_options=['scan', 'manual'])

    async def _read_candidates(self):
        configured = {entry.data.get(CONF_MAC) for entry in self._async_current_entries()}
        self._candidates = {host: detail for host, detail in (await discover(self.hass)).items()
                            if detail[0] is None or detail[0] not in configured}
        self._snapshots = {}
        semaphore = asyncio.Semaphore(6)

        async def read(host, detail):
            async with semaphore:
                try:
                    snapshot = await self._validate(host, detail[0], timeout=7)
                except ERRORS:
                    return
                if normalize_mac(snapshot.info['macAddr']) in configured:
                    self._candidates.pop(host, None)
                else:
                    self._snapshots[host] = snapshot

        await asyncio.gather(*(read(host, detail) for host, detail in list(self._candidates.items())))

    def _candidate_label(self, host, detail):
        snapshot = self._snapshots.get(host)
        if snapshot is None:
            return f'EDP — {host} — ' + self._text('pending')
        phases = self._text('three_phase' if snapshot.info.get('isThreePhase') else 'single_phase')
        return f'{self._label(snapshot)} — {host} — {phases}'

    async def async_step_scan(self, user_input=None):
        errors = {}
        if user_input is None or user_input.get(CONF_HOST) == 'rescan':
            await self._read_candidates()
        else:
            host = user_input[CONF_HOST]
            try:
                snapshot = await self._validate(host, self._candidates[host][0])
            except ERRORS:
                self._snapshots.pop(host, None)
                errors['base'] = 'cannot_connect'
            else:
                return await self._prepare_name(host, snapshot)
        if not self._candidates:
            errors['base'] = 'no_devices'
        options = [{'value': host, 'label': self._candidate_label(host, detail)}
                   for host, detail in sorted(self._candidates.items(), key=lambda item: (item[0] not in self._snapshots, item[0]))]
        options.append({'value': 'rescan', 'label': self._text('rescan')})
        return self.async_show_form(step_id='scan', data_schema=vol.Schema({
            vol.Required(CONF_HOST): selector.SelectSelector(selector.SelectSelectorConfig(options=options)),
        }), errors=errors)

    async def _prepare_name(self, host, snapshot):
        self._selected_host = host
        self._selected_mac = normalize_mac(snapshot.info['macAddr'])
        self._selected_snapshot = snapshot
        if self.source == config_entries.SOURCE_USER:
            for flow in self._async_in_progress(
                include_uninitialized=True,
                match_context={
                    "unique_id": self._selected_mac,
                    "source": config_entries.SOURCE_DHCP,
                },
            ):
                self.hass.config_entries.flow.async_abort(
                    flow["flow_id"]
                )

        await self.async_set_unique_id(self._selected_mac)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        return await self.async_step_name()

    async def async_step_name(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                snapshot = await self._validate(self._selected_host, self._selected_mac)
            except ERRORS:
                errors['base'] = 'cannot_connect'
            else:
                name = user_input[CONF_NAME].strip() or self._default_name(snapshot)
                property_name = user_input.get('property', '').strip()
                title = f'{property_name} — {name}' if property_name else name
                self._abort_if_unique_id_configured(updates={CONF_HOST: self._selected_host})
                # The name and property only form the title; the meter is found by MAC.
                return self.async_create_entry(title=title, data={
                    CONF_HOST: self._selected_host, CONF_MAC: self._selected_mac})
        return self.async_show_form(step_id='name', data_schema=vol.Schema({
            vol.Required(CONF_NAME, default=self._default_name(self._selected_snapshot)): str,
            vol.Optional('property'): str,
        }), errors=errors, description_placeholders={'role': self._label(self._selected_snapshot), 'host': self._selected_host})

    async def async_step_manual(self, user_input=None):
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if not _valid_host(host):
                errors['base'] = 'invalid_host'
            else:
                try:
                    snapshot = await self._validate(host)
                except ERRORS:
                    errors['base'] = 'cannot_connect'
                else:
                    return await self._prepare_name(host, snapshot)
        return self.async_show_form(step_id='manual', data_schema=vol.Schema({
            vol.Required(CONF_HOST): str,
        }), errors=errors)

    async def async_step_dhcp(self, discovery_info):
        try:
            mac = normalize_mac(discovery_info.macaddress)
            base_url(str(discovery_info.ip))
        except ValueError:
            return self.async_abort(reason='not_supported')
        await self.async_set_unique_id(mac)
        self._abort_if_unique_id_configured(updates={CONF_HOST: str(discovery_info.ip)})
        if not discovery_info.hostname.lower().startswith('edp-meter-wifi'):
            return self.async_abort(reason='not_supported')
        self._discovered_host = str(discovery_info.ip)
        self._discovered_mac = mac
        self.context['title_placeholders'] = {'name': discovery_info.hostname}
        try:
            snapshot = await self._validate(self._discovered_host, mac, timeout=7)
        except ERRORS:
            return await self.async_step_discovery_confirm()
        self.context['title_placeholders'] = {'name': self._default_name(snapshot)}
        return await self._prepare_name(self._discovered_host, snapshot)

    async def async_step_discovery_confirm(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                snapshot = await self._validate(self._discovered_host, self._discovered_mac)
            except ERRORS:
                errors['base'] = 'cannot_connect'
            else:
                return await self._prepare_name(self._discovered_host, snapshot)
        return self.async_show_form(step_id='discovery_confirm', data_schema=vol.Schema({}),
                                    errors=errors, description_placeholders={'host': self._discovered_host})

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if not _valid_host(host):
                errors['base'] = 'invalid_host'
            else:
                try:
                    await self._validate(host, entry.data[CONF_MAC])
                except ERRORS:
                    errors['base'] = 'cannot_connect'
                else:
                    return self.async_update_reload_and_abort(entry, data_updates={CONF_HOST: host})
        return self.async_show_form(step_id='reconfigure', data_schema=vol.Schema({
            vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
        }), errors=errors)


class EdpSolarLocalOptionsFlow(config_entries.OptionsFlow):
    """Set how often entity states are written; short intervals need confirmation."""

    def _placeholders(self, **extra):
        return {'default': str(DEFAULT_UPDATE_INTERVAL),
                'recommended': str(RECOMMENDED_MIN_UPDATE_INTERVAL), **extra}

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            self._interval = int(user_input[CONF_UPDATE_INTERVAL])
            if self._interval < RECOMMENDED_MIN_UPDATE_INTERVAL:
                return await self.async_step_confirm_short_interval()
            return self._save()
        current = self.config_entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
        return self.async_show_form(step_id='init', data_schema=vol.Schema({
            vol.Required(CONF_UPDATE_INTERVAL, default=current): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_UPDATE_INTERVAL, max=MAX_UPDATE_INTERVAL, step=1,
                    unit_of_measurement='s', mode=selector.NumberSelectorMode.BOX)),
        }), description_placeholders=self._placeholders())

    async def async_step_confirm_short_interval(self, user_input=None):
        if user_input is not None:
            return self._save()
        return self.async_show_form(step_id='confirm_short_interval', data_schema=vol.Schema({}),
                                    description_placeholders=self._placeholders(interval=str(self._interval)))

    def _save(self):
        warn_short_interval(self._interval)
        return self.async_create_entry(data={CONF_UPDATE_INTERVAL: self._interval})
