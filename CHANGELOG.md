# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are `YEAR.MONTH.PATCH`, and `b1`, `b2` … mark betas.

## [Unreleased]

### Added

- Switches that turn ports on and off, for ports chosen in the options. None is chosen by default, and the port with the internet connection of a router is not turned off. Needs SNMP write access. Tried on one port of a GWN7003 only.
- Routers, switches and access points have their own icons on the page of the integration.

### Changed

- Setup asks how to sign in, with a community or with a user and keys, instead of for the SNMP version. With a community, v2c is tried first, then v1. Existing devices keep working.
- Only network ports get entities. Those of virtual interfaces are removed, and `eth0`, `eth0.6` and `eth0.7` of the GWN7003 no longer count as ports, but its second SFP socket does.
- A port's link is named after the port (`GE 1`, and `Port 4` with the socket number on a GWN7003), has an icon for its socket (RJ45 or SFP), and is listed apart from the diagnostic values.

## [2027.1.0b1] - Unreleased

First beta. Not yet tested on Grandstream hardware.

### Added

- Setup in the user interface over SNMP v1, v2c and v3, with sign-in repair and address change.
- Online, uptime, and link, speed and throughput per interface.
- Diagnostics without private data.
- English and Hebrew texts.
- `scripts/probe.py`, which records a device with private data replaced.
