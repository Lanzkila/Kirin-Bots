# Kirin Bots Cross-Platform Sync Service

This service provides the shared storage used by the Windows Node.js bot and the Android Kotlin bot. It is designed for the single-bot / personal-server setup.

## Shared data scope

- Shared MyAnimeList News RSS snapshot.
- Shared per-Discord-server snapshots for core settings, moderation warnings, community features, leveling XP/rank, music settings and saved library, AniList, social/RSS feeds, Telegram bridges and notification settings.
- User-wide music favourites and personal anime watchlists, plus Telegram discovery state, retry queue and global update cursor.
- Revision-checked namespaced records with local baselines to reconcile changes made while either platform is offline.
- One renewable MAL News producer lease. Only the platform holding the lease fetches MyAnimeList RSS; the other platform consumes the shared snapshot.
- Secrets and credentials remain local. Active Discord Gateway connections and local media/attachment files are not transferred.

## Deploy

Requires a Cloudflare account, Wrangler and a D1 database.

1. From this folder, run \`npm install\`.
2. Create the D1 database: \`npx wrangler d1 create kirin-bots-sync\`.
3. Copy the returned database ID into \`wrangler.toml\`.
4. Apply the schema: \`npm run db:remote\`.
5. Generate a strong random secret of at least 32 characters. Use the same secret on the Worker and both bot platforms.
6. Set the Worker secret: \`npx wrangler secret put SYNC_API_TOKEN\`.
7. Deploy: \`npm run deploy\`.

7. Create a **GitHub fine-grained personal access token** for the private \`Lanzkila/Kirin-Bots\` repository with **Contents: Read-only** permission.
8. Store that token only as a Cloudflare Worker secret: \`npx wrangler secret put GITHUB_RELEASES_TOKEN\`.
9. Deploy or redeploy the Worker: \`npm run deploy\`.

The deployed Worker URL becomes \`KIRIN_SYNC_URL\`, for example \`https://kirin-bots-sync.<your-subdomain>.workers.dev\`. Do not include \`/v1\` at the end.


## Private application update proxy

The updater uses the same Worker URL and \`SYNC_API_TOKEN\` already configured for Cloud Sync. Because the Kirin-Bots GitHub repository is private, the Worker reads GitHub releases with its server-side \`GITHUB_RELEASES_TOKEN\` secret and never exposes that token to clients.

- Android requests \`GET /v1/app-updates/android\`; Windows requests \`GET /v1/app-updates/windows\`.
- The Worker returns only the latest non-draft, non-prerelease release for the matching platform tag (\`vMAJOR.MINOR.PATCH\` for Android and \`desktop-vMAJOR.MINOR.PATCH\` for Windows).
- Asset downloads go through \`/v1/app-updates/{platform}/releases/{tag}/assets/{assetId}\`. The Worker verifies that the requested asset belongs to that exact stable release, then returns a short-lived GitHub download redirect.
- The client verifies the downloaded checksum before Android opens Package Installer or Windows starts the NSIS update process.

For the fine-grained GitHub token, grant access to this repository only and keep repository contents permission read-only. If the Worker secret is missing or has insufficient permissions, the app update check returns an error; it will not fall back to embedding a GitHub token in the app.

## Windows

Add these values to the Windows bot's local \`.env\` file:

\`\`\`dotenv
KIRIN_SYNC_URL=https://kirin-bots-sync.<your-subdomain>.workers.dev
KIRIN_SYNC_TOKEN=replace-with-the-same-32-plus-character-secret
\`\`\`

Do not commit the token. The existing desktop \`.env\` importer keeps non-Discord integration keys in the local AppData copy.

## Android

Open **Settings → Cloud Sync**, enter the same Worker URL and token, save them, keep Auto Sync enabled and use **Sync Now** for an immediate settings pull/push. The token is encrypted with Android Keystore.

Both platforms also provide \`/malnews sync\` in Discord. The command synchronizes saved bot data and MAL News metadata; it does not force a new RSS request while an existing snapshot is available.

## Producer / consumer behavior

- A bot process renews its producer lease while it is polling.
- The lease holder fetches RSS only when the shared snapshot is older than 10 minutes or does not exist.
- It writes the fetched articles and timestamp to D1.
- A non-holder reads the current snapshot and does not fetch RSS again, even if the snapshot is old while the active producer still owns the lease.
- When the producer goes offline, the lease expires after at most 3 minutes. The other platform can acquire it, fetch the next snapshot and publish it. When the previous platform returns, it reads that new snapshot first.
- Per-server \`lastGuid\` / \`lastSeenAt\` cursors are stored in D1 and merged monotonically to avoid replaying already-acknowledged articles.

## Failure behavior

When sync is configured but the Worker is unreachable, MAL News pauses rather than independently fetching RSS on both platforms. This fail-closed behavior is intentional: it avoids creating divergent feeds or duplicate delivery during a cloud outage. When sync is not configured at all, the original local-only RSS behavior remains available.

Never store the Discord bot token, Telegram token, Gemini key or Twitch credentials in this service. The service token is a separate sync credential.
