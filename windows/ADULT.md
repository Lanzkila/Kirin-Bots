# Adult Collection Link Publisher

Kirin-Bots creates a custom embed when a supported Adult source URL is pasted into a Discord channel marked Age-Restricted (18+).

## Automatic link-post categories

Only these three Adult source groups are auto-published from a pasted link:

- **Cosplay:** \`cosplaytele.com\` — the Telegram channel \`@cosplaytele2\` is only where links are discovered. Copy the actual website URL from a Telegram post and paste that URL into Discord.
- **Manga:** \`hentainexus.com\` and \`hentaifox.com\`.
- **Hentai Anime:** \`hentaimama.io\`, \`hentaimama.com\` and \`oppai.stream\`.

The shared preview resolver follows safe redirects within the supported source domains, reads Open Graph and Twitter Card metadata, and resolves relative image paths against the final page URL. It reads the page title, description and preview image without downloading or mirroring the media. If a source blocks metadata access or does not publish an image tag, the bot falls back to a text card and source button.

Links from other Adult domains are not auto-published. This keeps automatic posting limited to the three configured source groups above.

## Manual /adult commands

The manual publisher remains available in the same Age-Restricted channel:

- /adult cosplay
- /adult manga
- /adult video

These commands keep their manually entered title, description and category details. For links on the three supported source groups, the bot now fills the preview image from page metadata when no image attachment is supplied. A manually attached image always takes priority. For other video/source domains, attach an image manually because automatic metadata fetching is intentionally restricted to the supported domains.

## Safety and permissions

Adult links are only processed when posted in a Discord channel that Discord marks as Age-Restricted (18+). The bot needs View Channel, Send Messages and Embed Links. The manual /adult commands also require the post destination to be Age-Restricted.

Keep posts and links lawful, consensual, properly credited, and compliant with Discord's rules and the laws applicable to the server.

## Extending supported sites

Additional domains can be added to the allowlist in src/auto-link-publisher.js and src/adult-link-preview.js. Add them to both places so classification and metadata fetching remain in sync.
