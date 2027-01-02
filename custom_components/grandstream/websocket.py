# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Live data for the dashboard cards, also for ports whose entities are turned off."""

from __future__ import annotations

from collections.abc import Callable
import re
from typing import Any

from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED, ConfigEntry, ConfigEntryChange, ConfigEntryState
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
import probatio

from .const import CONF_LATENCY_SENSOR, DOMAIN
from .coordinator import GrandstreamConfigEntry, PortRates
from .entity import async_port_name, is_poe, is_sfp, port_label
from .health import DATA_HEALTH, Finding
from .health.rules import WIFI
from .health.score import INTERNET, RELIABILITY, combine
from .health.score import WIFI as WIFI_CHECKS
from .health.stats import LEARNING
from .topology import DATA_TOPOLOGY, PortId

_SHOWN = {"name", "entity_id"}  # what the cards show or use of an entity


@callback
def _async_get_entry(hass: HomeAssistant, device_id: str) -> GrandstreamConfigEntry | None:
    """Return the entry of a device, if it is one of ours."""
    device = dr.async_get(hass).async_get(device_id)
    entry = device and hass.config_entries.async_get_entry(device.config_entry_id)
    return entry if entry and entry.domain == DOMAIN else None


@callback
def _async_get_online_entity(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> str | None:
    """Return the entity that decides who may read the device."""
    return er.async_get(hass).async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, f"{entry.unique_id}_online")


@callback
def _async_may_read(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, entry: GrandstreamConfigEntry
) -> bool:
    online = _async_get_online_entity(hass, entry)
    return not online or connection.user.permissions.check_entity(online, POLICY_READ)


@callback
def _async_describe(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> dict[str, Any]:
    """Return what a card shows."""
    host = entry.data[CONF_HOST]
    if entry.state is not ConfigEntryState.LOADED:
        return {"online": False, "host": host, "started": None, "ports": []}
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "online": coordinator.last_update_success,
        "host": host,
        "started": data.started.isoformat() if data.started else None,
        "ports": _async_describe_ports(hass, entry),
    }


@callback
def _async_describe_ports(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> list[dict[str, Any]]:
    """Return the network ports of a loaded device."""
    coordinator = entry.runtime_data
    data = coordinator.data
    registry = er.async_get(hass)
    affected = hass.data[DATA_HEALTH].affected_ports()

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
                "poe": is_poe(coordinator.identity.model, port),
                "powering": port.powering,
                "power": port.power_watts,
                "rx": rates.rx,
                "tx": rates.tx,
                "entity": link and link.entity_id,
                "switch": switch and switch.entity_id,
                "problem": (coordinator.identity.mac, port.key) in affected,
            }
        )
    return ports


