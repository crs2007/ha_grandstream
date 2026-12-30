# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Uptime, link speed and throughput."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfDataRate, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .backends.base import PortStatus
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator, PortRates
from .entity import GrandstreamEntity, GrandstreamPortEntity, async_add_port_entities, is_poe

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


async def async_setup_entry(
    hass: HomeAssistant, entry: GrandstreamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors of a device."""
    coordinator = entry.runtime_data
    async_add_entities([UptimeSensor(coordinator)])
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
