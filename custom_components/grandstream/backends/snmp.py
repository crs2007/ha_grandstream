# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""SNMP backend. The only thing it ever writes is whether a port is enabled."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
import logging
import re
from typing import Any, Protocol

from pysnmp.hlapi.v3arch.asyncio import (
    USM_AUTH_HMAC96_MD5,
    USM_AUTH_HMAC96_SHA,
    USM_AUTH_HMAC192_SHA256,
    USM_AUTH_HMAC384_SHA512,
    USM_AUTH_NONE,
    USM_PRIV_CBC56_DES,
    USM_PRIV_CFB128_AES,
    USM_PRIV_CFB256_AES,
    USM_PRIV_NONE,
    CommunityData,
    ContextData,
    ObjectIdentity,
    ObjectType,
    SnmpEngine,
    UdpTransportTarget,
    UsmUserData,
    get_cmd,
    next_cmd,
    set_cmd,
)
from pysnmp.proto import errind, rfc1902, rfc1905
from pysnmp.smi import view

from . import oids
from .base import (
    DeviceIdentity,
    DeviceStatus,
    GwnAuthError,
    GwnBackend,
    GwnConnectionError,
    GwnError,
    GwnUnsupportedError,
    GwnUplinkError,
    GwnWriteError,
    PortCounters,
    PortStatus,
    RadioStatus,
    SystemStatus,
    WifiClient,
)

_LOGGER = logging.getLogger(__name__)

TIMEOUT = 5
RETRIES = 1

AUTH_PROTOCOLS = {
    "none": USM_AUTH_NONE,
    "md5": USM_AUTH_HMAC96_MD5,
    "sha": USM_AUTH_HMAC96_SHA,
    "sha256": USM_AUTH_HMAC192_SHA256,
    "sha512": USM_AUTH_HMAC384_SHA512,
}
PRIV_PROTOCOLS = {
    "none": USM_PRIV_NONE,
    "des": USM_PRIV_CBC56_DES,
    "aes": USM_PRIV_CFB128_AES,
    "aes256": USM_PRIV_CFB256_AES,
}

_AUTH_ERRORS = (
    errind.AuthenticationError,
    errind.AuthenticationFailure,
    errind.DecryptionError,
    errind.UnknownSecurityName,
    errind.UnknownUserName,
    errind.UnsupportedSecurityLevel,
    errind.WrongDigest,
)
_NO_SUCH_NAME = 2  # SNMP v1: the end of the device's data
_ACCESS_DENIED = (6, 16)  # noAccess, authorizationError: valid credentials without read rights

_UP, _DOWN = 1, 2  # ifAdminStatus
_DELIVERING_POWER = 3  # pethPsePortDetectionStatus

_ETHERNET = (6, 117)  # ethernetCsmacd, and gigabitEthernet of older devices
# Routers and access points say that nearly every interface is Ethernet and has a connector,
# so the names that Linux and Grandstream give to internal interfaces are left out here.
_INTERNAL = re.compile(
    r"ath|bond|br-|dummy|erspan|gre|ifb|ip6|ip_vti|lan_int|lo$|miireg|mld|nas|ovs-|sit|soc|tun|wan_int|wifi"
)
# A GWN7003 gives this address to interfaces that have no socket.
_NO_SOCKET = "00:aa:bb:01:23:40"
_MAX_SOCKETS = 64
_SWITCH_PORT = re.compile(r"GE (\d+)")

# Octet strings stay bytes: only the reader of an object knows if it is text or an address.
type SnmpValue = int | bytes | str


@dataclass(frozen=True, slots=True)
class SnmpConfig:
    """How to reach a device."""

    host: str
    port: int = 161
    version: str = "2c"
    community: str = "public"
    write_community: str = ""  # empty: the community may do both
    username: str = ""
    auth_protocol: str = "none"
    auth_key: str | None = None
    priv_protocol: str = "none"
    priv_key: str | None = None


