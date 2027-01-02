# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""The health monitor: what it remembers, the repairs it shows and the score."""

from __future__ import annotations

from collections.abc import AsyncGenerator
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser
from pytest_homeassistant_custom_component.typing import MockHAClientWebSocket, WebSocketGenerator

from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import GwnConnectionError
from custom_components.grandstream.const import CONF_LATENCY_SENSOR, DOMAIN
from custom_components.grandstream.diagnostics import async_get_config_entry_diagnostics
from custom_components.grandstream.health import DATA_HEALTH, HealthMonitor
from custom_components.grandstream.topology import DATA_TOPOLOGY
from custom_components.grandstream.websocket import _async_describe_ports, async_subscribe_health

from .conftest import ENTRY_DATA, MAC, FakeReader, load_walk

OTHER_MAC = "00:00:5e:00:53:02"
DEFAULT_ROUTE = f"{oids.CIDR_DEFAULT_ROUTE_IF_INDEX}.192.0.2.254"
UPTIME = f"{oids.HR_SYSTEM_UPTIME}.0"
ERRORS, DISCARDS, BYTES = oids.IF_IN_ERRORS, oids.IF_IN_DISCARDS, oids.IF_HC_IN_OCTETS
LINK, SPEED = f"{oids.IF_OPER_STATUS}.2", f"{oids.IF_HIGH_SPEED}.2"
LEARNED = 73  # hours
CLIENTS = "00:00:5e:00:54:"  # how the addresses of all Wi-Fi clients begin
SENSOR = "sensor.example_ping"
TEXTS = Path(__file__).parents[1] / "custom_components" / "grandstream" / "translations"


