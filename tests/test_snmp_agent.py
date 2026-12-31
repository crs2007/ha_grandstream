# SPDX-FileCopyrightText: 2027 Sharon (crs2007)
# SPDX-License-Identifier: MIT
"""The SNMP client against a real SNMP service (net-snmp), if it is installed."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
import os
from pathlib import Path
import shutil
import socket
import sys

import pytest

from custom_components.grandstream.backends import oids
from custom_components.grandstream.backends.base import GwnAuthError, GwnConnectionError, GwnWriteError
from custom_components.grandstream.backends.snmp import PysnmpReader, SnmpBackend, SnmpConfig

SNMPD = shutil.which("snmpd", path="/usr/sbin:/usr/bin:/sbin:/bin")
pytestmark = [
    pytest.mark.skipif(SNMPD is None, reason="snmpd is not installed"),
    pytest.mark.usefixtures("socket_enabled"),
]


@pytest.fixture
async def port(tmp_path: Path) -> AsyncGenerator[int]:
    """Start an SNMP service that only this computer can reach."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        number = probe.getsockname()[1]
    config = tmp_path / "snmpd.conf"
    config.write_text(
        f"agentaddress udp:127.0.0.1:{number}\n"
        f"[snmp] persistentDir {tmp_path}\n"
        "rocommunity example-secret\n"
        "sysDescr GWN test\n"
        "sysName test-device\n"
        "createUser reader SHA example-key AES example-key2\n"
        "rouser reader authpriv\n"
        "rwcommunity example-writer\n"
        "createUser writer SHA example-key AES example-key2\n"
        "rwuser writer authpriv\n"
        "createUser norights SHA example-key AES example-key2\n"
    )
    assert SNMPD
    process = await asyncio.create_subprocess_exec(SNMPD, "-f", "-Ln", "-C", "-c", str(config))
    try:
        await asyncio.sleep(1)
        assert process.returncode is None
        yield number
    finally:
        process.terminate()
        await process.wait()


async def _reader(**config: object) -> PysnmpReader:
    return await asyncio.get_running_loop().run_in_executor(
        None,
        lambda: PysnmpReader(SnmpConfig("127.0.0.1", **config)),  # type: ignore[arg-type]
    )


V3 = {"version": "3", "username": "reader", "auth_protocol": "sha", "priv_protocol": "aes"}


@pytest.mark.parametrize(
    "config",
    [
        {"version": "1", "community": "example-secret"},
        {"version": "2c", "community": "example-secret"},
        {**V3, "auth_key": "example-key", "priv_key": "example-key2"},
    ],
    ids=["v1", "v2c", "v3"],
)
async def test_read(port: int, config: dict) -> None:
    """All versions return typed values and stop at the end of a table and of all data."""
    reader = await _reader(port=port, **config)
    try:
        assert await reader.scalar(oids.SYS_DESCR) == b"GWN test"
        assert isinstance(await reader.scalar(oids.SYS_OBJECT_ID), str)
        assert isinstance(await reader.scalar(oids.SYS_UPTIME), int)
        assert await reader.scalar(oids.GS_MODEL) is None
        assert await reader.walk("1.3.9") == {}
        load = await reader.walk("1.3.6.1.4.1.2021.10.1")
        assert isinstance(load["6.1"], bytes)  # a decimal number in an Opaque value
        names = await reader.walk(oids.IF_DESCR)
        assert b"lo" in names.values()
        status = await SnmpBackend(reader).async_get_status()
        assert status.ports["lo"].link in (True, None)
        assert status.uptime_seconds
        system = await SnmpBackend(reader).async_get_system()
        assert system.memory_total and system.memory_available
        assert system.memory_total >= system.memory_available
    finally:
        reader.close()


@pytest.mark.parametrize(
    ("config", "error"),
    [
        ({**V3, "username": "stranger", "auth_key": "example-key", "priv_key": "example-key2"}, GwnAuthError),
        ({**V3, "auth_key": "wrong-key-1", "priv_key": "example-key2"}, GwnAuthError),
        ({**V3, "username": "norights", "auth_key": "example-key", "priv_key": "example-key2"}, GwnAuthError),
        ({"version": "2c", "community": "wrong"}, GwnConnectionError),
    ],
    ids=["unknown user", "wrong key", "no read rights", "wrong community"],
)
async def test_rejected(port: int, config: dict, error: type[Exception], monkeypatch: pytest.MonkeyPatch) -> None:
    """Wrong credentials are told apart where the protocol allows it."""
    monkeypatch.setattr("custom_components.grandstream.backends.snmp.TIMEOUT", 1)
    monkeypatch.setattr("custom_components.grandstream.backends.snmp.RETRIES", 0)
    reader = await _reader(port=port, **config)
    try:
        with pytest.raises(error):
            await reader.scalar(oids.SYS_DESCR)
    finally:
        reader.close()


@pytest.mark.parametrize(("community", "code"), [("example-secret", 0), ("wrong", 1)])
async def test_probe_command(port: int, community: str, code: int) -> None:
    """The recorder runs from the command line, reaches the last subtree and exits cleanly."""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-B",
        str(Path(__file__).parent.parent / "scripts" / "probe.py"),
        "127.0.0.1",
        f"--port={port}",
        env={**os.environ, "GS_COMMUNITY": community},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    output, errors = (stream.decode() for stream in await process.communicate())
    assert process.returncode == code, errors
    assert "Traceback" not in errors
    assert ("# Grandstream: 0 values" in output) is (code == 0)
    assert "test-device" not in output
    assert "example-secret" not in output


async def test_bad_host() -> None:
    """A name that does not exist is a connection error, not a crash."""
    reader = await asyncio.get_running_loop().run_in_executor(None, PysnmpReader, SnmpConfig("device.invalid"))
    try:
        with pytest.raises(GwnConnectionError):
            await reader.scalar(oids.SYS_DESCR)
    finally:
        reader.close()


KEYS = {"auth_key": "example-key", "priv_key": "example-key2"}
# net-snmp does not change interfaces. snmpEnableAuthenTraps is also a number that is 1 or 2.
SETTING = "1.3.6.1.2.1.11.30.0"


@pytest.mark.parametrize(
    ("config", "allowed"),
    [
        ({"version": "1", "community": "example-writer"}, True),
        ({"version": "2c", "community": "example-writer"}, True),
        ({"version": "1", "community": "example-secret", "write_community": "example-writer"}, True),
        ({"version": "2c", "community": "example-secret", "write_community": "example-writer"}, True),
        ({**V3, **KEYS, "username": "writer"}, True),
        ({"version": "1", "community": "example-secret"}, False),
        ({"version": "2c", "community": "example-secret"}, False),
        ({**V3, **KEYS}, False),
    ],
    ids=["v1", "v2c", "v1 separate", "v2c separate", "v3", "v1 read-only", "v2c read-only", "v3 read-only"],
)
async def test_write(port: int, config: dict, allowed: bool) -> None:
    """A change arrives, and a user without write rights is told so."""
    reader = await _reader(port=port, **config)
    try:
        before = await reader.get(SETTING)
        assert before in (1, 2)
        if allowed:
            for value in (1, 2):
                await reader.write(SETTING, value)
                assert await reader.get(SETTING) == value
        else:
            with pytest.raises(GwnWriteError):
                await reader.write(SETTING, 1 if before == 2 else 2)
            assert await reader.get(SETTING) == before
        assert await reader.get("1.3.9.1.0") is None
    finally:
        reader.close()
