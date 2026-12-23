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

## Provider catalogue

The provider names are based on Morphe's Music Lyrics registry. Kirin Bots uses its own Node.js request and parsing code; Morphe's Android implementation is a reference, not a copied runtime.

**Direct providers in this Node.js runtime**
- LyricsPlus — TTML endpoint with official host and mirrors.
- LrcRed — ISRC search and song TTML document.
- bLyrics — BetterLyrics TTML endpoint.
- AMLL — search and TTML retrieval API.
- Genius — public search endpoint and song-page lyric containers.

**Providers reached through LiriQo when returned by its response**
- Apple Music, Unison, PetitLyrics, QQ Music, KuGou, Musixmatch, YouTube Music, NetEase Cloud Music, Kuwo and LRCLIB.
- LiriQo may return a different primary provider depending on the title, language, region and available match. The bot respects its selected result only after title/artist validation.

**Not yet integrated as independent Node.js sources**
- Lyricify, SimpMusic, Luna, LunaBeat, YouTube Captions, Spotify, Deezer and Spicy Lyrics.
- These remain outside the direct fallback until their current endpoint requirements can be implemented without relying on an account session or an unverified token.

## Discord presentation

- The panel displays lyric text only; LRC time markers such as `[00:12.34]` are removed before the text is shown.
- Plain-text lyrics are preferred. When a provider returns only synced LRC, its timestamped lines are parsed into clean lyric lines.
- Timestamp metadata remains available internally for provider quality and ordering, but it is not printed beside the lyrics.
- Previous / Next navigate long results within Discord embed limits.
- Refresh bypasses the cached result and performs a new lookup.
- Panels are owner-scoped, expire after 15 minutes, and the in-memory session map is bounded.

Discord messages are not a continuously running lyric overlay. The panel shows readable lyric lines only; the bot does not edit a message every second to imitate an in-app karaoke overlay.

## Translation, romanization and downloads

- Select Bahasa Melayu or English from the lyrics panel to translate the current lyrics.
- Translation uses MyMemory. The source language is inferred from script and a small set of Malay/Indonesian word markers; Latin-script lyrics that cannot be distinguished default to English.
- Lyrics are sent to MyMemory only after a user selects a translation target. The language menu identifies this external transfer. MyMemory's terms state that submitted segments may be retained long-term, so do not translate private or sensitive text. Translation quality is machine-generated and may not preserve poetic meaning. [MyMemory terms](https://mymemory.translated.net/terms-and-conditions).
- Requests are split by lyric paragraph and each segment stays below MyMemory's 500-byte UTF-8 limit. One translation is capped at 4,500 characters and 12 requests; separate verses are never combined into one request. [API specification](https://mymemory.translated.net/doc/spec.php).
- MyMemory's documented lookup quota is 5,000 characters/day anonymously or 50,000 characters/day with a valid `de` email parameter. Set optional `LYRICS_TRANSLATE_EMAIL` in the Windows Node.js environment to identify the application. This is an email address, not an API key; keep personal addresses out of the repository. [Usage limits](https://mymemory.translated.net/doc/usagelimits.php).
- Romanization is local and requires no network request: Japanese Hiragana/Katakana uses Hepburn-style kana conversion, Korean Hangul uses Revised Romanization, and Han-only text is assumed to be Mandarin Pinyin without tone marks. Mixed Japanese text keeps Kanji unchanged and romanizes Kana. Pure Kanji without Kana is ambiguous and may be read as Chinese.
- Download exports the currently displayed view as a `.txt` attachment without LRC timestamps. The file includes the title, artist, provider and view label; the attachment is sent as an ephemeral response.

## Auto Follow

- Lyrics opened from the currently playing Player track start with Auto Follow enabled.
- Manual `/lyrics query` or prefix search starts with Auto Follow disabled; it can be enabled from the panel.
- When the queue advances, the panel looks up the new track asynchronously and replaces its text. A newer track supersedes an older in-flight lookup.
- Auto Follow is owner-scoped and uses the same bounded 15-minute panel sessions. Ephemeral Discord interaction panels remain subject to Discord's interaction-token lifetime.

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
- LiriQo, LRCLIB and MyMemory use bounded request timeouts.
- MyMemory translations use a separate 80-entry LRU cache with a six-hour TTL.
- No external login, cookies, user tokens, or API secrets are required.

## Scope

This implementation changes only \`window-nodejs/\`. Android, Python, Desktop UI and the generic \`/video\` command are not modified. Imported local LRC files and live karaoke overlays are not included.
