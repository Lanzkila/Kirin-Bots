# Node.js Music Lyrics

Windows Node.js Music Lyrics is a provider-backed lyric lookup flow for the Discord Music Player.

## Commands

- \`/lyrics\` — show lyrics for the track currently playing.
- \`/lyrics query:"Song Title - Artist"\` — search without starting playback.
- \`~lyrics\`, \`~lyric\`, \`~lirik\` — current track or manual search.
- Manual search accepts \`Title - Artist\`, \`Title | Artist\`, \`Title — Artist\`, or \`Title by Artist\`.

The title and artist are both required for manual search. This prevents a short or ambiguous title from being treated as a confident match.

The new optional slash-command argument must be registered once with `npm run deploy` from an environment containing `DISCORD_TOKEN` and `CLIENT_ID`. Prefix aliases work after the bot is restarted with the updated source.

## Lookup pipeline

1. LiriQo is queried first. It aggregates several upstream lyric providers and can receive a YouTube video ID when the playing track has a YouTube URL.
2. Candidate results are checked against title and artist identity. Duration contributes to the score when available; timestamped lyrics receive a small quality preference.
3. LRCLIB is the independent fallback. An exact track/artist/album/duration lookup is tried when those fields exist, followed by a title/artist search with local candidate matching.
4. A result that does not meet title and artist thresholds is rejected instead of being shown as a false match.

LiriQo and LRCLIB are the configured sources in this Node.js runtime. Morphe's YouTube Music Lyrics implementation is used as an architectural reference for modular providers, result validation/ranking, and resilient lyric presentation. Its Android bytecode/UI implementation is not copied into this Node.js project.

## Discord presentation

- Synced LRC and plain-text lyrics are stored separately when both are provided.
- The panel defaults to synced timestamps when available.
- Previous / Next navigate long results within Discord embed limits.
- Synced / Plain switches the displayed representation without another network request.
- Refresh bypasses the cached result and performs a new lookup.
- Panels are owner-scoped, expire after 15 minutes, and the in-memory session map is bounded.

Discord messages are not a continuously running lyric overlay. Timestamped lines are displayed with their time markers; the bot does not edit a message every second to imitate an in-app karaoke overlay.

## LRC handling

The parser supports:
- \`[mm:ss.xx]\` and millisecond-style timestamps.
- Multiple timestamps on one lyric line.
- Signed \`[offset:+/-milliseconds]\` metadata.
- Stable timeline ordering and duplicate timestamp/text removal.
- Safe page splitting without exceeding the embed description limit.

## Cache and request safety

- Successful results are cached for 10 minutes.
- Not-found results are cached for 90 seconds.
- Cache entries use LRU eviction with a 300-entry maximum.
- Concurrent requests for the same track share one in-flight lookup.
- The next queued track is prefetched in the background through a single-worker queue capped at five waiting tracks; duplicate targets share one job.
- LiriQo and LRCLIB use bounded request timeouts.
- No external login, cookies, user tokens, or API secrets are required.

## Scope

This implementation changes only \`window-nodejs/\`. Android, Python, Desktop UI and the generic \`/video\` command are not modified. Translation, romanization, imported local LRC files and live karaoke overlays are not claimed as supported by this version.
