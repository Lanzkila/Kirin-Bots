# Node.js → Python Module Map

Python uses `snake_case` for module filenames while preserving the Node.js feature names. The Python port also keeps implementation layers (`runtime/`, `services/`, `storage/`, `core/` and `backup/`) separate; one Node.js file can therefore map to several focused Python modules.

| Node.js module | Python module(s) |
|---|---|
| `adult-commands.js`, `adult.js`, `adult-publisher.js` | `runtime/publishers.py`, `core/publisher_policy.py` |
| `adult-link-preview.js` | `core/publisher_policy.py` |
| `advanced.js` | `runtime/advanced.py`, `runtime/legacy_notify.py`, `services/notification_feed.py` |
| `feeds/*` | `runtime/feeds/{common,manager,poller,delivery,subscriptions}.py`, `services/feeds/registry.py`, `services/feeds/shared/`, `services/feeds/{youtube,twitch,github,tiktok,instagram,bluesky,mastodon,medium,tumblr,substack,rss}/` |

| `advanced-store.js` | `storage/advanced_store.py` |
| `anilist.js` | `runtime/anilist.py`, `services/anilist.py` |
| `anilist-feed.js` | `services/anime_discovery.py` |
| `anime-cards.js`, `anime-compare.js`, `anime-tools.js` | `runtime/anime_tools.py`, `core/anime_data.py` |
| `auto-link-publisher.js` | `runtime/auto_link_publisher.py` |
| `commands.js` | `runtime/commands.py` |
| `community.js` | `runtime/community.py`, `storage/feature_store.py` |
| `deploy-commands.js`, `index.js` | `runtime/discord_client.py`, `runtime/cli.py` |
| `error-log.js` | `runtime/error_log.py` |
| `feature-commands.js` | `runtime/feature_commands.py` |
| `feature-store.js` | `storage/feature_store.py` |
| `full-backup.js` | `backup/windows_adapter.py`, `backup/registry.py` |
| `health-watch.js` | `runtime/health_watch.py` |
| `help.js` | `runtime/help.py` |
| `kirin-backup-cli.js` | `backup/cli.py` |
| `kirin-backup.js` | `backup/core.py`, `backup/manifest.py`, `backup/checksum.py`, `backup/zip_archive.py` |
| `l4d2-commands.js`, `l4d2.js` | `runtime/publishers.py` |
| `level-rewards.js` | `runtime/level_rewards.py`, `core/level_rewards.py` |
| `mal-news.js` | `services/mal_news.py` |
| `music-colors.js` | `core/music_colors.py` |
| `music-lyrics.js` | `core/music_lyrics.py`, `services/music_lyrics.py` |
| `music-panel.js` | `runtime/music_panel.py` |
| `music-playlist.js` | `core/youtube_playlist.py`, `runtime/music_queue.py` |
| `music-store.js` | `storage/music_store.py` |
| `music.js` | `runtime/music_commands.py`, `runtime/music_player.py`, `runtime/music_queue.py`, `services/yt_dlp.py` |
| `notification-center.js` | `runtime/notification_center.py`, `storage/notification_store.py` |
| `notification-feed.js` | `services/notification_feed.py`, `storage/notification_feed_store.py` |
| `prefix.js` | `core/prefix.py` |
| `presence.js` | `runtime/presence.py`, `core/presence_policy.py` |
| `rank-card.js` | `runtime/rank_card.py` |
| `runtime-lock.js` | `runtime_lock.py` |
| `social.js` | `services/social_sources.py` (legacy YouTube/Twitch/GitHub client reused by the unified `/notify` manager) |
| `store.js` | `storage/json_store.py` |
| `system.js` | `runtime/system.py` |
| `telegram-bridge.js` | `runtime/telegram_bridge.py`, `services/telegram_api.py`, `storage/telegram_store.py` |
| `video.js` | `runtime/video.py` |

## Naming rules

- Feature-facing Python modules use the Node.js basename converted to `snake_case`: for example, `system.js` → `system.py` and `rank-card.js` → `rank_card.py`.
- Helper modules keep descriptive names where they do not have a direct Node.js counterpart.
- Shared storage modules remain in `storage/`; `storage/json_store.py` is deliberately kept as the common JSON engine used by several subsystems.
- Music source and module paths are unchanged while the live Music test is in progress.
