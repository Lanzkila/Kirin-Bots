# Adult Collection Link Publisher

Kirin-Bots automatically creates a custom embed when a supported Adult source URL is pasted into a Discord channel marked Age-Restricted (18+).

## Automatic embed categories

- **Cosplay:** `cosplaytele.com` — the Telegram channel `@cosplaytele2` is only where links are discovered. Copy the actual website URL from a Telegram post and paste that URL into Discord.
- **Manga:** `hentainexus.com` and `hentaifox.com`.
- **Hentai Anime:** `hentaimama.io`, `hentaimama.com` and `oppai.stream`.

The bot reads public page metadata (title, description and preview image when available). If a site blocks metadata access, it falls back to the URL and a generated title. Each automatic card has its own accent color and a button to open the original source. The bot does not download or mirror media.

## Existing Video publisher — unchanged

The original **Video** feature remains separate and unchanged in `src/adult-publisher.js`, including its `/adult video` command and manually supplied title, description, creator, category, duration and image. The new Hentai Anime auto-embed does not rename, replace or modify that Video feature.

## Safety and permissions

Adult links are only processed when posted in a Discord channel that Discord marks as Age-Restricted (18+). The bot needs View Channel, Send Messages and Embed Links. It will not publish an Adult card in a normal channel.

Keep posts and links lawful, consensual, properly credited, and compliant with Discord's rules and the laws applicable to the server.

## Manual fallback

The existing `/adult cosplay`, `/adult manga` and `/adult video` commands remain available when a post needs manually supplied details or an image. Pasting a supported Cosplay, Manga or Hentai Anime link is the normal automatic workflow.

## Extending supported sites

Additional domains can be added to the allowlist in `src/auto-link-publisher.js`. Use exact source domains so unrelated links are not misclassified.