class SnmpReader(Protocol):
    """Access to a device's SNMP data."""

    async def walk(self, oid: str) -> dict[str, SnmpValue]:
        """Return everything below oid, keyed by the rest of the identifier."""

    async def scalar(self, oid: str) -> SnmpValue | None:
        """Return the single value below oid, or None if the device has none."""

    async def get(self, oid: str) -> SnmpValue | None:
        """Return the value of exactly this object, or None if the device has none."""

    async def write(self, oid: str, value: int) -> None:
        """Set a number. Raises GwnWriteError if the device refuses."""

    def close(self) -> None:
        """Release the connection."""


def _build_engine() -> SnmpEngine:
    """Create an engine with its definitions loaded, so that no query reads from disk."""
    engine = SnmpEngine()
    controller = view.MibViewController(engine.message_dispatcher.mib_instrum_controller.get_mib_builder())
    engine.cache["mibViewController"] = controller
    controller.mibBuilder.load_modules()
    return engine


def _convert(value: Any) -> SnmpValue:
    if isinstance(value, rfc1902.IpAddress):
        return str(value.prettyPrint())
    if isinstance(value, rfc1902.OctetString | rfc1902.Opaque):  # Opaque: Linux devices wrap decimals in it
        return bytes(value)
    if hasattr(value, "__int__"):  # every number type; identifiers have none
        return int(value)
    return str(value.prettyPrint())


class PysnmpReader:
    """SNMP access through pysnmp.

    Values are read one at a time with GETNEXT: other projects found that Grandstream
    devices answer GETBULK, parallel and multi-value requests unreliably.
    """

    def __init__(self, config: SnmpConfig) -> None:
        """Prepare the connection. Blocking: call it outside the event loop."""
        self._config = config
        # One engine per device: an engine remembers SNMPv3 keys by user name, so a shared
        # one would mix up devices and keep using an old password after it was changed.
        self._engine = _build_engine()
        self._target: UdpTransportTarget | None = None
        self._lock = asyncio.Lock()  # a change must not run next to a poll: see above
        self._auth: CommunityData | UsmUserData
        if config.version == "3":
            self._auth = UsmUserData(
                config.username,
                authKey=config.auth_key or None,
                privKey=config.priv_key or None,
                authProtocol=AUTH_PROTOCOLS[config.auth_protocol],
                privProtocol=PRIV_PROTOCOLS[config.priv_protocol],
            )
        else:
            self._auth = CommunityData(config.community, mpModel=0 if config.version == "1" else 1)
        self._write_auth = self._auth
        if config.version != "3" and config.write_community:
            # On a GWN7711P the write community can't read, so both are needed.
            self._write_auth = CommunityData(config.write_community, mpModel=0 if config.version == "1" else 1)

    async def _send(self, command: Callable[..., Any], oid: str, *value: Any) -> tuple[Any, Any]:
        """Send one request and return the status and the values of the answer."""
        try:
            async with self._lock:
                if self._target is None:
                    self._target = await UdpTransportTarget.create(
                        (self._config.host, self._config.port), timeout=TIMEOUT, retries=RETRIES
                    )
                error, status, _, binds = await command(
                    self._engine,
                    self._write_auth if command is set_cmd else self._auth,
                    self._target,
                    ContextData(),
                    ObjectType(ObjectIdentity(oid), *value),
                    lookupMib=False,
                )
        except Exception as err:  # pysnmp raises many unrelated types, for example on a bad host name
            raise GwnConnectionError(f"{type(err).__name__}: {err}") from err
        if error:
            if isinstance(error, _AUTH_ERRORS):
                raise GwnAuthError(str(error))
            raise GwnConnectionError(str(error))
        return status, binds

    async def _read(self, command: Callable[..., Any], oid: str) -> tuple[str, SnmpValue] | None:
        """Return the name and value that the device answers, or None if there is nothing."""
        status, binds = await self._send(command, oid)
        if int(status) == _NO_SUCH_NAME:
            return None
        if int(status) in _ACCESS_DENIED:
            raise GwnAuthError(f"The device refuses to share its data: {status.prettyPrint()}")
        if status:
            raise GwnConnectionError(f"SNMP error: {status.prettyPrint()}")
        if not binds:
            return None
        name, value = binds[0]
        if isinstance(value, rfc1905.EndOfMibView | rfc1905.NoSuchObject | rfc1905.NoSuchInstance):
            return None
        return str(name), _convert(value)

    async def walk(self, oid: str) -> dict[str, SnmpValue]:
        """Return everything below oid, keyed by the rest of the identifier."""
        prefix = f"{oid}."
        result: dict[str, SnmpValue] = {}
        current = oid
        while (found := await self._read(next_cmd, current)) and found[0].startswith(prefix):
            name, value = found
            suffix = name[len(prefix) :]
            if suffix in result:
                raise GwnConnectionError(f"The device repeats {name}")
            result[suffix] = value
            current = name
        return result

    async def scalar(self, oid: str) -> SnmpValue | None:
        """Return the single value below oid, or None if the device has none."""
        found = await self._read(next_cmd, oid)
        return found[1] if found and found[0].startswith(f"{oid}.") else None

    async def get(self, oid: str) -> SnmpValue | None:
        """Return the value of exactly this object, or None if the device has none."""
        found = await self._read(get_cmd, oid)
        return found[1] if found else None

    async def write(self, oid: str, value: int) -> None:
        """Set a number. Raises GwnWriteError if the device refuses."""
        status, _ = await self._send(set_cmd, oid, rfc1902.Integer32(value))
        if int(status):
            raise GwnWriteError(status.prettyPrint())

    def close(self) -> None:
        """Release the connection."""
        self._engine.close_dispatcher()


