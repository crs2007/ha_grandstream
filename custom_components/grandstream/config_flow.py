# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Setup, sign-in repair, address change and options."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL, CONF_URL, CONF_USERNAME, UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    EntityWithDeviceFilterSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
import probatio as vol
from yarl import URL

from .backends.base import DeviceIdentity, GwnAuthError, GwnConnectionError, GwnError, GwnUnsupportedError
from .backends.snmp import AUTH_PROTOCOLS, PRIV_PROTOCOLS, format_mac
from .const import (
    CONF_AUTH_KEY,
    CONF_AUTH_PROTOCOL,
    CONF_CHECK_FIRMWARE,
    CONF_COMMUNITY,
    CONF_CONTROLLED_PORTS,
    CONF_LATENCY_SENSOR,
    CONF_PRIV_KEY,
    CONF_PRIV_PROTOCOL,
    CONF_SIGN_IN,
    CONF_SNMP_VERSION,
    CONF_WRITE_COMMUNITY,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MANUFACTURER,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import async_create_backend
from .entity import async_port_name

_LOGGER = logging.getLogger(__name__)

# Newest first: only v2c has the 64-bit counters.
_COMMUNITY_VERSIONS = ("2c", "1")
_USER_VERSIONS = ("3",)

_SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _select(options: list[str], translation_key: str) -> SelectSelector:
    return SelectSelector(SelectSelectorConfig(options=options, translation_key=translation_key))


HOST_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): TextSelector(),
        vol.Required(CONF_PORT, default=DEFAULT_PORT): NumberSelector(
            NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
        ),
        vol.Required(CONF_SIGN_IN, default="community"): _select(["community", "user"], "sign_in"),
    }
)
COMMUNITY_SCHEMA = vol.Schema({vol.Required(CONF_COMMUNITY): _SECRET, vol.Optional(CONF_WRITE_COMMUNITY): _SECRET})
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): TextSelector(),
        vol.Required(CONF_AUTH_PROTOCOL, default="sha"): _select(list(AUTH_PROTOCOLS), "auth_protocol"),
        vol.Optional(CONF_AUTH_KEY): _SECRET,
        vol.Required(CONF_PRIV_PROTOCOL, default="aes"): _select(list(PRIV_PROTOCOLS), "priv_protocol"),
        vol.Optional(CONF_PRIV_KEY): _SECRET,
    }
)


def _check_keys(user_input: Mapping[str, Any]) -> dict[str, str]:
    """Return form errors for SNMPv3 settings that can't work together."""
    errors = {}
    for protocol, key in ((CONF_AUTH_PROTOCOL, CONF_AUTH_KEY), (CONF_PRIV_PROTOCOL, CONF_PRIV_KEY)):
        if user_input[protocol] != "none" and len(user_input.get(key, "")) < 8:
            errors[key] = "key_too_short"
    if user_input[CONF_PRIV_PROTOCOL] != "none" and user_input[CONF_AUTH_PROTOCOL] == "none":
        errors[CONF_PRIV_PROTOCOL] = "privacy_needs_auth"
    return errors


def _is_web_address(value: str) -> bool:
    """Return True for a complete address. Home Assistant refuses to set up a device with any other."""
    try:
        url = URL(value)
    except ValueError:
        return False
    return url.scheme in ("http", "https") and bool(url.host)


def _sign_in_method(data: Mapping[str, Any]) -> str:
    """Return the sign-in choice that belongs to stored entry data."""
    return "user" if data[CONF_SNMP_VERSION] == "3" else "community"


class GrandstreamConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add or change a device."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with nothing entered."""
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> GrandstreamOptionsFlow:
        """Return the options flow."""
        return GrandstreamOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask where the device is."""
        if user_input is not None:
            return await self._async_host_entered(user_input)
        return self.async_show_form(step_id="user", data_schema=HOST_SCHEMA)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change address or sign-in of a device."""
        if user_input is not None:
            return await self._async_host_entered(user_input)
        stored = self._get_reconfigure_entry().data
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                HOST_SCHEMA, {**stored, CONF_SIGN_IN: _sign_in_method(stored)}
            ),
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Ask for new credentials after the device rejected the old ones."""
        return await self._async_host_entered(
            {
                CONF_HOST: entry_data[CONF_HOST],
                CONF_PORT: entry_data[CONF_PORT],
                CONF_SIGN_IN: _sign_in_method(entry_data),
            }
        )

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Follow a known device to its new address."""
        await self.async_set_unique_id(format_mac(discovery_info.macaddress))
        self._abort_if_unique_id_configured(updates={CONF_HOST: discovery_info.ip})
        # Only registered devices are matched, so this is one that is set up by another entry.
        return self.async_abort(reason="not_supported")

    async def _async_host_entered(self, user_input: dict[str, Any]) -> ConfigFlowResult:
        self._data = {CONF_HOST: user_input[CONF_HOST], CONF_PORT: int(user_input[CONF_PORT])}
        if user_input[CONF_SIGN_IN] == "user":
            return await self.async_step_credentials()
        return await self.async_step_community()

    async def async_step_community(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the community (SNMP v1 and v2c)."""
        return await self._async_sign_in("community", COMMUNITY_SCHEMA, _COMMUNITY_VERSIONS, user_input, {})

    async def async_step_credentials(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the user (SNMP v3)."""
        errors = {} if user_input is None else _check_keys(user_input)
        return await self._async_sign_in("credentials", USER_SCHEMA, _USER_VERSIONS, user_input, errors)

    async def _async_sign_in(
        self,
        step_id: str,
        schema: vol.Schema,
        versions: tuple[str, ...],
        user_input: dict[str, Any] | None,
        errors: dict[str, str],
    ) -> ConfigFlowResult:
        """Show the form, or sign in with the first SNMP version that the device answers."""
        if user_input is not None and not errors:
            for version in versions:
                data = {**self._data, CONF_SNMP_VERSION: version, **user_input}
                identity, error = await self._async_try(data)
                if identity is not None:
                    return await self._async_finish(identity, data)
                errors = {"base": error}
                if error != "cannot_connect_community":  # it answered: another version won't help
                    break
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, self._suggested(user_input)),
            errors=errors,
            description_placeholders={"host": self._data[CONF_HOST]},
        )

    def _suggested(self, user_input: dict[str, Any] | None) -> dict[str, Any]:
        """Keep what was entered, but never send a stored secret back to the browser."""
        if user_input is not None:
            return user_input
        if self.source == SOURCE_REAUTH:
            stored = self._get_reauth_entry().data
        elif self.source == SOURCE_RECONFIGURE:
            stored = self._get_reconfigure_entry().data
        else:
            return {}
        return {key: stored[key] for key in (CONF_USERNAME, CONF_AUTH_PROTOCOL, CONF_PRIV_PROTOCOL) if key in stored}

    async def _async_try(self, data: dict[str, Any]) -> tuple[DeviceIdentity | None, str]:
        backend = None
        try:
            backend = await async_create_backend(self.hass, data)
            return await backend.async_probe(), ""
        except GwnAuthError:
            return None, "invalid_auth"
        except GwnConnectionError as err:
            _LOGGER.debug("No answer from the device: %s", err)
            return None, "cannot_connect" if data[CONF_SNMP_VERSION] == "3" else "cannot_connect_community"
        except GwnUnsupportedError as err:
            _LOGGER.debug("Not a Grandstream networking device: %s", err)
            return None, "unsupported_device"
        except Exception:
            _LOGGER.exception("Unexpected error while connecting")
            return None, "unknown"
        finally:
            if backend is not None:
                backend.close()

    async def _async_finish(self, identity: DeviceIdentity, data: dict[str, Any]) -> ConfigFlowResult:
        await self.async_set_unique_id(identity.mac)
        if self.source in (SOURCE_REAUTH, SOURCE_RECONFIGURE):
            self._abort_if_unique_id_mismatch(reason="wrong_device")
            entry = self._get_reauth_entry() if self.source == SOURCE_REAUTH else self._get_reconfigure_entry()
            # Replace everything: a switch from v3 to v2c must not leave old keys behind.
            return self.async_update_reload_and_abort(entry, data=data)
        self._abort_if_unique_id_configured(updates={CONF_HOST: data[CONF_HOST]})
        return self.async_create_entry(title=identity.name or identity.model or MANUFACTURER, data=data)


class GrandstreamOptionsFlow(OptionsFlowWithReload):
    """Change how often a device is read, its web page, the firmware check, controlled ports and the latency sensor."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options."""
        errors = {}
        if user_input is not None:
            url = user_input.get(CONF_URL, "").strip()
            if not url or _is_web_address(url):
                options: dict[str, Any] = {
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_CHECK_FIRMWARE: user_input[CONF_CHECK_FIRMWARE],
                    CONF_CONTROLLED_PORTS: user_input.get(CONF_CONTROLLED_PORTS, []),
                }
                if url:
                    options[CONF_URL] = url
                if sensor := user_input.get(CONF_LATENCY_SENSOR):
                    options[CONF_LATENCY_SENSOR] = sensor
                return self.async_create_entry(data=options)
            errors[CONF_URL] = "invalid_url"
        fields: dict[vol.Marker, Any] = {
            vol.Required(CONF_SCAN_INTERVAL, default=int(DEFAULT_SCAN_INTERVAL.total_seconds())): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    unit_of_measurement=UnitOfTime.SECONDS,
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
            vol.Required(CONF_CHECK_FIRMWARE, default=False): BooleanSelector(),
        }
        if ports := await self._async_port_options():
            fields[vol.Optional(CONF_CONTROLLED_PORTS)] = SelectSelector(
                SelectSelectorConfig(options=ports, multiple=True)
            )
        if self._has_internet():
            fields[vol.Optional(CONF_LATENCY_SENSOR)] = EntitySelector(
                EntitySelectorConfig(
                    filter=EntityWithDeviceFilterSelectorConfig(
                        domain="sensor", unit_of_measurement=[UnitOfTime.MILLISECONDS, UnitOfTime.SECONDS]
                    )
                )
            )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(fields), self.config_entry.options if user_input is None else user_input
            ),
            errors=errors,
            # Home Assistant does not allow web addresses in the translations.
            description_placeholders={"example": "https://192.0.2.1:8443"},
        )

    def _has_internet(self) -> bool:
        """Return True for a router. A sensor chosen before can be changed even while the router is silent."""
        entry = self.config_entry
        loaded = entry.state is ConfigEntryState.LOADED
        return CONF_LATENCY_SENSOR in entry.options or (loaded and bool(entry.runtime_data.data.uplinks))

    async def _async_port_options(self) -> list[SelectOptionDict]:
        """Return the ports to choose from. Chosen ones stay in the list, even while the device is silent."""
        entry = self.config_entry
        keys: list[str] = []
        if entry.state is ConfigEntryState.LOADED:
            try:
                keys = await entry.runtime_data.async_get_controllable_ports()
            except GwnError as err:
                _LOGGER.debug("Could not read which ports can be controlled: %s", err)
        keys += [key for key in entry.options.get(CONF_CONTROLLED_PORTS, []) if key not in keys]
        mac = entry.unique_id or ""
        return [SelectOptionDict(value=key, label=async_port_name(self.hass, mac, key)) for key in keys]
