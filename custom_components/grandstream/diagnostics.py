# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Diagnostics without private data."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_AUTH_KEY, CONF_COMMUNITY, CONF_PRIV_KEY, CONF_WRITE_COMMUNITY
from .coordinator import GrandstreamConfigEntry

TO_REDACT = {
    CONF_AUTH_KEY,
    CONF_COMMUNITY,
    CONF_HOST,
    CONF_PRIV_KEY,
    CONF_URL,
    CONF_USERNAME,
    CONF_WRITE_COMMUNITY,
    "mac",
    "name",
    "serial",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> dict[str, Any]:
    """Return what is needed to debug a problem."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "identity": async_redact_data(asdict(coordinator.identity), TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "last_error": type(coordinator.last_exception).__name__ if coordinator.last_exception else None,
        # Interface names (eth0, br-lan) are kept: they are needed and not personal.
        "ports": [asdict(port) for port in coordinator.data.ports.values()],
    }
