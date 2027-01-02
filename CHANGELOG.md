# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are `YEAR.MONTH.PATCH`, and `b1`, `b2` … mark betas.

## [Unreleased]

### Added

- Sensors for CPU load, memory usage and, per port, errors per hour. They are disabled at first, are read every 5 minutes, and exist only if the device reports the values: the GWN7711P has no CPU load or memory usage. The diagnostics list the counters of errors, dropped packets and broadcasts. Tested with recorded and simulated devices only.
- A health score per device, from 0 to 100, and repairs that explain what is wrong and what to do: a damaged cable, a slow connection between two Grandstream devices, and an overloaded port. The score starts after three days of learning what is normal. For a router, an existing latency sensor can be chosen in the options. The hourly values are stored in Home Assistant only: see [Privacy](README.md#privacy). The limits are starting values. Tested with simulated devices only, not on hardware.
- For access points, a Wi-Fi part of the health score, from the signals of the clients and the channel changes, and a repair for a Wi-Fi client that seems stuck on the wrong access point. For this, the MAC addresses of the clients are read, but kept in memory only. Tested with simulated devices only, not on hardware.
- A dashboard card with the health of the network: one score for all devices, what it is made of, the last 7 days, every problem with what to do about it, and which access points use overlapping Wi-Fi channels. The device cards and the map mark ports with a problem. The hourly score of the last week is stored in Home Assistant only. See [Network health card](README.md#network-health-card). Tested with simulated devices only, not on hardware.

### Documentation

- What the access points and the router report about load, radios and Wi-Fi clients, compared with Grandstream's MIB: see [Load, radios and clients](docs/devices.md#load-radios-and-clients).

## [2027.1.0b3] - 2026-12-30

Third beta. The changes to the map were tested in a desktop browser with simulated devices, not yet in a real Home Assistant or on a phone.

### Added

- PoE ports: the link of each port has the attribute `poe`, on models whose data sheet or manual tells which ports can supply power.
- Whether a PoE port supplies power, and how many watts, if the device reports it. The dashboard cards then show it with the yellow light, instead of what is set in the card. The GWN7711P needs firmware 1.0.9.18 or newer for this, according to its release notes. Tested with simulated devices only.
- Administrators can name a port on the network map: tap it and type what is plugged in. This renames the link entity, so the device cards show the name too.

### Changed

- Open cards show a new name of a port at once, not only after the next update.
- The network map leaves out ports with nothing connected, also if you gave them a name.

## [2027.1.0b2] - 2026-12-29

Second beta. The connections on the map were compared with the actual cables of one home network. The number of Wi-Fi clients was not yet compared with the web pages of the access points.

### Added

- A dashboard card with a map of the network: which port leads to which device, with speed, traffic and the number of Wi-Fi clients. Every device looks like itself, with its lights, ports in use or clients, uptime and address. The integration finds the connections by comparing traffic: likely ones after 6 to 10 minutes, certain ones after 30 to 40. Administrators can set them by hand.
- A link on the device page that opens the web page of the device. If that uses `https://` or another port, its address can be set in the options, also for the dashboard cards. Tested with simulated devices only.
- Firmware: shows the installed and the newest version, and Home Assistant lists the update. Off by default, because it loads Grandstream's public firmware page once a day. Turn it on per device in the options. It installs nothing. Tested with simulated devices and the real page.

### Fixed

- The firmware on the device page is read again after the device restarts, so it is right after an update.

## [2027.1.0b1] - 2026-12-29

First beta. Built from the recorded data of a GWN7003, a GWN7711P and a GWN7670, and set up with all three in a test installation. Several checks on the devices are still open: see the [results](docs/devices.md#results).

### Added

- Setup in the user interface, with a community (SNMP v2c, then v1) or with a user and keys (v3), with sign-in repair and address change.
- Online and uptime, and link, speed and throughput per network port. Virtual interfaces get no entities. Ports are named after the number on the device where it is known, and have an icon for their socket, RJ45 or SFP.
- Switches that turn ports on and off, for ports chosen in the options. None is chosen by default, and the port with the internet connection of a router is not turned off. Needs SNMP write access; devices with a separate write community, such as the GWN7711P, can be given both. Tried only on two ports of a GWN7003 and one of a GWN7711P, all without a cable.
- Several ports of one device are not turned off at the same moment, for example by a command for all switches: none of them goes off, and Home Assistant shows an error. One after another works. Tested with two ports of a GWN7003, otherwise with simulated devices only.
- Dashboard cards for routers, switches and access points. They show the ports with their lights, speed and traffic, warn about important ports, turn chosen ports on and off, and can switch the outlet that powers the device. The integration loads them itself, so no dashboard resource is needed. Tested with recorded and simulated devices only.
- Icons for routers, switches and access points on the page of the integration, and icons colored by state on the device page. Tested with simulated devices only.
- Diagnostics without private data.
- English and Hebrew texts.
- `scripts/probe.py`, which records a device with private data replaced.