class Lab:
    """A router and a switch, whose time and counters only move when a test wants it."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        """Prepare both devices. Each has one port, eth0."""
        self.hass = hass
        self.freezer = freezer
        self.router, self.switch = (FakeReader(load_walk("router_synthetic.snmp")) for _ in range(2))
        self.switch.values[f"{oids.GS_MAC}.0"] = OTHER_MAC.upper().encode()
        self.readers = {"192.0.2.1": self.router, "192.0.2.2": self.switch}
        self.entries: list[MockConfigEntry] = []
        self.per_hour: dict[str, float] = {}  # how fast counters of the router grow
        for number, reader in enumerate(self.readers.values(), 1):
            reader.values |= {f"{ERRORS}.2": 0, f"{DISCARDS}.2": 0, f"{oids.GS_NAME}.0": f"Example {number}".encode()}

    @property
    def monitor(self) -> HealthMonitor:
        """Return the monitor of all devices."""
        return self.hass.data[DATA_HEALTH]

    async def add(self, mac: str = MAC, **options: Any) -> MockConfigEntry:
        """Set a device up."""
        number = 1 if mac == MAC else 2
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=f"Example {number}",
            unique_id=mac,
            data={**ENTRY_DATA, "host": f"192.0.2.{number}"},
            options=options,
        )
        entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.hass.async_block_till_done()
        self.entries.append(entry)
        return entry

    async def poll(self) -> None:
        """Read the state of all devices, but not their errors and load."""
        for entry in self.entries:
            await entry.runtime_data.async_refresh()
        await self.hass.async_block_till_done()

    async def step(self, count: int = 1, minutes: int = 5) -> None:
        """Let time pass, and read everything after each step."""
        for _ in range(count):
            for reader in self.readers.values():
                reader.values[UPTIME] += minutes * 6000  # type: ignore[operator]
            for oid, rate in self.per_hour.items():
                self.router.values[oid] += round(rate * minutes / 60)  # type: ignore[operator]
            self.freezer.tick(minutes * 60)
            await self.poll()
            for entry in self.entries:
                await entry.runtime_data.health.async_refresh()
        await self.hass.async_block_till_done()

    async def restart(self) -> None:
        """Restart Home Assistant, as far as the monitor can tell."""
        await self.monitor._store.async_save(self.monitor._data_to_save())
        for entry in self.entries:
            await self.hass.config_entries.async_unload(entry.entry_id)
        for _, issue_id in list(ir.async_get(self.hass).issues):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        self.hass.data[DATA_HEALTH] = HealthMonitor(self.hass)
        await self.monitor.async_load()
        for entry in self.entries:
            assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.hass.async_block_till_done()

    def cards(self) -> dict[str, ir.IssueEntry]:
        """Return the repairs by ID. All their texts must be complete, in both languages."""
        cards = {key: issue for (domain, key), issue in ir.async_get(self.hass).issues.items() if domain == DOMAIN}
        for issue in cards.values():
            for language in ("en", "he"):
                texts = json.loads((TEXTS / f"{language}.json").read_text(encoding="utf-8"))["issues"]
                for text in texts[issue.translation_key].values():
                    assert "{" not in text.format(**issue.translation_placeholders or {})
        return cards

    def score(self) -> tuple[str, dict[str, Any]]:
        """Return the state and the attributes of the health score of the router."""
        entity_id = er.async_get(self.hass).async_get_entity_id("sensor", DOMAIN, f"{MAC}_health_score")
        assert entity_id
        state = self.hass.states.get(entity_id)
        assert state
        return state.state, {key: state.attributes.get(key) for key in ("learning", "reliability", "internet")}


@pytest.fixture
async def lab(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> AsyncGenerator[Lab]:
    """Replace the network with a router and a switch."""
    freezer.move_to("2027-01-04 12:00:00+00:00")
    lab = Lab(hass, freezer)
    module = "custom_components.grandstream.coordinator"
    with (
        patch(f"{module}.PysnmpReader", side_effect=lambda config: lab.readers[config.host]),
        patch(f"{module}.monotonic", side_effect=lambda: dt_util.utcnow().timestamp()),
    ):
        assert await async_setup_component(hass, DOMAIN, {})
        yield lab


def _add_ports(reader: FakeReader, count: int) -> list[str]:
    """Add copies of eth0 and return the numbers of all ports."""
    numbers = ["2"]
    for index in range(20, 20 + count):
        for oid in [oid for oid in reader.values if oid.startswith("1.3.6.1.2.1.") and oid.endswith(".2")]:
            if oid.startswith(("1.3.6.1.2.1.2.2.1.", "1.3.6.1.2.1.31.1.1.1.")):
                reader.values[f"{oid.rpartition('.')[0]}.{index}"] = reader.values[oid]
        for table in (oids.IF_DESCR, oids.IF_NAME):
            reader.values[f"{table}.{index}"] = f"eth{index - 19}".encode()
        reader.values[f"{oids.IF_PHYS_ADDRESS}.{index}"] = bytes.fromhex(f"00005e0053{index:02x}")
        numbers.append(str(index))
    return numbers


async def _connect(lab: Lab) -> tuple[MockConfigEntry, MockConfigEntry]:
    """Set up both devices with a slow cable between them."""
    entries = await lab.add(), await lab.add(OTHER_MAC)
    lab.hass.data[DATA_TOPOLOGY].async_connect((MAC, "eth0"), (OTHER_MAC, "eth0"))
    lab.router.values[SPEED] = lab.switch.values[SPEED] = 100
    return entries


async def test_damaged_cable(lab: Lab) -> None:
    """A repair appears after an hour of errors, follows the names, and closes itself after a good day."""
    entry = await lab.add()
    lab.per_hour[f"{ERRORS}.2"] = 120
    await lab.step(11)
    assert lab.cards() == {}
    await lab.step()
    issue_id = f"bad_cable_{entry.entry_id}_eth0"
    card = lab.cards()[issue_id]
    assert (card.translation_key, card.severity, card.is_fixable) == ("bad_cable", ir.IssueSeverity.WARNING, False)
    assert card.translation_placeholders == {"device": "Example 1", "port": "ETH 0", "errors": "120"}
    # Home Assistant adds the list of repairs to its diagnostics, and saves the texts of persistent ones.
    assert MAC not in issue_id
    assert not card.is_persistent

    registry = dr.async_get(lab.hass)
    device = registry.async_get_device_by_identifier((DOMAIN, MAC), entry.entry_id)
    assert device
    registry.async_update_device(device.id, name_by_user="Hall")
    lab.per_hour[f"{ERRORS}.2"] = 0
    await lab.step(287)
    placeholders = lab.cards()[issue_id].translation_placeholders
    assert placeholders and placeholders["device"] == "Hall"
    await lab.step()
    assert lab.cards() == {}
    assert list(lab.monitor.findings(MAC)) == []


async def test_three_repairs_a_day(lab: Lab) -> None:
    """Many problems at once don't flood the user. The serious one comes first, and the last one waits a day."""
    numbers = _add_ports(lab.router, 3)
    entry = await lab.add()
    await lab.step()
    lab.router.values[f"{oids.IF_HIGH_SPEED}.{numbers[-1]}"] = 100
    lab.per_hour = {f"{ERRORS}.{number}": 120 for number in numbers}
    await lab.step(12)
    cards = lab.cards()
    assert len(cards) == 3
    card = cards[f"bad_cable_{entry.entry_id}_eth3"]
    assert (card.translation_key, card.severity) == ("bad_cable_slow", ir.IssueSeverity.ERROR)
    placeholders = card.translation_placeholders
    assert placeholders and (placeholders["speed"], placeholders["best"]) == ("100", "1000")

    await lab.step(23, minutes=60)
    assert len(lab.cards()) == 3
    await lab.step(minutes=60)
    assert len(lab.cards()) == 4


