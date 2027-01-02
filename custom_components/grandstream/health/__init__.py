# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Judges how well the network works."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from math import isfinite
from typing import Any

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfTime
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.unit_conversion import DurationConverter

from ..const import CONF_LATENCY_SENSOR, DOMAIN, MANUFACTURER
from ..coordinator import GrandstreamCoordinator
from ..entity import async_port_name
from ..topology import DATA_TOPOLOGY, PortId
from .rules import GIGABIT, RULES, WEAK_SIGNAL, WIFI, Client, Finding, Network, Port
from .score import Scores, combine, linear, unusual, worst
from .stats import KEEP, LEARNING, Baseline, Series

MAX_CARDS = 3  # new ones per day

# Limits of the scores, as (good, bad). Starting values, to be tuned on real devices.
_ERRORS = (5, 120)  # received per hour
_LOST_LINKS = (5, 30)  # of one port per day: a computer also loses its link when it goes to sleep
_RESTARTS = (2, 6)  # per day. An update can count twice: the device is silent, then it has restarted.
_CPU = (70, 100)  # percent
_MEMORY = (85, 100)  # percent
_LINK_SPEED = (GIGABIT, 100)  # Mbit/s between two devices
_WEAK_CLIENTS = (10, 50)  # percent of the Wi-Fi clients
_CHANNEL_CHANGES = (6, 24)  # of one radio per day

# What may always be added to the usual value.
_MORE_DISCARDS = 100  # per hour
_MORE_LATENCY = 20  # ms

_DAY = 24 * 3600
_SAVE_DELAY = 3600  # seconds: nothing here is worth more writes
_MAX_EVENTS = 100  # per day, far beyond the bad limits
_RECENT = 15 * 60  # seconds: another access point that was silent for longer may be off
_SAME_START = 60  # seconds: the start time moves a little with every poll


@dataclass(slots=True)
class _Device:
    """A device that is loaded."""

    coordinator: GrandstreamCoordinator
    links: dict[str, bool | None] = field(default_factory=dict)  # by port, at the last poll
    silent: bool = False
    channels: dict[str, int] = field(default_factory=dict)  # by radio, the last ones known
    # By address, which must never be stored, logged or shown.
    clients: dict[str, Client] = field(default_factory=dict, repr=False)
    clients_read: float = 0
    weak_clients: Series = field(default_factory=Series)  # percent
    scores: Scores = field(default_factory=lambda: Scores({}))


