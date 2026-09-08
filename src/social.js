const Parser = require('rss-parser');
const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, EmbedBuilder, MessageFlags
} = require('discord.js');
const db = require('./advanced-store');
const errorLog = require('./error-log');

const parser = new Parser();
const COLORS = { youtube: 0xFF0000, twitch: 0x9146FF, github: 0x24292F };
const CATCHUP_WINDOW_MS = 48 * 60 * 60_000;
function wait(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }

function sources(guildId) {
  const g = db.guild(guildId);
  return g.social ||= [];
}

function clean(value = '') {
  return value.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

function parseLink(input) {
  let url;
  try { url = new URL(input.trim()); } catch { throw new Error('Masukkan link penuh yang bermula dengan https://'); }
  const host = url.hostname.toLowerCase().replace(/^www\./, '');
  if (host === 'youtube.com' || host === 'm.youtube.com' || host === 'youtu.be') return { type: 'youtube', url: url.href };
  if (host === 'twitch.tv' || host.endsWith('.twitch.tv')) {
    const login = url.pathname.split('/').filter(Boolean)[0]?.toLowerCase();
    if (!login || ['directory','downloads','jobs','p'].includes(login)) throw new Error('Link profil Twitch tidak sah.');
    return { type: 'twitch', source: login, url: `https://www.twitch.tv/${login}` };
  }
  if (host === 'github.com') {
    const parts = url.pathname.split('/').filter(Boolean);
    if (parts.length < 2) throw new Error('Masukkan link repository GitHub, bukan link profil sahaja.');
    return { type: 'github', source: `${parts[0]}/${parts[1].replace(/\.git$/i,'')}`, url: `https://github.com/${parts[0]}/${parts[1].replace(/\.git$/i,'')}` };
  }
  throw new Error('Link itu bukan YouTube, Twitch, atau GitHub.');
}

async function resolveYouTube(url) {
  const parsed = new URL(url);
  const direct = parsed.pathname.match(/^\/channel\/(UC[\w-]+)/)?.[1];
  if (direct) return direct;
  const response = await fetch(url, { headers: { 'user-agent': 'Mozilla/5.0' } });
  if (!response.ok) throw new Error('Channel YouTube tidak dapat dibuka.');
  const html = await response.text();
  const id = html.match(/"channelId":"(UC[\w-]+)"/)?.[1]
    || html.match(/<meta itemprop="channelId" content="(UC[\w-]+)"/)?.[1];
  if (!id) throw new Error('Channel ID YouTube tidak dapat dikesan daripada link itu.');
  return id;
}

async function youtubeItems(channelId) {
  const feed = await parser.parseURL(`https://www.youtube.com/feeds/videos.xml?channel_id=${encodeURIComponent(channelId)}`);
  if (!feed.items?.length) throw new Error('Feed YouTube kosong.');
  return feed.items.map(item => {
    const videoId = item.id?.split(':').pop() || item.link?.match(/[?&]v=([^&]+)/)?.[1];
    return {
      key: item.id || item.guid || item.link,
      title: item.title,
      author: item.author || feed.title,
      link: item.link,
      date: item.pubDate || item.isoDate,
      image: videoId ? `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg` : null
    };
  });
}

async function githubItems(repo) {
  const feed = await parser.parseURL(`https://github.com/${repo}/releases.atom`);
  if (!feed.items?.length) throw new Error('Repository itu belum mempunyai release.');
  return feed.items.map(item => ({
    key: item.id || item.guid || item.link,
    title: item.title,
    author: repo,
    link: item.link,
    date: item.pubDate || item.isoDate,
    description: clean(item.contentSnippet || item.content).slice(0, 700)
  }));
}

let twitchToken = { value: null, until: 0 };
async function twitchLive(login) {
  if (!process.env.TWITCH_CLIENT_ID || !process.env.TWITCH_CLIENT_SECRET) throw new Error('Isi TWITCH_CLIENT_ID dan TWITCH_CLIENT_SECRET dalam .env dahulu.');
  if (!twitchToken.value || Date.now() >= twitchToken.until) {
    const url = new URL('https://id.twitch.tv/oauth2/token');
    url.search = new URLSearchParams({ client_id: process.env.TWITCH_CLIENT_ID, client_secret: process.env.TWITCH_CLIENT_SECRET, grant_type: 'client_credentials' });
    const response = await fetch(url, { method: 'POST' });
    const body = await response.json();
    if (!response.ok) throw new Error(body.message || 'Token Twitch gagal.');
    twitchToken = { value: body.access_token, until: Date.now() + (body.expires_in - 60) * 1000 };
  }
  const response = await fetch(`https://api.twitch.tv/helix/streams?user_login=${encodeURIComponent(login)}`, {
    headers: { 'Client-Id': process.env.TWITCH_CLIENT_ID, Authorization: `Bearer ${twitchToken.value}` }
  });
  if (!response.ok) throw new Error('Twitch API gagal.');
  const live = (await response.json()).data?.[0];
  if (!live) return null;
  return {
    key: live.id,
    title: live.title,
    author: live.user_name,
    link: `https://www.twitch.tv/${login}`,
    date: live.started_at,
    description: `${live.game_name || 'Streaming'} • ${live.viewer_count} penonton`,
    image: live.thumbnail_url?.replace('{width}', '1280').replace('{height}', '720') + `?t=${Date.now()}`
  };
}

async function getItems(source) {
  if (source.type === 'youtube') return youtubeItems(source.source);
  if (source.type === 'github') return githubItems(source.source);
  const live = await twitchLive(source.source);
  return live ? [live] : [];
}

function itemTime(item) {
  const value = Date.parse(item?.date);
  return Number.isFinite(value) ? value : null;
}

function unseenItems(source, items) {
  if (!items.length || !source.lastKey) return [];
  const cutoff = Date.now() - CATCHUP_WINDOW_MS;
  const position = items.findIndex(item => item.key === source.lastKey);
  const candidates = position >= 0
    ? items.slice(0, position)
    : items.filter(item => {
      const published = itemTime(item);
      return published !== null && (!source.lastSeenAt || published > source.lastSeenAt);
    });

  return candidates
    .filter(item => {
      const published = itemTime(item);
      return published !== null && published >= cutoff;
    })
    .reverse();
}

function message(source, item, test = false) {
  const labels = { youtube: 'YouTube Upload', twitch: 'Twitch LIVE', github: 'GitHub Release' };
  const embed = new EmbedBuilder()
    .setColor(COLORS[source.type])
    .setAuthor({ name: `${labels[source.type]}${test ? ' • TEST' : ''}` })
    .setTitle((item.title || 'Kemas kini baru').slice(0, 256))
    .setURL(item.link)
    .setDescription((item.description || `Kemas kini baru daripada **${item.author || source.source}**.`).slice(0, 1000))
    .setFooter({ text: source.type === 'youtube' ? 'Boleh dimainkan melalui preview Discord di bawah' : 'Notifikasi sosial Kirin Bot' });
  const date = Date.parse(item.date);
  if (Number.isFinite(date)) embed.setTimestamp(date);
  if (item.image) embed.setImage(item.image);
  const label = source.type === 'youtube' ? 'Tonton Video' : source.type === 'twitch' ? 'Tonton LIVE' : 'Buka Release';
  const content = [source.roleId ? `<@&${source.roleId}>` : null, source.type !== 'github' ? item.link : null].filter(Boolean).join('\n') || undefined;
  return {
    content,
    embeds: [embed],
    components: [new ActionRowBuilder().addComponents(new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(label).setURL(item.link))]
  };
}

async function interaction(i) {
  const list = sources(i.guildId);
  const sub = i.options.getSubcommand();
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral });
  if (sub === 'list') {
    const rows = list.map((x, n) => `${n + 1}. **${x.type.toUpperCase()}** — ${x.url} → <#${x.channelId}>${x.roleId ? ` • <@&${x.roleId}>` : ''}`);
    return reply(rows.join('\n').slice(0, 1900) || 'Tiada sumber sosial.');
  }
  const id = sub === 'remove' || sub === 'test' ? i.options.getInteger('id', true) - 1 : -1;
  if (sub === 'remove') {
    if (!list[id]) return reply('❌ ID tidak dijumpai.');
    list.splice(id, 1); db.write();
    return reply('✅ Sumber sosial dibuang.');
  }
  if (sub === 'test') {
    const source = list[id];
    if (!source) return reply('❌ ID tidak dijumpai.');
    await i.deferReply({ flags: MessageFlags.Ephemeral });
    const item = (await getItems(source))[0];
    if (!item) return i.editReply('ℹ️ Channel Twitch itu sedang offline, jadi tiada kad LIVE untuk diuji.');
    const channel = i.guild.channels.cache.get(source.channelId);
    if (!channel?.isTextBased()) return i.editReply('❌ Channel tujuan tidak dijumpai.');
    await channel.send(message(source, item, true));
    return i.editReply('✅ Notifikasi ujian dihantar.');
  }
  await i.deferReply({ flags: MessageFlags.Ephemeral });
  const parsed = parseLink(i.options.getString('link', true));
  if (parsed.type === 'youtube') {
    parsed.source = await resolveYouTube(parsed.url);
    parsed.url = `https://www.youtube.com/channel/${parsed.source}`;
  }
  const duplicate = list.some(x => x.type === parsed.type && x.source.toLowerCase() === parsed.source.toLowerCase());
  if (duplicate) return i.editReply('❌ Sumber itu sudah ditambah.');
  const source = { ...parsed, channelId: i.options.getChannel('channel', true).id, roleId: i.options.getRole('role')?.id || null, lastKey: null, lastSeenAt: null, lastCheckedAt: null, lastError: null };
  const item = (await getItems(source))[0];
  source.lastKey = item?.key || null;
  source.lastSeenAt = item?.date && Number.isFinite(Date.parse(item.date)) ? Date.parse(item.date) : Date.now();
  list.push(source); db.write();
  return i.editReply(`✅ **${source.type.toUpperCase()}** berjaya ditambah. Kandungan lama direkod tanpa dihantar.`);
}

