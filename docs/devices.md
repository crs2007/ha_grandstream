# Devices

| Family | SNMP versions in Grandstream's documents | Tested here |
|---|---|---|
| GWN7001, 7002, 7003 | v2c, v3 (reported by a third party on GWN7003) | No |
| GWN780x, 781x, 782x, 783x | v1, v2c, v3 | No |
| GWN771x, 772x | v1, v2c | No |
| GWN7600, 7602, 7605, 7610, 7615, 7630 | v1, v2c, v3, read-only, firmware 1.0.19.4 or newer | No |
| GWN7660 and newer access points | v1, v2c, v3 in the family manual; not confirmed per model | No |
| GWN7700, 7701, 7702 | None | Not possible |

## What is known to be missing

- **Router ports:** a third party found that GWN700x routers report internal interfaces (VLAN, bridge, WAN) and not their physical ports.
- **Model, firmware and serial number** come from Grandstream's own SNMP objects. They are not confirmed, so they can be empty.
- **WAN state, clients, CPU, memory and PoE** are not read yet.

## Hardware checklist

Run this for each model before a stable release, and record model, firmware and date in the table above.

1. Setup finds the device, and the MAC address matches its label.
2. Uptime matches the device's web page.
3. Unplugging a cable turns the port's link off within one interval.
4. Throughput is close to a known download.
5. With SNMP turned off, Online is off and the log has one line. Everything recovers after turning it on.
6. The device's CPU load does not rise visibly within an hour.
