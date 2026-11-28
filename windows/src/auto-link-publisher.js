const { EmbedBuilder, ActionRowBuilder, ButtonBuilder, ButtonStyle, PermissionsBitField } = require('discord.js');
const { ADULT_HOSTS: ADULT_PREVIEW_HOSTS, safeHttpUrl, fetchPageInfo } = require('./adult-link-preview');

const ADULT_HOSTS = {
  cosplay: ['cosplaytele.com', 'www.cosplaytele.com'],
  manga: ['hentainexus.com', 'www.hentainexus.com', 'hentaifox.com', 'www.hentaifox.com'],
  anime: ['hentaimama.io', 'www.hentaimama.io', 'hentaimama.com', 'www.hentaimama.com', 'oppai.stream', 'www.oppai.stream']
};
const L4D2_HOSTS = ['steamcommunity.com', 'www.steamcommunity.com', 'gamemaps.com', 'www.gamemaps.com'];

function extractUrls(content) {
  return [...new Set((String(content || '').match(/https?:\/\/[^\s<>]+/gi) || [])
    .map(value => value.replace(/[)\]}>.,!?]+$/, '')))].slice(0, 5);
}
function hostMatches(host, hosts) { return hosts.some(item => host === item || host.endsWith('.' + item)); }
function classifyAdult(url) {
  const host = url.hostname.toLowerCase();
  for (const [kind, hosts] of Object.entries(ADULT_HOSTS)) if (hostMatches(host, hosts)) return kind;
  if (/hentainexus/i.test(host) || /hentaifox/i.test(host)) return 'manga';
  return null;
}
function classifyL4D2(url) {
  if (!hostMatches(url.hostname.toLowerCase(), L4D2_HOSTS)) return null;
  if (url.hostname.toLowerCase().includes('steamcommunity.com')) {
    if (!url.pathname.includes('/sharedfiles/filedetails/')) return null;
    return /[?&]id=\d+/.test(url.search) ? 'steam' : null;
  }
  return /gamemaps\.com/i.test(url.hostname) ? 'gamemaps' : null;
}
function safeUrl(raw) {
  return safeHttpUrl(raw);
}
async function pageInfo(url, allowedHosts) {
  return fetchPageInfo(url.href, allowedHosts);
}
function canPost(channel, guild, adult) {
  if (!channel?.isTextBased() || typeof channel.send !== 'function') return false;
  if (adult && !channel.nsfw) return false;
  const permissions = channel.permissionsFor(guild.members.me);
  return Boolean(permissions?.has([
    PermissionsBitField.Flags.ViewChannel,
    PermissionsBitField.Flags.SendMessages,
    PermissionsBitField.Flags.EmbedLinks
  ]));
}
function linkButton(url, label) {
  return [new ActionRowBuilder().addComponents(new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(label).setURL(url))];
}
function adultEmbed(kind, info, url) {
  const names = { cosplay: 'COSPLAY', manga: 'MANGA', anime: 'HENTAI ANIME' };
  const colors = { cosplay: 0xD66BA0, manga: 0x9B7AE6, anime: 0xB84B9B };
  const embed = new EmbedBuilder().setColor(colors[kind])
    .setAuthor({ name: 'KIRIN • ADULT COLLECTION • 18+' })
    .setTitle(info.title || url.hostname + url.pathname)
    .setURL(url.href)
    .setDescription(info.description || 'Sumber asal dibuka melalui pautan di bawah.')
    .setFooter({ text: 'Kirin Bots • 18+ Age-Restricted Channel • ' + names[kind] })
    .setTimestamp();
  if (info.image && safeHttpUrl(info.image)) embed.setImage(info.image);
  return embed;
}
function l4d2Embed(kind, info, url) {
  const title = info.title || (kind === 'steam' ? 'Steam Workshop Item' : 'GameMaps Download');
  const text = (title + ' ' + (info.description || '') + ' ' + url.pathname).toLowerCase();
  const isMap = /campaign|map|mission|survival|map pack|level/i.test(text);
  const category = isMap ? 'MAP / CAMPAIGN' : 'ADD-ON';
  const embed = new EmbedBuilder().setColor(isMap ? 0xE67E22 : 0x5865F2)
    .setAuthor({ name: 'KIRIN • LEFT 4 DEAD 2 • ' + (kind === 'steam' ? 'STEAM WORKSHOP' : 'GAMEMAPS') })
    .setTitle(title.slice(0, 250)).setURL(url.href)
    .setDescription(info.description || 'Left 4 Dead 2 community content. Buka sumber asal untuk maklumat lanjut.')
    .addFields({ name: 'CONTENT TYPE', value: category, inline: true }, { name: 'SOURCE', value: kind === 'steam' ? 'Steam Workshop' : 'GameMaps', inline: true })
    .setFooter({ text: 'Kirin Bots • Left 4 Dead 2 Community' }).setTimestamp();
  if (info.image && safeHttpUrl(info.image)) embed.setImage(info.image);
  return { embed, label: isMap ? 'View Map' : 'Open Add-on' };
}
async function onMessage(message) {
  if (!message.guild || message.author.bot || !message.content) return false;
  const urls = extractUrls(message.content);
  if (!urls.length) return false;
  const channelName = String(message.channel.name || '').toLowerCase();
  const isL4D2Channel = /l4d2|left[-_ ]?4[-_ ]?dead/i.test(channelName);
  for (const raw of urls) {
    const url = safeUrl(raw);
    if (!url) continue;
    const adultKind = classifyAdult(url);
    if (adultKind && message.channel.nsfw && canPost(message.channel, message.guild, true)) {
      const info = await pageInfo(url, ADULT_PREVIEW_HOSTS);
      await message.channel.send({
        embeds: [adultEmbed(adultKind, info, url)],
        components: linkButton(url.href, 'Open ' + ({ cosplay: 'Cosplay', manga: 'Manga', anime: 'Hentai Anime' })[adultKind]),
        allowedMentions: { parse: [] }
      });
      return true;
    }
    const l4d2Kind = classifyL4D2(url);
    if (l4d2Kind && isL4D2Channel && canPost(message.channel, message.guild, false)) {
      const info = await pageInfo(url, L4D2_HOSTS);
      const card = l4d2Embed(l4d2Kind, info, url);
      await message.channel.send({
        embeds: [card.embed], components: linkButton(url.href, card.label),
        allowedMentions: { parse: [] }
      });
      return true;
    }
  }
  return false;
}
module.exports = { onMessage };