@callback
def _async_remember_ports(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> list[dict[str, Any]]:
    """Return the ports of a device that is not loaded, as far as their entities tell."""
    ports = []
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        found = re.fullmatch(rf"{re.escape(entry.unique_id or '')}_port_(.+)_link", entity.unique_id)
        if not found:
            continue
        name = entity.original_name or found[1]
        number = re.fullmatch(r"Port (\d+)", name)  # see port_label
        ports.append(
            {
                "key": found[1],
                "name": entity.name or name,
                "label": entity.name,
                "number": int(number[1]) if number else None,
                "internet": False,
                "link": None,
                "enabled": None,
                "speed": None,
                "rx": None,
                "tx": None,
                "entity": None if entity.disabled else entity.entity_id,
            }
        )
    return ports


@callback
def _async_map_ports(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> list[dict[str, Any]]:
    """Return the ports of a device, also if it did not answer since Home Assistant started."""
    if entry.state is ConfigEntryState.LOADED:
        return _async_describe_ports(hass, entry)
    return _async_remember_ports(hass, entry)


@callback
def _async_describe_map(hass: HomeAssistant, connection: websocket_api.ActiveConnection) -> dict[str, Any]:
    """Return all devices that the user may read, and how they are connected."""
    topology = hass.data[DATA_TOPOLOGY]
    registry = dr.async_get(hass)
    ids: dict[str, str] = {}  # MAC address: device ID
    devices = []
    entry: GrandstreamConfigEntry
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False, include_disabled=False):
        mac = entry.unique_id
        device = mac and registry.async_get_device_by_identifier((DOMAIN, mac), entry.entry_id)
        if not mac or not device or not _async_may_read(hass, connection, entry):
            continue
        ids[mac] = device.id
        loaded = entry.state is ConfigEntryState.LOADED
        started = entry.runtime_data.data.started if loaded else None
        ports = _async_map_ports(hass, entry)
        for port in ports:
            port["manual"] = topology.is_manual((mac, port["key"]))
        devices.append(
            {
                "device_id": device.id,
                "online": loaded and entry.runtime_data.last_update_success,
                "host": entry.data[CONF_HOST],
                "started": started.isoformat() if started else None,
                "clients": entry.runtime_data.data.wifi_clients if loaded else None,
                "ports": ports,
            }
        )
    return {
        "devices": devices,
        "links": [
            {
                "ends": [{"device_id": ids[mac], "port": key} for mac, key in link.ends],
                "manual": link.manual,
                "likely": link.likely,
            }
            for link in topology.links
            if all(mac in ids for mac, _ in link.ends)
        ],
        "wait": topology.wait,
    }


@callback
def _async_describe_health(hass: HomeAssistant, connection: websocket_api.ActiveConnection) -> dict[str, Any]:
    """Return how well the devices that the user may read work together, and what is wrong with them."""
    monitor = hass.data[DATA_HEALTH]
    registry = dr.async_get(hass)
    ids: dict[str, str] = {}  # MAC address: device ID
    devices = []
    latency = None
    is_complete = True
    entry: GrandstreamConfigEntry
    for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False, include_disabled=False):
        mac = entry.unique_id
        device = mac and registry.async_get_device_by_identifier((DOMAIN, mac), entry.entry_id)
        if not mac or not device:
            continue
        if not _async_may_read(hass, connection, entry):
            is_complete = False
            continue
        ids[mac] = device.id
        online = entry.state is ConfigEntryState.LOADED and entry.runtime_data.last_update_success
        if monitor.scores(mac).internet is not None:
            latency = bool(latency or entry.options.get(CONF_LATENCY_SENSOR))
        radios = entry.runtime_data.health.data.radios if online else ()
        devices.append(
            {
                "device_id": device.id,
                "online": online,
                "learning": monitor.learning_day(mac),
                "channels": [
                    {"radio": radio.key, "channel": radio.channel}
                    for radio in sorted(radios, key=lambda radio: radio.key)
                    if radio.channel is not None
                ],
            }
        )

    scores = {mac: monitor.scores(mac) for mac in ids if not monitor.is_learning(mac)}
    total = combine(scores.values())
    parts = {}
    for part, score, checks in (
        ("reliability", total.reliability, RELIABILITY),
        ("internet", total.internet, INTERNET),
        ("wifi", total.wifi, WIFI_CHECKS),
    ):
        if score is None:
            continue
        parts[part] = {
            "score": round(score),
            "checks": [
                {
                    "check": check,
                    "score": round(worst),
                    "device_id": next(ids[mac] for mac in scores if scores[mac].checks.get(check) == worst),
                }
                for check in checks
                if (worst := total.checks[check]) is not None
            ],
        }
    return {
        "devices": devices,
        "learning_days": LEARNING // 24,
        "score": None if total.overall is None else round(total.overall),
        "parts": parts,
        "latency": latency,  # whether a sensor was chosen, None without an internet connection to judge
        "findings": _async_describe_findings(hass, ids),
        # It is about all devices, so it would tell something about those that the user may not read.
        "history": [[start, round(score)] for start, score in monitor.history()] if is_complete else None,
    }


@callback
def _async_describe_findings(hass: HomeAssistant, ids: dict[str, str]) -> list[dict[str, Any]]:
    """Return what is wrong with some devices, serious problems first. The card knows the texts and device names."""
    monitor = hass.data[DATA_HEALTH]

    def place(port: PortId) -> dict[str, str | None]:
        mac, key = port
        return {"device_id": ids[mac], "port": None if key == WIFI else async_port_name(hass, mac, key)}

    def describe(rule: str, port: PortId, finding: Finding) -> dict[str, Any] | None:
        hit = finding.hit
        if not finding.active or hit is None or (hit.other and hit.other[0] not in ids):
            return None
        return {
            "id": f"{rule} {ids[port[0]]} {port[1]}",
            "severity": hit.severity,
            "text": hit.text,
            "evidence": dict(hit.evidence),
            **place(port),
            "other": place(hit.other) if hit.other else None,
        }

    found = [describe(rule, (mac, port), finding) for mac in ids for rule, port, finding in monitor.findings(mac)]
    return sorted((item for item in found if item), key=lambda item: item["severity"] != "critical")


