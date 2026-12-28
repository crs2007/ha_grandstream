# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Reachability and link state."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .backends.base import PortStatus
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator
from .entity import (
    RJ45_ICON,
    SFP_ICON,
    GrandstreamEntity,
    GrandstreamPortEntity,
    async_add_port_entities,
    is_sfp,
)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: GrandstreamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the binary sensors of a device."""
    coordinator = entry.runtime_data
    async_add_entities([OnlineSensor(coordinator)])
    async_add_port_entities(entry, async_add_entities, lambda port: [LinkSensor(coordinator, port)])


class OnlineSensor(GrandstreamEntity, BinarySensorEntity):
    """Whether the device answers."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "online"

    def __init__(self, coordinator: GrandstreamCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "online")

    @property
    def available(self) -> bool:
        """Always available: being unreachable is the information."""
        return True

    @property
    def is_on(self) -> bool:
        """Return True if the last poll worked."""
        return self.coordinator.last_update_success


class LinkSensor(GrandstreamPortEntity, BinarySensorEntity):
    """Whether a port has a link; the main entity of a port, so it carries only the port's name."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "port_link"

    def __init__(self, coordinator: GrandstreamCoordinator, port: PortStatus) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, port, "link")
        self._attr_icon = SFP_ICON if is_sfp(coordinator.identity.model, port) else RJ45_ICON

    @property
    def is_on(self) -> bool | None:
        """Return the link state."""
        return self.coordinator.data.ports[self._port_key].link

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the speed in Mbit/s; frontend/device-icons.js colors the icon by it."""
        port = self.coordinator.data.ports[self._port_key]
        # Some devices report 0 when they don't know the speed.
        return {"link_speed": (port.speed_mbps or None) if port.link else None}