async def test_restart(lab: Lab) -> None:
    """Everything is known again after a restart, and the same problem is not a new repair."""
    await _connect(lab)
    lab.per_hour[f"{ERRORS}.2"] = 120
    await lab.step(12)
    before = lab.cards()
    assert {card.translation_key for card in before.values()} == {"bad_cable", "slow_backbone"}
    known = json.loads(json.dumps(lab.monitor._data_to_save()))
    assert len(known["cards"]) == 2

    await lab.restart()
    after = lab.cards()
    assert after.keys() == before.keys()
    for key, card in after.items():
        assert card.translation_placeholders == before[key].translation_placeholders
    assert json.loads(json.dumps(lab.monitor._data_to_save())) == known


async def test_saves_once_an_hour(lab: Lab) -> None:
    """A save that waits is not moved by the next values, or it would never happen."""
    await lab.add()
    lab.monitor._data_to_save()  # as if it was just written
    with patch.object(lab.monitor._store, "async_delay_save") as save:
        await lab.step(5)
        assert save.call_count == 1
        lab.monitor._data_to_save()
        await lab.step(5)
        assert save.call_count == 2


async def test_likely_connection(lab: Lab) -> None:
    """A connection that is not certain yet could be wrong, so it gets no repair."""
    await lab.add()
    await lab.add(OTHER_MAC)
    lab.router.values[SPEED] = lab.switch.values[SPEED] = 100
    topology = lab.hass.data[DATA_TOPOLOGY]
    with patch.object(topology, "_guess"):
        topology._likely = {((MAC, "eth0"), (OTHER_MAC, "eth0")): 0.01}
        await lab.step(6)
        assert [link.likely for link in topology.links] == [True]
    assert lab.cards() == {}


async def test_slow_cable_between_devices(lab: Lab) -> None:
    """There is one repair for both ends, and both devices get a lower score."""
    entry, _ = await _connect(lab)
    await lab.step(6)
    assert list(lab.cards()) == [f"slow_backbone_{entry.entry_id}_eth0"]
    placeholders = lab.cards()[f"slow_backbone_{entry.entry_id}_eth0"].translation_placeholders
    assert placeholders == {
        "device": "Example 1",
        "port": "ETH 0",
        "other_device": "Example 2",
        "other_port": "ETH 0",
        "speed": "100",
    }
    assert lab.monitor.scores(MAC).checks["device_links"] == 0
    assert lab.monitor.scores(OTHER_MAC).checks["device_links"] == 0


@pytest.mark.parametrize("first", [0, 1])
async def test_device_is_removed(lab: Lab, first: int) -> None:
    """Removing either end of a slow cable closes its repair. Nothing about a removed device stays."""
    entries = await _connect(lab)
    macs = (MAC, OTHER_MAC)
    await lab.step(3)
    assert len(lab.cards()) == 1

    removed, other = entries[first], entries[1 - first]
    lab.entries.remove(removed)
    await lab.hass.config_entries.async_remove(removed.entry_id)
    await lab.hass.async_block_till_done()
    assert lab.cards() == {}
    data = str(lab.monitor._data_to_save())
    assert macs[first] not in data
    assert macs[1 - first] in data
    await lab.step(3)
    assert lab.cards() == {}

    lab.entries.remove(other)
    await lab.hass.config_entries.async_remove(other.entry_id)
    await lab.hass.async_block_till_done()
    data = lab.monitor._data_to_save()
    assert [key for key, value in data.items() if value] == ["cards"]


