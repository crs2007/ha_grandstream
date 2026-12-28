# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Read-only SNMP backend."""

from __future__ import annotations

from dataclasses import dataclass, replace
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
    next_cmd,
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
    GwnUnsupportedError,
    PortStatus,
)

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

_ETHERNET = (6, 117)  # ethernetCsmacd, and gigabitEthernet of older devices
# Routers and access points say that nearly every interface is Ethernet and has a connector,
# so the names that Linux and Grandstream give to internal interfaces are left out here.
_INTERNAL = re.compile(
    r"ath|bond|br-|dummy|erspan|gre|ifb|ip6|ip_vti|lan_int|lo$|miireg|mld|nas|ovs-|sit|soc|tun|wan_int|wifi"
)
# A GWN7003 gives this address to interfaces that have no socket.
_NO_SOCKET = "00:aa:bb:01:23:40"
_MAX_SOCKETS = 64

# Octet strings stay bytes: only the reader of an object knows if it is text or an address.
type SnmpValue = int | bytes | str


@dataclass(frozen=True, slots=True)
class SnmpConfig:
    """How to reach a device."""

    host: str
    port: int = 161
    version: str = "2c"
    community: str = "public"
    username: str = ""
    auth_protocol: str = "none"
    auth_key: str | None = None
    priv_protocol: str = "none"
    priv_key: str | None = None


class SnmpReader(Protocol):
    """Reads parts of a device's SNMP data."""

    async def walk(self, oid: str) -> dict[str, SnmpValue]:
        """Return everything below oid, keyed by the rest of the identifier."""

    async def scalar(self, oid: str) -> SnmpValue | None:
        """Return the single value below oid, or None if the device has none."""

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

    async def _next(self, oid: str) -> tuple[str, SnmpValue] | None:
        """Return the object after oid, or None at the end."""
        try:
            if self._target is None:
                self._target = await UdpTransportTarget.create(
                    (self._config.host, self._config.port), timeout=TIMEOUT, retries=RETRIES
                )
            error, status, _, binds = await next_cmd(
                self._engine,
                self._auth,
                self._target,
                ContextData(),
                ObjectType(ObjectIdentity(oid)),
                lookupMib=False,
            )
        except Exception as err:  # pysnmp raises many unrelated types, for example on a bad host name
            raise GwnConnectionError(f"{type(err).__name__}: {err}") from err
        if error:
            if isinstance(error, _AUTH_ERRORS):
                raise GwnAuthError(str(error))
            raise GwnConnectionError(str(error))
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
        while (found := await self._next(current)) and found[0].startswith(prefix):
            name, value = found
            suffix = name[len(prefix) :]
            if suffix in result:
                raise GwnConnectionError(f"The device repeats {name}")
            result[suffix] = value
            current = name
        return result

    async def scalar(self, oid: str) -> SnmpValue | None:
        """Return the single value below oid, or None if the device has none."""
        found = await self._next(oid)
        return found[1] if found and found[0].startswith(f"{oid}.") else None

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


class SnmpBackend(GwnBackend):
    """Reads routers, switches and access points over SNMP."""

    def __init__(self, reader: SnmpReader) -> None:
        """Use the given reader."""
        self._reader = reader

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
            firmware=await self._first_text(oids.GS_FIRMWARE, oids.GS_AP_FIRMWARE),
            serial=await self._first_text(oids.GS_SERIAL),
        )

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
        ticks = _number(await self._reader.scalar(oids.HR_SYSTEM_UPTIME))
        if ticks is None:
            ticks = _number(await self._reader.scalar(oids.SYS_UPTIME))
        return DeviceStatus(
            uptime_seconds=None if ticks is None else ticks / 100,
            ports=await self._read_ports(),
        )

    async def _read_ports(self) -> dict[str, PortStatus]:
        walk = self._reader.walk
        descriptions = await walk(oids.IF_DESCR)
        names = await walk(oids.IF_NAME)
        types = await walk(oids.IF_TYPE)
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
            name = text(names.get(index)) or text(descriptions.get(index)) or f"Interface {index}"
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
            )
        for name, port in ports.items():
            # A GWN7003 lists its ports as eth0.1, eth0.2 ... below an eth0 that is always up without a speed.
            if port.link and port.speed_mbps == 0 and any(key.startswith(f"{name}.") for key in ports):
                addresses = await walk(oids.IF_PHYS_ADDRESS)
                macs = {key: format_mac(addresses.get(index)) for key, index in indexes.items()}
                return _number_sockets(ports, macs, name)
        return ports

    def close(self) -> None:
        """Release the connection."""
        self._reader.close()
