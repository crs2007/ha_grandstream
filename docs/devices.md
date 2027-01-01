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
| Errors and dropped packets per port | Yes | Yes | Yes |
| Received broadcasts per port | No, always 0 | Yes | No, always 0 |
| Clients | Yes, one list | No | Yes, with network and signal |
| WAN address, link and traffic | Yes, through the default route (see below) | – | – |
| WAN table of Grandstream's MIB | **No** | – | – |
| PoE | – | No, with firmware 1.0.7.9 (see below) | – |
| Temperature | No | No | No |
| Port turned on or off | Yes | Yes | Not checked |
| Port of the default route | Yes | No | Not a port, but a bridge |
| Neighbours (LLDP) and learned addresses per port | No | No, the list is empty | No |

## What is known to be missing

- **Not read yet:** WAN state and the clients of routers. Of the access points' clients, only the number is read.
- **WAN state:** the GWN7003 returns nothing for the WAN table of Grandstream's MIB. Its default route names the WAN interface instead (`eth0.4` on the recorded one), whose link, speed and counters are in the standard interface table. Grandstream's "Device IPv4" is the address of that interface. This does not tell whether the internet works behind it, and it is untested with two WANs or PPPoE.
- **Router and access point interfaces:** the GWN7003 and GWN7670 mark almost all interfaces as physical, including virtual ones, so known internal names are left out. On the GWN7003, `eth0` is always up without a speed and carries the ports. The sockets have consecutive MAC addresses that start with the one of `eth0`: sockets 1 to 5 are `eth0.9` to `eth0.13`, 6 to 10 are `eth0.1` to `eth0.5`, and 11 is `ae_wan`. Links and the web page confirm sockets 2, 3, 4, 9 and 11; the others follow from the addresses. `eth0.6` and `eth0.7` share the dummy address `00:aa:bb:01:23:40` and are not sockets. A port whose MAC address was changed by the user keeps its interface name.
- **PoE:** two GWN7711P with firmware 1.0.7.9 return nothing for the standard table of RFC 3621 (`1.3.6.1.2.1.105`), nor for the PoE objects of Grandstream's MIB (`1.3.6.1.4.1.42397.1.4.8`), read on 2026-12-30. The release notes of beta 1.0.9.21 list "adding PoE and port information in MIB" since 1.0.9.18. The integration reads the state of each port from the first table and its power from the second, by the number of the port. Not checked on a device: whether both exist, the port numbers and the unit.
- **Access point clients:** on the GWN7670 the columns are one place further than in Grandstream's MIB (January 2026): 1 is a row number, 2 the MAC address, 3 the IP address, and so on. All columns are [listed below](#clients).

## Load, radios and clients

