# EDP Solar Local

Independent, unofficial Home Assistant custom integration maintained by [@theyvidmac](https://github.com/theyvidmac). Original implementation with AI assistance, based on the observed local HTTP/SSE behavior of EDP Meter Wi-Fi devices. No upstream cloud integration code or EDP JavaScript is included. Thanks to the Portuguese HA community for the original local-interface lead.

## Experimental beta

Known real-device evidence: model 4002, firmware 3.6.0, hardware 1.2, live `metering`, `info` and `device_config` SSE events. Installation and DHCP discovery were validated in Home Assistant with the initial beta; the new role-aware configuration and runtime still require live testing. The local interface may require physical activation according to the device manual. On compatible meters, hold the external black button for about 10 seconds (5–10 seconds, until the LED flashes once). Then scan again or retry. Do not remove electrical covers, perform a reset or change Wi-Fi settings. Other models may use a different procedure; consult the manual. This button also enables pairing mode on some models. Do not reset or modify the meter. Keepalive is sent every 30 seconds only after identity and metering data are verified. No credentials, port forwarding or cloud service required. Continuous operation and other firmware versions are unverified.

## Install via HACS

Publish this repository and add its GitHub URL as a custom repository, category Integration, in HACS. Download EDP Solar Local, restart Home Assistant, then Settings > Devices & services > Add integration > EDP Solar Local. This is a custom repository, not a verified listing in the default HACS catalog. Choose **Discover on local network** or enter the meter's private IPv4 address manually. Add each meter separately. DHCP discoveries may also appear automatically. The discovery list identifies the role and phase type when the SSE interface is reachable. Unreadable meters are marked as unconfirmed, with a rescan option. Give each meter its automatically suggested name (or customize it), optionally prefix it with the property name, and assign it to a Home Assistant area. Each config flow creates one meter; repeat to add another. If the interface is off, the meter can be found through DHCP but cannot be configured until it becomes accessible.

Discovery checks HA's DHCP cache and, on explicit request, up to 512 local IPv4 addresses (at most a /24 per enabled adapter) for the EDP web page. A candidate is verified by its SSE identity before setup. Existing devices are matched by MAC, not IP; DHCP updates can reload the same config entry without changing entity IDs. If DHCP discovery is unavailable, use Reconfigure to update the IP; DHCP reservation is another fallback. Remote properties require private network connectivity, e.g. a site-to-site VPN. Never expose the meter HTTP interface to the internet.

## Sensors

Only configured non-empty measuring points are exposed to avoid duplicate unconfigured aggregates. Positive/negative energy in kWh, positive/negative power in W, voltage, current, signed power factor. Map the correct energy counters in the Energy dashboard after checking the device topology. On the observed production meter, EP04 negative power/energy is production. Do not assume that direction on every installation. Consumption and surplus derived sensors are not included yet; they require validated readings from the grid meter. Changes in measuring-point topology may require an integration reload.

## License

MIT. EDP is a third-party trademark; this project is not affiliated with EDP.
