# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""The live data of the dashboard cards."""

from __future__ import annotations

from collections.abc import Generator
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
from custom_components.grandstream.backends.snmp import SnmpConfig
from custom_components.grandstream.const import DOMAIN
from custom_components.grandstream.topology import DATA_TOPOLOGY

from .conftest import ENTRY_DATA, MAC, FakeReader, load_walk

AP_MAC = "00:00:5e:00:53:02"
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
        "poe": None,
        "powering": None,
        "power": None,
        "rx": None,
        "tx": None,
        "entity": link,
        "switch": None,
        "problem": False,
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


async def test_rename_is_sent(
    hass: HomeAssistant, router: FakeReader, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """Open cards show a new name at once, set like the map does it. Other changes and entities don't matter."""
    assert await async_setup_component(hass, "config", {})
    device_id = await _setup(hass, entry)
    registry = er.async_get(hass)
    link = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_port_eth0_link")
    assert link
    foreign = registry.async_get_or_create("sensor", "other", "1").entity_id
    client = await hass_ws_client(hass)
    await _subscribe(client, device_id)
    await _event(client)
    await _map(client)

    async def rename(name: str | None) -> list[dict[str, Any]]:
        """Return the port as the device card and the map get it."""
        await client.send_json_auto_id({"type": "config/entity_registry/update", "entity_id": link, "name": name})
        events = [await _event(client), await _event(client)]
        assert (await client.receive_json())["success"]
        return [event["ports"][0] if "ports" in event else event["devices"][0]["ports"][0] for event in events]

    assert [port["label"] for port in await rename("Printer")] == ["Printer", "Printer"]
    assert [(port["label"], port["name"]) for port in await rename(None)] == [(None, "ETH 0")] * 2

    registry.async_update_entity(foreign, name="Other")
    registry.async_update_entity(link, icon="mdi:printer")
    assert await _latest(client) == {}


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


@pytest.fixture
def access_point() -> FakeReader:
    """Return an access point with two clients and the ports of the synthetic router."""
    values = {key: value for key, value in load_walk("router_synthetic.snmp").items() if "42397" not in key}
    return FakeReader(
        values
        | {
            f"{oids.GS_AP_MODEL}.0": b"GWN7670",
            f"{oids.GS_AP_NAME}.0": b"Example access point",
            f"{oids.GS_AP_MAC}.0": AP_MAC.encode(),
            f"{oids.GS_AP_CLIENTS}.1": 1,
            f"{oids.GS_AP_CLIENTS}.2": 2,
        }
    )


@pytest.fixture
def network(router: FakeReader, access_point: FakeReader) -> Generator[None]:
    """Answer as the router or the access point, depending on the address."""

    def connect(config: SnmpConfig) -> FakeReader:
        return router if config.host == ENTRY_DATA["host"] else access_point

    with patch("custom_components.grandstream.coordinator.PysnmpReader", side_effect=connect):
        yield


@pytest.fixture
def ap_entry() -> MockConfigEntry:
    """Return a configured access point."""
    data = {**ENTRY_DATA, "host": "192.0.2.2"}
    return MockConfigEntry(domain=DOMAIN, title="Example access point", unique_id=AP_MAC, data=data)


async def _setup_both(hass: HomeAssistant, entry: MockConfigEntry, ap_entry: MockConfigEntry) -> tuple[str, str]:
    """Set both devices up and return their IDs."""
    ap_entry.add_to_hass(hass)
    router_id = await _setup(hass, entry)  # sets up every entry of the integration
    await hass.async_block_till_done()
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, AP_MAC), ap_entry.entry_id)
    assert device
    return router_id, device.id


async def _map(client: MockHAClientWebSocket) -> dict[str, Any]:
    await client.send_json_auto_id({"type": "grandstream/subscribe_map"})
    assert (await client.receive_json())["success"]
    return await _event(client)


