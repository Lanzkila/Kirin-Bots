# AniList and MyAnimeList runtime

## AniList feed and discovery

The runtime is registered with the Pycord Gateway and stores the legacy guilds.<guildId>.anime data under advanced.json. It polls Japanese, non-adult airing schedules every 60 seconds and checks the previous 48 hours for late/recovered episodes. A schedule ID is checkpointed after the Discord send succeeds; known final episodes remove the matching server or personal subscription. Server subscriptions and per-user reminders are persisted independently.

| Command | Purpose |
|---|---|
| /anilist | Show the server feed channel, role and selected anime subscriptions. |
| /anilist setchannel / /anilist removechannel | Configure or disable the server feed channel. |
| /anilist setrole / /anilist removerole | Configure or remove the optional role mention. |
| /anilist add <id> / /anilist remove <id> | Subscribe or unsubscribe a Japanese non-adult anime by AniList ID. |
| /anilist clear | Clear server subscriptions; an empty list means all eligible Japanese anime. |
| /anilist test | Send a test airing card without changing the feed checkpoint. |
| /anilist follow <id> / /anilist unfollow <id> | Add or remove a personal reminder to the current text channel. |
| /anilist mylist | Show personal reminders in the server. |
| /anilist seasonal [season] [year] | Browse seasonal anime with page controls. |
| /anilist schedule [season] [year] | Browse the season airing schedule; day labels use Asia/Kuala_Lumpur. |
| /anilist studio <name> | Search an animation studio and its popular anime. |
| /anilist manga <name> | Search manga metadata and synopsis. |
| /anilist staff <name> | Search staff/seiyuu and popular works. |
| /anilist trending [type] | Browse trending Anime or Manga. |

Feed cards only allow the intended role or user mention. API calls have a 15-second timeout and a 4 MiB response cap. Anime IDs and user/channel IDs are validated before persistence.

## MyAnimeList News

MAL News polls https://myanimelist.net/rss/news.xml every 10 minutes. The first successful poll stores the newest GUID/timestamp as a baseline and does not replay the old feed. Later polls catch up articles no older than 48 hours, send in chronological order and update guilds.<guildId>.malNews after every successful send.

| Command | Purpose |
|---|---|
| /malnews | Show the configured news channel, ping role and checkpoint state. |
| /malnews setchannel / /malnews removechannel | Configure or disable the RSS destination. |
| /malnews setrole / /malnews removerole | Configure or remove the optional role mention. |
| /malnews test | Send the newest RSS item without changing the delivery checkpoint. |

RSS XML is size-limited and rejects DTD/entity declarations. Article enrichment only accepts numeric myanimelist.net/news/<id> URLs, has a short timeout and bounded cache, and falls back to RSS tags if article HTML is unavailable.

## Lifecycle and acceptance

The poller starts on Gateway READY, survives Gateway RESUMED without creating a duplicate task, isolates AniList and MAL source failures, and is cancelled during bot shutdown. The JSON state shape is compatible with the Node runtime's advanced.json guild properties.

Automated tests cover GraphQL mapping/filters, RSS parsing and namespace content, date sorting, cache behavior, subscription normalization, duplicate prevention, first-run baseline, checkpoint progression, mention restrictions, poller shutdown and command registration.

Live guild acceptance remains open for real AniList/MAL API responses, Discord embed rendering, role/user mention permissions, channel deletion/recovery and restart behavior. Do not mark this integration DONE until those checks pass.