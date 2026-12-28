# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Grandstream Networking: routers, switches and access points in Home Assistant."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, async_create_backend

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Set up one device."""
    backend = await async_create_backend(hass, entry.data)
    entry.async_on_unload(backend.close)

    coordinator = GrandstreamCoordinator(hass, entry, backend)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    _async_remove_virtual_interfaces(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


@callback
def _async_remove_virtual_interfaces(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> None:
    """Remove entities of interfaces that are no network ports; early versions created them."""
    coordinator = entry.runtime_data
    virtual = {
        f"{coordinator.identity.mac}_port_{port.key}" for port in coordinator.data.ports.values() if not port.physical
    }
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id.rpartition("_")[0] in virtual:  # the last part is the kind of value
            registry.async_remove(entity.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Remove one device."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
