# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are `YEAR.MONTH.PATCH`, and `b1`, `b2` … mark betas.

## [Unreleased]

### Changed

- Only network ports get entities. Those of virtual interfaces are removed, and `eth0` of the GWN7003 no longer counts as a port.
- A port's link is named after the port (`GE 1`, `ETH 0.4`), has a network port icon, and is listed apart from the diagnostic values.

## [2027.1.0b1] - Unreleased

First beta. Not yet tested on Grandstream hardware.

### Added

- Setup in the user interface over SNMP v1, v2c and v3, with sign-in repair and address change.
- Online, uptime, and link, speed and throughput per interface.
- Diagnostics without private data.
- English and Hebrew texts.
- `scripts/probe.py`, which records a device with private data replaced.
