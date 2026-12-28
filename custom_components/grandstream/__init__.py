# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Grandstream Networking: routers, switches and access points in Home Assistant."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import CONF_CONTROLLED_PORTS, DEVICE_ICONS_URL, DOMAIN
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, async_create_backend

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Give the devices their own icons in the user interface, if there is one."""
    if "frontend" in hass.config.components:
        path = Path(__file__).parent / "frontend" / "device-icons.js"
        await hass.http.async_register_static_paths([StaticPathConfig(DEVICE_ICONS_URL, str(path), False)])
        add_extra_js_url(hass, DEVICE_ICONS_URL)
    return True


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
