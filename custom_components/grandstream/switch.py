# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Turns ports on and off, but only those chosen in the options."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .backends.base import PortStatus
from .const import CONF_CONTROLLED_PORTS
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator
from .entity import (
    RJ45_ICON,
    RJ45_OFF_ICON,
    SFP_ICON,
    GrandstreamPortEntity,
    async_add_port_entities,
    is_sfp,
)

PARALLEL_UPDATES = 0  # the coordinator must see all requests of one command, and changes one port at a time


async def async_setup_entry(
    hass: HomeAssistant, entry: GrandstreamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add a switch for each chosen port."""
    coordinator = entry.runtime_data
    chosen = entry.options.get(CONF_CONTROLLED_PORTS, [])
    async_add_port_entities(
        entry, async_add_entities, lambda port: [PortSwitch(coordinator, port)] if port.key in chosen else []
    )


class PortSwitch(GrandstreamPortEntity, SwitchEntity):
    """Whether a port is enabled; its link is a separate entity."""

    # A setting, so that "turn off everything in this area" does not reach it.
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "port_enabled"

    def __init__(self, coordinator: GrandstreamCoordinator, port: PortStatus) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, port, "enabled")
        self._sfp = is_sfp(coordinator.identity.model, port)

    @property
    def icon(self) -> str:
        """Return the socket, crossed out while an RJ45 port is off."""
        if self._sfp:
            return SFP_ICON
        return RJ45_OFF_ICON if self.available and self.is_on is False else RJ45_ICON

    @property
    def is_on(self) -> bool | None:
        """Return the setting of the port."""
        return self.coordinator.data.ports[self._port_key].enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the port."""
        await self.coordinator.async_turn_port_on(self._port_key)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the port."""
        await self.coordinator.async_turn_port_off(self._port_key)
