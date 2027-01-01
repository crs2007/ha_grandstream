# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""SNMP object identifiers.

The standard objects are defined in public RFCs. The Grandstream objects come from its MIB of
January 2026 (GWN_SNMP_MIB_2026Jan.zip). Not every device has all of them, so they are optional.
"""

from typing import Final

# SNMPv2-MIB (RFC 3418)
SYS_DESCR: Final = "1.3.6.1.2.1.1.1"
SYS_OBJECT_ID: Final = "1.3.6.1.2.1.1.2"
SYS_UPTIME: Final = "1.3.6.1.2.1.1.3"
SYS_NAME: Final = "1.3.6.1.2.1.1.5"

# HOST-RESOURCES-MIB (RFC 2790): uptime of the device, not of its SNMP service
HR_SYSTEM_UPTIME: Final = "1.3.6.1.2.1.25.1.1"

# IF-MIB (RFC 2863)
IF_DESCR: Final = "1.3.6.1.2.1.2.2.1.2"
IF_TYPE: Final = "1.3.6.1.2.1.2.2.1.3"
IF_PHYS_ADDRESS: Final = "1.3.6.1.2.1.2.2.1.6"
IF_ADMIN_STATUS: Final = "1.3.6.1.2.1.2.2.1.7"
IF_OPER_STATUS: Final = "1.3.6.1.2.1.2.2.1.8"
IF_IN_OCTETS: Final = "1.3.6.1.2.1.2.2.1.10"
IF_IN_DISCARDS: Final = "1.3.6.1.2.1.2.2.1.13"
IF_IN_ERRORS: Final = "1.3.6.1.2.1.2.2.1.14"
IF_OUT_OCTETS: Final = "1.3.6.1.2.1.2.2.1.16"
IF_OUT_DISCARDS: Final = "1.3.6.1.2.1.2.2.1.19"
IF_OUT_ERRORS: Final = "1.3.6.1.2.1.2.2.1.20"
IF_NAME: Final = "1.3.6.1.2.1.31.1.1.1.1"
IF_HC_IN_OCTETS: Final = "1.3.6.1.2.1.31.1.1.1.6"
IF_HC_IN_BROADCAST: Final = "1.3.6.1.2.1.31.1.1.1.9"
IF_HC_OUT_OCTETS: Final = "1.3.6.1.2.1.31.1.1.1.10"
IF_HIGH_SPEED: Final = "1.3.6.1.2.1.31.1.1.1.15"
IF_CONNECTOR_PRESENT: Final = "1.3.6.1.2.1.31.1.1.1.17"

# IP-FORWARD-MIB (RFC 2096): the interface of the default route, without the next hop at the end.
# Not the older table of RFC 1213: a GWN7711P gives 1 there for every route, which is no answer but looks like GE 1.
CIDR_DEFAULT_ROUTE_IF_INDEX: Final = "1.3.6.1.2.1.4.24.4.1.5.0.0.0.0.0.0.0.0"

# POWER-ETHERNET-MIB (RFC 3621): state of the power supply, by group and port. Only ports that can supply power.
PSE_PORT_STATUS: Final = "1.3.6.1.2.1.105.1.1.6"

# BRIDGE-MIB (RFC 4188): the address a switch identifies itself with
DOT1D_BASE_BRIDGE_ADDRESS: Final = "1.3.6.1.2.1.17.1.1"

# UCD-SNMP-MIB of Net-SNMP: memory in kB. Only some devices tell the available memory.
MEM_TOTAL: Final = "1.3.6.1.4.1.2021.4.5"
MEM_FREE: Final = "1.3.6.1.4.1.2021.4.6"
MEM_BUFFERS: Final = "1.3.6.1.4.1.2021.4.14"
MEM_CACHED: Final = "1.3.6.1.4.1.2021.4.15"
MEM_AVAILABLE: Final = "1.3.6.1.4.1.2021.4.27"
# The same MIB: CPU time in 1/100 s, of all processors together
CPU_IDLE: Final = "1.3.6.1.4.1.2021.11.53"
CPU_WAIT: Final = "1.3.6.1.4.1.2021.11.54"
CPU_BUSY: Final = (
    "1.3.6.1.4.1.2021.11.50",  # user
    "1.3.6.1.4.1.2021.11.51",  # nice
    "1.3.6.1.4.1.2021.11.52",  # system
    "1.3.6.1.4.1.2021.11.56",  # interrupts
    "1.3.6.1.4.1.2021.11.61",  # software interrupts
)

# GRANDSTREAM-GWN-PRODUCTS-MIB: the same for all product families
GRANDSTREAM: Final = "1.3.6.1.4.1.42397"
GS_MODEL: Final = "1.3.6.1.4.1.42397.1.3.1.1"
GS_NAME: Final = "1.3.6.1.4.1.42397.1.3.1.2"
GS_MAC: Final = "1.3.6.1.4.1.42397.1.3.1.3"
GS_FIRMWARE: Final = "1.3.6.1.4.1.42397.1.3.1.4"
GS_SERIAL: Final = "1.3.6.1.4.1.42397.1.3.1.9"

# gwnPowerEthernetExtMIB of small switches: milliwatts by port number, 0 also for ports that can't supply power
GS_PSE_PORT_POWER: Final = "1.3.6.1.4.1.42397.1.4.8.3.3.1.3"

# GRANDSTREAM-GWN-PRODUCTS-AP-MIB: access points have only the serial number in the common part
GS_AP_MODEL: Final = "1.3.6.1.4.1.42397.1.1.2.1"
GS_AP_NAME: Final = "1.3.6.1.4.1.42397.1.1.2.2"
GS_AP_MAC: Final = "1.3.6.1.4.1.42397.1.1.2.3"
GS_AP_FIRMWARE: Final = "1.3.6.1.4.1.42397.1.1.2.4"
GS_AP_RADIO_CHANNEL: Final = "1.3.6.1.4.1.42397.1.1.3.1.1.4"  # one row per radio
# One row per connected client. The rows are numbered 1, 2, 3, so a client can move to another row.
GS_AP_CLIENTS: Final = "1.3.6.1.4.1.42397.1.1.3.3.1.1"  # only the row number
GS_AP_CLIENT_MAC: Final = "1.3.6.1.4.1.42397.1.1.3.3.1.2"
GS_AP_CLIENT_SIGNAL: Final = "1.3.6.1.4.1.42397.1.1.3.3.1.6"