async def test_lost_links(lab: Lab) -> None:
    """Each lost link counts for a day, also between two looks at the errors. Turning a port off is no problem."""
    await lab.add()

    async def lose_link(enabled: int) -> None:
        for link, setting in ((2, enabled), (1, 1)):
            lab.router.values |= {LINK: link, f"{oids.IF_ADMIN_STATUS}.2": setting}
            await lab.poll()

    for _ in range(6):
        await lose_link(1)
    await lose_link(2)
    await lab.step()
    assert lab.monitor.summary(MAC)["port:eth0|lost_links"] == {"day": 6}
    assert lab.monitor.scores(MAC).checks["link_changes"] == pytest.approx(96)
    await lab.step(24, minutes=60)
    assert "port:eth0|lost_links" not in lab.monitor.summary(MAC)
    assert lab.monitor.scores(MAC).checks["link_changes"] == 100


async def test_restarts(lab: Lab) -> None:
    """A restart counts once, although the start time moves a little with every poll."""
    await lab.add()
    await lab.step()
    assert "restarts" not in lab.monitor.summary(MAC)  # it runs for longer than a day
    for uptime in (6000, 6500, 5500):
        lab.router.values[UPTIME] = uptime
        await lab.poll()
    assert lab.monitor.summary(MAC)["restarts"] == {"day": 1}
    await lab.step()
    lab.router.values[UPTIME] = 1000
    await lab.poll()
    assert lab.monitor.summary(MAC)["restarts"] == {"day": 2}
    await lab.step(25, minutes=60)
    assert "restarts" not in lab.monitor.summary(MAC)


async def test_silent_device(lab: Lab) -> None:
    """While a device is silent, its problems neither end nor get worse. Going silent counts once."""
    entry = await lab.add()
    lab.per_hour[f"{ERRORS}.2"] = 120
    await lab.step(12)
    before = [finding.to_dict() for _, _, finding in lab.monitor.findings(MAC)]
    assert len(before) == 1

    lab.router.error = GwnConnectionError("no answer")
    await lab.step(300)  # longer than it takes to close the repair
    assert [finding.to_dict() for _, _, finding in lab.monitor.findings(MAC)] == before
    assert list(lab.cards()) == [f"bad_cable_{entry.entry_id}_eth0"]
    assert len(lab.monitor._events[f"{MAC}|restarts"]) == 1

    lab.router.error = None
    lab.per_hour = {}
    await lab.step(2)
    assert next(lab.monitor.findings(MAC))[2].good


async def test_score(lab: Lab) -> None:
    """The score starts after three days. Only a router with a known internet port has an internet score."""
    await lab.add()
    await lab.step(LEARNED - 2, minutes=60)
    assert lab.score() == ("unknown", {"learning": True, "reliability": None, "internet": None})
    await lab.step(minutes=60)
    assert lab.score() == ("100", {"learning": False, "reliability": 100, "internet": None})

    lab.router.values[DEFAULT_ROUTE] = 2
    await lab.step()
    assert lab.score() == ("100", {"learning": False, "reliability": 100, "internet": 100})
    del lab.router.values[DEFAULT_ROUTE]  # the internet connection is lost, the link is not
    await lab.step()
    assert lab.monitor.scores(MAC).checks["internet_link"] == 0
    assert int(lab.score()[0]) < 80


async def test_score_with_serious_problem(lab: Lab) -> None:
    """A serious problem keeps the score low, however good everything else is. A restart doesn't start over."""
    await lab.add()
    await lab.step(LEARNED, minutes=60)
    lab.router.values[SPEED] = 100
    lab.per_hour[f"{ERRORS}.2"] = 60
    await lab.step(11)
    assert int(lab.score()[0]) > 49
    await lab.step()
    state, attributes = lab.score()
    assert (state, attributes["learning"]) == ("49", False)
    assert attributes["reliability"] > 49
    await lab.restart()
    assert lab.score()[0] == "49"


async def test_overloaded_port(lab: Lab) -> None:
    """A busy port that drops packets is only a problem if it drops more than usual."""
    entry = await lab.add()
    busy = 0.8 * 1_000_000_000 / 8 * 3600  # bytes per hour
    lab.per_hour = {f"{BYTES}.2": busy, f"{DISCARDS}.2": 1200}
    await lab.step(12)
    assert lab.cards() == {}  # nobody knows yet what is usual
    lab.per_hour = {}
    await lab.step(8 * 24, minutes=60)
    lab.per_hour = {f"{DISCARDS}.2": 1200}
    await lab.step(3)
    assert lab.cards() == {}  # not busy
    lab.per_hour = {f"{BYTES}.2": busy, f"{DISCARDS}.2": 1200}
    await lab.step(3)
    card = lab.cards()[f"congested_port_{entry.entry_id}_eth0"]
    placeholders = card.translation_placeholders
    assert placeholders and (placeholders["load"], placeholders["discards"]) == ("80", "1200")