let polling = false;
async function poll(client) {
  if (polling) return;
  polling = true;
  try {
    for (const [guildId, g] of Object.entries(db.read().guilds)) {
      for (const source of g.social || []) {
        try {
          const items = await getItems(source);
          source.lastCheckedAt = Date.now();
          source.lastError = null;
          db.write();
          if (!items.length) {
            if (source.type === 'twitch') {
              source.lastKey = 'offline';
              source.lastSeenAt = Date.now();
              db.write();
            }
            continue;
          }

          const newest = items[0];
          const newestTime = itemTime(newest);
          let unseen = [];

          if (!source.lastKey) {
            // Sumber baru / data lama tanpa checkpoint: jadikan item semasa sebagai baseline,
            // jangan membanjiri channel dengan sejarah sebelum sumber ditambah.
            source.lastKey = newest.key;
            source.lastSeenAt = newestTime || Date.now();
            db.write();
            continue;
          }

          if (source.type === 'twitch') {
            const cutoff = Date.now() - CATCHUP_WINDOW_MS;
            const started = newestTime;
            if (source.lastKey !== newest.key && started !== null && started >= cutoff && (!source.lastSeenAt || started > source.lastSeenAt)) {
              unseen = [newest];
            }
          } else {
            unseen = unseenItems(source, items);
          }

          if (!unseen.length) {
            // Kalau item yang terlepas sudah lebih 48 jam, gerakkan checkpoint ke item terbaru
            // supaya ia tidak dicuba semula pada poll berikutnya.
            if (source.lastKey !== newest.key) {
              source.lastKey = newest.key;
              source.lastSeenAt = newestTime || Date.now();
              db.write();
            }
            continue;
          }

          const channel = client.guilds.cache.get(guildId)?.channels.cache.get(source.channelId);
          if (!channel?.isTextBased()) continue;

          for (const item of unseen) {
            await channel.send(message(source, item));
            source.lastKey = item.key;
            source.lastSeenAt = itemTime(item) || Date.now();
            db.write();
            await wait(750);
          }
        } catch (error) {
          source.lastCheckedAt = Date.now();
          source.lastError = String(error.message || error).slice(0, 300);
          db.write();
          console.error(`Social ${source.type} ${source.source}:`, error.message);
          errorLog.report(guildId, `Social poll: ${source.type}`, error, source.source).catch(() => {});
        }
      }
    }
  } finally {
    polling = false;
  }
}

module.exports = { interaction, poll, parseLink, message };
