# Kirin Bots — Windows Python

Status: **WIP — core logic port only; Discord runtime is not ready.**

This folder is an isolated Python implementation of the Windows bot. It does not replace `windows/`, and it is not yet connected to `desktop/`. The existing Node.js bot remains the working runtime and the Desktop app continues to package that runtime.

## What is ported now

- YouTube / YouTube Music playlist URL detection, including exclusion of generated Mix/radio IDs.
- Playlist metadata normalization into the existing queue track shape. Valid entries retain their original order and intentional duplicates; private, deleted, and malformed entries are skipped.
- Presence activity validation, saved-config normalization, Chat Activity mapping, temporary activity durations, and the existing activity-priority rules.

These are Python translations of stable domain rules. They do not import or execute the JavaScript modules.

## Dedicated automation

- CI: [Windows Python CI](../.github/workflows/windows-python.yml) validates Python 3.11, 3.12 and 3.13 only.
- Auto changelog: [Windows Python Changelog](../.github/workflows/changelog-windows-python.yml) writes to [CHANGELOG.md](CHANGELOG.md).
- Neither workflow runs the Node.js Windows bot tests or updates `windows/CHANGELOG.md`.

## What is not ready

There is no Discord client, login entry point, command registration, voice player, queue/session runtime, persistent store adapter, or Desktop control bridge in this folder yet. Do not use this folder as a replacement bot or change the Desktop runtime to point at it.

The exact port/rewrite boundary is documented in [`docs/porting-matrix.md`](docs/porting-matrix.md). Work status is tracked in [`docs/roadmap.txt`](docs/roadmap.txt).

## Run the core tests

From this directory, with Python 3.11 or newer:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

No third-party Python packages are required for the current core tests.

## Migration rule

Keep `windows/` unchanged while this port is developed. Port one bounded feature at a time, preserve its data contract and expected behavior, add Python tests, and only consider runtime parity after the Discord, voice, storage, backup, and Desktop integration layers have been implemented and verified separately.
