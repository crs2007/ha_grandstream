# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Grandstream Networking: routers, switches and access points in Home Assistant."""

from __future__ import annotations

from functools import partial
from hashlib import sha256
from pathlib import Path

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import CONF_CHECK_FIRMWARE, CONF_CONTROLLED_PORTS, DOMAIN, FRONTEND_MODULES, FRONTEND_URL
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, async_create_backend
from .health import DATA_HEALTH, HealthMonitor
from .topology import DATA_TOPOLOGY, Topology
from .websocket import async_set_connection, async_subscribe_device, async_subscribe_health, async_subscribe_map

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH, Platform.UPDATE]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Add the cards and device icons to the user interface, if there is one."""
    topology = hass.data[DATA_TOPOLOGY] = Topology(hass)
    await topology.async_load()
    monitor = hass.data[DATA_HEALTH] = HealthMonitor(hass)
    await monitor.async_load()
    for command in (async_subscribe_device, async_subscribe_map, async_subscribe_health, async_set_connection):
        websocket_api.async_register_command(hass, command)
    if "frontend" in hass.config.components:
        # Browsers keep files by address. It changes with the files, even if the version stays the same.
        path = Path(__file__).parent / "frontend"
        url = f"{FRONTEND_URL}/{await hass.async_add_executor_job(_fingerprint, path)}"
        await hass.http.async_register_static_paths([StaticPathConfig(url, str(path), False)])
        for module in FRONTEND_MODULES:
            add_extra_js_url(hass, f"{url}/{module}")
    return True


def _fingerprint(folder: Path) -> str:
    """Return a text that changes with the content of any file in a folder."""
    return sha256(b"".join(sha256(path.read_bytes()).digest() for path in sorted(folder.glob("*.js")))).hexdigest()[:12]


async def async_setup_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> bool:
    """Set up one device."""
    backend = await async_create_backend(hass, entry.data)
    entry.async_on_unload(backend.close)

    coordinator = GrandstreamCoordinator(hass, entry, backend)
    await coordinator.async_config_entry_first_refresh()
    await coordinator.health.async_refresh()  # does not raise: the device works without these values
    entry.runtime_data = coordinator
    _async_remove_unwanted_entities(hass, entry)
    _async_compare_traffic(hass, entry)
    _async_watch_health(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


@callback
def _async_compare_traffic(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> None:
    """Give every poll to the map, which finds out what the ports are connected to."""
    coordinator = entry.runtime_data
    topology = hass.data[DATA_TOPOLOGY]
    mac = coordinator.identity.mac

    @callback
    def update() -> None:
        if not coordinator.last_update_success or coordinator.update_interval is None:
            topology.async_pause(mac)
            return
        data = coordinator.data
        interval = coordinator.update_interval.total_seconds()
        topology.async_add_poll(mac, data.measured, interval, data.started, data.ports, data.uplinks)

    entry.async_on_unload(coordinator.async_add_listener(update))
    entry.async_on_unload(partial(topology.async_pause, mac))
    update()


@callback
def _async_watch_health(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> None:
    """Let the health monitor see every poll, and judge the device whenever its errors and load were read."""
    coordinator = entry.runtime_data
    monitor = hass.data[DATA_HEALTH]
    mac = coordinator.identity.mac
    monitor.async_start(coordinator)
    entry.async_on_unload(partial(monitor.async_stop, mac))
    entry.async_on_unload(coordinator.async_add_listener(partial(monitor.async_add_poll, mac)))
    entry.async_on_unload(coordinator.health.async_add_listener(partial(monitor.async_judge, mac)))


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


async def async_remove_entry(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> None:
    """Forget the connections and the health of a device that was removed."""
    if entry.unique_id and (topology := hass.data.get(DATA_TOPOLOGY)):
        topology.async_forget(entry.unique_id)
    if entry.unique_id and (monitor := hass.data.get(DATA_HEALTH)):
        monitor.async_forget(entry.unique_id, entry.entry_id)
