# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Constants for the Grandstream Networking integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "grandstream"
MANUFACTURER: Final = "Grandstream"
FIRMWARE_URL: Final = "https://www.grandstream.com/support/firmware"
FRONTEND_URL: Final = "/grandstream"
FRONTEND_MODULES: Final = ("device-icons.js", "cards.js", "map.js", "health.js")

CONF_AUTH_KEY: Final = "auth_key"
CONF_AUTH_PROTOCOL: Final = "auth_protocol"
CONF_CHECK_FIRMWARE: Final = "check_firmware"
CONF_COMMUNITY: Final = "community"
CONF_CONTROLLED_PORTS: Final = "controlled_ports"
CONF_LATENCY_SENSOR: Final = "latency_sensor"
CONF_PRIV_KEY: Final = "priv_key"
CONF_PRIV_PROTOCOL: Final = "priv_protocol"
CONF_SIGN_IN: Final = "sign_in"
CONF_SNMP_VERSION: Final = "snmp_version"
CONF_WRITE_COMMUNITY: Final = "write_community"

DEFAULT_PORT: Final = 161
DEFAULT_SCAN_INTERVAL: Final = timedelta(seconds=30)
MIN_SCAN_INTERVAL: Final = 15
MAX_SCAN_INTERVAL: Final = 600