async def _set_connection(client: MockHAClientWebSocket, device_id: str, port: str, target: Any) -> dict[str, Any]:
    """Set a connection and return the answer, without the events before it."""
    await client.send_json_auto_id(
        {"type": "grandstream/set_connection", "device_id": device_id, "port": port, "connected_to": target}
    )
    while (response := await client.receive_json())["type"] == "event":
        pass
    result: dict[str, Any] = response
    return result


async def _latest(client: MockHAClientWebSocket) -> dict[str, Any]:
    """Return the last map that was sent."""
    await client.send_json_auto_id({"type": "ping"})
    latest: dict[str, Any] = {}
    while (message := await client.receive_json())["type"] != "pong":
        latest = message["event"]
    return latest


@pytest.mark.usefixtures("network")
async def test_map(
    hass: HomeAssistant, entry: MockConfigEntry, ap_entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """The map has every device with its ports and clients, and follows every change."""
    router_id, ap_id = await _setup_both(hass, entry, ap_entry)
    client = await hass_ws_client(hass)
    state = await _map(client)
    assert {(device["device_id"], device["online"], device["clients"]) for device in state["devices"]} == {
        (router_id, True, None),
        (ap_id, True, 2),
    }
    assert state["links"] == []
    assert state["wait"] > 0
    router = next(device for device in state["devices"] if device["device_id"] == router_id)
    assert router["host"] == entry.data[CONF_HOST]
    assert router["started"] == entry.runtime_data.data.started.isoformat()
    port = router["ports"][0]
    assert (port["key"], port["link"], port["speed"], port["manual"]) == ("eth0", True, 1000, False)

    hass.data[DATA_TOPOLOGY].async_connect((MAC, "eth0"), (AP_MAC, "eth0"))
    state = await _event(client)
    link = {
        "ends": [{"device_id": router_id, "port": "eth0"}, {"device_id": ap_id, "port": "eth0"}],
        "manual": True,
        "likely": False,
    }
    assert state["links"] == [link]
    assert state["devices"][0]["ports"][0]["manual"] is True

    # A device that is not loaded keeps its place, its ports and its link.
    registry = er.async_get(hass)
    entity = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{AP_MAC}_port_eth0_link")
    assert entity
    registry.async_update_entity(entity, name="Hall")
    await hass.config_entries.async_unload(ap_entry.entry_id)
    await hass.async_block_till_done()
    state = await _latest(client)
    device = next(device for device in state["devices"] if device["device_id"] == ap_id)
    assert (device["online"], device["clients"]) == (False, None)
    assert [(port["key"], port["name"], port["link"]) for port in device["ports"]] == [("eth0", "Hall", None)]
    assert state["links"] == [link]

    # A removed device is forgotten.
    await hass.config_entries.async_remove(ap_entry.entry_id)
    await hass.async_block_till_done()
    state = await _latest(client)
    assert [device["device_id"] for device in state["devices"]] == [router_id]
    assert state["links"] == []
    assert not hass.data[DATA_TOPOLOGY].is_manual((MAC, "eth0"))


@pytest.mark.usefixtures("network")
async def test_map_unsubscribe(
    hass: HomeAssistant, entry: MockConfigEntry, ap_entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """A closed map gets no updates."""
    await _setup_both(hass, entry, ap_entry)
    client = await hass_ws_client(hass)
    await _map(client)
    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": 1})
    assert (await client.receive_json())["success"]
    await _poll(hass, entry)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await _latest(client) == {}


@pytest.mark.usefixtures("network")
async def test_map_permission(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    ap_entry: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
) -> None:
    """A user sees only permitted devices, no links to others, and can't change anything."""
    router_id, ap_id = await _setup_both(hass, entry, ap_entry)
    hass.data[DATA_TOPOLOGY].async_connect((MAC, "eth0"), (AP_MAC, "eth0"))
    online = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_online")
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": {"entity_ids": {online: {"read": True}}}})
    client = await hass_ws_client(hass)
    state = await _map(client)
    assert [device["device_id"] for device in state["devices"]] == [router_id]
    assert state["links"] == []
    assert ap_id not in str(state)
    response = await _set_connection(client, router_id, "eth0", "automatic")
    assert response["error"]["code"] == "unauthorized"
    assert hass.data[DATA_TOPOLOGY].is_manual((MAC, "eth0"))


@pytest.mark.usefixtures("network")
async def test_set_connection(
    hass: HomeAssistant, entry: MockConfigEntry, ap_entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    """An administrator can set a connection and undo it, also of a device that is not loaded."""
    router_id, ap_id = await _setup_both(hass, entry, ap_entry)
    topology = hass.data[DATA_TOPOLOGY]
    client = await hass_ws_client(hass)
    await hass.config_entries.async_unload(ap_entry.entry_id)
    target = {"device_id": ap_id, "port": "eth0"}
    assert (await _set_connection(client, router_id, "eth0", target))["success"]
    assert [link.ends for link in topology.links] == [((MAC, "eth0"), (AP_MAC, "eth0"))]
    assert (await _set_connection(client, router_id, "eth0", "other"))["success"]
    assert topology.links == []
    assert topology.is_manual((MAC, "eth0"))
    assert (await _set_connection(client, router_id, "eth0", "automatic"))["success"]
    assert not topology.is_manual((MAC, "eth0"))

    for device_id, port, wrong, code in (
        ("missing", "eth0", "other", "not_found"),
        (router_id, "eth9", "other", "not_found"),
        (router_id, "eth0", {"device_id": ap_id, "port": "eth9"}, "not_found"),
        (router_id, "eth0", {"device_id": router_id, "port": "eth0"}, "not_allowed"),
        (router_id, "eth0", "nonsense", "invalid_format"),
    ):
        response = await _set_connection(client, device_id, port, wrong)
        assert response["error"]["code"] == code
    assert topology.links == []


@pytest.mark.usefixtures("network")
async def test_polls_reach_the_map(hass: HomeAssistant, entry: MockConfigEntry, ap_entry: MockConfigEntry) -> None:
    """The traffic of the real updates connects the devices."""
    await _setup_both(hass, entry, ap_entry)
    readers = {coordinator: coordinator._backend._reader for coordinator in (entry.runtime_data, ap_entry.runtime_data)}
    router_coordinator, ap_coordinator = readers
    for step in range(1, 81):
        now = 1000.0 + 30 * step
        for coordinator, received, sent in ((router_coordinator, 100_000, 900_000), (ap_coordinator, 900_000, 100_000)):
            values = readers[coordinator].values
            values[f"{oids.IF_HC_IN_OCTETS}.2"] = 1_000_000 + received * step
            values[f"{oids.IF_HC_OUT_OCTETS}.2"] = 1_000_000 + sent * step
            values[f"{oids.HR_SYSTEM_UPTIME}.0"] = 8_640_000 + 3000 * step
            with patch("custom_components.grandstream.coordinator.monotonic", return_value=now):
                await coordinator.async_refresh()
    links = hass.data[DATA_TOPOLOGY].links
    assert [(link.ends, link.manual) for link in links] == [(((MAC, "eth0"), (AP_MAC, "eth0")), False)]


@pytest.mark.usefixtures("network")
async def test_client_count_fails(hass: HomeAssistant, entry: MockConfigEntry, ap_entry: MockConfigEntry) -> None:
    """Without an answer about the clients, the last number stays and the update succeeds."""
    await _setup_both(hass, entry, ap_entry)
    coordinator = ap_entry.runtime_data
    with patch.object(coordinator._backend, "async_get_wifi_clients", side_effect=GwnConnectionError("no answer")):
        await _poll(hass, ap_entry)
    assert coordinator.last_update_success
    assert coordinator.data.wifi_clients == 2
