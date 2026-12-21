# KirinBots.KirinBackup Core

This folder is the raw, standalone reference implementation for the universal `.kbu` archive. It is intentionally independent of Android UI, Windows bot commands and Desktop UI.

<details>
<summary>Ownership across the three surfaces</summary>

- **Windows NodeJS bot:** consumes this core as the reference archive engine and supplies a reviewed Windows store adapter.
- **Windows Desktop:** calls backup operations through the existing Windows bot process/control bridge. It must not bundle a second engine or open a second bot runtime.
- **Android:** implements a Kotlin-native adapter against the same manifest, path, checksum and fixture contract. Android must not attempt to execute this NodeJS code.

The portable part is the archive contract and its tests, not one runtime binary shared across Kotlin and NodeJS.

</details>

<details>
<summary>Current core API</summary>

`createKirinBackup(options)` returns a validated ZIP buffer with a `.kbu` contract.

`readKirinBackup(buffer, options)` checks archive structure, manifest, path policy, checksums, payload size and JSON before returning store data.

`createStoreRegistry(definitions)` validates an explicit portable-store registry. This core never scans arbitrary data directories and never chooses files on behalf of a platform adapter.

</details>

<details>
<summary>Safety boundary</summary>

No credentials, tokens, OS-bound secrets, runtime buffers, caches, logs or media are collected by this core. A platform adapter must pass only explicitly reviewed JSON store data. Restore-to-live-files, runtime shutdown, staged application and rollback are intentionally not exposed yet; they follow after the exhaustive store audit and platform-specific transaction design.

</details>

<details>
<summary>Test</summary>

From this directory:

```sh
npm test
npm run check
```

The implementation has no third-party runtime dependencies. The ZIP reader accepts ordinary ZIP and ZIP64 central directories, while the v1 writer emits bounded standard ZIP entries. Archive size limits are deliberate; ZIP64 output can be added without changing the manifest contract when real store sizes require it.

</details>
