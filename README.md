# Grandstream Networking for Home Assistant

Monitor Grandstream GWN routers, switches and access points, and turn their ports on and off, from Home Assistant, directly over your own network. No GWN Manager, cloud account or controller is needed.

> **Early beta.** The integration has been tested against a real SNMP service and simulated devices, but **not yet on Grandstream hardware**. Reports from real devices are very welcome: see [Help to add your device](#help-to-add-your-device).

> **Safe by design.** It only reads, unless you choose ports to control. Turning those on and off is the only setting it can change.

[![HACS][hacs-badge]][hacs-url]
[![Tests][tests-badge]][tests-url]
[![Validate][validate-badge]][validate-url]
[![License: MIT][license-badge]](LICENSE)

[hacs-badge]: https://img.shields.io/badge/HACS-Custom-41BDF5.svg
[hacs-url]: https://hacs.xyz
[tests-badge]: https://github.com/crs2007/ha_grandstream/actions/workflows/tests.yml/badge.svg
[tests-url]: https://github.com/crs2007/ha_grandstream/actions/workflows/tests.yml
[validate-badge]: https://github.com/crs2007/ha_grandstream/actions/workflows/validate.yml/badge.svg
[validate-url]: https://github.com/crs2007/ha_grandstream/actions/workflows/validate.yml
[license-badge]: https://img.shields.io/badge/License-MIT-yellow.svg

## Supported devices

| Family | Models | State |
|---|---|---|
| Routers | GWN7001, GWN7002, GWN7003 | Expected to work, not tested |
| Managed switches | GWN780x, 781x, 782x, 783x | Expected to work, not tested |
| Managed-lite switches | GWN771x, 772x | Expected to work, not tested |
| Access points | GWN76xx with SNMP | Expected to work, not tested |
| Unmanaged switches | GWN7700, 7701, 7702 | Not possible: they have no management interface |

"Expected" means that Grandstream documents SNMP for the family. Details are in [docs/devices.md](docs/devices.md).

## Installation

You need Home Assistant 2026.10.4 or newer.

**With HACS**

1. Open HACS, then the three-dot menu, then **Custom repositories**.
2. Add `https://github.com/crs2007/ha_grandstream` with type **Integration**.
3. Download **Grandstream Networking**. While only beta versions exist, turn on pre-releases for it.
4. Restart Home Assistant.

**By hand:** copy `custom_components/grandstream` into the `custom_components` folder of your configuration and restart.

## Setup

1. Turn on SNMP on the device: see [docs/snmp-setup.md](docs/snmp-setup.md).
2. In Home Assistant, open **Settings → Devices & services → Add integration** and choose **Grandstream Networking**.
3. Enter the address and choose how to sign in: with the read community (v1, v2c), or with a user and keys (v3). With a community, v2c is tried first, then v1.

Add each router, switch and access point separately. If its address changes later, Home Assistant can follow it when it sees the device's DHCP request.

Two settings are in the options of the device entry:

- **Update interval:** 15 to 600 seconds, 30 by default.
- **Ports to control:** none by default. See [Turn ports on and off](#turn-ports-on-and-off).

## Entities

| Entity | Created | Notes |
|---|---|---|
| Online | Enabled | Off when the device stops answering |
| Uptime | Enabled | Start time of the device |
| Link, per network port | Enabled | Named after the port, such as `Port 4` |
| Link speed, received, sent, per network port | Disabled | Enable the ones you need on the device page |
| Switch, per chosen port | Only for ports you choose | Turns the port on and off |

Virtual interfaces, such as bridges and tunnels, get no entities. If a device does not tell which socket a port is, the entity has the name of the interface, such as `ETH 0`. You can rename the entities.

The icon of a link shows an RJ45 or an SFP socket. Devices do not report the type, so SFP is only recognized on the GWN7003 (sockets 10 and 11) and on ports with "SFP" in their name. All others show RJ45. Home Assistant has no SFP icon, so the integration brings its own, `grandstream:sfp`. You can change the icon in the settings of the entity.

On the device page, the icons are colored by state:

| Entity | Green | Amber | Grey | Red |
|---|---|---|---|---|
| Link | 1 Gbit/s or faster, or speed unknown | Slower than 1 Gbit/s | No link | |
| Switch | On | | Off | |
| Online | Yes | | | No |

The speed is the attribute `link_speed` of the link, in Mbit/s. Cards on a dashboard keep the colors that Home Assistant or you choose for them.

On the page of the integration, routers, switches and access points have their own icons.

Home Assistant has no setting for these colors and device icons, so the integration loads a small script into the user interface. Reload the page in your browser after installing or updating. If a new Home Assistant version changes these pages, the standard look returns and nothing else is affected.

Received and sent need two readings, so they are unknown for the first interval after a start.

## Turn ports on and off

1. Give the integration write access, with a user that may write or a **write community**: see [docs/snmp-setup.md](docs/snmp-setup.md#to-turn-ports-on-and-off).
2. Open the options of the device entry and choose the ports under **Ports to control**. Each gets a switch.

The switch shows whether the port is turned on in the device's settings, not whether a cable is connected.

> **Never choose a port that leads to Home Assistant.** After you turn it off, Home Assistant can't reach the device to turn it on again. You would have to use the device's web page through another port.

On a router, the port that carries the internet connection is not offered, and the integration refuses to turn it off. This works only if the router names the port in its default route. Switches and access points don't name the port that leads to the router, and PPPoE and two internet connections are untested, so check the list yourself.

This was tried on one port of a GWN7003 and one of a GWN7711P, both without a cable. No access point has been tested.

## Dashboard example

Standard cards are enough. Replace the entity names with yours:

```yaml
type: grid
cards:
  - type: heading
    heading: Network
    icon: mdi:router-network
  - type: tile
    entity: binary_sensor.my_router_online
    name: Router
  - type: tile
    entity: sensor.my_router_uptime
    name: Running since
  - type: tile
    entity: sensor.my_router_port_9_received
    name: Download
    features:
      - type: trend-graph
```

## Problems

See [docs/troubleshooting.md](docs/troubleshooting.md).

## Privacy

- The integration talks only to the address you enter.
- Diagnostics leave out the address, community, user, keys, MAC, device name and serial number.
- SNMP v1 and v2c are unencrypted. Use v3 where the device offers it, and never open SNMP to the internet.

## Similar projects

| Project | Choose it for |
|---|---|
| [grandstream_home](https://github.com/GrandstreamEngineering/grandstream_home) | Grandstream's own integration: door devices and network storage |
| [ha_gwn_manager](https://github.com/digitalbirdo/ha_gwn_manager) | Networks run by GWN Manager or GWN.Cloud |
| This project | Direct monitoring and port control without a controller |

## Help to add your device

Run the recorder on a computer with Python 3.12 or newer, from a copy of this repository:

```bash
pip install pysnmp cryptography
python scripts/probe.py 192.0.2.1 > my-device.txt
```

It asks for the community, reads the device, and replaces addresses, names and serial numbers. **Read the file before you share it**, then attach it to a [device support issue](https://github.com/crs2007/ha_grandstream/issues/new?template=device_support.yml).

To work on the code, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Not affiliated with or endorsed by Grandstream Networks, Inc. Grandstream and GWN are names of their owner and are used here only to say what the integration works with.