The integration reads CPU, memory, the number of clients, the channels of the radios, and the MAC addresses and signals of the clients. The addresses stay in memory: see [Privacy](../README.md#privacy). All of this comes from [Grandstream's MIB of January 2026](https://www.grandstream.com/hubfs/MIBs/GWN_SNMP_MIB_2026Jan.zip) and two recordings of each of three GWN7670 (firmware 1.0.29.7), 92 minutes apart, on 2026-12-27. The MIB gives names but no units. "Confirmed" means that the recorded values also fit the name.

### Radios

Table `1.3.6.1.4.1.42397.1.1.3.1.1`, one row for 2.4 GHz and one for 5 GHz. The columns are the ones of the MIB.

| Column | Name in the MIB | Result |
|---|---|---|
| 4 | Channel | Confirmed. Two of the six radios changed it between the recordings |
| 5 | Transmit power | Not confirmed: always 20 (2.4 GHz) or 18 (5 GHz), probably dBm |
| 6, 7, 8 | Sent frames: total, management, data | Confirmed: 6 is 7 and 8 together |
| 9 | Sent data bytes | Confirmed: close to the bytes sent by the wireless interfaces |
| 10 | Dropped when sending | Always 0, so it may not be counted |
| 11, 12, 14 | Received frames: total, data, management | Confirmed: 11 is 12 and 14 together |
| 13 | Received data bytes | Confirmed, like 9 |
| 15 | Received bad | 0 to 8 since the start almost 7 hours before the first recording, and no change between the recordings |

- **No rate of failed or repeated packets:** column 14 looked like failed packets, but counts management frames. Columns 10 and 15 hardly move. So the access points give no measure of interference.
- **Overflow:** all counters have 32 bits. The busiest radio sent 1.4 GB in 92 minutes, so the bytes can overflow within hours, or within minutes at full speed.

### Clients

Table `1.3.6.1.4.1.42397.1.1.3.3.1`. Column 1 is a row number that the MIB does not have, so every other column is one place further than there.

| Column | Name in the MIB | Result |
|---|---|---|
| 2, 3 | MAC address, IP address | Confirmed |
| 4, 5 | MAC address and name of the Wi-Fi network | Confirmed. Empty for one client that was connected |
| 6 | RSSI | Unit not confirmed: 14 to 67, so not dBm. Probably dB above the noise. Higher is better |
| 7 | Connected time | Confirmed, in 1/100 s: it grew by the time between the recordings, or started again |
| 8, 9, 10 | Manufacturer, host name, operating system | Often empty |
| 11, 14 | Send rate, receive rate | Probably Mbit/s of the last packets. Idle clients show 1 or 6, so a low rate alone means nothing |
| 12, 13 | Sent data frames, bytes | Confirmed: from the access point to the client |
| 15, 16 | Received data frames, bytes | Confirmed: from the client to the access point |
| 17, 18 | `node54`, `node55` | Always 0, and not explained |

The direction follows from one client that was connected for 16 minutes: column 13 showed 419 MB, while its radio received only 55 MB in the whole 92 minutes but sent 1.4 GB.

### CPU and memory

The GWN7003 and GWN7670 have the standard tables of Net-SNMP, the GWN7711P has none of them.

- **CPU:** `1.3.6.1.4.1.2021.11`, in 1/100 s: 50 user, 51 nice, 52 system, 53 idle, 54 wait, 56 interrupts, 61 software interrupts. Confirmed: on the access points they add up to the time between the recordings times the 4 processors, within 0.4%, and on the router to its uptime times 2. The load is therefore everything except 53 and 54: 3.7 to 4.6% on the access points.
- **Load average:** about 3.1 on access points whose CPU is 4% busy, so it does not show the load.
- **Memory:** `1.3.6.1.4.1.2021.4`, in kB: 5 total, 6 free, 14 buffers, 15 cached. Only the router also gives the available memory (27). There, free, buffers and cached together are 17% more than that, so on the access points this sum is an upper limit.

## Finding connections

No recorded device tells over SNMP what is plugged into its ports, so the [network map](../README.md#network-map) compares traffic counters. The limits come from three recordings on 2026-12-29 of 23 to 50 minutes, read every 30 seconds. The network has one GWN7003, two GWN7711P and four access points, with six cables between them. One access point and its cable are missing in the first recording.

| Time compared | Largest difference between the ends of a cable | Closest wrong pair |
|---|---|---|
| 5 minutes | 19.0% | 2.5% |
| 10 minutes | 11.3% | 5.8% |
| 20 minutes (used to be certain) | 4.2% | 10.1% |
| Limit | 3% | 10% |

The integration compares the last 20 minutes every 10 minutes, and believes a connection after two matches in a row. Tried from 58 starting moments in the two longer recordings, it found every cable within 30 minutes in 54 of them. All 19 that could be followed for 40 minutes were complete by then. No wrong connection was found. This is one home network on one day, and the periods overlap.

**Likely connections:** the first comparison comes after 5 to 6 minutes, with the same limits. Its matches are shown as likely, are not remembered, and disappear once the ends differ. Replayed from many starting moments, the recordings with six cables had 5.3 and 5.9 of them on average after 10 minutes, and the one with five had all. None was wrong, but the wrong pairs come closer in this short time than after 20 minutes.

- **Why averages:** the ends of a cable are read at different moments. A burst in between makes single readings differ by much more than the limit.
- **Counters:** only 64-bit counters are compared. At 1 Gbit/s, 32-bit ones overflow every 34 seconds.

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
7. On a switch that reports PoE: the PoE entities match ports and watts on the web page, also after unplugging a powered device.
8. A switch turns off a port with a connected device, the device loses its link, and it comes back after turning the port on. Note whether the setting survives a restart. On a router, the internet port is not offered in the options.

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
| 7. PoE | – | Not possible with this firmware | – |
| 8. Port turned off and on | Partly: ports without a cable, see above. The internet port is not offered | Partly: port without a cable, see above | Open: changes a setting of the device |

**Router's device list:** the web page of the GWN7003 lists all devices with MAC address and uptime. The uptimes the integration read agree with that list within 8 minutes. When the list was loaded is not known exactly, so a smaller difference could not be shown. The web page of each device was not opened.

**Throughput:** three downloads of 300 MB each, with the counters of all ports read before and after. The ports on the way counted 4.5 to 6.9 % more than the download on the GWN7003 (sockets 9 and 4) and 5.0 to 5.6 % more on the GWN7670 (`eth1` and `eth0`). Packet headers and other traffic at the same time are included.

**CPU load:** all values were read every 30 seconds for 60 minutes, after 10 minutes in which only the CPU load was read. The median went from 12.6 to 12.7 % on the GWN7003 and from 3.2 to 3.5 % on one GWN7670, and did not keep rising. The GWN7003 had a few short peaks of up to 61 %, whose cause is not known. Another Home Assistant probably read the devices all the time, so this shows the load of one more, not of the first one.