@callback
def _async_track_names(
    hass: HomeAssistant, send: Callable[[], None], entry: GrandstreamConfigEntry | None = None
) -> CALLBACK_TYPE:
    """Send at once when the user renames an entity of a device, or of any of our devices."""

    @callback
    def is_shown(data: er.EventEntityRegistryUpdatedData) -> bool:
        if data["action"] != "update" or not _SHOWN & data["changes"].keys():
            return False
        entity = er.async_get(hass).async_get(data["entity_id"])
        if entity is None or entity.platform != DOMAIN:
            return False
        return entry is None or entity.config_entry_id == entry.entry_id

    @callback
    def renamed(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        send()

    return hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, renamed, event_filter=is_shown)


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
    if not _async_may_read(hass, connection, entry):
        raise Unauthorized(entity_id=_async_get_online_entity(hass, entry))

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
    stop_tracking = _async_track_names(hass, send, entry)

    @callback
    def unsubscribe() -> None:
        stop_following()
        stop_tracking()
        stop()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    follow()


@websocket_api.websocket_command({probatio.Required("type"): "grandstream/subscribe_map"})
@callback
def async_subscribe_map(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send the map of all devices now, after every poll, and when a device is added, reloaded or removed."""

    @callback
    def send() -> None:
        connection.send_event(msg["id"], _async_describe_map(hass, connection))

    @callback
    def entry_changed(change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            send()

    stop_listening = hass.data[DATA_TOPOLOGY].async_add_listener(send)
    stop_following = async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, entry_changed)
    stop_tracking = _async_track_names(hass, send)

    @callback
    def unsubscribe() -> None:
        stop_listening()
        stop_following()
        stop_tracking()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command({probatio.Required("type"): "grandstream/subscribe_health"})
@callback
def async_subscribe_health(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the health of the network now, and whenever it changes."""
    last: dict[str, Any] | None = None

    @callback
    def send() -> None:
        nonlocal last
        state = _async_describe_health(hass, connection)
        if state != last:  # most polls change nothing
            last = state
            connection.send_event(msg["id"], state)

    @callback
    def entry_changed(change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            send()

    stop_listening = hass.data[DATA_HEALTH].async_add_listener(send)
    stop_polls = hass.data[DATA_TOPOLOGY].async_add_listener(send)  # also tells when a device stops answering
    stop_following = async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, entry_changed)
    stop_tracking = _async_track_names(hass, send)

    @callback
    def unsubscribe() -> None:
        stop_listening()
        stop_polls()
        stop_following()
        stop_tracking()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    send()


_PORT: dict[Any, Any] = {probatio.Required("device_id"): str, probatio.Required("port"): str}


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "grandstream/set_connection",
        **_PORT,
        probatio.Required("connected_to"): probatio.Any("automatic", "other", _PORT),
    }
)
@websocket_api.require_admin
@callback
def async_set_connection(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Let the user correct what a port is connected to."""

    def find(place: dict[str, Any]) -> PortId | None:
        entry = _async_get_entry(hass, place["device_id"])
        if entry is None or entry.unique_id is None:
            return None
        known = any(port["key"] == place["port"] for port in _async_map_ports(hass, entry))
        return (entry.unique_id, place["port"]) if known else None

    topology = hass.data[DATA_TOPOLOGY]
    target = msg["connected_to"]
    port = find(msg)
    other = find(target) if isinstance(target, dict) else None
    if port is None or (isinstance(target, dict) and other is None):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown port")
        return
    if other and other[0] == port[0]:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, "Both ports are on the same device")
        return
    if target == "automatic":
        topology.async_set_automatic(port)
    else:
        topology.async_connect(port, other)
    connection.send_result(msg["id"])
