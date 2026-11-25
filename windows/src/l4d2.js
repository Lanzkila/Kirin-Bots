const fs = require('node:fs');
const path = require('node:path');
const { EmbedBuilder, ActionRowBuilder, ButtonBuilder, ButtonStyle, MessageFlags } = require('discord.js');
const db = require('./advanced-store');
const errorLog = require('./error-log');

const APP_ID = 550;
const LOG_POLL_MS = 3000;
const WORKSHOP_POLL_MS = 10 * 60 * 1000;
const logCursors = new Map();
const startedClients = new WeakSet();
const CAMPAIGNS = {
  c1: 'Dead Center', c2: 'Dark Carnival', c3: 'Swamp Fever', c4: 'Hard Rain',
  c5: 'The Parish', c6: 'The Passing', c7: 'The Sacrifice', c8: 'No Mercy',
  c9: 'Crash Course', c10: 'Death Toll', c11: 'Dead Air', c12: 'Blood Harvest',
  c13: 'Cold Stream', c14: 'The Last Stand'
};
const CHAPTERS = {
  hotel: 'Hotel', streets: 'Streets', mall: 'Mall', atrium: 'Atrium',
  highway: 'Highway', fairgrounds: 'Fairgrounds', coaster: 'Coaster', barns: 'Barns', concert: 'Concert',
  planks: 'Plank Country', swamp: 'Swamp', shantytown: 'Shantytown', plantation: 'Plantation',
  milltown_a: 'Milltown', milltown_b: 'Sugar Mill', milltown_c: 'Milltown Escape',
  airport: 'Greenhouse', river: 'Crane', train: 'Construction Site', truckstop: 'Truck Depot',
  terminal: 'Terminal', bridge: 'Bridge', port: 'Port', boat: 'Boat House', warehouse: 'Warehouse',
  river_docks: 'Riverbank', bunker: 'Underground', street: 'Street', town: 'Town', farm: 'Farmhouse',
  woods: 'The Woods', lighthouse: 'The Lighthouse', subway: 'The Subway', sewer: 'The Sewer',
  hospital: 'The Hospital', rooftop: 'The Rooftop', alley: 'The Alleys', truck: 'The Truck Depot',
  garage: 'The Garage'
};

