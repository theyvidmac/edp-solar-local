# EDP Solar Local

Independent, unofficial Home Assistant custom integration maintained by [@theyvidmac](https://github.com/theyvidmac). Original implementation with AI assistance, based on the observed local HTTP/SSE behavior of EDP Meter Wi-Fi devices. No upstream cloud integration code or EDP JavaScript is included. Thanks to the Portuguese HA community for the original local-interface lead.

## Experimental beta

Known real-device evidence: model 4002, firmware 3.6.0, hardware 1.2, live `metering`, `info` and `device_config` SSE events. Installation and DHCP discovery were validated in Home Assistant with the initial beta; the new role-aware configuration and runtime still require live testing. The local interface may require physical activation according to the device manual. On model 4002, the only model confirmed so far, press and hold the external black button. The LED turns off, then blinks once, then blinks **twice**: release the button only after it blinks twice. Releasing earlier did not open the interface. Other models may use a different procedure; check the device manual. Then scan again or retry. Do not remove electrical covers, perform a reset or change Wi-Fi settings. Other models may use a different procedure; consult the manual. This button also enables pairing mode on some models. Do not reset or modify the meter. Keepalive is sent every 30 seconds only after identity and metering data are verified. No credentials, port forwarding or cloud service required. Continuous operation and other firmware versions are unverified.

## Install via HACS

Publish this repository and add its GitHub URL as a custom repository, category Integration, in HACS. Download EDP Solar Local, restart Home Assistant, then Settings > Devices & services > Add integration > EDP Solar Local. This is a custom repository, not a verified listing in the default HACS catalog. Choose **Discover on local network** or enter the meter's private IPv4 address manually. Add each meter separately. DHCP discoveries may also appear automatically. The discovery list identifies the role and phase type when the SSE interface is reachable. Unreadable meters are marked as unconfirmed, with a rescan option. Give each meter its automatically suggested name (or customize it), optionally prefix it with the property name, and assign it to a Home Assistant area. Each config flow creates one meter; repeat to add another. If the interface is off, the meter can be found through DHCP but cannot be configured until it becomes accessible.

Discovery checks HA's DHCP cache and, on explicit request, up to 512 local IPv4 addresses (at most a /24 per enabled adapter) for the EDP web page. A candidate is verified by its SSE identity before setup. Existing devices are matched by MAC, not IP; DHCP updates can reload the same config entry without changing entity IDs. If DHCP discovery is unavailable, use Reconfigure to update the IP; DHCP reservation is another fallback. Remote properties require private network connectivity, e.g. a site-to-site VPN. Never expose the meter HTTP interface to the internet.

## Sensors

Each configured measuring point (endpoint) gets these sensors:
- positive and negative active power (W)
- positive and negative active energy (kWh)
- voltage, current and signed power factor

Unconfigured endpoints are not exposed. Endpoint 01 is usually unconfigured; it is the sum of the three phases, so exposing it would double-count energy. When several endpoints are exposed, names end with the phase the meter reports ("phase R/S/T" or "total").

Notes:
- **Unwired phases start disabled.** A phase reading 0 V when the meter is added (for example the two unused phases of a single-phase inverter on a three-phase meter) has its sensors disabled by default. Enable them in the entity settings if needed.
- **Updates every 10 seconds by default.** The meter streams a reading about every second; states are written at most every 10 seconds to spare the recorder. Change it under **Configure** on the integration (1–300 s, applies immediately). Values below 5 s need confirmation and log a warning: they make the recorder database grow much faster and can wear out SD cards.
- **Energy dashboard: check the direction first.** On the observed production meter, negative power and energy are production, but do not assume that on every installation. Each sensor's `polarity_inverted` attribute shows whether the meter inverts that endpoint.
- **Not included yet:** consumption and surplus sensors derived from the grid meter, because they need validated grid-meter readings.
- **Topology changes** may need an integration reload.

## Diagnostics

Each meter also has diagnostic entities. Each one is unavailable while the meter does not report it.
- **Wi-Fi:** connected, plus signal strength (0–3 bars).
- **EDP cloud:** connected, plus the time of the last communication.
- **Firmware update:** state, with version and progress as attributes.
- **Current transformer rating:** in A.
- **Contracted power:** in W, on house meters that report it.

SSIDs, IP addresses and cloud host names are never stored.

## Documentation

- [Design decisions](docs/decisions.md): why endpoints are hidden, how phases are named, polarity, update rate, privacy.
- [Observed protocol](docs/protocol.md): HTTP paths and SSE events of the local interface.

## Development

Protocol tests need only Python 3.13+ and aiohttp:

```bash
python -m unittest discover -s tests -p "test_protocol.py"
```

The Home Assistant tests also need `pytest-homeassistant-custom-component` plus the requirements of HA's `dhcp` and `network` components (see `.github/workflows/validate.yml`):

```bash
pytest tests/ha
```

## License

MIT. EDP is a third-party trademark; this project is not affiliated with EDP.