def text(value: SnmpValue | None) -> str | None:
    """Return a readable string, or None if there is nothing to read."""
    if value is None:
        return None
    decoded = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
    return decoded.replace("\x00", "").strip() or None


def format_mac(value: SnmpValue | None) -> str | None:
    """Return aa:bb:cc:dd:ee:ff from six raw bytes or from text, None if it is no usable address."""
    if isinstance(value, bytes) and len(value) == 6:
        digits = value.hex()
    else:
        digits = (text(value) or "").replace(":", "").replace("-", "").replace(".", "").lower()
    if len(digits) != 12 or any(char not in "0123456789abcdef" for char in digits):
        return None
    if digits == "0" * 12 or int(digits[:2], 16) & 1:  # empty, broadcast or multicast
        return None
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def _number(value: SnmpValue | None) -> int | None:
    return value if isinstance(value, int) else None


def _interface_name(index: str, name: SnmpValue | None, description: SnmpValue | None) -> str:
    return text(name) or text(description) or f"Interface {index}"


def _is_physical(name: str, kind: SnmpValue | None, connector: SnmpValue | None) -> bool:
    """Return True for a network port. Switches do not report whether there is a connector."""
    return kind in _ETHERNET and connector in (1, None) and not _INTERNAL.match(name)


def _number_sockets(ports: dict[str, PortStatus], macs: dict[str, str | None], parent: str) -> dict[str, PortStatus]:
    """Return ports with socket numbers: socket 1 has the address of parent, socket 2 the next one, and so on."""

    def update(key: str, port: PortStatus) -> PortStatus:
        mac, first = macs[key], macs[parent]
        if key == parent or mac == _NO_SOCKET:
            return replace(port, physical=False)
        if not port.physical or mac is None or first is None:
            return port
        number = int(mac.replace(":", ""), 16) - int(first.replace(":", ""), 16) + 1
        return replace(port, number=number) if 1 <= number <= _MAX_SOCKETS else port

    return {key: update(key, port) for key, port in ports.items()}