@pytest.mark.parametrize(
    ("state", "unit", "expected"),
    [
        ("20", "ms", 20),
        ("0.02", "s", 20),
        ("unavailable", "ms", None),
        ("nan", "ms", None),
        ("-1", "ms", None),
        ("20", "Mbit/s", None),
        ("20", None, None),
        (None, None, None),
    ],
)
async def test_latency_units(lab: Lab, state: str | None, unit: str | None, expected: float | None) -> None:
    """The chosen sensor can use another unit, and be missing or broken."""
    lab.router.values[DEFAULT_ROUTE] = 2
    if state is not None:
        lab.hass.states.async_set(SENSOR, state, {"unit_of_measurement": unit} if unit else {})
    await lab.add(**{CONF_LATENCY_SENSOR: SENSOR})
    await lab.step()
    values = lab.monitor.summary(MAC).get("latency")
    assert (values and values["latest"]) == (expected and pytest.approx(expected))


async def test_latency(lab: Lab) -> None:
    """A slow answer is only bad if it is slower than usual."""
    lab.router.values[DEFAULT_ROUTE] = 2
    lab.hass.states.async_set(SENSOR, "150", {"unit_of_measurement": "ms"})
    await lab.add(**{CONF_LATENCY_SENSOR: SENSOR})
    await lab.step()
    assert lab.monitor.scores(MAC).checks["latency"] is None
    await lab.step(4 * 24, minutes=60)
    assert lab.monitor.scores(MAC).checks["latency"] == 100
    lab.hass.states.async_set(SENSOR, "300", {"unit_of_measurement": "ms"})
    await lab.step(minutes=60)
    assert lab.monitor.scores(MAC).checks["latency"] == 0
    assert lab.score()[1]["internet"] < 80


def _hear(reader: FakeReader, *signals: int) -> None:
    """Make a device an access point with two radios, and give its clients 1, 2, 3 a signal. 0 is not connected."""
    for oid in [oid for oid in reader.values if oid.startswith((oids.GS_AP_CLIENT_MAC, oids.GS_AP_CLIENT_SIGNAL))]:
        del reader.values[oid]
    reader.values |= {f"{oids.GS_AP_MAC}.0": b"00:00:5E:00:53:99", f"{oids.GS_AP_RADIO_CHANNEL}.2": 36}
    reader.values.setdefault(f"{oids.GS_AP_RADIO_CHANNEL}.1", 11)
    clients = [(number, signal) for number, signal in enumerate(signals, 1) if signal]
    for row, (number, signal) in enumerate(clients, 1):
        reader.values[f"{oids.GS_AP_CLIENT_MAC}.{row}"] = f"{CLIENTS}{number:02x}".upper().encode()
        reader.values[f"{oids.GS_AP_CLIENT_SIGNAL}.{row}"] = signal


async def _two_access_points(lab: Lab, first: list[int], second: list[int]) -> tuple[MockConfigEntry, MockConfigEntry]:
    """Set up both devices as access points."""
    _hear(lab.router, *first)
    _hear(lab.switch, *second)
    return await lab.add(), await lab.add(OTHER_MAC)


async def test_stuck_client(lab: Lab, caplog: pytest.LogCaptureFixture) -> None:
    """A client that stays with the wrong access point gets a repair, which doesn't tell whose it is."""
    caplog.set_level("DEBUG")
    entry, other = await _two_access_points(lab, [50], [50, 60])
    await lab.step()
    _hear(lab.router, 50, 12)
    _hear(lab.switch, 50)
    await lab.step(6)  # at the first one, the other access point still lists it
    assert lab.cards() == {}
    await lab.step()
    issue_id = f"sticky_client_{entry.entry_id}_wifi"
    cards = lab.cards()
    assert list(cards) == [issue_id]
    placeholders = cards[issue_id].translation_placeholders
    assert placeholders and {key: value for key, value in placeholders.items() if "port" not in key} == {
        "device": "Example 1",
        "other_device": "Example 2",
        "signal": "12",
        "better": "60",
    }

    async def assert_private() -> None:
        texts = [str(lab.cards()), json.dumps(lab.monitor._data_to_save()), caplog.text, repr(lab.monitor._devices)]
        for known in (entry, other):
            diagnostics = await async_get_config_entry_diagnostics(lab.hass, known)
            texts.append(json.dumps(diagnostics, default=str))
        for text in texts:
            assert CLIENTS not in text.lower()

    assert len(lab.monitor._signals) == 2
    await assert_private()
    await lab.restart()
    assert list(lab.cards()) == [issue_id]
    await assert_private()
    await lab.step(5)
    assert list(lab.cards()) == [issue_id]
    await lab.step()  # nobody remembers that the client was heard better
    assert lab.cards() == {}


