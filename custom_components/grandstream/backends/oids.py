# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""SNMP object identifiers.

The standard objects are defined in public RFCs. The Grandstream objects were reported by
other projects and are NOT yet confirmed on our own devices, so they are always optional.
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
IF_PHYS_ADDRESS: Final = "1.3.6.1.2.1.2.2.1.6"
IF_OPER_STATUS: Final = "1.3.6.1.2.1.2.2.1.8"
IF_IN_OCTETS: Final = "1.3.6.1.2.1.2.2.1.10"
IF_OUT_OCTETS: Final = "1.3.6.1.2.1.2.2.1.16"
IF_NAME: Final = "1.3.6.1.2.1.31.1.1.1.1"
IF_HC_IN_OCTETS: Final = "1.3.6.1.2.1.31.1.1.1.6"
IF_HC_OUT_OCTETS: Final = "1.3.6.1.2.1.31.1.1.1.10"
IF_HIGH_SPEED: Final = "1.3.6.1.2.1.31.1.1.1.15"
IF_CONNECTOR_PRESENT: Final = "1.3.6.1.2.1.31.1.1.1.17"

# BRIDGE-MIB (RFC 4188): the address a switch identifies itself with
DOT1D_BASE_BRIDGE_ADDRESS: Final = "1.3.6.1.2.1.17.1.1"

# Grandstream enterprise subtree (unconfirmed)
GRANDSTREAM: Final = "1.3.6.1.4.1.42397"
GS_ROUTER_MODEL: Final = "1.3.6.1.4.1.42397.1.3.1.1"
GS_ROUTER_NAME: Final = "1.3.6.1.4.1.42397.1.3.1.2"
GS_ROUTER_MAC: Final = "1.3.6.1.4.1.42397.1.3.1.3"
GS_ROUTER_FIRMWARE: Final = "1.3.6.1.4.1.42397.1.3.1.4"
GS_ROUTER_SERIAL: Final = "1.3.6.1.4.1.42397.1.3.1.9"
