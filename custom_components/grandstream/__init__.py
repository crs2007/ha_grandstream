# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Grandstream Networking: routers, switches and access points in Home Assistant."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, async_create_backend

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Set up one device."""
    backend = await async_create_backend(hass, entry.data)
    entry.async_on_unload(backend.close)

    coordinator = GrandstreamCoordinator(hass, entry, backend)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Remove one device."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
