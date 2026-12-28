# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Live data for the dashboard cards, also for ports whose entities are turned off."""

from __future__ import annotations

from typing import Any

from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
import probatio

from .const import DOMAIN
from .coordinator import GrandstreamConfigEntry, PortRates
from .entity import is_sfp, port_label


@callback
def _async_get_entry(hass: HomeAssistant, device_id: str) -> GrandstreamConfigEntry | None:
    """Return the entry of a device, if it is one of ours."""
    device = dr.async_get(hass).async_get(device_id)
    entry = device and hass.config_entries.async_get_entry(device.config_entry_id)
    return entry if entry and entry.domain == DOMAIN else None


@callback
def _async_describe(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> dict[str, Any]:
    """Return what a card shows."""
    host = entry.data[CONF_HOST]
    if entry.state is not ConfigEntryState.LOADED:
        return {"online": False, "host": host, "started": None, "ports": []}
    coordinator = entry.runtime_data
    data = coordinator.data
    registry = er.async_get(hass)

    def entity(platform: Platform, key: str) -> er.RegistryEntry | None:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{coordinator.identity.mac}_port_{key}")
        found = registry.async_get(entity_id) if entity_id else None
        return None if found is None or found.disabled else found

    ports = []
    for port in data.ports.values():
        if not port.physical:
            continue
        link = entity(Platform.BINARY_SENSOR, f"{port.key}_link")
        switch = entity(Platform.SWITCH, f"{port.key}_enabled")
        rates = data.rates.get(port.key, PortRates())
        ports.append(
            {
                "key": port.key,
                "name": (link and link.name) or port_label(port),
                "label": link and link.name,  # only a name given by the user, such as what is connected
                "number": port.number,
                "sfp": is_sfp(coordinator.identity.model, port),
                "internet": port.key in data.uplinks,
                "link": port.link,
                "enabled": port.enabled,
                "speed": port.speed_mbps,
                "rx": rates.rx,
                "tx": rates.tx,
                "entity": link and link.entity_id,
                "switch": switch and switch.entity_id,
            }
        )
    return {
        "online": coordinator.last_update_success,
        "host": host,
        "started": data.started.isoformat() if data.started else None,
        "ports": ports,
    }


@websocket_api.websocket_command(
    {probatio.Required("type"): "grandstream/subscribe_device", probatio.Required("device_id"): str}
)
@callback
def async_subscribe_device(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the state of a device now and after every update, also across reloads of its entry."""
    entry = _async_get_entry(hass, msg["device_id"])
    if entry is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown device")
        return
    online = er.async_get(hass).async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, f"{entry.unique_id}_online")
    if online and not connection.user.permissions.check_entity(online, POLICY_READ):
        raise Unauthorized(entity_id=online)

    stop_listening: CALLBACK_TYPE | None = None

    @callback
    def send() -> None:
        connection.send_event(msg["id"], _async_describe(hass, entry))

    @callback
    def stop() -> None:
        nonlocal stop_listening
        if stop_listening:
            stop_listening()
            stop_listening = None

    @callback
    def follow() -> None:
        """Listen to the current coordinator: a reload creates a new one."""
        nonlocal stop_listening
        stop()
        if entry.state is ConfigEntryState.LOADED:
            stop_listening = entry.runtime_data.async_add_listener(send)
        send()

    stop_following = entry.async_on_state_change(follow)

    @callback
    def unsubscribe() -> None:
        stop_following()
        stop()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    follow()