def _number_by_name(ports: dict[str, PortStatus]) -> dict[str, PortStatus]:
    """Return ports with the numbers in their names, if a switch calls all of them "GE 1", "GE 2" and so on.

    With other kinds of ports next to them, a number could stand for two sockets, so the names stay.
    """
    found = {key: _SWITCH_PORT.fullmatch(port.name) for key, port in ports.items() if port.physical}
    numbers = {key: int(match[1]) for key, match in found.items() if match}
    if len(set(numbers.values())) != len(found):
        return ports
    return {key: replace(port, number=numbers.get(key)) for key, port in ports.items()}


def _add_power(ports: dict[str, PortStatus], states: dict[int, bool], watts: dict[int, float]) -> dict[str, PortStatus]:
    """Return ports with what the device tells about power over the cable, by the number of the port."""

    def update(port: PortStatus) -> PortStatus:
        number = port.number
        if number is None and (match := _SWITCH_PORT.fullmatch(port.name)):  # a switch with SFP ports next to them
            number = int(match[1])
        if number is None or not port.physical:
            return port
        power = watts.get(number)
        return replace(port, powering=states.get(number, None if power is None else power > 0), power_watts=power)

    return {key: update(port) for key, port in ports.items()} if states or watts else ports


class SnmpBackend(GwnBackend):
    """Reads routers, switches and access points over SNMP, and turns their ports on and off."""

    def __init__(self, reader: SnmpReader) -> None:
        """Use the given reader."""
        self._reader = reader
        self._interfaces: dict[str, tuple[str, str]] = {}  # key of a port: its number and name
        self._is_access_point: bool | None = None  # not asked yet

    async def async_probe(self) -> DeviceIdentity:
        """Identify the device."""
        description = text(await self._reader.scalar(oids.SYS_DESCR)) or ""
        object_id = text(await self._reader.scalar(oids.SYS_OBJECT_ID)) or ""
        if not (
            f"{object_id}.".startswith(f"{oids.GRANDSTREAM}.")
            or any(word in description.lower() for word in ("grandstream", "gwn"))
            or await self._reader.scalar(oids.GRANDSTREAM) is not None
        ):
            raise GwnUnsupportedError(description)
        mac = await self._read_mac()
        if mac is None:
            raise GwnUnsupportedError("The device reports no MAC address")
        return DeviceIdentity(
            mac=mac,
            name=await self._first_text(oids.GS_NAME, oids.GS_AP_NAME, oids.SYS_NAME),
            model=await self._first_text(oids.GS_MODEL, oids.GS_AP_MODEL),
            firmware=await self.async_get_firmware(),
            serial=await self._first_text(oids.GS_SERIAL),
        )

    async def async_get_firmware(self) -> str | None:
        """Read the installed firmware."""
        return await self._first_text(oids.GS_FIRMWARE, oids.GS_AP_FIRMWARE)

    async def _first_text(self, *candidates: str) -> str | None:
        for oid in candidates:
            if found := text(await self._reader.scalar(oid)):
                return found
        return None

    async def _read_mac(self) -> str | None:
        for oid in (oids.GS_MAC, oids.GS_AP_MAC, oids.DOT1D_BASE_BRIDGE_ADDRESS):
            if mac := format_mac(await self._reader.scalar(oid)):
                return mac
        # Lowest factory-assigned address: interface numbers can change, this does not.
        macs = [mac for raw in (await self._reader.walk(oids.IF_PHYS_ADDRESS)).values() if (mac := format_mac(raw))]
        return min(macs, key=lambda mac: (int(mac[:2], 16) & 2, mac), default=None)

    async def async_get_status(self) -> DeviceStatus:
        """Read uptime and all interfaces."""
        return DeviceStatus(
            uptime_seconds=await self.async_get_uptime(),
            ports=_add_power(await self._read_ports(), *await self._read_power()),
        )

    async def async_get_uptime(self) -> float | None:
        """Read how long the device runs."""
        ticks = _number(await self._reader.scalar(oids.HR_SYSTEM_UPTIME))
        if ticks is None:
            ticks = _number(await self._reader.scalar(oids.SYS_UPTIME))
        return None if ticks is None else ticks / 100

    async def async_get_counters(self, keys: Iterable[str]) -> dict[str, PortCounters]:
        """Read the counters port by port: walking the tables would ask for dozens of virtual interfaces too."""

        async def read(oid: str, index: str) -> int | None:
            return _number(await self._reader.get(f"{oid}.{index}"))

        interfaces = self._interfaces  # replaced by a poll that runs at the same time
        return {
            key: PortCounters(
                in_errors=await read(oids.IF_IN_ERRORS, index),
                out_errors=await read(oids.IF_OUT_ERRORS, index),
                in_discards=await read(oids.IF_IN_DISCARDS, index),
                out_discards=await read(oids.IF_OUT_DISCARDS, index),
                in_broadcast=await read(oids.IF_HC_IN_BROADCAST, index),
            )
            for key, index in [(key, interfaces[key][0]) for key in keys if key in interfaces]
        }

    async def async_get_system(self) -> SystemStatus:
        """Read CPU and memory. A device without these values costs one request for each."""

        async def read(oid: str) -> int | None:
            return _number(await self._reader.get(f"{oid}.0"))

        ticks = available = None
        idle = await read(oids.CPU_IDLE) or None  # Net-SNMP gives 0 for the first seconds after its start
        if idle is not None:
            idle += await read(oids.CPU_WAIT) or 0
            ticks = idle + sum([await read(oid) or 0 for oid in oids.CPU_BUSY])
        if total := await read(oids.MEM_TOTAL):
            available = await read(oids.MEM_AVAILABLE)
            if available is None and (free := await read(oids.MEM_FREE)) is not None:
                # An upper limit: a part of the cache can't be freed.
                available = free + (await read(oids.MEM_BUFFERS) or 0) + (await read(oids.MEM_CACHED) or 0)
        return SystemStatus(ticks, idle, total, available)

    async def _read_power(self) -> tuple[dict[int, bool], dict[int, float]]:
        """Return which ports supply power and how much, by port number.

        A device without these tables costs one request for each. They are only shown, so a failure
        does not fail the update, and leaves the state unknown instead of an old one.
        """
        try:
            states = await self._reader.walk(oids.PSE_PORT_STATUS)
            power = await self._reader.walk(oids.GS_PSE_PORT_POWER)
        except GwnError as err:
            _LOGGER.debug("Could not read the power of the ports: %s", err)
            return {}, {}

        def numbers(table: dict[str, SnmpValue]) -> dict[int, int]:
            return {int(row.rpartition(".")[2]): value for row, value in table.items() if isinstance(value, int)}

        return (
            {port: state == _DELIVERING_POWER for port, state in numbers(states).items()},
            {port: milliwatts / 1000 for port, milliwatts in numbers(power).items()},
        )

    async def _read_ports(self) -> dict[str, PortStatus]:
        walk = self._reader.walk
        descriptions = await walk(oids.IF_DESCR)
        names = await walk(oids.IF_NAME)
        types = await walk(oids.IF_TYPE)
        settings = await walk(oids.IF_ADMIN_STATUS)
        states = await walk(oids.IF_OPER_STATUS)
        speeds = await walk(oids.IF_HIGH_SPEED)
        connectors = await walk(oids.IF_CONNECTOR_PRESENT)
        received = await walk(oids.IF_HC_IN_OCTETS)
        sent = await walk(oids.IF_HC_OUT_OCTETS)
        bits = 64
        if not received:  # SNMP v1 and simple devices only have the small counters
            bits = 32
            received = await walk(oids.IF_IN_OCTETS)
            sent = await walk(oids.IF_OUT_OCTETS)

        ports: dict[str, PortStatus] = {}
        indexes: dict[str, str] = {}
        for index, state in states.items():
            name = _interface_name(index, names.get(index), descriptions.get(index))
            key = name if name not in ports else f"{name}_{index}"
            indexes[key] = index
            ports[key] = PortStatus(
                key=key,
                name=name,
                physical=_is_physical(name, types.get(index), connectors.get(index)),
                link={1: True, 2: False, 6: False, 7: False}.get(_number(state) or 0),
                speed_mbps=_number(speeds.get(index)),
                rx_bytes=_number(received.get(index)),
                tx_bytes=_number(sent.get(index)),
                counter_bits=bits,
                enabled={_UP: True, _DOWN: False}.get(_number(settings.get(index)) or 0),
            )
        self._interfaces = {key: (index, ports[key].name) for key, index in indexes.items()}
        for name, port in ports.items():
            # A GWN7003 lists its ports as eth0.1, eth0.2 ... below an eth0 that is always up without a speed.
            if port.link and port.speed_mbps == 0 and any(key.startswith(f"{name}.") for key in ports):
                addresses = await walk(oids.IF_PHYS_ADDRESS)
                macs = {key: format_mac(addresses.get(index)) for key, index in indexes.items()}
                return _number_sockets(ports, macs, name)
        return _number_by_name(ports)

    async def async_get_uplinks(self) -> set[str]:
        """Return the ports that a default route uses. Switches do not tell theirs."""
        routes = await self._reader.walk(oids.CIDR_DEFAULT_ROUTE_IF_INDEX)
        numbers = {str(number) for number in routes.values()}
        return {key for key, (index, _) in self._interfaces.items() if index in numbers}

    async def async_get_wifi_clients(self) -> int | None:
        """Count the clients of an access point."""
        return len(await self._reader.walk(oids.GS_AP_CLIENTS)) if await self._has_wifi() else None

    async def _has_wifi(self) -> bool:
        """Return True for an access point. Asks the device only once."""
        if self._is_access_point is None:
            self._is_access_point = await self._reader.scalar(oids.GS_AP_MAC) is not None
        return self._is_access_point

    async def async_get_radios(self) -> list[RadioStatus]:
        """Read the channels of an access point."""
        if not await self._has_wifi():
            return []
        channels = await self._reader.walk(oids.GS_AP_RADIO_CHANNEL)
        return [RadioStatus(row, _number(channel) or None) for row, channel in channels.items()]

    async def async_get_client_signals(self) -> list[WifiClient] | None:
        """Read how well an access point hears its clients.

        When a client leaves, the others can move to another row between two requests. So the addresses are
        read again after the signals, and a row counts only if it belongs to the same client both times.
        """
        if not await self._has_wifi():
            return None
        before = await self._reader.walk(oids.GS_AP_CLIENT_MAC)
        signals = await self._reader.walk(oids.GS_AP_CLIENT_SIGNAL)
        after = await self._reader.walk(oids.GS_AP_CLIENT_MAC)
        return [
            WifiClient(mac, signal)
            for row, raw in before.items()
            if (mac := format_mac(raw))
            and mac == format_mac(after.get(row))
            # Zero or less would be another unit than on the recorded devices, such as dBm.
            and (signal := _number(signals.get(row)) or 0) > 0
        ]

    async def async_set_port_enabled(self, key: str, enabled: bool) -> None:
        """Turn a port on or off."""
        if key not in self._interfaces:
            raise GwnError("The device does not list this port")
        index, name = self._interfaces[key]
        # Interface numbers can change when the device restarts: never touch another port by mistake.
        now = await self._reader.get(f"{oids.IF_NAME}.{index}"), await self._reader.get(f"{oids.IF_DESCR}.{index}")
        if _interface_name(index, *now) != name:
            raise GwnError("The device has renumbered its ports")
        if not enabled and key in await self.async_get_uplinks():
            raise GwnUplinkError(name)
        oid, value = f"{oids.IF_ADMIN_STATUS}.{index}", _UP if enabled else _DOWN
        reason = "The device did not keep the change"
        try:
            await self._reader.write(oid, value)
        except GwnConnectionError as err:
            # It answered just before: a GWN7711P stays silent if the community may only read.
            reason = str(err)
        if await self._reader.get(oid) != value:
            raise GwnWriteError(reason)

    def close(self) -> None:
        """Release the connection."""
        self._reader.close()