function emptyState() {
  return {
    channelId: null,
    panelMessageId: null,
    logPath: null,
    steamId64: null,
    maps: [],
    workshop: { manualIds: [], items: [], seen: {}, profileInitialized: false, lastPollAt: null, lastError: null }
  };
}
function getState(guildId) {
  const data = db.guild(guildId);
  data.l4d2 ||= emptyState();
  const state = data.l4d2;
  const base = emptyState();
  for (const [key, value] of Object.entries(base)) if (state[key] === undefined || state[key] === null) state[key] = value;
  state.maps = Array.isArray(state.maps) ? state.maps : [];
  state.workshop ||= base.workshop;
  for (const [key, value] of Object.entries(base.workshop)) if (state.workshop[key] === undefined || state.workshop[key] === null) state.workshop[key] = value;
  state.workshop.manualIds = Array.isArray(state.workshop.manualIds) ? state.workshop.manualIds : [];
  state.workshop.items = Array.isArray(state.workshop.items) ? state.workshop.items : [];
  state.workshop.seen ||= {};
  return state;
}
function save() { db.write(); }
function text(value, max = 200) {
  return String(value || '').replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, max);
}
function mapInfo(raw) {
  const map = String(raw || '').trim().toLowerCase();
  const match = /^(c\d+)m\d+_([a-z0-9_-]+)$/.exec(map);
  if (!match) {
    const title = map.replace(/_/g, ' ').replace(/\b\w/g, item => item.toUpperCase());
    return { map, title, campaign: 'Custom / Workshop Map' };
  }
  const campaign = CAMPAIGNS[match[1]] || match[1].toUpperCase();
  const chapter = CHAPTERS[match[2]] || match[2].replace(/_/g, ' ').replace(/\b\w/g, item => item.toUpperCase());
  return { map, title: campaign + ' — ' + chapter, campaign };
}
function parseMapLine(line) {
  const patterns = [
    /\bLoading map\s+["']?([a-z0-9][a-z0-9_-]{1,79})/i,
    /\bChanging map to\s+["']?([a-z0-9][a-z0-9_-]{1,79})/i,
    /\bChangeLevel\s*:\s*(?:Changing level to\s+)?["']?([a-z0-9][a-z0-9_-]{1,79})/i,
    /^\s*changelevel\s+["']?([a-z0-9][a-z0-9_-]{1,79})/i
  ];
  for (const pattern of patterns) {
    const found = pattern.exec(line);
    if (found) return found[1].toLowerCase();
  }
  return null;
}
async function getChannel(client, guildId, channelId) {
  const guild = client.guilds.cache.get(guildId) || await client.guilds.fetch(guildId).catch(() => null);
  if (!guild || !channelId) return null;
  const channel = guild.channels.cache.get(channelId) || await guild.channels.fetch(channelId).catch(() => null);
  return channel?.isTextBased() && typeof channel.send === 'function' ? channel : null;
}
async function sendActivity(client, guildId, payload) {
  const channel = await getChannel(client, guildId, getState(guildId).channelId);
  if (!channel) return false;
  await channel.send(payload);
  return true;
}
function mapEmbed(entry) {
  const info = mapInfo(entry.map);
  return new EmbedBuilder().setColor(0xE67E22)
    .setTitle('Left 4 Dead 2 — Map Started')
    .setDescription('**' + info.title + '**\nMap: ' + info.map)
    .addFields(
      { name: 'Campaign / Type', value: info.campaign, inline: true },
      { name: 'Source', value: entry.source === 'manual' ? 'Manual entry' : 'Local console log', inline: true }
    )
    .setFooter({ text: 'Kirin Bots • L4D2 Activity' })
    .setTimestamp(new Date(entry.playedAt));
}
function workshopUrl(id) {
  return 'https://steamcommunity.com/sharedfiles/filedetails/?id=' + encodeURIComponent(String(id));
}
function workshopItem(raw) {
  const id = String(raw?.publishedfileid || raw?.published_file_id || raw?.id || '').trim();
  if (!/^\d{5,25}$/.test(id)) return null;
  const preview = raw.preview_url || raw.previews?.[0]?.url || null;
  return {
    id,
    title: text(raw.title || ('Workshop item ' + id), 240),
    description: text(raw.short_description || raw.description || '', 250),
    preview: typeof preview === 'string' && /^https?:\/\//i.test(preview) ? preview : null,
    created: Number(raw.time_created || 0),
    updated: Number(raw.time_updated || 0),
    url: workshopUrl(id)
  };
}
function workshopEmbed(item, kind) {
  const title = kind === 'new' ? 'New L4D2 Workshop Upload'
    : kind === 'tracked' ? 'L4D2 Workshop Item Added to Watchlist'
      : 'L4D2 Workshop Item Updated';
  const embed = new EmbedBuilder().setColor(kind === 'new' ? 0x57F287 : 0x5865F2)
    .setTitle(title).setURL(item.url)
    .setDescription('**' + item.title + '**' + (item.description ? '\n' + item.description : ''))
    .addFields(
      { name: 'Published File ID', value: item.id, inline: true },
      { name: 'Last Updated', value: item.updated ? '<t:' + item.updated + ':R>' : 'Unknown', inline: true }
    ).setFooter({ text: 'Steam Workshop • Left 4 Dead 2' }).setTimestamp();
  if (item.preview) embed.setThumbnail(item.preview);
  return embed;
}
function dashboardEmbed(state) {
  const latestMap = state.maps[0];
  const latestItem = state.workshop.items[0];
  const latestMapText = latestMap
    ? '**' + mapInfo(latestMap.map).title + '**\n' + latestMap.map + '\n<t:' + Math.floor(new Date(latestMap.playedAt).getTime() / 1000) + ':R>'
    : 'No map activity recorded yet.';
  const latestWorkshopText = latestItem
    ? '**' + latestItem.title + '**\n[Open Workshop item](' + latestItem.url + ')'
    : 'No Workshop items tracked yet.';
  const logStatus = state.logPath
    ? (fs.existsSync(state.logPath) ? 'Configured — file found' : 'Configured — waiting for file')
    : 'Not configured';
  const embed = new EmbedBuilder().setColor(0x5865F2)
    .setTitle('LEFT 4 DEAD 2 — KIRIN DASHBOARD')
    .setDescription('Local map activity and Steam Workshop feed.')
    .addFields(
      { name: 'Latest Map', value: latestMapText },
      { name: 'Latest Workshop', value: latestWorkshopText },
      { name: 'Maps Recorded', value: String(state.maps.length), inline: true },
      { name: 'Workshop Items', value: String(state.workshop.items.length), inline: true },
      { name: 'Local Console Monitor', value: logStatus, inline: false }
    ).setFooter({ text: 'Kirin Bots • L4D2 • Use the buttons to view history' }).setTimestamp();
  if (latestItem?.preview) embed.setThumbnail(latestItem.preview);
  return embed;
}
function dashboardButtons() {
  return [new ActionRowBuilder().addComponents(
    new ButtonBuilder().setCustomId('l4d2:refresh').setLabel('Refresh').setStyle(ButtonStyle.Primary),
    new ButtonBuilder().setCustomId('l4d2:maps').setLabel('Map History').setStyle(ButtonStyle.Secondary),
    new ButtonBuilder().setCustomId('l4d2:workshop').setLabel('Workshop').setStyle(ButtonStyle.Secondary)
  )];
}
function mapHistoryEmbed(state) {
  const lines = state.maps.slice(0, 15).map((entry, index) => {
    const stamp = Math.floor(new Date(entry.playedAt).getTime() / 1000);
    return '**' + (index + 1) + '. ' + mapInfo(entry.map).title + '**\n' + entry.map + ' • <t:' + stamp + ':R>';
  });
  return new EmbedBuilder().setColor(0xE67E22).setTitle('L4D2 — Recent Map History')
    .setDescription(lines.length ? lines.join('\n\n').slice(0, 4000) : 'No map history recorded yet.')
    .setFooter({ text: 'Showing up to 15 of ' + state.maps.length + ' records' });
}
function workshopListEmbed(state) {
  const lines = state.workshop.items.slice(0, 15).map((item, index) => {
    const updated = item.updated ? ' • <t:' + item.updated + ':R>' : '';
    return '**' + (index + 1) + '. [' + item.title + '](' + item.url + ')**' + updated + '\n' + item.id;
  });
  return new EmbedBuilder().setColor(0x5865F2).setTitle('L4D2 — Workshop Watchlist')
    .setDescription(lines.length ? lines.join('\n\n').slice(0, 4000) : 'No Workshop items tracked yet.')
    .setFooter({ text: 'Showing up to 15 of ' + state.workshop.items.length + ' items' });
}
async function refreshPanel(client, guildId) {
  const state = getState(guildId);
  const channel = await getChannel(client, guildId, state.channelId);
  if (!channel) return false;
  const payload = { embeds: [dashboardEmbed(state)], components: dashboardButtons() };
  if (state.panelMessageId) {
    const existing = await channel.messages.fetch(state.panelMessageId).catch(() => null);
    if (existing) {
      await existing.edit(payload);
      return true;
    }
    state.panelMessageId = null;
  }
  const message = await channel.send(payload);
  state.panelMessageId = message.id;
  save();
  return true;
}
async function recordMap(client, guildId, name, source = 'manual') {
  const map = String(name || '').trim().toLowerCase();
  if (!/^[a-z0-9][a-z0-9_-]{1,79}$/.test(map)) throw new Error('Nama map tidak sah. Contoh: c1m1_hotel');
  const state = getState(guildId);
  const previous = state.maps[0];
  if (previous?.map === map && Date.now() - new Date(previous.playedAt).getTime() < 90_000) return { duplicate: true, entry: previous };
  const entry = { map, source, playedAt: new Date().toISOString() };
  state.maps.unshift(entry);
  state.maps = state.maps.slice(0, 50);
  save();
  await sendActivity(client, guildId, { embeds: [mapEmbed(entry)] }).catch(error => errorLog.report(guildId, 'L4D2 map activity', error).catch(() => {}));
  await refreshPanel(client, guildId).catch(error => errorLog.report(guildId, 'L4D2 panel refresh', error).catch(() => {}));
  return { duplicate: false, entry };
}
function readLog(filePath) {
  let stat;
  try { stat = fs.statSync(filePath); }
  catch {
    if (!logCursors.has(filePath)) logCursors.set(filePath, { offset: 0, carry: '' });
    return '';
  }
  if (!stat.isFile()) return '';
  let cursor = logCursors.get(filePath);
  if (!cursor) {
    logCursors.set(filePath, { offset: stat.size, carry: '' });
    return '';
  }
  if (stat.size < cursor.offset) { cursor.offset = 0; cursor.carry = ''; }
  const length = Math.min(256 * 1024, Math.max(0, stat.size - cursor.offset));
  if (!length) return '';
  const fd = fs.openSync(filePath, 'r');
  let buffer;
  try {
    buffer = Buffer.allocUnsafe(length);
    const read = fs.readSync(fd, buffer, 0, length, cursor.offset);
    cursor.offset += read;
    buffer = buffer.subarray(0, read);
  } finally { fs.closeSync(fd); }
  const lines = (cursor.carry + buffer.toString('utf8')).split(/\r?\n/);
  cursor.carry = lines.pop() || '';
  return lines.join('\n');
}
async function scanLogs(client) {
  const paths = new Map();
  for (const guild of client.guilds.cache.values()) {
    const file = getState(guild.id).logPath;
    if (!file) continue;
    const normalized = path.resolve(file);
    if (!paths.has(normalized)) paths.set(normalized, []);
    paths.get(normalized).push(guild.id);
  }
  for (const [file, guildIds] of paths) {
    let body;
    try { body = readLog(file); }
    catch (error) {
      for (const id of guildIds) errorLog.report(id, 'L4D2 console log reader', error).catch(() => {});
      continue;
    }
    if (!body) continue;
    for (const line of body.split('\n')) {
      const map = parseMapLine(line);
      if (!map) continue;
      for (const id of guildIds) {
        await recordMap(client, id, map, 'local-console').catch(error => errorLog.report(id, 'L4D2 map tracker', error).catch(() => {}));
      }
    }
  }
}
function normalizeLogPath(value) {
  const clean = String(value || '').trim().replace(/^["']|["']$/g, '');
  if (!clean) throw new Error('Masukkan laluan penuh ke console.log.');
  return path.resolve(clean);
}
function parseWorkshopId(value) {
  const input = String(value || '').trim();
  const found = input.match(/(?:[?&](?:id|publishedfileid)=)(\d{5,25})/i) || input.match(/^(\d{5,25})$/);
  if (!found) throw new Error('Masukkan URL Steam Workshop atau Published File ID yang sah.');
  return found[1];
}
function normalizeWorkshop(raw) {
  const id = String(raw?.publishedfileid || raw?.id || '').trim();
  if (!/^\d{5,25}$/.test(id)) return null;
  return {
    id,
    title: text(raw.title || ('Workshop item ' + id), 240),
    description: text(raw.short_description || raw.description || '', 250),
    preview: /^https?:\/\//i.test(raw.preview_url || '') ? raw.preview_url : null,
    created: Number(raw.time_created || 0),
    updated: Number(raw.time_updated || 0),
    url: workshopUrl(id)
  };
}
function rememberWorkshop(state, item) {
  const index = state.workshop.items.findIndex(value => value.id === item.id);
  if (index >= 0) state.workshop.items[index] = { ...state.workshop.items[index], ...item };
  else state.workshop.items.unshift(item);
  state.workshop.items.sort((a, b) => Number(b.updated || b.created || 0) - Number(a.updated || a.created || 0));
  state.workshop.items = state.workshop.items.slice(0, 100);
}
async function steamJson(url, options = {}) {
  const response = await fetch(url, { ...options, signal: AbortSignal.timeout(20_000) });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error('Steam API returned HTTP ' + response.status + '.');
  return payload;
}
async function workshopDetails(ids) {
  const values = [...new Set(ids.map(String))].filter(id => /^\d{5,25}$/.test(id)).slice(0, 100);
  if (!values.length) return [];
  const form = new URLSearchParams({ itemcount: String(values.length) });
  values.forEach((id, index) => form.set('publishedfileids[' + index + ']', id));
  const payload = await steamJson('https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/', {
    method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: form
  });
  return payload.response?.publishedfiledetails || [];
}
async function profileWorkshop(steamId64) {
  if (!process.env.STEAM_API_KEY) throw new Error('STEAM_API_KEY belum diset dalam environment bot.');
  const url = new URL('https://api.steampowered.com/IPublishedFileService/GetUserFiles/v1/');
  url.searchParams.set('key', process.env.STEAM_API_KEY);
  url.searchParams.set('input_json', JSON.stringify({
    steamid: steamId64,
    appid: APP_ID,
    creator_appid: APP_ID,
    page: 1,
    numperpage: 100,
    required_kv_tags: {},
    match_cloud_filename: '',
    admin_query: false,
    return_tags: true,
    return_kv_tags: false,
    return_previews: true,
    return_children: false,
    return_vote_data: false,
    return_for_sale_data: false,
    return_playtime_stats: 0,
    strip_description_bbcode: true,
    startindex_override: 0,
    return_apps: false
  }));
  const payload = await steamJson(url);
  return payload.response?.publishedfiledetails || payload.response?.files || [];
}
async function pollWorkshopGuild(client, guildId) {
  const state = getState(guildId);
  const feed = state.workshop;
  let changed = false;
  let announced = false;
  try {
    if (state.steamId64 && process.env.STEAM_API_KEY) {
      const files = await profileWorkshop(state.steamId64);
      const firstScan = !feed.profileInitialized;
      for (const raw of files) {
        const item = normalizeWorkshop(raw);
        if (!item) continue;
        const previous = Number(feed.seen[item.id] || 0);
        rememberWorkshop(state, item);
        if (firstScan) {
          feed.seen[item.id] = item.updated || item.created || previous;
        } else if (!previous) {
          feed.seen[item.id] = item.updated || item.created || 0;
          await sendActivity(client, guildId, { embeds: [workshopEmbed(item, 'new')] });
          announced = true;
        } else if (item.updated && item.updated > previous) {
          feed.seen[item.id] = item.updated;
          await sendActivity(client, guildId, { embeds: [workshopEmbed(item, 'updated')] });
          announced = true;
        }
        changed = true;
      }
      feed.profileInitialized = true;
      changed = true;
    }
    if (feed.manualIds.length) {
      const details = await workshopDetails(feed.manualIds);
      for (const raw of details) {
        if (Number(raw.result) !== 1) continue;
        const item = normalizeWorkshop(raw);
        if (!item) continue;
        const previous = Number(feed.seen[item.id] || 0);
        rememberWorkshop(state, item);
        if (previous && item.updated && item.updated > previous) {
          feed.seen[item.id] = item.updated;
          await sendActivity(client, guildId, { embeds: [workshopEmbed(item, 'updated')] });
          announced = true;
        } else if (!previous) {
          feed.seen[item.id] = item.updated || item.created || 0;
        }
        changed = true;
      }
    }
    feed.lastError = null;
  } catch (error) {
    feed.lastError = text(error.message, 300);
    errorLog.report(guildId, 'L4D2 Workshop monitor', error).catch(() => {});
    changed = true;
  }
  feed.lastPollAt = new Date().toISOString();
  changed = true;
  if (changed) save();
  if (changed || announced) await refreshPanel(client, guildId).catch(() => {});
}
async function pollWorkshop(client) {
  for (const guild of client.guilds.cache.values()) {
    const state = getState(guild.id);
    if (state.channelId || state.steamId64 || state.workshop.manualIds.length) await pollWorkshopGuild(client, guild.id);
  }
}
function statusEmbed(state) {
  return new EmbedBuilder().setColor(0x5865F2).setTitle('L4D2 Dashboard — Status')
    .addFields(
      { name: 'Activity Channel', value: state.channelId ? '<#' + state.channelId + '>' : 'Not configured', inline: true },
      { name: 'Dashboard', value: state.panelMessageId ? 'Created' : 'Not created', inline: true },
      { name: 'Console Log', value: state.logPath ? (fs.existsSync(state.logPath) ? 'File found' : 'Waiting for file') : 'Not configured', inline: true },
      { name: 'SteamID64', value: state.steamId64 || 'Not configured', inline: true },
      { name: 'Steam API Key', value: process.env.STEAM_API_KEY ? 'Available' : 'Missing', inline: true },
      { name: 'Maps Recorded', value: String(state.maps.length), inline: true },
      { name: 'Workshop Items', value: String(state.workshop.items.length), inline: true },
      { name: 'Last Workshop Check', value: state.workshop.lastPollAt ? '<t:' + Math.floor(new Date(state.workshop.lastPollAt).getTime() / 1000) + ':R>' : 'Not checked', inline: true },
      { name: 'Workshop Status', value: state.workshop.lastError || 'No known errors.', inline: false }
    ).setFooter({ text: 'Left 4 Dead 2 App ID: ' + APP_ID });
}
async function handleCommand(interaction, client) {
  const group = interaction.options.getSubcommandGroup();
  const sub = interaction.options.getSubcommand();
  const state = getState(interaction.guildId);

  if (group === 'setup' && sub === 'channel') {
    const channel = interaction.options.getChannel('channel', true);
    state.channelId = channel.id;
    save();
    await interaction.reply({ content: '✅ L4D2 activity channel → ' + channel + '.', flags: MessageFlags.Ephemeral });
    await refreshPanel(client, interaction.guildId);
    return;
  }
  if (group === 'setup' && sub === 'logpath') {
    const old = state.logPath;
    state.logPath = normalizeLogPath(interaction.options.getString('path', true));
    if (old) logCursors.delete(path.resolve(old));
    logCursors.delete(path.resolve(state.logPath));
    save();
    await interaction.reply({
      content: fs.existsSync(state.logPath)
        ? '✅ Console log path disimpan. Pembacaan bermula dari output baharu.'
        : '✅ Path disimpan. Bot akan mula membaca apabila fail console.log diwujudkan.',
      flags: MessageFlags.Ephemeral
    });
    await refreshPanel(client, interaction.guildId);
    return;
  }
  if (group === 'setup' && sub === 'steamid') {
    const id = interaction.options.getString('id', true).trim();
    if (!/^7656119\d{10}$/.test(id)) throw new Error('SteamID64 tidak sah; masukkan 17 digit SteamID64.');
    state.steamId64 = id;
    state.workshop.profileInitialized = false;
    state.workshop.lastError = null;
    save();
    await interaction.reply({
      content: '✅ SteamID64 disimpan. Auto-detect upload memerlukan STEAM_API_KEY dalam environment bot.',
      flags: MessageFlags.Ephemeral
    });
    await pollWorkshopGuild(client, interaction.guildId);
    await refreshPanel(client, interaction.guildId);
    return;
  }
  if (group === 'dashboard' && sub === 'panel') {
    if (!state.channelId) throw new Error('Tetapkan channel dahulu dengan /l4d2 setup channel.');
    await interaction.deferReply({ flags: MessageFlags.Ephemeral });
    const ok = await refreshPanel(client, interaction.guildId);
    await interaction.editReply(ok ? '✅ Dashboard L4D2 sudah dihantar atau dikemas kini.' : '❌ Bot tidak dapat mengakses channel itu.');
    return;
  }
  if (group === 'dashboard' && sub === 'status') {
    await interaction.reply({ embeds: [statusEmbed(state)], flags: MessageFlags.Ephemeral });
    return;
  }
  if (group === 'map' && sub === 'history') {
    await interaction.reply({ embeds: [mapHistoryEmbed(state)], flags: MessageFlags.Ephemeral });
    return;
  }
  if (group === 'map' && sub === 'record') {
    await interaction.deferReply({ flags: MessageFlags.Ephemeral });
    const result = await recordMap(client, interaction.guildId, interaction.options.getString('name', true), 'manual');
    await interaction.editReply(result.duplicate
      ? 'ℹ️ Map itu sudah direkodkan baru-baru ini.'
      : '✅ Map direkodkan: ' + result.entry.map);
    return;
  }
  if (group === 'workshop' && sub === 'list') {
    await interaction.reply({ embeds: [workshopListEmbed(state)], flags: MessageFlags.Ephemeral });
    return;
  }
  if (group === 'workshop' && sub === 'add') {
    await interaction.deferReply({ flags: MessageFlags.Ephemeral });
    const id = parseWorkshopId(interaction.options.getString('item', true));
    const details = await workshopDetails([id]);
    const raw = details.find(item => String(item.publishedfileid) === id);
    if (!raw || Number(raw.result) !== 1) throw new Error('Steam tidak dapat mendapatkan maklumat item itu. Semak URL atau ID.');
    const item = normalizeWorkshop(raw);
    if (!item) throw new Error('Steam memulangkan maklumat item yang tidak sah.');
    if (!state.workshop.manualIds.includes(id)) state.workshop.manualIds.unshift(id);
    state.workshop.manualIds = state.workshop.manualIds.slice(0, 100);
    rememberWorkshop(state, item);
    state.workshop.seen[id] = item.updated || item.created || 0;
    save();
    await interaction.editReply({
      content: '✅ Item ditambah ke watchlist. Bot akan memantau timestamp kemas kini.',
      embeds: [workshopEmbed(item, 'tracked')]
    });
    await refreshPanel(client, interaction.guildId);
    return;
  }
  if (group === 'workshop' && sub === 'remove') {
    const id = parseWorkshopId(interaction.options.getString('id', true));
    state.workshop.manualIds = state.workshop.manualIds.filter(value => value !== id);
    if (!state.steamId64 || !state.workshop.profileInitialized) {
      delete state.workshop.seen[id];
      state.workshop.items = state.workshop.items.filter(item => item.id !== id);
    }
    save();
    await interaction.reply({ content: '✅ Item ' + id + ' dibuang daripada watchlist manual.', flags: MessageFlags.Ephemeral });
    await refreshPanel(client, interaction.guildId);
    return;
  }
  if (group === 'workshop' && sub === 'check') {
    await interaction.deferReply({ flags: MessageFlags.Ephemeral });
    await pollWorkshopGuild(client, interaction.guildId);
    const workshop = getState(interaction.guildId).workshop;
    await interaction.editReply('✅ Semakan selesai. ' + workshop.items.length + ' item disimpan.' + (workshop.lastError ? '\n⚠️ ' + workshop.lastError : ''));
    return;
  }
  throw new Error('Arahan L4D2 tidak dikenali.');
}
async function handleComponent(interaction, client) {
  const action = interaction.customId.split(':')[1];
  const state = getState(interaction.guildId);
  if (action === 'refresh') {
    await interaction.deferUpdate();
    await refreshPanel(client, interaction.guildId);
    return true;
  }
  if (action === 'maps') {
    await interaction.reply({ embeds: [mapHistoryEmbed(state)], flags: MessageFlags.Ephemeral });
    return true;
  }
  if (action === 'workshop') {
    await interaction.reply({ embeds: [workshopListEmbed(state)], flags: MessageFlags.Ephemeral });
    return true;
  }
  return false;
}
function start(client) {
  if (startedClients.has(client)) return;
  startedClients.add(client);
  scanLogs(client).catch(error => console.error('L4D2 log monitor:', error));
  pollWorkshop(client).catch(error => console.error('L4D2 Workshop monitor:', error));
  const logTimer = setInterval(() => scanLogs(client).catch(error => console.error('L4D2 log monitor:', error)), LOG_POLL_MS);
  const workshopTimer = setInterval(() => pollWorkshop(client).catch(error => console.error('L4D2 Workshop monitor:', error)), WORKSHOP_POLL_MS);
  logTimer.unref?.();
  workshopTimer.unref?.();
}
module.exports = { start, interaction: handleCommand, component: handleComponent, recordMap };
