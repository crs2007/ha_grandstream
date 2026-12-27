# Turn on SNMP

Menu names differ by model and firmware, so look for a page or section called **SNMP** in the web interface. Networks run by GWN Manager or GWN.Cloud may have to change it there.

| Device | Where |
|---|---|
| Router | Maintenance > SNMP |
| Switch | Maintenance > SNMP > Global Settings |
| Access point | Service > SNMP |
| GWN.Cloud | Settings > System > SNMP |

## With SNMP v3 (recommended)

1. Turn on SNMP and add a v3 user with **read-only** access.
2. Choose authentication and encryption. Prefer SHA over MD5 and AES over DES.
3. Set two different keys of at least 8 characters.
4. Enter the same values in Home Assistant.

On GWN700x routers:

- The user belongs to a **group** of version SNMPv3 (tab Group Management). Keep both enabled.
- Check the user's **Allowed Source IP**. The type *IP Address* allows only that one address, so a network address such as `192.168.1.0` allows no one. Enter the address of Home Assistant, or choose *IP Subnet* and enter the network with its prefix length, such as `192.168.1.0/24`.

If the source is not allowed, the router accepts the user and keys but refuses to share its data (`authorizationError`).

## With SNMP v2c or v1

1. Turn on SNMP and set a **read** community that is hard to guess. Never keep `public`.
2. If there is a write community, change or clear it. This integration never needs it.
3. If the device can limit SNMP to certain addresses, allow only Home Assistant.

v1 and v2c send the community and all values unencrypted. Use them only on a network you trust.

## Network

Home Assistant must reach the device on UDP port 161. If they are in different VLANs, allow this in the firewall. Never allow it from the internet.

## Grandstream manuals

- [Routers GWN700x](https://documentation.grandstream.com/knowledge-base/gwn700x-user-guide/)
- [Switches GWN771x](https://documentation.grandstream.com/knowledge-base/gwn771x-user-manual/)
- [Switches GWN780x](https://documentation.grandstream.com/knowledge-base/gwn780xp-managed-switches-user-manual/)
- [Switches GWN781x, 782x, 783x](https://documentation.grandstream.com/knowledge-base/gwn781x-gwn782x-gwn783x-user-manual/)
- [Access points GWN76xx](https://documentation.grandstream.com/knowledge-base/gwn76xx-user-manual/)
