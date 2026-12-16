# KirinBots.KirinBackup Core (.kbu)

This directory contains the standalone raw backup-format core. It has no Android, Discord, Tauri, UI, credential-store or application-data dependencies.

## Current responsibility

- Create a .kbu ZIP archive from an explicit list of already-approved JSON stores.
- Validate the universal manifest, scope, canonical paths, SHA-256 checksum list, payload sizes and JSON encoding.
- Reject duplicate entries, path traversal, malformed ZIP records, unsupported compression/encryption and unsafe archive sizes.
- Inspect unknown optional stores as skipped and reject unknown required stores when the caller supplies its supported store registry.
- Return validated store data in memory; the caller remains responsible for staging, safety snapshots, runtime shutdown, atomic apply and rollback.

## API

The module exports createKirinBackup, inspectKirinBackup and readKirinBackup from backup/src.

createKirinBackup accepts sourcePlatform, appVersion, scope, an explicit stores array and an optional fixed timestamp. Each store contains storeId, schemaVersion, required and JSON data.

inspectKirinBackup validates the complete archive without applying data. Pass supportedStoreIds to identify optional stores that this platform does not understand.

readKirinBackup returns only validated stores supported by the receiving platform. It never writes files or changes live data.

The core is intentionally side-effect-free: it does not read application folders, write live data, stop a bot or import credentials. Platform adapters must provide an explicit allowlisted store list.

## Platform use

- Windows NodeJS bot will consume this core through a thin adapter in windows/src.
- Windows Desktop will request backup operations from the existing Windows bot process; it must not bundle a second data engine.
- Android will implement a Kotlin-native adapter against the exact same .kbu contract and shared conformance fixtures. It must not execute or import this NodeJS module.

## Current ZIP capability boundary

The first raw implementation writes and reads ZIP32 DEFLATE archives with conservative size limits. It rejects ZIP64 markers rather than silently misreading them. ZIP64 support is an explicit follow-up before raising the size limits. Encryption is not supported in v1.

## Validation

Run npm test and npm run check from this directory.
