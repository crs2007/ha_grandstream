# Troubleshooting

| Message or symptom | What to check |
|---|---|
| "The device did not answer" | Address, SNMP turned on, UDP port 161 allowed between Home Assistant and the device. With v1 or v2c, also the community: devices stay silent when it is wrong. |
| "The device rejected the user, a key or a protocol" | User name, both keys, and that both protocols match the device. |
| "Not recognized as a Grandstream router, switch or access point" | The address belongs to another device, or your model describes itself differently. In the second case, open a device support issue. |
| "A different device answers at this address" | The address was given to another device. Use **Reconfigure** to enter the new one. |
| Model or firmware is empty | The device does not offer it in the expected place. A recording helps to fix this. |
| The firmware entity is unknown | Home Assistant could not load `https://www.grandstream.com/support/firmware`, which is tried again every hour, or the page does not list your model. The log names the first case. |
| Received and sent are unknown | Normal for one interval after a start, and after the device restarts. |
| "Not turned off: several ports of this device …" | One command, such as one for all switches or a group, was to turn off several ports. None was turned off. Turn them off one after another. |
| "The device refused the change" | The SNMP user or community may only read. See [To turn ports on and off](snmp-setup.md#to-turn-ports-on-and-off). |
| "The device did not confirm the change" | The device stopped answering or changed its ports. If the port leads to Home Assistant, turn it on again on the device's web page, through another port. |
| A port is missing under "Ports to control" | It carries the internet connection, or the device does not report whether it is turned on. |
| No link entity for a port | The device may describe its ports differently. Download the diagnostics, which list every interface, and open a device support issue. |
| A device stays under "Connection not known yet" on the map | Most connections show up 6 to 10 minutes after Home Assistant started, the others within 40 minutes with some traffic on the cable. The card says when the first ones are expected. If another device is in between, such as an unmanaged switch, or the device uses SNMP v1, tap the port and set the connection. |
| A connection on the map is wrong | Tap the line, choose the right port or "Something else", and save. After moving a cable, the old connection disappears by itself within about 40 minutes with traffic. |
| The map shows no internet line | The router does not name the port in its default route. |

## Check SNMP without Home Assistant

```bash
python scripts/probe.py 192.0.2.1
```

If this gets no answer either, the cause is the device, the network or the credentials.

## Report a problem

Download the diagnostics from the device page and attach them to a bug report. For more detail, choose **Enable debug logging** on the integration page, reproduce the problem and turn it off again. Unlike the diagnostics, the log can contain addresses, so read it before you share it.
