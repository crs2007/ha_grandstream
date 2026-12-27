#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""Record what a device offers over SNMP, with private data replaced.

Needs only Python 3.12+ and "pip install pysnmp cryptography". It reads and never writes to the device.

    python scripts/probe.py 192.0.2.1 > my-device.txt

The community or SNMPv3 keys are asked for, or read from GS_COMMUNITY, GS_AUTH_KEY and
GS_PRIV_KEY, so that they do not end up in the shell history.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Iterable
from getpass import getpass
import ipaddress
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "custom_components" / "grandstream"))

from backends import oids  # noqa: E402
from backends.base import GwnError  # noqa: E402
from backends.snmp import AUTH_PROTOCOLS, PRIV_PROTOCOLS, PysnmpReader, SnmpConfig, SnmpValue  # noqa: E402

# Address tables (ARP, routes, learned MACs) are left out on purpose: they list the whole home.
SUBTREES = {
    "system": "1.3.6.1.2.1.1",
    "interfaces": "1.3.6.1.2.1.2",
    "interface names and 64-bit counters": "1.3.6.1.2.1.31.1.1",
    "bridge address": oids.DOT1D_BASE_BRIDGE_ADDRESS,
    "host uptime": oids.HR_SYSTEM_UPTIME,
    "PoE": "1.3.6.1.2.1.105",
    "temperature and other sensors": "1.3.6.1.2.1.99",
    "CPU and memory": "1.3.6.1.4.1.2021",
    "Grandstream": oids.GRANDSTREAM,
}

# Only text of these objects is kept. All other text is replaced, so that an unknown object
# that holds a password or a name can't slip through.
KEEP_FIRMWARE = (oids.GS_FIRMWARE, oids.GS_AP_FIRMWARE)
KEEP_TEXT = (oids.IF_DESCR, oids.IF_NAME, oids.GS_MODEL, oids.GS_AP_MODEL, *KEEP_FIRMWARE)
_HARMLESS = re.compile(r"-?\d{1,5}(\.\d{1,3})?\s?(%|dBm|GHz|MHz|Mbps)?", re.IGNORECASE)
# Looks like an IP address. Grandstream numbers start with 1; anything else is masked.
_FIRMWARE = re.compile(r"1(\.\d{1,3}){3}")
_MAC = re.compile(r"\b[0-9a-f]{2}([:-][0-9a-f]{2}){5}\b", re.IGNORECASE)
_IP = re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")


class Redactor:
    """Replaces private values; the same value always gets the same replacement."""

    def __init__(self) -> None:
        """Start without known values."""
        self._macs: dict[bytes, int] = {}
        self._ips: dict[str, int] = {}
        self._texts: dict[str, int] = {}
        self._rows: dict[str, int] = {}

    @staticmethod
    def _number(known: dict, value: object) -> int:
        return known.setdefault(value, len(known) + 1)

    def mac(self, raw: bytes) -> bytes:
        """Return a documentation MAC address (RFC 7042); empty ones stay."""
        if raw in (b"\x00" * 6, b"\xff" * 6):
            return raw
        return bytes.fromhex("00005e0053") + bytes([self._number(self._macs, raw) % 256])

    def ip(self, value: str) -> str:
        """Return a documentation address (RFC 5737); empty ones and masks stay."""
        if value in ("0.0.0.0", "127.0.0.1") or value.startswith("255."):  # noqa: S104
            return value
        return f"192.0.2.{self._number(self._ips, value) % 256}"

    def oid(self, oid: str) -> str:
        """Hide addresses and names that a vendor table uses as row numbers."""
        prefix = f"{oids.GRANDSTREAM}."
        if not oid.startswith(prefix):
            return oid
        arcs = oid[len(prefix) :].split(".")
        try:
            private = ipaddress.ip_address(".".join(arcs[-4:])).is_private and len(arcs) > 4
        except ValueError:
            private = False
        if len(arcs) <= 8 and not private and all(int(arc) < 100 for arc in arcs[4:]):
            return oid
        keep = min(6, len(arcs) - 1) if not private else min(6, len(arcs) - 4)
        return f"{prefix}{'.'.join(arcs[:keep])}.{self._number(self._rows, '.'.join(arcs[keep:]))}"

    def value(self, oid: str, value: SnmpValue) -> str:
        """Return the printable, private-data-free form of a value."""
        if isinstance(value, int):
            return f"INT: {value}"
        if isinstance(value, str):
            if _IP.fullmatch(value):
                return f"IP: {self.ip(value)}"
            return f"OID: {value}"
        if not value:
            return "TEXT: "
        text = value.rstrip(b"\x00").decode("utf-8", "replace")
        if oid.removesuffix(".0") in KEEP_FIRMWARE and _FIRMWARE.fullmatch(text):
            return f"TEXT: {text}"
        if any(oid.startswith(f"{kept}.") for kept in KEEP_TEXT) and text.isprintable():
            return f"TEXT: {self._clean(text)}"
        if len(value) == 6:
            return f"HEX: {self.mac(value).hex()}"
        if _MAC.fullmatch(text) or _IP.fullmatch(text) or _HARMLESS.fullmatch(text):
            return f"TEXT: {self._clean(text)}"
        if oid.startswith(f"{oids.SYS_DESCR}."):
            words = [word for word in ("Grandstream", "GWN", "Linux") if word.lower() in text.lower()]
            return f"TEXT: {' '.join(words)} (shortened)"
        return f"TEXT: text-{self._number(self._texts, text)} ({len(value)} bytes)"

    def _clean(self, text: str) -> str:
        text = _MAC.sub(lambda found: self.mac(bytes.fromhex(re.sub("[:-]", "", found[0]))).hex(":").upper(), text)
        return _IP.sub(lambda found: self.ip(found[0]), text)