async def test_client_moves(lab: Lab) -> None:
    """The repair closes itself half an hour after the client went to the better access point."""
    await _two_access_points(lab, [12], [0])
    _hear(lab.router)
    _hear(lab.switch, 60)
    await lab.step()
    _hear(lab.router, 12)
    _hear(lab.switch)
    await lab.step(7)
    assert len(lab.cards()) == 1
    _hear(lab.router)
    _hear(lab.switch, 60)
    await lab.step(5)
    assert len(lab.cards()) == 1
    await lab.step()
    assert lab.cards() == {}


async def test_weak_client_without_better_place(lab: Lab) -> None:
    """A client that no access point hears well isn't stuck, nor is one that another one hears better right now."""
    await _two_access_points(lab, [12, 12], [20, 40])
    await lab.step(12)
    assert lab.cards() == {}


async def test_better_access_point_is_off(lab: Lab) -> None:
    """Nobody is told to use an access point that doesn't answer."""
    await _two_access_points(lab, [0], [60])
    await lab.step()
    _hear(lab.router, 12)
    _hear(lab.switch)
    lab.switch.error = GwnConnectionError("no answer")
    await lab.step(12)
    assert lab.cards() == {}
    lab.switch.error = None
    await lab.step(7)
    assert len(lab.cards()) == 1


async def test_clients_are_unknown(lab: Lab) -> None:
    """While the clients can't be read, the repair neither closes nor gets worse."""
    entry, _ = await _two_access_points(lab, [0], [60])
    await lab.step()
    _hear(lab.router, 12)
    _hear(lab.switch)
    await lab.step(7)
    before = [finding.to_dict() for _, _, finding in lab.monitor.findings(MAC)]
    with patch.object(entry.runtime_data._backend, "async_get_client_signals", side_effect=GwnConnectionError("no")):
        await lab.step(12)
        assert entry.runtime_data.health.last_update_success
    assert [finding.to_dict() for _, _, finding in lab.monitor.findings(MAC)] == before
    assert len(lab.cards()) == 1


@pytest.mark.parametrize("removed", [0, 1])
async def test_access_point_is_removed(lab: Lab, removed: int) -> None:
    """Removing either access point closes the repair and forgets what it heard."""
    entries = await _two_access_points(lab, [0], [60])
    await lab.step()
    _hear(lab.router, 12)
    _hear(lab.switch)
    await lab.step(7)
    assert len(lab.cards()) == 1
    for index in (removed, 1 - removed):
        lab.entries.remove(entries[index])
        await lab.hass.config_entries.async_remove(entries[index].entry_id)
        await lab.hass.async_block_till_done()
        assert lab.cards() == {}
        assert all((MAC, OTHER_MAC)[index] not in heard for heard in lab.monitor._signals.values())
    assert lab.monitor._signals == {}


async def test_clients_are_forgotten(lab: Lab) -> None:
    """A client that was not heard for a week is forgotten."""
    _hear(lab.router, 50)
    await lab.add()
    _hear(lab.router)
    await lab.step(7 * 24, minutes=60)
    assert len(lab.monitor._signals) == 1
    await lab.step(minutes=60)
    assert lab.monitor._signals == {}


async def test_channel_changes(lab: Lab) -> None:
    """Each new channel counts for a day. A radio that is turned off and on again has not changed."""
    _hear(lab.router)
    await lab.add()
    channel = f"{oids.GS_AP_RADIO_CHANNEL}.1"
    for value in (0, 11, 1, 6, 11, 1, 6, 11, 1, 6, 11):
        lab.router.values[channel] = value
        await lab.step()
    assert lab.monitor.summary(MAC)["radio:1|channel_changes"] == {"day": 9}
    assert "radio:2|channel_changes" not in lab.monitor.summary(MAC)
    assert lab.monitor.scores(MAC).checks["channel_changes"] == pytest.approx(100 * 15 / 18)
    await lab.restart()
    assert lab.monitor.scores(MAC).checks["channel_changes"] == pytest.approx(100 * 15 / 18)
    await lab.step(25, minutes=60)
    assert lab.monitor.scores(MAC).checks["channel_changes"] == 100


