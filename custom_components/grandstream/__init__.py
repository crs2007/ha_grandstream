# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Grandstream Networking: routers, switches and access points in Home Assistant."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import CONF_CHECK_FIRMWARE, CONF_CONTROLLED_PORTS, DOMAIN, FRONTEND_MODULES, FRONTEND_URL
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, async_create_backend
from .websocket import async_subscribe_device

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH, Platform.UPDATE]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Add the cards and device icons to the user interface, if there is one."""
    websocket_api.async_register_command(hass, async_subscribe_device)
    if "frontend" in hass.config.components:
        # The version is part of the address, so that browsers do not mix files of two versions.
        url = f"{FRONTEND_URL}/{(await async_get_integration(hass, DOMAIN)).version}"
        path = Path(__file__).parent / "frontend"
        await hass.http.async_register_static_paths([StaticPathConfig(url, str(path), False)])
        for module in FRONTEND_MODULES:
            add_extra_js_url(hass, f"{url}/{module}")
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
    """Remove what is no longer chosen in the options, and what early versions made for virtual interfaces."""
    coordinator = entry.runtime_data
    virtual = {
        f"{coordinator.identity.mac}_port_{port.key}" for port in coordinator.data.ports.values() if not port.physical
    }
    chosen = {f"{coordinator.identity.mac}_port_{key}" for key in entry.options.get(CONF_CONTROLLED_PORTS, [])}
    check_firmware = entry.options.get(CONF_CHECK_FIRMWARE, False)
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        port = entity.unique_id.rpartition("_")[0]  # the last part is the kind of value
        if (
            port in virtual
            or (entity.domain == Platform.SWITCH and port not in chosen)
            or (entity.domain == Platform.UPDATE and not check_firmware)
        ):
            registry.async_remove(entity.entity_id)


async def async_unload_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Remove one device."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
