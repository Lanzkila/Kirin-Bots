const Parser = require('rss-parser');
const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, EmbedBuilder, MessageFlags
} = require('discord.js');
const db = require('./advanced-store');
const errorLog = require('./error-log');

const FEED = 'https://myanimelist.net/rss/news.xml';
const FETCH_TIMEOUT_MS = 15_000;
const CATCHUP_WINDOW_MS = 24 * 60 * 60_000;
const parser = new Parser({ customFields: { item: [['media:thumbnail', 'thumbnail']] } });

function settings(guildId) {
  const g = db.guild(guildId);
  const state = g.malNews ||= { channelId: null, roleId: null, lastGuid: null, lastSeenAt: null };
  if (state.lastSeenAt === undefined) state.lastSeenAt = null;
  return state;
}

function clean(value = '') {
  return String(value)
    .replace(/<[^>]+>/g, ' ')
    .replace(/&amp;#039;|&#039;|&apos;/g, "'")
    .replace(/&amp;quot;|&quot;/g, '"')
    .replace(/&amp;mdash;|&mdash;/g, '—')
    .replace(/&amp;ndash;|&ndash;/g, '–')
    .replace(/&amp;amp;|&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/\s+/g, ' ')
    .trim();
}

function itemId(item) {
  return item.guid || item.link || `${item.title || ''}:${item.pubDate || item.isoDate || ''}`;
}

async function latest() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(FEED, {
      signal: controller.signal,
      headers: {
        accept: 'application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8',
        'user-agent': 'KirinDiscordBot/2.x (MyAnimeList RSS reader)'
      }
    });
    if (!response.ok) throw new Error(`MyAnimeList RSS gagal (${response.status}).`);
    const xml = await response.text();
    const feed = await parser.parseString(xml);
    return feed.items || [];
  } catch (error) {
    if (error?.name === 'AbortError') throw new Error('MyAnimeList RSS lambat memberi respons.');
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

function itemTime(item) {
  const value = Date.parse(item?.pubDate || item?.isoDate);
  return Number.isFinite(value) ? value : null;
}

function wait(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }

function thumbnailUrl(item) {
  if (typeof item.thumbnail === 'string' && item.thumbnail.startsWith('http')) return item.thumbnail;
  if (item.thumbnail?.url) return item.thumbnail.url;
  if (item.thumbnail?.$?.url) return item.thumbnail.$.url;
  return null;
}

function card(item, test = false) {
  const link = item.link || item.guid || 'https://myanimelist.net/news';
  const description = clean(item.contentSnippet || item.content || item.description);
  const embed = new EmbedBuilder()
    .setColor(0x2E51A2)
    .setAuthor({ name: test ? 'MyAnimeList News • TEST' : 'MyAnimeList News' })
    .setTitle(clean(item.title || 'Berita anime terbaru').slice(0, 256))
    .setURL(link)
    .setDescription((description || 'Buka artikel untuk membaca berita penuh.').slice(0, 1000))
    .setFooter({ text: 'News provided by MyAnimeList' });

  const date = Date.parse(item.pubDate || item.isoDate);
  if (Number.isFinite(date)) embed.setTimestamp(date);

  const thumbnail = thumbnailUrl(item);
  if (thumbnail) embed.setImage(thumbnail);

  return {
    embeds: [embed],
    components: [new ActionRowBuilder().addComponents(
      new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('Baca di MyAnimeList').setURL(link)
    )]
  };
}

async function interaction(i) {
  const s = settings(i.guildId);
  const sub = i.options.getSubcommand();
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral });

  if (sub === 'setchannel') {
    s.channelId = i.options.getChannel('channel', true).id;
    db.write();
    return reply('✅ Channel berita MyAnimeList disimpan. Berita baru diperiksa setiap 10 minit.');
  }
  if (sub === 'removechannel') {
    s.channelId = null;
    db.write();
    return reply('✅ Berita MyAnimeList dimatikan.');
  }
  if (sub === 'setrole') {
    s.roleId = i.options.getRole('role', true).id;
    db.write();
    return reply('✅ Role ping berita disimpan.');
  }
  if (sub === 'removerole') {
    s.roleId = null;
    db.write();
    return reply('✅ Role ping berita dibuang.');
  }
  if (sub === 'status') {
    return reply(`**Channel:** ${s.channelId ? `<#${s.channelId}>` : 'belum ditetapkan'}\n**Role:** ${s.roleId ? `<@&${s.roleId}>` : 'tiada'}\n**Artikel terakhir:** ${s.lastGuid ? 'sudah direkod' : 'belum direkod'}`);
  }

  if (!s.channelId) return reply('❌ Tetapkan channel dahulu dengan `/malnews setchannel`.');

  await i.deferReply({ flags: MessageFlags.Ephemeral });
  const channel = i.guild.channels.cache.get(s.channelId);
  if (!channel?.isTextBased()) return i.editReply('❌ Channel tersimpan tidak dijumpai. Tetapkan semula.');

  const item = (await latest())[0];
  if (!item) return i.editReply('❌ Feed MyAnimeList kosong buat masa ini.');

  await channel.send({
    content: s.roleId ? `<@&${s.roleId}>` : undefined,
    allowedMentions: { parse: [], roles: s.roleId ? [s.roleId] : [] },
    ...card(item, true)
  });
  return i.editReply('✅ Kad berita ujian dihantar.');
}

