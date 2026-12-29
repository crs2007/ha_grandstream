# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""The newest firmware of each model, from Grandstream's public firmware page.

Devices don't tell over SNMP whether there is an update. The page is loaded once for all devices, and
nothing about them is sent: the model is looked up here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from html import unescape
import logging
import re

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, FIRMWARE_URL

_LOGGER = logging.getLogger(__name__)

CHECK_INTERVAL = timedelta(days=1)
RETRY_AFTER = timedelta(hours=1)

_ROW = re.compile(r"<tr\b.*?</tr>", re.DOTALL | re.IGNORECASE)
_CELL = re.compile(r"<td\b[^>]*>(.*?)</td>", re.DOTALL | re.IGNORECASE)
_BREAK = re.compile(r"<(?:br|/p)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_MODEL = re.compile(r"(GWN\d{4}[A-Z]*)(\(P\))?((?:/\d{4})*)(PRO|LITE)?")
_VERSION = re.compile(r"\d+(?:\.\d+){3}")
_NOTES = re.compile(r'href="(https://firmware\.grandstream\.com/Release_Note_[^"]+)"', re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Firmware:
    """The newest released firmware of a model."""

    version: str
    notes_url: str | None = None


def _normalize(model: str) -> str:
    return re.sub(r"\s", "", model).upper()


def _models(cell: str) -> list[str]:
    """Return the models of the first column, such as "GWN7001/7002/7003" or "GWN7711(P)"."""
    models = []
    for line in _BREAK.split(cell):
        if match := _MODEL.fullmatch(_normalize(unescape(_TAG.sub("", line)))):
            name, with_p, others, suffix = match.groups(default="")
            names = [name, *(f"GWN{number}" for number in others.split("/")[1:])]
            if with_p:
                names.append(f"{name}P")
            models += [f"{name}{suffix}" for name in names]
    return models


def parse_firmware_page(page: str) -> dict[str, Firmware]:
    """Return the newest released firmware by model. Beta versions have their own column, which is not read."""
    found: dict[str, Firmware] = {}
    for row in _ROW.findall(page):
        cells = _CELL.findall(row)
        if len(cells) < 2:
            continue
        # The version comes first; warnings below it name older ones. A space for each tag keeps numbers apart.
        version = _VERSION.match(unescape(_TAG.sub(" ", cells[1])).strip())
        if version is None:
            continue
        # Some rows also link the notes of older versions or of other models.
        notes = next((url for url in _NOTES.findall(row) if url.endswith(f"_{version[0]}.pdf")), None)
        for model in _models(cells[0]):
            found.setdefault(model, Firmware(version[0], notes))
    return found


class FirmwareCoordinator(DataUpdateCoordinator[dict[str, Firmware]]):
    """Reads the firmware page once a day, as long as a device wants to know."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the coordinator. It belongs to no device, because all of them share it."""
        super().__init__(
            hass, _LOGGER, config_entry=None, name=f"{DOMAIN} firmware page", update_interval=CHECK_INTERVAL
        )

    async def _async_update_data(self) -> dict[str, Firmware]:
        """Load the page. After a failure, the last answer stays in use."""
        retry = RETRY_AFTER.total_seconds()
        try:
            async with async_get_clientsession(self.hass).get(
                FIRMWARE_URL, timeout=ClientTimeout(total=60)
            ) as response:
                response.raise_for_status()
                page = await response.text()
        except (ClientError, TimeoutError, UnicodeDecodeError) as err:
            raise UpdateFailed(f"Could not load {FIRMWARE_URL}: {err!r}", retry_after=retry) from err
        if not (found := await self.hass.async_add_executor_job(parse_firmware_page, page)):
            raise UpdateFailed(f"No firmware versions found on {FIRMWARE_URL}", retry_after=retry)
        return found

    def latest(self, model: str | None) -> Firmware | None:
        """Return the newest firmware of a model, None if it is not known (yet)."""
        # There is no data before the first answer.
        return (self.data or {}).get(_normalize(model or ""))


_DATA: HassKey[FirmwareCoordinator] = HassKey(f"{DOMAIN}_firmware")


@callback
def async_get_firmware_coordinator(hass: HomeAssistant) -> FirmwareCoordinator:
    """Return the coordinator that all devices share. The first one starts it, without waiting for the page."""
    if (coordinator := hass.data.get(_DATA)) is None:
        coordinator = hass.data[_DATA] = FirmwareCoordinator(hass)
        hass.async_create_background_task(coordinator.async_refresh(), f"{DOMAIN} firmware page")
    return coordinator