def render(values: Iterable[tuple[str, SnmpValue]], redactor: Redactor) -> list[str]:
    """Return one line per value."""
    return [f"{redactor.oid(oid)} = {redactor.value(oid, value)}" for oid, value in values]


def _secret(variable: str, prompt: str) -> str:
    return os.environ.get(variable) or getpass(f"{prompt}: ")


def _config(arguments: argparse.Namespace) -> SnmpConfig:
    if arguments.version != "3":
        return SnmpConfig(
            arguments.host, arguments.port, arguments.version, community=_secret("GS_COMMUNITY", "Read community")
        )
    return SnmpConfig(
        arguments.host,
        arguments.port,
        "3",
        username=arguments.user,
        auth_protocol=arguments.auth,
        auth_key=None if arguments.auth == "none" else _secret("GS_AUTH_KEY", "Authentication key"),
        priv_protocol=arguments.priv,
        priv_key=None if arguments.priv == "none" else _secret("GS_PRIV_KEY", "Encryption key"),
    )


async def _record(reader: PysnmpReader) -> int:
    redactor = Redactor()
    total = 0
    for name, subtree in SUBTREES.items():
        try:
            found = await reader.walk(subtree)
        except GwnError as err:
            # Not the message itself: it can contain the address.
            print(f"# {name}: failed ({type(err).__name__})", flush=True)
            print(f"{name}: {err}", file=sys.stderr)
            if not total:
                return 1
            continue
        total += len(found)
        print(f"# {name}: {len(found)} values")
        print("\n".join(render(((f"{subtree}.{rest}", value) for rest, value in found.items()), redactor)), flush=True)
    return 0


async def _run(reader: PysnmpReader) -> int:
    try:
        return await _record(reader)
    finally:
        reader.close()  # needs the running event loop


def main() -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description="Record a sanitized SNMP walk of a Grandstream device.")
    parser.add_argument("host")
    parser.add_argument("--port", type=int, default=161)
    parser.add_argument("--version", choices=("1", "2c", "3"), default="2c")
    parser.add_argument("--user", default="", help="SNMPv3 user name")
    parser.add_argument("--auth", choices=tuple(AUTH_PROTOCOLS), default="sha")
    parser.add_argument("--priv", choices=tuple(PRIV_PROTOCOLS), default="aes")
    result = asyncio.run(_run(PysnmpReader(_config(parser.parse_args()))))
    print("Read the output before you share it.", file=sys.stderr)
    return result


if __name__ == "__main__":
    sys.exit(main())
