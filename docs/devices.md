# Devices

| Family | SNMP versions in Grandstream's documents | Tested here |
|---|---|---|
| GWN7001, 7002, 7003 | v1, v2c, v3 | GWN7003, firmware 1.0.11.63: recorded over v2c and v3 on 2026-12-27, set up over v3 on 2026-12-28 |
| GWN780x, 781x, 782x, 783x | v1, v2c, v3 | No |
| GWN771x, 772x | v1, v2c | GWN7711P, firmware 1.0.7.9: recorded over v2c on 2026-12-27, set up over v2c on 2026-12-28 |
| GWN7600, 7602, 7605, 7610, 7615, 7630 | v1, v2c, v3, read-only, firmware 1.0.19.4 or newer | No |
| GWN7660 and newer access points | v1, v2c, v3 in the family manual; not confirmed per model | GWN7670, firmware 1.0.29.7: recorded over v2c and v3 on 2026-12-27, set up over v2c on 2026-12-28 |
| GWN7700, 7701, 7702 | None | Not possible |

"Recorded" means that the device's SNMP data was read and compared with Grandstream's MIB. "Set up" means that the integration added the device and read it, in a test installation of Home Assistant 2026.10.4 without a user interface. Neither means that the [hardware checklist](#hardware-checklist) is done.

## What the recorded devices report

| Data | GWN7003 | GWN7711P | GWN7670 |
|---|---|---|---|
| Model, name, MAC address, firmware | Yes | Yes | Yes |
| Serial number | Yes | No | Yes |
| Interfaces, 64-bit counters | Yes, internal ones too | Yes | Yes, internal ones too |
| CPU and memory | Yes | No | Yes |
| Clients | Yes, one list | No | Yes, with network and signal |
| WAN address, link and traffic | Yes, through the default route (see below) | – | – |
| WAN table of Grandstream's MIB | **No** | – | – |
| PoE, temperature | No | No | No |
| Port turned on or off | Yes | Yes | Not checked |
| Port of the default route | Yes | No | Not a port, but a bridge |

## What is known to be missing

- **Not read yet:** WAN state, clients, CPU and memory.
- **WAN state:** the GWN7003 returns nothing for the WAN table of Grandstream's MIB. Its default route names the WAN interface instead (`eth0.4` on the recorded one), whose link, speed and counters are in the standard interface table. Grandstream's "Device IPv4" is the address of that interface. This does not tell whether the internet works behind it, and it is untested with two WANs or PPPoE.
- **Router and access point interfaces:** the GWN7003 and GWN7670 mark almost all interfaces as physical, including virtual ones, so known internal names are left out. On the GWN7003, `eth0` is always up without a speed and carries the ports. The sockets have consecutive MAC addresses that start with the one of `eth0`: sockets 1 to 5 are `eth0.9` to `eth0.13`, 6 to 10 are `eth0.1` to `eth0.5`, and 11 is `ae_wan`. Links and the web page confirm sockets 2, 3, 4, 9 and 11; the others follow from the addresses. `eth0.6` and `eth0.7` share the dummy address `00:aa:bb:01:23:40` and are not sockets. A port whose MAC address was changed by the user keeps its interface name.
- **Access point clients:** on the GWN7670 the columns are one place further than in Grandstream's MIB (January 2026): 1 is a row number, 2 the MAC address, 3 the IP address, and so on.

## Turning ports on and off

The integration writes `ifAdminStatus` of the standard interface table (1 is on, 2 is off) and reads it back.

- **GWN7003, firmware 1.0.11.63, 2026-12-28:** `eth0.13` was turned off and on over v3, without a cable. The router accepted both and kept "off" for the 10 seconds until it was turned on. Not checked: the effect on a connected device, whether the setting survives a restart, and whether the web page shows it.
- **GWN7003, same firmware, 2026-12-29:** port 6 (`eth0.1`), which had no link and had never carried data, was turned off and on over v3 by the integration's switch in a test installation of Home Assistant 2026.10.4. The router kept "off" until it was turned on 18 seconds later. Not checked: the same three points.
- **GWN7711P, 2026-12-28:** one port without a cable was turned off and on. Nothing else was written down, so the port number, the SNMP version, the time it stayed off and the three points above are open.
- **Other switches, and access points:** not tested.

If several ports of one device are to be turned off within half a second, none of them is. On the GWN7003 this was checked with one command for ports 6 and 7: the command was refused, nothing was sent to the router, and both stayed on. More ports, and other devices, were tested with simulated devices only.

The port of the default route is not turned off. The GWN7003 names it (`eth0.4` on the recorded one). The GWN7711P does not tell its port to the router: its old route table gives interface 1 for every route and for its own address, so that table is not used, and its list of learned addresses is empty.

## Hardware checklist

Run this for each model before a stable release, and record model, firmware and date in the table above.

1. Setup finds the device, and the MAC address matches its label.
2. Uptime matches the device's web page.
3. Unplugging a cable turns the port's link off within one interval.
4. Throughput is close to a known download.
5. With SNMP turned off, Online is off and the log has one line. Everything recovers after turning it on.
6. The device's CPU load does not rise visibly within an hour.
7. A switch turns off a port with a connected device, the device loses its link, and it comes back after turning the port on. Note whether the setting survives a restart. On a router, the internet port is not offered in the options.

### Results

As of 2026-12-29. Checks 1, 2, 4 and 6 were done on 2026-12-28. "Open" means not checked on the device. "Partly" names what is left.

| Check | GWN7003, 1.0.11.63 | GWN7711P, 1.0.7.9 | GWN7670, 1.0.29.7 |
|---|---|---|---|
| 1. Setup, MAC address | Partly: set up over v3, MAC address matches the router's device list. Label not compared | Partly: set up over v2c, MAC address matches the router's device list. Label not compared | Partly: three of them set up over v2c, MAC addresses match the router's device list. Labels not compared |
| 2. Uptime | Partly: matches the router's device list, see below | Partly: matches the router's device list, see below | Partly: matches the router's device list for three of them, see below |
| 3. Unplugged cable | Open: someone has to unplug one | Open: someone has to unplug one | Open: someone has to unplug one |
| 4. Throughput | Done, see below | Open: the test downloads did not pass through it | Done, see below |
| 5. SNMP turned off | Open: changes a setting of the device | Open: changes a setting of the device | Open: changes a setting of the device |
| 6. CPU load | Done, see below | Open: reports no CPU load, so only its web page can show it | Done, see below |
| 7. Port turned off and on | Partly: ports without a cable, see above. The internet port is not offered | Partly: port without a cable, see above | Open: changes a setting of the device |

**Router's device list:** the web page of the GWN7003 lists all devices with MAC address and uptime. The uptimes the integration read agree with that list within 8 minutes. When the list was loaded is not known exactly, so a smaller difference could not be shown. The web page of each device was not opened.

**Throughput:** three downloads of 300 MB each, with the counters of all ports read before and after. The ports on the way counted 4.5 to 6.9 % more than the download on the GWN7003 (sockets 9 and 4) and 5.0 to 5.6 % more on the GWN7670 (`eth1` and `eth0`). Packet headers and other traffic at the same time are included.

**CPU load:** all values were read every 30 seconds for 60 minutes, after 10 minutes in which only the CPU load was read. The median went from 12.6 to 12.7 % on the GWN7003 and from 3.2 to 3.5 % on one GWN7670, and did not keep rising. The GWN7003 had a few short peaks of up to 61 %, whose cause is not known. Another Home Assistant probably read the devices all the time, so this shows the load of one more, not of the first one.
