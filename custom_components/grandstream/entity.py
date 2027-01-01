# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Shared entity code."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import re

from homeassistant.const import CONF_HOST, CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .backends.base import PortStatus
from .const import DOMAIN, MANUFACTURER
from .coordinator import GrandstreamConfigEntry, GrandstreamCoordinator

# Socket numbers, as on the router's own port page.
_SFP_SOCKETS = {"GWN7003": (10, 11)}

# Ports that can supply power over the cable (PoE), by the start of the model. Only from data sheets and manuals.
_POE_PORTS = (
    (re.compile(r"GWN(7711P|7710R)"), range(1, 5)),
    (re.compile(r"GWN78(0[1236]|13)P"), None),  # every RJ45 port
)

# These are part of the state, not in icons.json: the user interface reads that file once per page, so an
# open page would keep the old icons, and it allows only the icons of Home Assistant, which has none for SFP.
RJ45_ICON = "mdi:ethernet"
RJ45_OFF_ICON = "mdi:ethernet-off"
SFP_ICON = "grandstream:sfp"  # drawn in frontend/device-icons.js


def port_label(port: PortStatus) -> str:
    """Return "Port 4" if the socket is known. Else "eth0" becomes "ETH 0", and other names stay."""
    if port.number is not None:
        return f"Port {port.number}"
    return re.sub(r"^([a-z]+)(?=\d)", lambda match: f"{match[1].upper()} ", port.key)


@callback
def async_port_name(hass: HomeAssistant, mac: str, key: str) -> str:
    """Return the name of a port, after the one the user gave to its link sensor. Also works while it is silent."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{mac}_port_{key}_link")
    entity = registry.async_get(entity_id) if entity_id else None
    name = (entity and entity.original_name) or key
    return f"{entity.name} ({name})" if entity and entity.name else name


def is_sfp(model: str | None, port: PortStatus) -> bool:
    """Return True for an SFP socket. No device tells it directly, so a port that is not known to be one is RJ45."""
    return "sfp" in port.name.lower() or port.number in _SFP_SOCKETS.get(model or "", ())


def is_poe(model: str | None, port: PortStatus) -> bool | None:
    """Return whether a port can supply power, None if that is not known for the model."""
    for pattern, numbers in _POE_PORTS:
        if pattern.match(model or ""):
            return port.number in numbers if numbers else not is_sfp(model, port)
    # Not asked first: Grandstream's table can also list ports that can't supply power.
    return True if port.powering is not None else None


def web_page(entry: GrandstreamConfigEntry) -> str:
    """Return the address of the device's web page: the one from the options, else the address of the device."""
    if url := entry.options.get(CONF_URL):
        return str(url)
    host = entry.data[CONF_HOST]
    return f"http://[{host}]/" if ":" in host else f"http://{host}/"


class GrandstreamEntity(CoordinatorEntity[GrandstreamCoordinator]):
    """An entity of a device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GrandstreamCoordinator, key: str) -> None:
        """Attach the entity to its device."""
        super().__init__(coordinator)
        identity = coordinator.identity
        self._attr_unique_id = f"{identity.mac}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, identity.mac)},
            connections={(CONNECTION_NETWORK_MAC, identity.mac)},
            manufacturer=MANUFACTURER,
            model=identity.model,
            name=identity.name or identity.model or MANUFACTURER,
            serial_number=identity.serial,
            sw_version=identity.firmware,
            configuration_url=web_page(coordinator.config_entry),
        )


class GrandstreamPortEntity(GrandstreamEntity):
    """An entity of one network port."""

    def __init__(self, coordinator: GrandstreamCoordinator, port: PortStatus, key: str) -> None:
        """Attach the entity to its port."""
        super().__init__(coordinator, f"port_{port.key}_{key}")
        self._port_key = port.key
        self._attr_translation_placeholders = {"port": port_label(port)}

    @property
    def available(self) -> bool:
        """Return False while the device does not list the port."""
        return super().available and self._port_key in self.coordinator.data.ports


@callback
def async_add_port_entities(
    entry: GrandstreamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[PortStatus], Iterable[Entity]],
    ready: Callable[[PortStatus], bool] = lambda port: True,
) -> None:
    """Add entities for all network ports that are ready, now and whenever another one is."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new() -> None:
        ports = coordinator.data.ports.items()
        new = [port for key, port in ports if port.physical and key not in known and ready(port)]
        if new:
            known.update(port.key for port in new)
            async_add_entities(entity for port in new for entity in create(port))

    entry.async_on_unload(coordinator.async_add_listener(add_new))
    entry.async_on_unload(coordinator.health.async_add_listener(add_new))  # it can be what makes a port ready
    add_new()
