# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Diagnostics without private data."""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_AUTH_KEY, CONF_COMMUNITY, CONF_LATENCY_SENSOR, CONF_PRIV_KEY, CONF_WRITE_COMMUNITY
from .coordinator import GrandstreamConfigEntry
from .health import DATA_HEALTH
from .topology import DATA_TOPOLOGY

TO_REDACT = {
    CONF_AUTH_KEY,
    CONF_COMMUNITY,
    CONF_HOST,
    CONF_LATENCY_SENSOR,
    CONF_PRIV_KEY,
    CONF_URL,
    CONF_USERNAME,
    CONF_WRITE_COMMUNITY,
    "mac",
    "name",
    "serial",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: GrandstreamConfigEntry) -> dict[str, Any]:
    """Return what is needed to debug a problem."""
    coordinator = entry.runtime_data
    links = hass.data[DATA_TOPOLOGY].links
    # Numbers instead of addresses. This device is always 0.
    numbers = {coordinator.identity.mac: 0}
    for link in links:
        for mac, _ in link.ends:
            numbers.setdefault(mac, len(numbers))
    monitor = hass.data[DATA_HEALTH]
    health = coordinator.health.data
    findings = []
    for rule, port, finding in monitor.findings(coordinator.identity.mac):
        found = finding.to_dict()
        if finding.hit and finding.hit.other:
            mac, key = finding.hit.other
            found["hit"][-1] = {"device": numbers.setdefault(mac, len(numbers)), "port": key}
        findings.append({"rule": rule, "port": port, **found})
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "identity": async_redact_data(asdict(coordinator.identity), TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "last_error": type(coordinator.last_exception).__name__ if coordinator.last_exception else None,
        # Interface names (eth0, br-lan) are kept: they are needed and not personal.
        "ports": [asdict(port) for port in coordinator.data.ports.values()],
        "wifi_clients": coordinator.data.wifi_clients,
        # Signals only, in an order that says nothing about whose they are.
        "health": asdict(replace(health, clients=None))
        | {"clients": None if health.clients is None else sorted(client.signal for client in health.clients)},
        "health_score": {
            "learning": monitor.is_learning(coordinator.identity.mac),
            "checks": dict(monitor.scores(coordinator.identity.mac).checks),
            "findings": findings,
            "values": monitor.summary(coordinator.identity.mac),
        },
        "links": [
            {
                "ends": [{"device": numbers[mac], "port": key} for mac, key in link.ends],
                "manual": link.manual,
                "difference": link.difference,
            }
            for link in links
        ],
    }
