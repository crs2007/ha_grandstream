# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are `YEAR.MONTH.PATCH`, and `b1`, `b2` … mark betas.

## [Unreleased]

### Added

- Switches that turn ports on and off, for ports chosen in the options. None is chosen by default, and the port with the internet connection of a router is not turned off. They have the icon of their socket, RJ45 or SFP. Needs SNMP write access; devices with a separate write community, such as the GWN7711P, can be given both.
- Routers, switches and access points have their own icons on the page of the integration.
- The icons of links, port switches and Online are colored by state on the device page. A link is green, amber below 1 Gbit/s, and grey when disconnected; its speed is the new attribute `link_speed`.
- Dashboard cards for routers, switches and access points. They show the ports with their lights, speed and traffic, warn about important ports, turn chosen ports on and off, and can switch the outlet that powers the device. The integration loads them itself, so no dashboard resource is needed.
- A dashboard card with a map of the network: which port leads to which device, with speed, traffic and the number of Wi-Fi clients. Every device looks like itself, with its lights, ports in use or clients, uptime and address. The integration finds the connections by comparing traffic: likely ones after 6 to 10 minutes, certain ones after 30 to 40. Administrators can set them by hand.

### Changed

- Setup asks how to sign in, with a community or with a user and keys, instead of for the SNMP version. With a community, v2c is tried first, then v1. Existing devices keep working.
- Only network ports get entities. Those of virtual interfaces are removed, and `eth0`, `eth0.6` and `eth0.7` of the GWN7003 no longer count as ports, but its second SFP socket does.
- A port's link is named after the port (`Port 4`, with the socket number, on a GWN7003 and on switches that call their ports `GE 1`, `GE 2` …), has an icon for its socket (RJ45 or SFP), and is listed apart from the diagnostic values.

## [2027.1.0b1] - Unreleased

First beta. Not yet tested on Grandstream hardware.

### Added

- Setup in the user interface over SNMP v1, v2c and v3, with sign-in repair and address change.
- Online, uptime, and link, speed and throughput per interface.
- Diagnostics without private data.
- English and Hebrew texts.
- `scripts/probe.py`, which records a device with private data replaced.
