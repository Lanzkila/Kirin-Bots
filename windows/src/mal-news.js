const Parser = require('rss-parser');
const { createHash } = require('node:crypto');
const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, EmbedBuilder, MessageFlags,
  ModalBuilder, TextDisplayBuilder
} = require('discord.js');
const db = require('./advanced-store');
const errorLog = require('./error-log');
const sync = require('./mal-news-sync');
const crossPlatformSync = require('./cross-platform-sync');

const FEED = 'https://myanimelist.net/rss/news.xml';
const FETCH_TIMEOUT_MS = 15_000;
const CATCHUP_WINDOW_MS = 48 * 60 * 60_000;
const ARTICLE_TIMEOUT_MS = 3500;
const INFO_PREFIX = 'mal_news';
const INFO_TTL_MS = 6 * 60 * 60_000;
const CACHE_LIMIT = 300;
const infoCache = new Map();
const tagCache = new Map();
const pendingTags = new Map();
// News tag groups and colours from MyAnimeList's news page, not anime list statuses.
const TAG_GROUPS = {
  1: { name: 'Anime', emoji: '🔴', color: 0xBE3A47, tags: ['New Anime', 'Preview', 'Broadcast', 'English Dub', 'BD DVD', 'More Info', 'Screening'] },
  2: { name: 'Manga', emoji: '🟡', color: 0xEEB438, tags: ['Adapts Manga', 'Light Novels', 'New Manga', 'Series End', 'Hiatus', 'Special Chapter', 'Adapts Novel'] },
  3: { name: 'People', emoji: '🟢', color: 0x3CBB32, tags: ['Seiyuu', 'Mangaka', 'Life Event', 'Staff', 'Interview'] },
  4: { name: 'Music', emoji: '🔵', color: 0x3E5EA6, tags: ['Musician', 'New CD', 'OP ED'] },
  5: { name: 'Events', emoji: '🟣', color: 0xBF3F93, tags: ['Anime Expo', 'Exhibition', 'Interest', 'Manga Awards', 'Live', 'Anime Awards', 'People Awards', 'Otakon', 'Anime Festival Asia', 'Comiket', 'Wonder Festival', 'Japan Expo', 'AnimeJapan', 'Machi Asobi', 'Anime NYC', 'Sakura-con', 'Anime Central', 'SMASH', 'NYCC', 'Jump Festa', 'AOF'] },
  6: { name: 'Industry', emoji: '⚪', color: 0x787878, tags: ['Anime Sales', 'Licenses', 'Manga Sales', 'Music Sales', 'Light Novel Sales', 'First Volume Sales', 'Live Action', 'Magazines', 'Companies', 'KonoSugoi', 'Yearly Rankings', 'Crowdfunding', 'Editorial'] }
};
const TAG_NAMES = new Map(Object.entries(TAG_GROUPS).flatMap(([group, value]) => value.tags.map(name => [name.toLowerCase(), Number(group)])));
const parser = new Parser({ customFields: { item: [['media:thumbnail', 'thumbnail']] } });

function settings(guildId) {
  const g = db.guild(guildId);
  const state = g.malNews ||= { channelId: null, roleId: null, lastGuid: null, lastSeenAt: null, syncDirty: false, syncPending: {} };
  if (state.lastSeenAt === undefined) state.lastSeenAt = null;
  if (state.syncDirty === undefined) state.syncDirty = false;
  if (!state.syncPending || typeof state.syncPending !== 'object') state.syncPending = {};
  return state;
}

