# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""The live data of the dashboard cards."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser
from pytest_homeassistant_custom_component.typing import MockHAClientWebSocket, WebSocketGenerator

from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import GwnConnectionError
from custom_components.grandstream.const import DOMAIN

from .conftest import MAC, FakeReader

DEFAULT_ROUTE = f"{oids.CIDR_DEFAULT_ROUTE_IF_INDEX}.192.0.2.254"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, **options: Any) -> str:
    """Set the device up and return its ID."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options=options)
    with patch("custom_components.grandstream.coordinator.monotonic", return_value=1000.0):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, MAC), entry.entry_id)
    assert device
    return device.id


async def _subscribe(client: MockHAClientWebSocket, device_id: str) -> dict[str, Any]:
    await client.send_json_auto_id({"type": "grandstream/subscribe_device", "device_id": device_id})
    response: dict[str, Any] = await client.receive_json()
    return response


async def _event(client: MockHAClientWebSocket) -> dict[str, Any]:
    message = await client.receive_json()
    assert message["type"] == "event"
    event: dict[str, Any] = message["event"]
    return event


async def _poll(hass: HomeAssistant, entry: MockConfigEntry, at: float = 1010.0) -> None:
    with patch("custom_components.grandstream.coordinator.monotonic", return_value=at):
        await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_state_and_updates(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """A card gets the network ports at once and after every update, though most entities are turned off."""
    router.values[DEFAULT_ROUTE] = 2
    device_id = await _setup(hass, entry)
    client = await hass_ws_client(hass)
    assert (await _subscribe(client, device_id))["success"]

    state = await _event(client)
    assert state["online"] is True
    assert state["host"] == entry.data[CONF_HOST]
    assert state["started"]
    link = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_port_eth0_link")
    port = {
        "key": "eth0",
        "name": "ETH 0",
        "label": None,
        "number": None,
        "sfp": False,
        "internet": True,
        "link": True,
        "enabled": state["ports"][0]["enabled"],
        "speed": 1000,
        "rx": None,
        "tx": None,
        "entity": link,
        "switch": None,
    }
    assert state["ports"] == [port]

    router.values[f"{oids.IF_HC_IN_OCTETS}.2"] = 1_000_000 + 10_000_000
    router.values[f"{oids.HR_SYSTEM_UPTIME}.0"] = 8_641_000
    await _poll(hass, entry)
    assert (await _event(client))["ports"] == [{**port, "rx": 8_000_000.0, "tx": 0.0}]


async def test_unsubscribe(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """A closed card no longer gets updates, also not after a reload."""
    device_id = await _setup(hass, entry)
    client = await hass_ws_client(hass)
    subscription = (await _subscribe(client, device_id))["id"]
    await _event(client)
    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": subscription})
    assert (await client.receive_json())["success"]

    await _poll(hass, entry)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await client.send_json_auto_id({"type": "ping"})
    assert (await client.receive_json())["type"] == "pong"


async def test_offline(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """A card learns that the device is silent, and that it is back."""
    device_id = await _setup(hass, entry)
    client = await hass_ws_client(hass)
    await _subscribe(client, device_id)
    assert (await _event(client))["online"] is True
    router.error = GwnConnectionError("no answer")
    await _poll(hass, entry)
    assert (await _event(client))["online"] is False
    router.error = None
    await _poll(hass, entry, 1020.0)
    assert (await _event(client))["online"] is True


async def test_reload(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """A card keeps working when the entry is reloaded, and learns about a new switch."""
    device_id = await _setup(hass, entry)
    client = await hass_ws_client(hass)
    await _subscribe(client, device_id)
    assert (await _event(client))["ports"][0]["switch"] is None

    hass.config_entries.async_update_entry(entry, options={"controlled_ports": ["eth0"]})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    event = await _event(client)
    assert event == {"online": False, "host": entry.data[CONF_HOST], "started": None, "ports": []}
    while not event["online"]:
        event = await _event(client)

    # The switch exists once the platforms are ready, so at the latest the next update has it.
    await _poll(hass, entry)
    while event["ports"][0]["switch"] is None:
        event = await _event(client)
    assert event["ports"][0]["switch"] == er.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, f"{MAC}_port_eth0_enabled"
    )


async def test_renamed_port(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """The name that the user gave a port is shown. A link that the user turned off can't be opened."""
    device_id = await _setup(hass, entry)
    registry = er.async_get(hass)
    link = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_port_eth0_link")
    assert link
    registry.async_update_entity(link, name="Printer")
    client = await hass_ws_client(hass)
    await _subscribe(client, device_id)
    port = (await _event(client))["ports"][0]
    assert (port["name"], port["label"], port["entity"]) == ("Printer", "Printer", link)

    registry.async_update_entity(link, disabled_by=er.RegistryEntryDisabler.USER)
    await _poll(hass, entry)
    port = (await _event(client))["ports"][0]
    assert port["entity"] is None


async def test_unknown_device(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """Devices that do not exist or belong to others are refused."""
    await _setup(hass, entry)
    other = MockConfigEntry(domain="other")
    other.add_to_hass(hass)
    foreign = dr.async_get(hass).async_get_or_create(config_entry_id=other.entry_id, identifiers={("other", "1")})
    client = await hass_ws_client(hass)
    for device_id in ("missing", foreign.id):
        response = await _subscribe(client, device_id)
        assert response["error"]["code"] == "not_found"


@pytest.mark.parametrize("allowed", [True, False])
async def test_permission(
    hass: HomeAssistant,
    router: FakeReader,
    entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    allowed: bool,
) -> None:
    """Only users who may see the device get its data."""
    device_id = await _setup(hass, entry)
    online = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_online")
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": {"entity_ids": {online: {"read": True}}}} if allowed else {})
    client = await hass_ws_client(hass)
    response = await _subscribe(client, device_id)
    assert response["success"] is allowed
    if not allowed:
        assert response["error"]["code"] == "unauthorized"


async def test_not_set_up(hass: HomeAssistant, hass_ws_client: WebSocketGenerator) -> None:
    """The command exists before the first device is added."""
    assert await async_setup_component(hass, DOMAIN, {})
    response = await _subscribe(await hass_ws_client(hass), "missing")
    assert response["error"]["code"] == "not_found"


async def test_uplinks(hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry) -> None:
    """The internet port is read at every update. If only that fails, the update succeeds with the last answer."""
    router.values[DEFAULT_ROUTE] = 2
    await _setup(hass, entry)
    coordinator = entry.runtime_data
    assert coordinator.data.uplinks == {"eth0"}

    with patch.object(coordinator._backend, "async_get_uplinks", side_effect=GwnConnectionError("no answer")):
        await _poll(hass, entry)
    assert coordinator.last_update_success
    assert coordinator.data.uplinks == {"eth0"}

    del router.values[DEFAULT_ROUTE]
    await _poll(hass, entry, 1020.0)
    assert coordinator.data.uplinks == frozenset()