async def test_wifi_score(lab: Lab) -> None:
    """An access point also gets a Wi-Fi score, which is there right after a restart."""
    _hear(lab.router, 50, 50, 50, 12)
    await lab.add()
    await lab.add(OTHER_MAC)
    await lab.step(LEARNED, minutes=60)
    assert lab.monitor.scores(OTHER_MAC).wifi is None

    def wifi() -> int:
        entity_id = er.async_get(lab.hass).async_get_entity_id("sensor", DOMAIN, f"{MAC}_health_score")
        state = lab.hass.states.get(entity_id or "")
        assert state
        return state.attributes["wifi"]

    # 25% of the clients are weak: 62.5 points of 100, which count four times as much as the channels.
    assert lab.monitor.scores(MAC).checks["client_signal"] == pytest.approx(62.5)
    assert wifi() == 70
    assert int(lab.score()[0]) == round((100 * 40 + 70 * 30) / 70)
    await lab.restart()
    assert wifi() == 70


async def _latest(client: MockHAClientWebSocket) -> dict[str, Any] | None:
    """Return the last state that was sent, None if there was nothing new."""
    await client.send_json_auto_id({"type": "ping"})
    latest = None
    while (message := await client.receive_json())["type"] != "pong":
        latest = message["event"]
    return latest


async def _watch(client: MockHAClientWebSocket) -> dict[str, Any]:
    """Open a health card and return what it shows first."""
    await client.send_json_auto_id({"type": "grandstream/subscribe_health"})
    assert (await client.receive_json())["success"]
    state = await _latest(client)
    assert state
    return state


class Card:
    """A health card without a real connection, which would expire when a test lets hours pass."""

    def __init__(self, lab: Lab, user: MockUser) -> None:
        """Open the card."""
        self._sent: list[dict[str, Any]] = []
        connection = MagicMock(user=user, subscriptions={})
        connection.send_event.side_effect = lambda _, state: self._sent.append(state)
        async_subscribe_health(lab.hass, connection, {"id": 1, "type": "grandstream/subscribe_health"})

    def latest(self) -> dict[str, Any] | None:
        """Return the last state that was sent, None if there was nothing new."""
        latest = self._sent[-1] if self._sent else None
        self._sent.clear()
        return latest


def _device_id(lab: Lab, entry: MockConfigEntry) -> str:
    device = dr.async_get(lab.hass).async_get_device_by_identifier((DOMAIN, entry.unique_id or ""), entry.entry_id)
    assert device
    return device.id


async def test_card(lab: Lab, hass_admin_user: MockUser) -> None:
    """The health card gets the days of learning, then scores with their reasons, and is told only what is new."""
    lab.router.values[DEFAULT_ROUTE] = 2
    entry, other = await _connect(lab)
    ids = _device_id(lab, entry), _device_id(lab, other)
    card = Card(lab, hass_admin_user)
    assert card.latest() == {
        "devices": [{"device_id": device_id, "online": True, "learning": 1, "channels": []} for device_id in ids],
        "learning_days": 3,
        "score": None,
        "parts": {},
        "latency": False,
        "findings": [],
        "history": [],
    }
    await lab.poll()
    assert card.latest() is None

    await lab.step(3)
    state = card.latest()
    assert state
    finding = {
        "id": f"slow_backbone {ids[0]} eth0",
        "severity": "warning",
        "text": "slow_backbone",
        "evidence": {"speed": 100},
        "device_id": ids[0],
        "port": "ETH 0",
        "other": {"device_id": ids[1], "port": "ETH 0"},
    }
    assert state["findings"] == [finding]
    assert lab.monitor.affected_ports() == {(MAC, "eth0"), (OTHER_MAC, "eth0")}
    for entry in lab.entries:
        ports = _async_describe_ports(lab.hass, entry)
        assert [port["problem"] for port in ports] == [True]

    await lab.step(24, minutes=60)
    assert [lab.monitor.learning_day(mac) for mac in (MAC, OTHER_MAC)] == [2, 2]
    await lab.step(LEARNED - 24, minutes=60)
    state = card.latest()
    assert state
    assert [device["learning"] for device in state["devices"]] == [None, None]
    reliability = state["parts"]["reliability"]
    assert {"check": "device_links", "score": 0, "device_id": ids[0]} in reliability["checks"]
    assert state["parts"]["internet"]["score"] == 100
    assert "wifi" not in state["parts"]
    assert state["score"] == round((reliability["score"] * 40 + 100 * 30) / 70)
    assert state["history"][-1][1] == state["score"]
    history = [(start, round(score, 3)) for start, score in lab.monitor.history()]
    await lab.restart()
    assert lab.monitor.history() == history


