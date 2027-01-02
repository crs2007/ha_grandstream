# Grandstream Networking for Home Assistant

Monitor Grandstream GWN routers, switches and access points, and turn their ports on and off, from Home Assistant, directly over your own network. No GWN Manager, cloud account or controller is needed.

> **Early beta.** The integration was built from the recorded SNMP data of a GWN7003, a GWN7711P and a GWN7670, and could add and read all three. **Several checks on the devices themselves are still open**, such as an unplugged cable: see the [hardware checklist](docs/devices.md#results). Reports from real devices are very welcome: see [Help to add your device](#help-to-add-your-device).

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
| Routers | GWN7001, GWN7002, GWN7003 | GWN7003: added and read. Others: expected to work, not tested |
| Managed switches | GWN780x, 781x, 782x, 783x | Expected to work, not tested |
| Managed-lite switches | GWN771x, 772x | GWN7711P: added and read. Others: expected to work, not tested |
| Access points | GWN76xx with SNMP | GWN7670: added and read. Others: expected to work, not tested |
| Unmanaged switches | GWN7700, 7701, 7702 | Not possible: they have no management interface |

"Added and read" means that the integration was set up with a real device in a test installation and read all its values. "Expected" means that Grandstream documents SNMP for the family. Details are in [docs/devices.md](docs/devices.md).

## Installation

You need Home Assistant 2026.10.4 or newer. The installation was tested on 2026.10.4 and 2026.12.3, with simulated devices.

**With the Marketplace** (Home Assistant 2026.11 or newer)

1. Open **Settings → Marketplace** and select **Add from link** in the upper-right corner. A narrow screen shows only its icon.
2. Under **GitHub link**, enter `https://github.com/crs2007/ha_grandstream` and select **Add**. The Marketplace asks you to connect GitHub if you haven't yet.
3. Open **Grandstream Networking**. While only beta versions exist, open the three-dot menu, select **Install another version**, and choose the newest one. The **Install** button on the page would give you the unreleased code.
4. Restart Home Assistant if it asks for it.

To be offered later betas, choose **Include pre-releases** in the same three-dot menu.

**With HACS** (older versions)

1. Open HACS, then the three-dot menu, then **Custom repositories**.
2. Add `https://github.com/crs2007/ha_grandstream` with type **Integration**.
3. Open **Grandstream Networking** and select **Download**. While only beta versions exist, open **Need a different version?** and choose the newest one, because otherwise you get the unreleased code.
4. Restart Home Assistant.

To be offered later betas, enable the **Pre-release** switch of the repository, which is a disabled entity at first, and turn it on.

**By hand:** copy `custom_components/grandstream` into the `custom_components` folder of your configuration and restart.

## Setup

1. Turn on SNMP on the device: see [docs/snmp-setup.md](docs/snmp-setup.md).
2. In Home Assistant, open **Settings → Devices & services → Add integration** and choose **Grandstream Networking**.
3. Enter the address and choose how to sign in: with the read community (v1, v2c), or with a user and keys (v3). With a community, v2c is tried first, then v1.

Add each router, switch and access point separately. If its address changes later, Home Assistant can follow it when it sees the device's DHCP request.

These settings are in the options of the device entry:

- **Update interval:** 15 to 600 seconds, 30 by default.
- **Address of the web page:** where the link to the device leads, if it is not `http://` and the address of the device. See [Open the device's web page](#open-the-devices-web-page).
- **Check for new firmware:** off by default. See [Firmware](#firmware).
- **Ports to control:** none by default. See [Turn ports on and off](#turn-ports-on-and-off).
- **Latency sensor:** only for a router that reports its internet port, none by default. See [Health](#health).

## Entities

| Entity | Created | Notes |
|---|---|---|
| Online | Enabled | Off when the device stops answering |
| Uptime | Enabled | Start time of the device |
| Health score | Enabled | From 0 to 100, unknown for the first three days. See [Health](#health) |
| Link, per network port | Enabled | Named after the port, such as `Port 4` |
| Link speed, received, sent, per network port | Disabled | Enable the ones you need on the device page |
| CPU load, memory usage | Disabled, and only if the device reports it | In percent. On access points the memory usage is a lower limit, because they don't tell how much of the cache can be freed |
| Errors per hour, per network port | Disabled, and only if the device reports it | Broken packets, received and sent together. A cable or plug can be the cause |
| PoE, PoE power, per PoE port | Only if the device reports it | Whether the port supplies power, and the watts, which are disabled at first. See [Power over Ethernet](#power-over-ethernet) |
| Firmware | Only if you turn on the check | Installed and newest version |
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

CPU load, memory usage and errors are read every 5 minutes, whatever the update interval is. CPU load and errors compare two readings, so they are unknown for the first 5 minutes after a start, and after the device restarts.

## Health

The integration watches every device for signs of a bad cable, an overloaded port or a stuck Wi-Fi client, and tells you with a repair under **Settings**. This was tested with simulated devices only. All limits are starting values that were not yet compared with real problems, so please [report](https://github.com/crs2007/ha_grandstream/issues) a repair that is wrong.

### Repairs

| Repair | Appears when | Closes itself after |
|---|---|---|
| Damaged cable | A port receives 60 or more broken packets per hour, for an hour. It is an error instead of a warning if the link is also slower than within the last week | 24 hours without the problem |
| Slow connection between two devices | A cable between two of your Grandstream devices runs at less than 1 Gbit/s for 15 minutes. The [network map](#network-map) must be certain of the connection, or you set it by hand | 1 hour |
| Overloaded port | A port uses more than 70% of its speed and drops more packets than usual at this time of day, for 15 minutes. Needs three days to learn what is usual | 2 hours |
| Stuck Wi-Fi client | An access point hears a client with a signal below 20 for half an hour, although another of your access points heard the same client at least 15 better within the last week. There is one repair per access point, about its weakest stuck client | 30 minutes. Also after a restart of Home Assistant, which forgets the signals |

Each repair says what was found, why it is a problem and what to do. The integration changes nothing by itself. There are at most three new repairs per day, serious ones first. While a device doesn't answer, its repairs stay as they are.

**Stuck Wi-Fi clients:** the unit of the signal is not known, but higher is better. To protect privacy, the repair doesn't say which client it is. It can be wrong: a phone that was close to another access point and is now in the garden looks stuck, although no access point reaches it well there.

### Health score

Each device has a **Health score** from 0 (bad) to 100 (good). It is unknown for the first three days, while the attribute `learning` is true. Then its attributes show the parts:

- `reliability`: broken packets, lost links, restarts, the speed of cables between your devices, and CPU load and memory usage.
- `internet`, only for a router that reports its internet port: whether the connection is up, broken and dropped packets on that port, and the latency if you chose a sensor.
- `wifi`, only for an access point: how many clients have a weak signal, and how often the radios change their channel.

What a device doesn't report is left out of its score. With a serious repair, the score is at most 49.

The [network health card](#network-health-card) shows all devices together, with the problems and the last week.

**Latency:** the router doesn't report how fast the internet answers, and this integration sends no pings. If you have a sensor for it, choose it under **Latency sensor** in the options of the router. With the Ping integration of Home Assistant, that is the average round-trip time, which is disabled at first.

## Power over Ethernet

**Which ports are PoE ports:** the link of each port has the attribute `poe`, which is true or false. The integration knows this from data sheets and manuals for the GWN7711P and GWN7710R (ports 1 to 4) and for the GWN7801P, 7802P, 7803P, 7806P and 7813P (every RJ45 port). On other models the attribute is missing, unless the device reports PoE itself.

**Whether a port supplies power:** only the device can tell. If it does, each PoE port gets the entity `Port 2 PoE`, which is on while the port supplies power, and `Port 2 PoE power` in watts. They appear by themselves after a firmware update.

The GWN7711P with firmware 1.0.7.9 does not report it. Grandstream's release notes announce it for firmware 1.0.9.18 and newer, from which you can't go back to an older version. This part follows Grandstream's MIB and the standard RFC 3621, and has not been tried on a device that reports it.

A link does not mean power: a computer on a PoE port has a link and takes none.

## Open the device's web page

The device page has a **Visit** link that opens the web page of the router, switch or access point, where you sign in as usual. The [dashboard cards](#dashboard-cards) have the same link.

It leads to `http://` and the address of the device. If the web page uses `https://` or another port, enter its address in the options of the device entry, for example `https://192.0.2.1:8443`. Your browser opens the page directly, so it must be able to reach the device: away from home, that needs a VPN.

## Firmware

The device page always shows the installed version. To be told about newer ones, open the options of the device entry and turn on **Check for new firmware**. The device then gets a **Firmware** entity, and Home Assistant lists a waiting update under **Settings**, with a link to the release notes.

- Devices don't report whether there is an update, so the integration loads [Grandstream's firmware page](https://www.grandstream.com/support/firmware) once a day, and once for all devices. Nothing about your devices is sent.
- Beta versions are not offered.
- The integration doesn't install anything. Use the web page of the device, and read the release notes first.
- The entity is unknown if the page can't be loaded or doesn't list the model.

## Turn ports on and off

1. Give the integration write access, with a user that may write or a **write community**: see [docs/snmp-setup.md](docs/snmp-setup.md#to-turn-ports-on-and-off).
2. Open the options of the device entry and choose the ports under **Ports to control**. Each gets a switch.

The switch shows whether the port is turned on in the device's settings, not whether a cable is connected.

> **Never choose a port that leads to Home Assistant.** After you turn it off, Home Assistant can't reach the device to turn it on again. You would have to use the device's web page through another port.

> **Choose only the ports you need.** Home Assistant doesn't ask before it turns off a switch. Keep these switches out of groups, don't expose them to voice assistants, and set `show_header_toggle: false` on an Entities card that shows them.

If several ports of one device are to be turned off at the same moment, for example by a command for all switches, the integration refuses: none of them is turned off, and Home Assistant shows an error. Requests less than half a second apart count as the same moment, so each port turns off half a second late. This does not stop an automation or script that turns off ports one after another, or a command that reaches one port on each of several devices. Turning ports on is never refused.

On a router, the port that carries the internet connection is not offered, and the integration refuses to turn it off. This works only if the router names the port in its default route. Switches and access points don't name the port that leads to the router, and PPPoE and two internet connections are untested, so check the list yourself.

This was tried on two ports of a GWN7003 and one of a GWN7711P, all without a cable. The refusal of several ports at once was tried with two ports of the GWN7003. No access point has been tested.

## Dashboard cards

The integration brings a card for each kind of device, **Grandstream router**, **Grandstream switch** and **Grandstream access point**, a [map of the network](#network-map) and a card for the [health of the network](#network-health-card). There is nothing else to install or to add to the dashboard resources. The device cards were tested with recorded and simulated devices, not yet with real ones.

1. Edit a dashboard and choose **Add card**.
2. Under **By card**, search for `Grandstream`. Under **By entity**, choose any entity of the device and the card is suggested.
3. Choose the device and, if you like, another name.

Every device card shows a picture of the device, how many ports are connected, how long it is running, its address and its ports:

| On the card | Meaning |
|---|---|
| Green light | Connected. It blinks with traffic, faster with more |
| Yellow light | Powers a device over the cable. If the device doesn't [report this](#power-over-ethernet), choose these ports in the card |
| `100M` next to the number | Connected at less than 1 Gbit/s. With more than 12 ports, the number is yellow and underlined |
| Faded socket, `off` | Turned off in the device's settings |
| Lock | Cannot be turned off from this card |
| Globe | Carries the internet connection, on routers that report it. Always locked |
| Orange headline with a warning | An important port, or the internet port, is off or has no link |
| Orange triangle next to the number | A problem was found on this port. The [network health card](#network-health-card) says what it is and what to do |

- **Tap a port** for its speed and traffic. You don't need to enable these entities. For ports you [chose to control](#turn-ports-on-and-off), the card also asks whether to turn the port off or on.
- **Hold a port** for the details and history in Home Assistant.
- **Tap the top of the card** for the device page.
- **To label a port**, such as "Printer", rename its link entity, or [name it on the map](#name-a-port). Up to 12 ports show their label.

All options can be set in the card editor:

| Option | Meaning |
|---|---|
| `device_id` | The device |
| `name` | Replaces the area of the device |
| `note` | Your own text below the ports |
| `image` | Your own picture, such as `/local/switch.png` |
| `url` | Address of the web page for this card only. Without it, the card uses the [address of the device entry](#open-the-devices-web-page) |
| `legend` | `false` hides the explanation of the lights |
| `locked_ports` | Ports that cannot be turned off from this card |
| `important_ports` | Ports that give a warning when they are off or have no link |
| `poe_ports` | Ports that power a device. Their yellow light is on while they have a link. Not needed if the device [reports PoE](#power-over-ethernet): then the light shows whether the port supplies power |
| `port_notes` | What stops when a port is off, shown before turning it off |
| `power_switch` | The smart outlet that powers the device. The card shows its state and asks before switching it |
| `power_tap_action` | An [action](https://www.home-assistant.io/dashboards/actions/) to run instead, such as a script |
| `power_sensor` | Power consumption, shown in the corner |

A lock only applies to the card: the port's switch still works elsewhere in Home Assistant.

In YAML, the types are `custom:grandstream-router-card`, `custom:grandstream-switch-card` and `custom:grandstream-access-point-card`:

```yaml
type: custom:grandstream-switch-card
device_id: 0123456789abcdef0123456789abcdef # in the address of the device page
name: Office
locked_ports: ["1"]
important_ports: ["1", "2"]
poe_ports: ["2"]
port_notes:
  "2": The camera at the door stops.
power_switch: switch.office_outlet
```

If the cards are missing after installing or updating, reload the page in your browser.

## Network map

The card **Grandstream network map** shows which port leads to which device, starting at the router: the port numbers at both ends of every cable and its speed. Every device looks like itself, with its lights, the ports in use or the number of clients, how long it is up, its address, and what else is plugged in. On a narrow card, the map becomes an indented list.

| On the map | Meaning |
|---|---|
| Green line or dot | 1 Gbit/s or faster |
| Yellow line or dot | Slower than 1 Gbit/s |
| Dashed line or circle | No link |
| "?" beside a line | Likely, still being checked |
| Orange triangle | A problem was found on this port or cable. The [network health card](#network-health-card) says what it is and what to do |
| Faded device | Does not answer |
| "Connection not known yet" | Devices whose cable was not found so far |

Tap a line or a port for its speed and traffic. Ports have the name you gave their link entity, such as "Printer". Ports with nothing connected are left out; the device cards show them.

### Name a port

As an administrator, tap a port, type what is plugged in under **Name**, such as "Printer", and save. This renames the link entity of the port, so the device cards show the name too. Its entity ID stays, so automations keep working. An empty name brings the original one back.

Ports that lead to another Grandstream device have no such field, because the map already shows what is there.

### How connections are found

Grandstream devices don't name their neighbours over SNMP. But what leaves one end of a cable arrives at the other, so the integration compares the traffic counters of all ports. Two ports are connected if both directions agree within 3% over 20 minutes and no other port comes close, twice in a row.

- **The first connections show up after 6 to 10 minutes**, with a "?". They are certain after 30 to 40 minutes, and are then remembered. It takes longer with an update interval above one minute.
- **Add every device.** Only devices that are set up in this integration can be found.
- **A cable needs traffic**, at least 100 kB in each direction within 20 minutes. Until then, the connection stays unknown.
- **Other devices in between are invisible**, such as an unmanaged switch. Its other traffic usually prevents a match, so set such a connection by hand.
- **With SNMP v1**, connections must be set by hand, because its counters overflow too quickly.

### Set a connection by hand

As an administrator, tap the port or the line, choose what it is **connected to**, and save. "Something else" means that no Grandstream device is on that port. "Automatic" returns to what the integration finds. What you set always wins over what was found, for all users and cards.

### Options

| Option | Meaning |
|---|---|
| `title` | Replaces "Network map" |
| `hide_unnamed` | `true` shows only Grandstream devices and ports that you gave a name |

```yaml
type: custom:grandstream-map-card
title: Home
hide_unnamed: true
```

## Network health card

The card **Grandstream network health** answers whether the network works well, what is wrong and what to do about it. It was tested with simulated devices only, in a desktop browser. What is judged and when is described under [Health](#health).

| On the card | Meaning |
|---|---|
| Score | From 0 to 100 for all devices together. Good from 80, fair from 50, poor below. Each check counts where it is worst, so one bad cable isn't hidden by ten good ones |
| "Learning" | No device has been watched for three days yet. Problems that need no learning, such as a damaged cable, already show up |
| Last 7 days | Tap it for a chart with the score of every hour. A gap means that there was no score |
| Reliability, Internet, Wi-Fi | Tap a part to see its checks, and which device is the lowest |
| Problems | Serious ones first. Tap one to read what was found, why it is a problem and what to do. The texts are the ones of the [repairs](#repairs), but the card shows every problem, also if there were already three new repairs that day |
| "No answer from …" | These devices are not reachable at the moment |
| Wi-Fi channels | Which access points use the same or a neighbouring channel. This is only information: whether they hear each other is not known, and it doesn't change the score |

At 2.4 GHz, channels less than 5 apart overlap. At 5 GHz, only the same channel is compared, because the devices don't report how wide their channels are.

If you may not see all devices, the card only covers the ones you may see, and leaves out the last 7 days.

The only option is `title`, which replaces "Network health":

```yaml
type: custom:grandstream-health-card
title: Home
```

## Problems

See [docs/troubleshooting.md](docs/troubleshooting.md).

## Privacy

- The integration talks only to the address you enter. If you turn on **Check for new firmware**, it also loads a public page from `www.grandstream.com`, without sending anything about your devices.
- Diagnostics leave out the address, community, user, keys, MAC, device name, serial number and the name of the latency sensor.
- For the [health score](#health), Home Assistant stores on its own disk: hourly values of the last week for each device and port, the times of lost links, restarts and channel changes of the last day, when each device was first seen, its internet port, and the problems that were found. They are listed under the MAC addresses of your Grandstream devices and are deleted when you remove the device. The hourly score of all devices together in the last week is stored too, and is deleted with the last device. A repair about a stuck Wi-Fi client is stored with its two signals, but without its address.
- To find stuck Wi-Fi clients, the integration reads the MAC addresses and signals of all clients of your access points. It keeps them in memory for a week at most. The addresses are never stored, logged, shown, sent anywhere or listed in the diagnostics.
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