class HealthMonitor:
    """Remembers what is normal for all devices, finds what is wrong, and tells the user with repairs."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start without any knowledge."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.health")
        # All keys start with the MAC address of the device, those of findings with the rule and then the address.
        self._series: dict[str, Series] = {}
        self._events: dict[str, list[float]] = {}  # times within the last day
        self._findings: dict[str, Finding] = {}
        self._since: dict[str, float] = {}  # when a device was first seen
        self._uplinks: dict[str, list[str]] = {}  # the last ports with the internet connection
        self._cards: list[float] = []  # when the last repairs were created
        self._history = Series()  # the score of all devices together
        self._devices: dict[str, _Device] = {}
        # Signals by Wi-Fi client and access point. In memory only: the addresses of clients are never stored.
        self._signals: dict[str, dict[str, Series]] = {}
        self._listeners: list[CALLBACK_TYPE] = []
        self._save_waits = False

    async def async_load(self) -> None:
        """Read what was known before the restart."""
        data = await self._store.async_load() or {}
        self._series = {key: Series(rows) for key, rows in data.get("series", {}).items()}
        self._events = data.get("events", {})
        self._findings = {key: Finding.from_dict(finding) for key, finding in data.get("findings", {}).items()}
        self._since = data.get("since", {})
        self._uplinks = data.get("uplinks", {})
        self._cards = data.get("cards", [])
        self._history = Series(data.get("history"))

    @callback
    def _async_save(self, delay: float = _SAVE_DELAY) -> None:
        # Asking again would move a save that waits, and it would never happen.
        if self._save_waits and delay == _SAVE_DELAY:
            return
        self._save_waits = True
        self._store.async_delay_save(self._data_to_save, delay)

    def _data_to_save(self) -> dict[str, Any]:
        self._save_waits = False
        return {
            "series": {key: series.rows() for key, series in self._series.items()},
            "events": self._events,
            "findings": {key: finding.to_dict() for key, finding in self._findings.items()},
            "since": self._since,
            "uplinks": self._uplinks,
            "cards": self._cards,
            "history": self._history.rows(),
        }

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call a function whenever a device was judged. Returns a function that stops it."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def learning_day(self, mac: str) -> int | None:
        """Return which day of learning it is, from 1. None once enough is known to tell what is normal."""
        now = _now()
        hours = (now - self._since.get(mac, now)) / 3600
        return int(hours // 24) + 1 if hours < LEARNING else None

    def is_learning(self, mac: str) -> bool:
        """Return True until enough is known to tell what is normal."""
        return self.learning_day(mac) is not None

    def scores(self, mac: str) -> Scores:
        """Return the scores of a loaded device."""
        device = self._devices.get(mac)
        return device.scores if device else Scores({})

    def findings(self, mac: str) -> Iterator[tuple[str, str, Finding]]:
        """Return what is or may be wrong with a device: rule, port and finding."""
        for key, finding in list(self._findings.items()):
            rule, device, port = key.split("|", 2)
            if device == mac:
                yield rule, port, finding

    def affected_ports(self) -> set[PortId]:
        """Return the ports with a problem. A bad connection affects both of its ends."""
        ports: set[PortId] = set()
        for key, finding in self._findings.items():
            if finding.active and finding.hit:
                _, mac, port = key.split("|", 2)
                ports.add((mac, port))
                if finding.hit.other:
                    ports.add(finding.hit.other)
        return {port for port in ports if port[1] != WIFI}

    def history(self) -> list[tuple[int, float]]:
        """Return the score of all devices together in the last week: start of the hour, average."""
        return self._history.means(_now())

    def summary(self, mac: str) -> dict[str, dict[str, float | None]]:
        """Return the values of a device for the diagnostics, without the name of the latency sensor."""
        now = _now()
        values: dict[str, dict[str, float | None]] = {}
        for key, series in self._series.items():
            device, _, name = key.partition("|")
            if device == mac:
                baseline = series.baseline(now)
                usual, spread = (baseline.usual, baseline.spread) if baseline else (None, None)
                name = "latency" if name.startswith("latency|") else name
                values[name] = {"latest": series.latest(now), "usual": usual, "spread": spread}
        for key in self._events:
            device, _, name = key.partition("|")
            if device == mac:
                values[name] = {"day": self._count(key, now)}
        return values

    @callback
    def async_start(self, coordinator: GrandstreamCoordinator) -> None:
        """Watch a device. Repairs from before a restart of Home Assistant are shown again."""
        mac = coordinator.identity.mac
        now = _now()
        self._devices[mac] = _Device(coordinator)
        self._since[mac] = min(now, self._since.get(mac, now))
        self.async_add_poll(mac)
        self._add_wifi(mac, now)
        self._show_cards(mac, now)
        self._rate(mac, self._network(now), now)
        self._async_save()

    @callback
    def async_stop(self, mac: str) -> None:
        """Go on without a device that is no longer loaded. What is known about it stays."""
        self._devices.pop(mac, None)

    @callback
    def async_forget(self, mac: str, entry_id: str) -> None:
        """Forget a device that was removed, and close its repairs."""
        self._devices.pop(mac, None)
        for rule, port, _ in self.findings(mac):
            self._drop(rule, mac, port, entry_id)
        # A connection is listed at one end only, and that can be the other device.
        for key, finding in list(self._findings.items()):
            if finding.hit and finding.hit.other and finding.hit.other[0] == mac:
                rule, device, port = key.split("|", 2)
                entry = self._hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, device)
                self._drop(rule, device, port, entry.entry_id if entry else "")
        for values in (self._series, self._events):
            for key in [key for key in values if key.startswith(f"{mac}|")]:
                del values[key]
        self._keep_signals(lambda other, _: other != mac)
        self._since.pop(mac, None)
        self._uplinks.pop(mac, None)
        if not self._since:
            self._history = Series()
        self._async_save(1)

    @callback
    def async_add_poll(self, mac: str) -> None:
        """Count lost links and restarts, which are over too soon to be seen every five minutes."""
        device = self._devices[mac]
        if not device.coordinator.last_update_success:
            return
        now = _now()
        data = device.coordinator.data
        for key, port in data.ports.items():
            if not port.physical:
                continue
            if device.links.get(key) and port.link is False and port.enabled is not False:
                self._add_event(f"{mac}|port:{key}|lost_links", now, now)
            device.links[key] = port.link
        if data.started:
            started = data.started.timestamp()
            known = self._events.get(f"{mac}|restarts", [])
            if now - started < _DAY and all(abs(started - time) > _SAME_START for time in known):
                self._add_event(f"{mac}|restarts", started, now)
        if data.uplinks:
            self._uplinks[mac] = sorted(data.uplinks)

    @callback
    def async_judge(self, mac: str) -> None:
        """Add the values that were just read, and look for problems."""
        device = self._devices[mac]
        now = _now()
        if not device.coordinator.last_update_success:  # nothing is known: findings neither get better nor worse
            if not device.silent:
                device.silent = True
                self._add_event(f"{mac}|restarts", now, now)
            return
        device.silent = False
        self._add_values(mac, now)
        self._add_wifi(mac, now)
        network = self._network(now)
        self._apply_rules(mac, network, now)
        self._show_cards(mac, now)
        self._rate(mac, network, now)
        overall = combine(self.scores(known) for known in self._devices if not self.is_learning(known)).overall
        if overall is not None:
            self._history.add(now, overall)
        self._async_save()
        for listener in list(self._listeners):
            listener()

    def _add_event(self, key: str, time: float, now: float) -> None:
        recent = [other for other in self._events.get(key, []) if now - other < _DAY]
        self._events[key] = [*recent, time][-_MAX_EVENTS:]
        self._async_save()

    def _count(self, key: str, now: float) -> int:
        return sum(now - time < _DAY for time in self._events.get(key, []))

    def _add_values(self, mac: str, now: float) -> None:
        """Add the values of a device to its hours, and forget what is no longer reported."""
        coordinator = self._devices[mac].coordinator
        health = coordinator.health.data
        values: dict[str, float | None] = {"cpu": health.cpu_percent, "memory": health.memory_percent}
        for key, port in coordinator.data.ports.items():
            if port.physical and port.link:  # an unused port has no errors, which says nothing
                values[f"port:{key}|errors"] = health.received_errors_per_hour.get(key)
                values[f"port:{key}|discards"] = health.discards_per_hour.get(key)
                values[f"port:{key}|speed"] = port.speed_mbps or None
        if sensor := coordinator.config_entry.options.get(CONF_LATENCY_SENSOR):
            values[f"latency|{sensor}"] = self._latency(sensor)  # another sensor has another normal value
        for name, value in values.items():
            if value is not None:
                self._series.setdefault(f"{mac}|{name}", Series()).add(now, value)
        for key in [key for key, series in self._series.items() if series.is_outdated(now)]:
            del self._series[key]
        for key in [key for key in self._events if not self._count(key, now)]:
            del self._events[key]

    def _add_wifi(self, mac: str, now: float) -> None:
        """Count the channel changes of an access point, and compare its clients with what others heard."""
        device = self._devices[mac]
        health = device.coordinator.health.data
        for radio in health.radios:
            if radio.channel is None:  # turned off
                continue
            if device.channels.get(radio.key, radio.channel) != radio.channel:
                self._add_event(f"{mac}|radio:{radio.key}|channel_changes", now, now)
            device.channels[radio.key] = radio.channel
        if health.clients is None:
            return
        signals: dict[str, int] = {}
        for listed in health.clients:  # twice, if it moved from one radio to the other
            signals[listed.mac] = max(listed.signal, signals.get(listed.mac, 0))
        before = device.clients
        device.clients = {}
        device.clients_read = now
        for address, signal in signals.items():
            self._signals.setdefault(address, {}).setdefault(mac, Series()).add(now, signal)
            client = self._compare(address, mac, signal, now)
            if client.should_move:
                last = before.get(address)
                client = replace(client, stuck=last.stuck + 1 if last else 1)
            device.clients[address] = client
        if signals:
            weak = sum(signal < WEAK_SIGNAL for signal in signals.values())
            device.weak_clients.add(now, 100 * weak / len(signals))
        self._keep_signals(lambda _, series: not series.is_outdated(now))

    def _keep_signals(self, wanted: Callable[[str, Series], bool]) -> None:
        """Forget the signals at some access points, and clients without any."""
        self._signals = {
            address: kept
            for address, heard in self._signals.items()
            if (kept := {mac: series for mac, series in heard.items() if wanted(mac, series)})
        }

    def _compare(self, address: str, mac: str, signal: int, now: float) -> Client:
        """Return a client of an access point, with the best signal it had at another one that works now."""
        found = Client(signal)
        for other, series in self._signals[address].items():
            device = self._devices.get(other)
            if other == mac or device is None or now - device.clients_read > _RECENT:
                continue
            if (listed := device.clients.get(address)) and listed.signal > signal:
                return Client(signal)  # it is just moving
            highest = series.highest(now)
            if highest is not None and (found.better is None or highest > found.better):
                found = Client(signal, round(highest), other)
        return found

    def _latency(self, sensor: str) -> float | None:
        """Return the milliseconds that a sensor of the user shows."""
        state = self._hass.states.get(sensor)
        unit = state and state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if not state or unit not in DurationConverter.VALID_UNITS:
            return None
        try:
            value = DurationConverter.convert(float(state.state), unit, UnitOfTime.MILLISECONDS)
        except ValueError:  # unknown or unavailable
            return None
        return value if isfinite(value) and value >= 0 else None

    def _latest(self, key: str, now: float) -> float | None:
        series = self._series.get(key)
        return series.latest(now) if series else None

    def _baseline(self, key: str, now: float) -> Baseline | None:
        series = self._series.get(key)
        return series.baseline(now) if series else None

    def _network(self, now: float) -> Network:
        """Return what the rules look at: all devices that answer, and the connections that are certain."""
        ports = {}
        clients = {}
        for mac, device in self._devices.items():
            coordinator = device.coordinator
            if not coordinator.last_update_success:
                continue
            health = coordinator.health.data
            if health.clients is not None:
                clients[mac] = list(device.clients.values())
            for key, port in coordinator.data.ports.items():
                if not port.physical:
                    continue
                speeds = self._series.get(f"{mac}|port:{key}|speed")
                best = speeds.highest(now) if speeds else None
                discards = health.discards_per_hour.get(key)
                usual = self._baseline(f"{mac}|port:{key}|discards", now)
                ports[mac, key] = Port(
                    link=port.link,
                    speed=(port.speed_mbps or None) if port.link else None,
                    best_speed=int(best) if best else None,
                    errors=health.received_errors_per_hour.get(key),
                    load=health.loads.get(key),
                    discards=discards,
                    many_discards=discards > usual.limit(_MORE_DISCARDS) if usual and discards is not None else None,
                )
        cables: dict[PortId, PortId] = {}
        for link in self._hass.data[DATA_TOPOLOGY].links:
            if not link.likely:
                one, other = link.ends
                cables |= {one: other, other: one}
        return Network(ports, cables, clients)

    def _apply_rules(self, mac: str, network: Network, now: float) -> None:
        for rule, (find, policy) in RULES.items():
            for port, hit in find(network, mac):
                key = f"{rule}|{mac}|{port}"
                if (finding := self._findings.get(key)) is None:
                    if hit is None:
                        continue
                    finding = self._findings[key] = Finding()
                finding.update(now, hit, policy)
        for rule, port, finding in self.findings(mac):
            over = not finding.active and not finding.bad
            if over or now - finding.judged > KEEP * 3600:  # or the port is gone
                self._drop(rule, mac, port, self._devices[mac].coordinator.config_entry.entry_id)

    def _drop(self, rule: str, mac: str, port: str, entry_id: str) -> None:
        self._findings.pop(f"{rule}|{mac}|{port}", None)
        ir.async_delete_issue(self._hass, DOMAIN, _issue_id(rule, entry_id, port))

    def _show_cards(self, mac: str, now: float) -> None:
        """Create the repairs of a device, or update the names in them. Serious ones come first."""
        active = [
            (finding.hit.severity != "critical", rule, port, finding, finding.hit)
            for rule, port, finding in self.findings(mac)
            if finding.active and finding.hit
        ]
        for _, rule, port, finding, hit in sorted(active, key=lambda found: found[0]):
            if not finding.card:
                self._cards = [time for time in self._cards if now - time < _DAY]
                if len(self._cards) >= MAX_CARDS:  # tried again with the next values
                    continue
                self._cards.append(now)
                finding.card = True
            device_name, port_name = self._names((mac, port))
            placeholders = {"device": device_name, "port": port_name}
            if hit.other:
                placeholders["other_device"], placeholders["other_port"] = self._names(hit.other)
            placeholders |= {name: str(value) for name, value in hit.evidence.items()}
            ir.async_create_issue(
                self._hass,
                DOMAIN,
                _issue_id(rule, self._devices[mac].coordinator.config_entry.entry_id, port),
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR if hit.severity == "critical" else ir.IssueSeverity.WARNING,
                translation_key=hit.text,
                translation_placeholders=placeholders,
            )

    def _names(self, port: PortId) -> tuple[str, str]:
        """Return the names of a device and its port, as the user knows them."""
        mac, key = port
        name = None
        if entry := self._hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, mac):
            device = dr.async_get(self._hass).async_get_device_by_identifier((DOMAIN, mac), entry.entry_id)
            name = (device and (device.name_by_user or device.name)) or entry.title
        return name or MANUFACTURER, async_port_name(self._hass, mac, key)

    def _rate(self, mac: str, network: Network, now: float) -> None:
        """Calculate the scores of a device."""
        device = self._devices[mac]
        data = device.coordinator.data
        ports = [key for key, port in data.ports.items() if port.physical]
        known = [key for key in ports if data.ports[key].link is not None]
        speeds = []
        for one, other in network.cables.items():
            ends = network.ports.get(one), network.ports.get(other)
            if one[0] == mac and ends[0] and ends[1] and ends[0].speed and ends[1].speed:
                speeds.append(min(ends[0].speed, ends[1].speed))
        checks = {
            "port_errors": worst(linear(self._latest(f"{mac}|port:{key}|errors", now), *_ERRORS) for key in ports),
            "link_changes": worst(
                linear(self._count(f"{mac}|port:{key}|lost_links", now), *_LOST_LINKS) for key in known
            ),
            "restarts": linear(self._count(f"{mac}|restarts", now), *_RESTARTS) if data.started else None,
            "device_links": worst(linear(speed, *_LINK_SPEED) for speed in speeds),
            "load": worst(
                (
                    linear(self._latest(f"{mac}|cpu", now), *_CPU),
                    linear(self._latest(f"{mac}|memory", now), *_MEMORY),
                )
            ),
            "client_signal": linear(device.weak_clients.latest(now), *_WEAK_CLIENTS),
            "channel_changes": worst(
                linear(self._count(f"{mac}|radio:{key}|channel_changes", now), *_CHANNEL_CHANGES)
                for key in device.channels
            ),
        }
        if uplinks := self._uplinks.get(mac):
            # Without a default route there is no internet connection, even if the port has a link.
            up = any(port.link for key in data.uplinks if (port := data.ports.get(key)))
            checks["internet_link"] = 100.0 if up else 0.0
            checks["internet_port"] = worst(
                score
                for key in uplinks
                for score in (
                    linear(self._latest(f"{mac}|port:{key}|errors", now), *_ERRORS),
                    self._unusual(f"{mac}|port:{key}|discards", _MORE_DISCARDS, now),
                )
            )
            if sensor := device.coordinator.config_entry.options.get(CONF_LATENCY_SENSOR):
                checks["latency"] = self._unusual(f"{mac}|latency|{sensor}", _MORE_LATENCY, now)
        critical = any(
            finding.active and finding.hit and finding.hit.severity == "critical"
            for _, _, finding in self.findings(mac)
        )
        device.scores = Scores(checks, critical)

    def _unusual(self, key: str, floor: float, now: float) -> float | None:
        return unusual(self._latest(key, now), self._baseline(key, now), floor)


def _now() -> float:
    return dt_util.utcnow().timestamp()


def _issue_id(rule: str, entry_id: str, port: str) -> str:
    """Return the ID of a repair. The ID is part of all diagnostics, so it has no MAC address."""
    return f"{rule}_{entry_id}_{port}"


DATA_HEALTH: HassKey[HealthMonitor] = HassKey(f"{DOMAIN}_health")
