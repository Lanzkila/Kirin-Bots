# Windows Node.js source structure

The Node.js bot keeps `src/index.js` as its single runtime entry point. Feature modules live in folders grouped by responsibility.

| Folder | Responsibility |
| --- | --- |
| `commands/` | Slash-command registry, deployment, help and prefix routing |
| `core/` | Runtime lock, health checks, logging, presence, settings and system status |
| `storage/` | JSON-backed stores shared by feature modules |
| `music/` | Music playback orchestration, player panels, playlists, lyrics and styling |
| `radio/` | Kirin Radio station management, stream process and panel |
| `anime/` | AniList commands, anime cards, comparison and anime utilities |
| `media/` | YouTube and general video workflows |
| `notifications/` | Notification scheduling, configuration and delivery |
| `feeds/` | Social and MyAnimeList feed polling |
| `integrations/` | External service bridges, including Telegram |
| `community/` | Server community features, leveling rewards and rank cards |
| `adult/` | Adult-category commands, link preview and publishing |
| `l4d2/` | Left 4 Dead 2 publishing commands and cards |
| `backup/` | Full backup, KirinBackup and its CLI |
| `publishers/` | Automatic link classification and publishing |
| `features/` | Cross-cutting advanced message, voice and interaction features |
| `utility/` | Utility commands and converters |

Data files remain in the existing `data/` directory. Moving source modules must not move user data or change the data-file format.

Run `npm run check` to syntax-check every JavaScript file under `src/`, including nested feature folders. Run `npm test` for the existing regression suite.
