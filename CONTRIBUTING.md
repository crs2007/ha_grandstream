# Contributing

Reports from real devices help the most, even "it works on model X".

## Add a device

Run `python scripts/probe.py <host>`, read the output for private data, and attach it to a **Device support** issue. Never post a raw SNMP walk, a community or a key.

## Change the code

1. Fork, then branch from `main`: `feature/…`, `fix/…`, `docs/…` or `device/…`.
2. Use Python 3.14 on Linux, macOS or WSL, and run `pip install -r requirements_test.txt`.
3. Before you push, run:

   ```bash
   ruff check . && ruff format . && mypy custom_components && pytest
   ```

The tests in `tests/test_snmp_agent.py` read from a real SNMP service. They are skipped unless `snmpd` is installed (`apt install snmpd`).

## Pull requests

- One topic each, with tests and a line under `Unreleased` in `CHANGELOG.md`.
- State the model and firmware you tested, or "not tested on hardware".
- Update both `translations/en.json` and `translations/he.json`. If you don't write Hebrew, say so and someone will help.
- Anything that changes a device setting must be off by default, and needs a test on hardware.
- Commit messages start with `feat:`, `fix:`, `docs:` or `ci:`.

## Ground rules for the code

- Entities depend on what a device reports, never on its model name.
- Read SNMP values one after another. GWN devices answer bulk and parallel requests unreliably.
- Grandstream's own objects are optional until a recording confirms them.
- Fixtures contain only documentation addresses. A test checks this.

## Release (maintainer)

1. Set the version in `manifest.json` and add its entry with the date to `CHANGELOG.md`.
2. Merge, then push the tag `v<version>`. The workflow checks that all three match, runs the tests and creates the release.
