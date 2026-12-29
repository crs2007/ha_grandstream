# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Tells whether there is newer firmware, if the user wants to know. It never installs it."""

from __future__ import annotations

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_CHECK_FIRMWARE, FIRMWARE_URL
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator
from .entity import GrandstreamEntity
from .firmware import FirmwareCoordinator, async_get_firmware_coordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: GrandstreamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the firmware of a device. Without the option, the firmware page is never loaded."""
    if entry.options.get(CONF_CHECK_FIRMWARE, False):
        async_add_entities([FirmwareUpdate(entry.runtime_data, async_get_firmware_coordinator(hass))])


class FirmwareUpdate(GrandstreamEntity, UpdateEntity):
    """The installed and the newest firmware. Unknown if the page does not list the model."""

    _attr_device_class = UpdateDeviceClass.FIRMWARE

    def __init__(self, coordinator: GrandstreamCoordinator, firmware: FirmwareCoordinator) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, "firmware")
        self._firmware = firmware

    async def async_added_to_hass(self) -> None:
        """Follow the firmware page as well as the device."""
        await super().async_added_to_hass()
        self.async_on_remove(self._firmware.async_add_listener(self.async_write_ha_state))

    async def async_update(self) -> None:
        """Load the page now: "Check for updates" of Home Assistant asks for this."""
        await super().async_update()
        await self._firmware.async_request_refresh()

    @property
    def installed_version(self) -> str | None:
        """Return the firmware of the device."""
        return self.coordinator.identity.firmware

    @property
    def latest_version(self) -> str | None:
        """Return the newest released firmware for the model."""
        latest = self._firmware.latest(self.coordinator.identity.model)
        return latest.version if latest else None

    @property
    def release_url(self) -> str:
        """Return the release notes, or the page itself."""
        latest = self._firmware.latest(self.coordinator.identity.model)
        return (latest and latest.notes_url) or FIRMWARE_URL
