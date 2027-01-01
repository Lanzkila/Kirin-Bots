const { spawn } = require('node:child_process');
const { EmbedBuilder } = require('discord.js');
const { getSettings } = require('./settings-store');

let last = {};
const serviceState = new Map();
const FAILURE_THRESHOLD = 2;

function run(exe, args, timeoutMs = 8000) {
  return new Promise(resolve => {
    let done = false;
    let output = '';
    let proc;
    let timer = null;
    const finish = value => {
      if (done) return;
      done = true;
      if (timer) clearTimeout(timer);
      resolve(value);
    };
    try { proc = spawn(exe, args, { windowsHide: true }); }
    catch (error) { finish({ ok: false, detail: error.message }); return; }
    proc.stdout?.on('data', d => { output += d; });
    proc.stderr?.on('data', d => { if (!output) output += d; });
    proc.on('error', error => finish({ ok: false, detail: error.message }));
    proc.on('close', code => finish({ ok: code === 0, detail: code === 0 ? String(output).trim().split(/\r?\n/)[0].slice(0, 120) || 'OK' : `exit ${code}` }));
    timer = setTimeout(() => { try { proc.kill(); } catch {} finish({ ok: false, detail: 'timeout' }); }, timeoutMs);
    timer.unref?.();
  });
}

async function fetchCheck(url, options = {}, label = 'HTTP') {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10_000);
  try {
    const response = await fetch(url, { ...options, signal: controller.signal });
    return { ok: response.ok, detail: `${label} ${response.status}` };
  } catch (error) {
    return { ok: false, detail: error?.name === 'AbortError' ? 'timeout' : error.message };
  } finally { clearTimeout(timer); }
}

async function checkAll() {
  const [yt, ff, ani, mal] = await Promise.all([
    run(process.env.YTDLP_PATH || 'yt-dlp', ['--version']),
    run(process.env.FFMPEG_PATH || 'ffmpeg', ['-version']),
    fetchCheck('https://graphql.anilist.co', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ query: 'query{Page(page:1,perPage:1){media(type:ANIME){id}}}' })
    }, 'AniList'),
    fetchCheck('https://myanimelist.net/rss/news.xml', { headers: { 'user-agent': 'KirinDiscordBot/2.x health-check' } }, 'MAL RSS')
  ]);
  return { 'yt-dlp': yt, FFmpeg: ff, AniList: ani, 'MAL News': mal };
}

async function sendEvents(client, events) {
  if (!events.length) return;
  for (const guild of client.guilds.cache.values()) {
    const channelId = getSettings(guild.id).errorLogChannelId;
    if (!channelId) continue;
    const channel = guild.channels.cache.get(channelId);
    if (!channel?.isTextBased()) continue;
    for (const event of events) {
      const embed = new EmbedBuilder()
        .setColor(event.recovered ? 0x57F287 : 0xED4245)
        .setTitle(event.recovered ? `✅ Service pulih: ${event.name}` : `⚠️ Service bermasalah: ${event.name}`)
        .setDescription(event.detail || (event.recovered ? 'Service normal semula.' : `Health check gagal ${FAILURE_THRESHOLD} kali berturut-turut.`))
        .setFooter({ text: event.recovered ? 'Health Watch recovery' : `${FAILURE_THRESHOLD} health check berturut-turut gagal` })
        .setTimestamp();
      await channel.send({ embeds: [embed] }).catch(() => {});
    }
  }
}

function transitions(current) {
  const events = [];
  for (const [name, value] of Object.entries(current)) {
    const state = serviceState.get(name) || { failures: 0, alerted: false };
    if (value.ok) {
      if (state.alerted) events.push({ name, recovered: true, detail: value.detail });
      state.failures = 0;
      state.alerted = false;
    } else {
      state.failures += 1;
      if (state.failures >= FAILURE_THRESHOLD && !state.alerted) {
        state.alerted = true;
        events.push({ name, recovered: false, detail: `${value.detail || 'Health check gagal'} • ${state.failures}x berturut-turut` });
      }
    }
    state.last = value;
    serviceState.set(name, state);
  }
  return events;
}

async function poll(client) {
  try {
    last = await checkAll();
    await sendEvents(client, transitions(last));
  } catch (error) {
    console.error('Health watch:', error);
  }
  return last;
}

function lastStatus() {
  return { ...last };
}

module.exports = { poll, lastStatus, checkAll, FAILURE_THRESHOLD };