let polling = false;
async function poll(client) {
  if (polling) return;
  polling = true;

  try {
    const guilds = Object.entries(db.read().guilds).filter(([, g]) => g.malNews?.channelId);
    if (!guilds.length) return;

    const items = await latest();
    if (!items.length) return;

    const cutoff = Date.now() - CATCHUP_WINDOW_MS;

    for (const [guildId] of guilds) {
      const s = settings(guildId);
      const newest = items[0];
      const newestId = itemId(newest);
      const newestTime = itemTime(newest);
      const channel = client.guilds.cache.get(guildId)?.channels.cache.get(s.channelId);
      if (!channel?.isTextBased()) continue;

      // Kali pertama channel MAL News diaktifkan: rekod item semasa sebagai baseline
      // tanpa menghantar sejarah sebelum konfigurasi dibuat.
      if (!s.lastGuid && !s.lastSeenAt) {
        s.lastGuid = newestId;
        s.lastSeenAt = newestTime || Date.now();
        db.write();
        continue;
      }

      const position = s.lastGuid ? items.findIndex(x => itemId(x) === s.lastGuid) : -1;
      if (!s.lastSeenAt && position >= 0) {
        s.lastSeenAt = itemTime(items[position]);
        db.write();
      }

      let candidates;
      if (position >= 0) {
        candidates = items.slice(0, position);
      } else if (s.lastSeenAt) {
        candidates = items.filter(item => {
          const published = itemTime(item);
          return published !== null && published > s.lastSeenAt;
        });
      } else {
        // Migrasi data lama yang hanya mempunyai lastGuid tetapi item itu sudah keluar dari RSS.
        candidates = items;
      }

      const fresh = candidates
        .filter(item => {
          const published = itemTime(item);
          return published !== null && published >= cutoff;
        })
        .reverse();

      for (const item of fresh) {
        await channel.send({
          content: s.roleId ? `<@&${s.roleId}>` : undefined,
          allowedMentions: { parse: [], roles: s.roleId ? [s.roleId] : [] },
          ...card(item)
        });
        s.lastGuid = itemId(item);
        s.lastSeenAt = itemTime(item) || Date.now();
        db.write();
        await wait(750);
      }

      if (!fresh.length && s.lastGuid !== newestId) {
        // Semua item yang belum dilihat sudah melebihi 24 jam: jangan hantar kemudian.
        s.lastGuid = newestId;
        s.lastSeenAt = newestTime || Date.now();
        db.write();
      }
    }
  } catch (error) {
    console.error('MAL news:', error.message);
    for (const guildId of Object.keys(db.read().guilds)) errorLog.report(guildId, 'MAL news poll', error).catch(() => {});
  } finally {
    polling = false;
  }
}

module.exports = { interaction, poll, card, latest, itemId, thumbnailUrl };
