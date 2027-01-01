# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Health score, uptime, load, link speed, throughput and errors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfDataRate, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .backends.base import PortStatus
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, HealthData, PortRates
from .entity import GrandstreamEntity, GrandstreamPortEntity, async_add_port_entities, is_poe
from .health import DATA_HEALTH

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PortSensorDescription(SensorEntityDescription):
    """How to read a value of a port."""

    value_fn: Callable[[PortStatus, PortRates], float | None]


PORT_SENSORS = (
    PortSensorDescription(
        key="speed",
        translation_key="port_speed",
        device_class=SensorDeviceClass.DATA_RATE,
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        value_fn=lambda port, rates: port.speed_mbps,
    ),
    PortSensorDescription(
        key="rx",
        translation_key="port_rx",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.BITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        suggested_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        value_fn=lambda port, rates: rates.rx,
    ),
    PortSensorDescription(
        key="tx",
        translation_key="port_tx",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.BITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        suggested_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        value_fn=lambda port, rates: rates.tx,
    ),
)

POE_SENSOR = PortSensorDescription(
    key="poe_power",
    translation_key="port_poe_power",
    device_class=SensorDeviceClass.POWER,
    native_unit_of_measurement=UnitOfPower.WATT,
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=1,
    value_fn=lambda port, rates: port.power_watts,
)


@dataclass(frozen=True, kw_only=True)
class SystemSensorDescription(SensorEntityDescription):
    """How to read a value of the device itself."""

    reported_fn: Callable[[HealthData], bool]  # not every device tells it
    value_fn: Callable[[HealthData], float | None]


SYSTEM_SENSORS = (
    SystemSensorDescription(
        key="cpu",
        translation_key="cpu",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        reported_fn=lambda health: health.system.cpu_ticks is not None,
        value_fn=lambda health: health.cpu_percent,
    ),
    SystemSensorDescription(
        key="memory",
        translation_key="memory",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        reported_fn=lambda health: health.memory_percent is not None,
        value_fn=lambda health: health.memory_percent,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GrandstreamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors of a device."""
    coordinator = entry.runtime_data
    async_add_entities([UptimeSensor(coordinator), HealthScoreSensor(coordinator)])
    async_add_port_entities(
        entry,
        async_add_entities,
        lambda port: [PortSensor(coordinator, port, description) for description in PORT_SENSORS],
    )
    async_add_port_entities(
        entry,
        async_add_entities,
        lambda port: [PortSensor(coordinator, port, POE_SENSOR)],
        lambda port: port.power_watts is not None and bool(is_poe(coordinator.identity.model, port)),
    )
    async_add_port_entities(
        entry,
        async_add_entities,
        lambda port: [PortErrorsSensor(coordinator, port)],
        lambda port: _counts_errors(coordinator.health.data, port.key),
    )
    known: set[str] = set()

    @callback
    def add_system() -> None:
        health = coordinator.health.data
        new = [item for item in SYSTEM_SENSORS if item.key not in known and item.reported_fn(health)]
        if new:
            known.update(item.key for item in new)
            async_add_entities(SystemSensor(coordinator, item) for item in new)

    # Always listening also keeps the values up to date while all these sensors are disabled.
    entry.async_on_unload(coordinator.health.async_add_listener(add_system))
    add_system()


def _counts_errors(health: HealthData, key: str) -> bool:
    counters = health.counters.get(key)
    return counters is not None and (counters.in_errors is not None or counters.out_errors is not None)


class UptimeSensor(GrandstreamEntity, SensorEntity):
    """When the device started."""

    _attr_device_class = SensorDeviceClass.UPTIME
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: GrandstreamCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "uptime")

    @property
    def native_value(self) -> datetime | None:
        """Return the start time."""
        return self.coordinator.data.started


class PortSensor(GrandstreamPortEntity, SensorEntity):
    """A value of one port; created disabled because a switch has dozens."""

    _attr_entity_registry_enabled_default = False
    entity_description: PortSensorDescription

    def __init__(
        self, coordinator: GrandstreamCoordinator, port: PortStatus, description: PortSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, port, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        """Return the value."""
        data = self.coordinator.data
        return self.entity_description.value_fn(data.ports[self._port_key], data.rates.get(self._port_key, PortRates()))


class HealthScoreSensor(GrandstreamEntity, SensorEntity):
    """How well the device, its cables, the internet connection and the Wi-Fi work, from 0 to 100."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "health_score"

    def __init__(self, coordinator: GrandstreamCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "health_score")

    async def async_added_to_hass(self) -> None:
        """Also show a new score when it comes between two polls."""
        await super().async_added_to_hass()
        monitor = self.hass.data[DATA_HEALTH]
        self.async_on_remove(monitor.async_add_listener(self._handle_coordinator_update))

    @property
    def native_value(self) -> int | None:
        """Return the score, nothing while the integration still learns what is normal."""
        monitor = self.hass.data[DATA_HEALTH]
        mac = self.coordinator.identity.mac
        return None if monitor.is_learning(mac) else _rounded(monitor.scores(mac).overall)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what the score consists of. Only a router has an internet score, only an access point a Wi-Fi one."""
        monitor = self.hass.data[DATA_HEALTH]
        mac = self.coordinator.identity.mac
        if monitor.is_learning(mac):
            return {"learning": True}
        scores = monitor.scores(mac)
        attributes: dict[str, Any] = {"learning": False, "reliability": _rounded(scores.reliability)}
        if scores.internet is not None:
            attributes["internet"] = _rounded(scores.internet)
        if scores.wifi is not None:
            attributes["wifi"] = _rounded(scores.wifi)
        return attributes


def _rounded(score: float | None) -> int | None:
    return None if score is None else round(score)


class HealthSensor(GrandstreamEntity, SensorEntity):
    """A value that is read less often; created disabled because few people need it."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    async def async_added_to_hass(self) -> None:
        """Also show new values when they come between two polls."""
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.health.async_add_listener(self._handle_coordinator_update))


class SystemSensor(HealthSensor):
    """A value of the device itself."""

    entity_description: SystemSensorDescription

    def __init__(self, coordinator: GrandstreamCoordinator, description: SystemSensorDescription) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.health.data)


class PortErrorsSensor(GrandstreamPortEntity, HealthSensor):
    """Broken packets on one port, received and sent."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    _attr_translation_key = "port_errors"

    def __init__(self, coordinator: GrandstreamCoordinator, port: PortStatus) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, port, "errors")

    @property
    def native_value(self) -> float | None:
        """Return the errors per hour."""
        return self.coordinator.health.data.errors_per_hour.get(self._port_key)
