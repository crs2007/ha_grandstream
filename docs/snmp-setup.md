# Turn on SNMP

Menu names differ by model and firmware, so look for a page or section called **SNMP** in the web interface. Networks run by GWN Manager or GWN.Cloud may have to change it there.

| Device | Where |
|---|---|
| Router | Maintenance > SNMP |
| Switch | Maintenance > SNMP > Global Settings |
| Access point | Service > SNMP |
| GWN.Cloud | Settings > System > SNMP |

## With SNMP v3 (recommended)

1. Turn on SNMP and add a v3 user with **read-only** access, if the device offers the choice.
2. Choose authentication and encryption. Prefer SHA over MD5 and AES over DES.
3. Set two different keys of at least 8 characters.
4. In Home Assistant, choose **User and keys** and enter the same values.

On GWN700x routers:

- The manual shows no read-only choice for a v3 user, and on a GWN7003 a normal user could change a port. Keep the keys secret and the allowed source narrow.
- The user belongs to a **group** of version SNMPv3 (tab Group Management). Keep both enabled.
- Check the user's **Allowed Source IP**. The type *IP Address* allows only that one address, so a network address such as `192.168.1.0` allows no one. Enter the address of Home Assistant, or choose *IP Subnet* and enter the network with its prefix length, such as `192.168.1.0/24`.

If the source is not allowed, the router accepts the user and keys but refuses to share its data (`authorizationError`).

## With SNMP v2c or v1

1. Turn on SNMP and set a **read** community that is hard to guess. Never keep `public`.
2. If there is a write community, change or clear it. This integration needs it only to turn ports on and off.
3. If the device can limit SNMP to certain addresses, allow only Home Assistant.
4. In Home Assistant, choose **Community** and enter the **Read community**. The version is found automatically: v2c is tried first, then v1.

v1 and v2c send the community and all values unencrypted. Use them only on a network you trust.

## To turn ports on and off

- **v3 (recommended):** use a user with write access.
- **v2c or v1:** set a **write** community that is hard to guess, never `private`, and enter it in Home Assistant as **Write community**, next to the read community. For a device that is already set up, choose **Reconfigure** and enter both again. Anyone who can listen on the network can read it and change the device, so prefer v3.

In both cases, allow only the address of Home Assistant. Without write access everything else keeps working, and a switch reports that the device refused the change.

## Network

Home Assistant must reach the device on UDP port 161. If they are in different VLANs, allow this in the firewall. Never allow it from the internet.

## Grandstream manuals

- [Routers GWN700x](https://documentation.grandstream.com/knowledge-base/gwn700x-user-guide/)
- [Switches GWN771x](https://documentation.grandstream.com/knowledge-base/gwn771x-user-manual/)
- [Switches GWN780x](https://documentation.grandstream.com/knowledge-base/gwn780xp-managed-switches-user-manual/)
- [Switches GWN781x, 782x, 783x](https://documentation.grandstream.com/knowledge-base/gwn781x-gwn782x-gwn783x-user-manual/)
- [Access points GWN76xx](https://documentation.grandstream.com/knowledge-base/gwn76xx-user-manual/)
