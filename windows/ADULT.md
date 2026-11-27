# Adult Collection Publisher

Kirin-Bots includes a manual publisher for a dedicated Discord age-restricted channel. It provides three separate embed layouts:

- /adult cosplay — cosplay post with character, cosplayer, source credit, preview image and source link.
- /adult manga — manga post with author, artist, genre, chapter/volume, cover and source link.
- /adult video — video post with creator, category, duration, thumbnail and video link.

## Channel safety

Run the command directly inside the intended Discord channel. The publisher refuses to post unless that channel is marked Age-Restricted (18+) by Discord. It does not accept a different destination channel, which helps avoid accidentally sending adult-section posts into a general channel.

The command is limited to members with Manage Server permission. The bot needs View Channel, Send Messages and Embed Links.

## Manual workflow

The server moderator supplies the title, description, optional metadata, image attachment and link when running the relevant command. The bot formats those details into a larger vertical embed with its own accent color and a link button. It does not scrape websites, download media, or automatically collect content.

Keep posts and links lawful, consensual, properly credited, and compliant with Discord's rules and the laws applicable to the server.
