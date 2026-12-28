# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Grandstream Networking: routers, switches and access points in Home Assistant."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import CONF_CONTROLLED_PORTS
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, async_create_backend

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Set up one device."""
    backend = await async_create_backend(hass, entry.data)
    entry.async_on_unload(backend.close)

    coordinator = GrandstreamCoordinator(hass, entry, backend)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    _async_remove_unwanted_entities(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


@callback
def _async_remove_unwanted_entities(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> None:
    """Remove switches that are no longer chosen, and entities that early versions made for virtual interfaces."""
    coordinator = entry.runtime_data
    virtual = {
        f"{coordinator.identity.mac}_port_{port.key}" for port in coordinator.data.ports.values() if not port.physical
    }
    chosen = {f"{coordinator.identity.mac}_port_{key}" for key in entry.options.get(CONF_CONTROLLED_PORTS, [])}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        port = entity.unique_id.rpartition("_")[0]  # the last part is the kind of value
        if port in virtual or (entity.domain == Platform.SWITCH and port not in chosen):
            registry.async_remove(entity.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Remove one device."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