function clean(value = '') {
  let text = String(value ?? '').replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/gi, ' ');
  for (let pass = 0; pass < 2; pass++) text = text.replace(/&(#x[0-9a-f]+|#\d+|amp|quot|apos|lt|gt|nbsp|ndash|mdash|hellip);/gi, (entity, key) => {
    if (key[0] === '#') {
      const point = key[1].toLowerCase() === 'x' ? parseInt(key.slice(2), 16) : Number(key.slice(1));
      return point > 0 && point <= 0x10ffff && !(point >= 0xd800 && point <= 0xdfff) ? String.fromCodePoint(point) : '';
    }
    return { amp: '&', quot: '"', apos: "'", lt: '<', gt: '>', nbsp: ' ', ndash: '–', mdash: '—', hellip: '…' }[key.toLowerCase()] || entity;
  });
  return text.replace(/<[^>]+>/g, ' ').replace(/[\u0000-\u001f]/g, ' ').replace(/\s+/g, ' ').trim();
}

function crop(value, limit) {
  const text = String(value ?? '');
  return text.length <= limit ? text : text.slice(0, limit - 1).replace(/[\uD800-\uDBFF]$/, '').replace(/\\$/, '') + '…';
}

function safe(value, limit = 1000) {
  return crop(clean(value).replace(/@/g, '@\u200b').replace(/([\\`*_{}\[\]()<>#+\-.!|~])/g, '\\$1'), limit);
}

function webUrl(value) {
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && url.href.length <= 2048 ? url.href : null;
  } catch { return null; }
}

function articleUrl(value) {
  try {
    const url = new URL(value);
    const id = url.pathname.match(/^\/news\/(\d+)\/?$/)?.[1];
    return ['http:', 'https:'].includes(url.protocol) && ['myanimelist.net', 'www.myanimelist.net'].includes(url.hostname) && !url.username && !url.password && id ? `https://myanimelist.net/news/${id}` : null;
  } catch { return null; }
}

function newsLink(item) { return articleUrl(item.link) || articleUrl(item.guid) || 'https://myanimelist.net/news'; }
function infoKey(link) { return createHash('sha256').update(link).digest('hex').slice(0, 20); }

function remember(cache, key, data, ttl = INFO_TTL_MS) {
  cache.delete(key); cache.set(key, { data, until: Date.now() + ttl });
  while (cache.size > CACHE_LIMIT) cache.delete(cache.keys().next().value);
  return data;
}

function recalled(cache, key) {
  const entry = cache.get(key);
  if (entry && Date.now() < entry.until) return entry.data;
  cache.delete(key); return null;
}

function tagsOf(values) {
  const input = Array.isArray(values) ? values : values ? [values] : [];
  const result = [], seen = new Set();
  for (const value of input) {
    const name = crop(clean(typeof value === 'string' ? value : value?.name || value?._ || value?.term), 80);
    const key = name.toLowerCase();
    if (!name || seen.has(key)) continue;
    const explicit = Number(value?.group);
    const group = TAG_GROUPS[explicit] ? explicit : TAG_NAMES.get(key) || (/^(spring|summer|fall|winter) \d{4}$/i.test(name) ? 1 : 0);
    seen.add(key); result.push({ name, group });
    if (result.length >= 12) break;
  }
  return result;
}

function tagText(tags) {
  return tags.map(tag => `${TAG_GROUPS[tag.group]?.emoji || '🏷️'} ${safe(tag.name, 120)}`).join(' · ');
}

function articleTags(html) {
  // Restrict parsing to the article's own tags; the sidebar has unrelated trending tags.
  const block = String(html).match(/<(?:div|p)\b[^>]*class\s*=\s*(["'])tags\1[^>]*>([\s\S]*?)<\/(?:div|p)>/i)?.[2];
  if (!block) return [];
  const tags = [];
  for (const match of block.matchAll(/<a\b([^>]*)>([\s\S]*?)<\/a>/gi)) {
    const classes = match[1].match(/\bclass\s*=\s*(["'])(.*?)\1/i)?.[2] || '';
    const group = classes.match(/(?:^|\s)tag-color([1-6])(?:\s|$)/)?.[1];
    tags.push({ name: clean(match[2]), group: Number(group || 0) });
  }
  return tagsOf(tags);
}

async function enrich(item) {
  const supplied = tagsOf(item.tags || item.categories);
  if (supplied.length) return { ...item, tags: supplied };
  const link = articleUrl(item.link) || articleUrl(item.guid);
  if (!link) return { ...item, tags: [] };
  const cached = recalled(tagCache, link);
  if (cached) return { ...item, tags: cached };
  if (!pendingTags.has(link)) {
    const request = (async () => {
      try {
        const response = await fetch(link, {
          signal: AbortSignal.timeout(ARTICLE_TIMEOUT_MS),
          headers: { accept: 'text/html', 'user-agent': 'KirinDiscordBot/2.x (MyAnimeList RSS reader)' }
        });
        if (!response.ok) throw new Error('MAL article unavailable');
        const tags = articleTags(await response.text());
        return remember(tagCache, link, tags, tags.length ? 24 * 60 * 60_000 : 2 * 60_000);
      } catch {
        // RSS delivery still succeeds if the optional tag lookup is unavailable.
        return remember(tagCache, link, [], 2 * 60_000);
      }
    })();
    pendingTags.set(link, request);
  }
  try { return { ...item, tags: await pendingTags.get(link) }; }
  finally { pendingTags.delete(link); }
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

async function loadNews() {
  return sync.sharedFeed(latest);
}

function thumbnailUrl(item) {
  return webUrl(typeof item.thumbnail === 'string' ? item.thumbnail : item.thumbnail?.url || item.thumbnail?.$?.url);
}

function card(item, test = false) {
  const link = newsLink(item);
  const description = clean(item.contentSnippet || item.content || item.description);
  const title = clean(item.title || 'Berita anime terbaru');
  const tags = tagsOf(item.tags || item.categories);
  const group = tags.map(tag => TAG_GROUPS[tag.group]).find(Boolean);
  const key = infoKey(link);
  remember(infoCache, key, { title: crop(title, 1000), description: crop(description, 12_000), tags, link, published: itemTime(item) });
  const labels = tagText(tags);
  const embed = new EmbedBuilder()
    .setColor(group?.color || 0x2E51A2)
    .setAuthor({ name: test ? 'MyAnimeList News • TEST' : 'MyAnimeList News' })
    .setTitle(crop(title, 256))
    .setURL(link)
    .setDescription(`${safe(description || 'Buka artikel untuk membaca berita penuh.', 320)}${labels ? `\n\n${crop(labels, 600)}` : ''}`)
    .setFooter({ text: `MyAnimeList · ${group?.name || 'RSS News'}` });

  const date = Date.parse(item.pubDate || item.isoDate);
  if (Number.isFinite(date)) embed.setTimestamp(date);

  const thumbnail = thumbnailUrl(item);
  if (thumbnail) embed.setThumbnail(thumbnail);

  return {
    embeds: [embed],
    components: [new ActionRowBuilder().addComponents(
      new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('Baca di MAL').setURL(link),
      new ButtonBuilder().setStyle(ButtonStyle.Secondary).setEmoji('ℹ️').setCustomId(`${INFO_PREFIX}:info:${key}`)
    )]
  };
}

function infoModal(info, userId) {
  const date = info.published != null ? `<t:${Math.floor(info.published / 1000)}:F>` : 'Tidak diketahui';
  const blocks = [
    `### ${safe(info.title, 300)}\n**Sumber** · MyAnimeList News\n**Diterbitkan** · ${date}`,
    `**Tags**\n${crop(tagText(info.tags) || 'Tag tidak tersedia.', 700)}`,
    `**Ringkasan feed**\n${safe(info.description || 'Buka sumber untuk membaca berita penuh.', 2400)}`,
    `[Baca berita di MyAnimeList](${info.link})`
  ];
  const modal = new ModalBuilder().setCustomId(`${INFO_PREFIX}:modal:${userId}`).setTitle('Maklumat berita');
  let remaining = 3900;
  for (const block of blocks) {
    if (remaining <= 0) break;
    const content = crop(block, remaining);
    modal.addTextDisplayComponents(new TextDisplayBuilder().setContent(content));
    remaining -= content.length;
  }
  return modal;
}

function infoFromCard(embed, link) {
  const parts = String(embed.description || '').split('\n\n');
  const tags = parts.length > 1 ? parts.at(-1).split(' · ').flatMap(label => {
    const match = label.match(/^(🔴|🟡|🟢|🔵|🟣|⚪|🏷️)\s+(.+)$/u);
    if (!match) return [];
    const group = Object.entries(TAG_GROUPS).find(([, value]) => value.emoji === match[1])?.[0] || 0;
    return [{ name: match[2].replace(/\\([\\`*_{}\[\]()<>#+\-.!|~])/g, '$1'), group }];
  }) : [];
  if (tags.length) parts.pop();
  return {
    title: embed.title || 'MyAnimeList News', link,
    description: parts.join('\n\n').replace(/\\([\\`*_{}\[\]()<>#+\-.!|~])/g, '$1'), tags: tagsOf(tags),
    published: Number.isFinite(Date.parse(embed.timestamp)) ? Date.parse(embed.timestamp) : null
  };
}

async function component(i) {
  const customId = String(i.customId || '');
  if (!customId.startsWith(`${INFO_PREFIX}:`)) return false;
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  if (!i.inGuild()) { await reply('❌ Gunakan kad ini dalam server.'); return true; }
  if (i.isModalSubmit()) {
    if (customId !== `${INFO_PREFIX}:modal:${i.user.id}`) await reply('❌ Popup ini bukan untuk pengguna ini.');
    else await i.deferUpdate();
    return true;
  }
  const match = customId.match(/^mal_news:info:([a-f0-9]{20})$/);
  if (!i.isButton() || !match || i.message?.author?.id !== i.client.user.id) {
    await reply('❌ Kawalan ini bukan daripada kad Kirin.'); return true;
  }
  const embed = i.message.embeds?.[0];
  const link = articleUrl(embed?.url) || (embed?.url === 'https://myanimelist.net/news' ? embed.url : null);
  if (!link || infoKey(link) !== match[1]) { await reply('❌ Pautan kad ini tidak dapat dibaca.'); return true; }
  // Old cards remain usable after a restart, using the metadata already visible on the message.
  const info = recalled(infoCache, match[1]) || infoFromCard(embed, link);
  await i.showModal(infoModal(info, i.user.id));
  return true;
}

async function interaction(i) {
  const s = settings(i.guildId);
  const sub = i.options.getSubcommand();
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral });

  if (sub === 'setchannel') {
    s.channelId = i.options.getChannel('channel', true).id;
    db.write();
    const synced = await sync.saveGuild(db, i.guildId, s, { channelId: s.channelId });
    return reply('✅ Channel berita MyAnimeList disimpan.' + (synced ? ' Cloud Sync dikemas kini.' : ' Sync cloud akan dicuba semula apabila tersedia.'));
  }
  if (sub === 'removechannel') {
    s.channelId = null;
    db.write();
    const synced = await sync.saveGuild(db, i.guildId, s, { channelId: null });
    return reply('✅ Berita MyAnimeList dimatikan.' + (synced ? ' Cloud Sync dikemas kini.' : ' Sync cloud akan dicuba semula apabila tersedia.'));
  }
  if (sub === 'setrole') {
    s.roleId = i.options.getRole('role', true).id;
    db.write();
    const synced = await sync.saveGuild(db, i.guildId, s, { roleId: s.roleId });
    return reply('✅ Role ping berita disimpan.' + (synced ? ' Cloud Sync dikemas kini.' : ' Sync cloud akan dicuba semula apabila tersedia.'));
  }
  if (sub === 'removerole') {
    s.roleId = null;
    db.write();
    const synced = await sync.saveGuild(db, i.guildId, s, { roleId: null });
    return reply('✅ Role ping berita dibuang.' + (synced ? ' Cloud Sync dikemas kini.' : ' Sync cloud akan dicuba semula apabila tersedia.'));
  }
  if (sub === 'sync') {
    await i.deferReply({ flags: MessageFlags.Ephemeral });
    const dataResult = await crossPlatformSync.syncAll(i.client);
    const result = await sync.syncNow(db);
    if (!result.configured) return i.editReply('⚠️ Cloud Sync belum dikonfigurasi. Isi KIRIN_SYNC_URL dan KIRIN_SYNC_TOKEN dalam .env Windows.');
    const errors = dataResult.errors?.length ? ' · Ralat data: **' + dataResult.errors.length + '**' : '';
    const loadedAt = result.fetchedAt ? `<t:${Math.floor(result.fetchedAt / 1000)}:R>` : 'belum ada snapshot';
    return i.editReply('✅ Cloud Sync selesai. Data server: **' + (dataResult.synced || 0) + '** · MAL News server: **' + result.synced + '** · Snapshot: **' + loadedAt + '** · Artikel: **' + (result.feedCount || 0) + '**' + errors + '.');
  }
  if (sub === 'status') {
    return reply(`**Channel:** ${s.channelId ? `<#${s.channelId}>` : 'belum ditetapkan'}\n**Role:** ${s.roleId ? `<@&${s.roleId}>` : 'tiada'}\n**Artikel terakhir:** ${s.lastGuid ? 'sudah direkod' : 'belum direkod'}`);
  }

  if (!s.channelId) return reply('❌ Tetapkan channel dahulu dengan `/malnews setchannel`.');

  await i.deferReply({ flags: MessageFlags.Ephemeral });
  const channel = i.guild.channels.cache.get(s.channelId);
  if (!channel?.isTextBased()) return i.editReply('❌ Channel tersimpan tidak dijumpai. Tetapkan semula.');

  const shared = await loadNews();
  const newest = shared.items[0];
  const item = newest && await enrich(newest);
  if (!item) return i.editReply('❌ Feed MyAnimeList kosong buat masa ini.');

  await channel.send({
    content: s.roleId ? `<@&${s.roleId}>` : undefined,
    allowedMentions: { parse: [], roles: s.roleId ? [s.roleId] : [] },
    ...card(item, true)
  });
  return i.editReply('✅ Kad berita ujian dihantar.');
}

let polling = false;
let lastLocalPollAt = 0;
async function poll(client) {
  if (polling) return;
  polling = true;

  try {
    const cloudEnabled = sync.isConfigured();
    if (!cloudEnabled && Date.now() - lastLocalPollAt < 10 * 60_000) return;
    if (!cloudEnabled) lastLocalPollAt = Date.now();
    if (cloudEnabled) await sync.syncGuilds(db);
    const guilds = Object.entries(db.read().guilds).filter(([, g]) => g.malNews?.channelId);
    if (!guilds.length) return;

    const shared = await loadNews();
    const items = shared.items;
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
      if ((!s.lastGuid && !s.lastSeenAt) || s.lastGuid === 'baseline_pending') {
        s.lastGuid = newestId;
        s.lastSeenAt = newestTime || Date.now();
        db.write();
        await sync.updateCursor(db, guildId, s);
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
          ...card(await enrich(item))
        });
        s.lastGuid = itemId(item);
        s.lastSeenAt = itemTime(item) || Date.now();
        db.write();
        await sync.updateCursor(db, guildId, s);
        await wait(750);
      }

      if (!fresh.length && s.lastGuid !== newestId) {
        // Semua item yang belum dilihat sudah melebihi 48 jam: jangan hantar kemudian.
        s.lastGuid = newestId;
        s.lastSeenAt = newestTime || Date.now();
        db.write();
        await sync.updateCursor(db, guildId, s);
      }
    }
  } catch (error) {
    console.error('MAL news:', error.message);
    for (const guildId of Object.keys(db.read().guilds)) errorLog.report(guildId, 'MAL news poll', error).catch(() => {});
  } finally {
    polling = false;
  }
}

module.exports = { interaction, poll, card, latest, itemId, thumbnailUrl, component };