async def test_card_offline(lab: Lab, hass_ws_client: WebSocketGenerator) -> None:
    """The card is told at once that a device no longer answers, and forgets a removed one."""
    entry = await lab.add()
    other = await lab.add(OTHER_MAC)
    client = await hass_ws_client(lab.hass)
    await _watch(client)
    lab.router.error = GwnConnectionError("no answer")
    await lab.poll()
    state = await _latest(client)
    assert state and [device["online"] for device in state["devices"]] == [False, True]
    await lab.hass.config_entries.async_remove(entry.entry_id)
    await lab.hass.async_block_till_done()
    state = await _latest(client)
    assert state and [device["device_id"] for device in state["devices"]] == [_device_id(lab, other)]

    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": 1})
    assert (await client.receive_json())["success"]
    await lab.hass.config_entries.async_remove(other.entry_id)
    await lab.hass.async_block_till_done()
    assert await _latest(client) is None
    assert lab.monitor.history() == []


async def test_card_wifi(lab: Lab, hass_admin_user: MockUser) -> None:
    """The card gets the channels and a stuck client, but not its address."""
    entry, other = await _two_access_points(lab, [50], [50, 60])
    await lab.step()
    _hear(lab.router, 50, 12)
    _hear(lab.switch, 50)
    await lab.step(7)
    state = Card(lab, hass_admin_user).latest()
    assert state
    assert state["devices"][0]["channels"] == [{"radio": "1", "channel": 11}, {"radio": "2", "channel": 36}]
    (finding,) = state["findings"]
    assert (finding["text"], finding["device_id"], finding["port"]) == ("sticky_client", _device_id(lab, entry), None)
    assert finding["other"] == {"device_id": _device_id(lab, other), "port": None}
    assert lab.monitor.affected_ports() == set()
    for private in (CLIENTS, MAC, OTHER_MAC):
        assert private not in json.dumps(state).lower()


async def test_card_permission(lab: Lab, hass_ws_client: WebSocketGenerator, hass_admin_user: MockUser) -> None:
    """A user learns nothing about other devices: not their problems, and no history that includes them."""
    entry, other = await _connect(lab)
    await lab.step(3)
    online = er.async_get(lab.hass).async_get_entity_id("binary_sensor", DOMAIN, f"{MAC}_online")
    hass_admin_user.groups = []
    hass_admin_user.mock_policy({"entities": {"entity_ids": {online: {"read": True}}}})
    state = await _watch(await hass_ws_client(lab.hass))
    assert [device["device_id"] for device in state["devices"]] == [_device_id(lab, entry)]
    assert (state["findings"], state["history"]) == ([], None)
    assert _device_id(lab, other) not in str(state)


async def test_diagnostics(lab: Lab) -> None:
    """The diagnostics tell what was found, but not whose network it is."""
    lab.router.values[DEFAULT_ROUTE] = 2
    lab.hass.states.async_set(SENSOR, "20", {"unit_of_measurement": "ms"})
    entry = await lab.add(**{CONF_LATENCY_SENSOR: SENSOR})
    await lab.add(OTHER_MAC)
    lab.hass.data[DATA_TOPOLOGY].async_connect((MAC, "eth0"), (OTHER_MAC, "eth0"))
    lab.router.values[SPEED] = lab.switch.values[SPEED] = 100
    await lab.step(3)
    result = await async_get_config_entry_diagnostics(lab.hass, entry)
    health = result["health_score"]
    assert health["learning"] is True
    assert health["checks"]["device_links"] == 0
    assert health["values"]["latency"]["latest"] == 20
    finding = health["findings"][0]
    assert (finding["rule"], finding["port"], finding["active"]) == ("slow_backbone", "eth0", True)
    assert finding["hit"] == ["warning", "slow_backbone", {"speed": 100}, {"device": 1, "port": "eth0"}]
    text = json.dumps(result, default=str)
    for private in (MAC, OTHER_MAC, SENSOR, "Example 1", "Example 2", "192.0.2."):
        assert private not in text
