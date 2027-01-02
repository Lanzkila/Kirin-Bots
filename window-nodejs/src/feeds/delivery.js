'use strict';

const { EmbedBuilder, escapeMarkdown } = require('discord.js');
const panel = require('./shared/social-panel');
const normal = require('./shared/normalize');
const { safeHttps } = require('./shared/url');
const history = require('../storage/notification-feed');
const { labels } = require('./registry');

const HISTORY_PLATFORMS = new Set(['youtube', 'twitch', 'github', 'tiktok']);

function cleanText(value, max) {
  return String(value || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, max);
}

function safeUrl(value) {
  return safeHttps(value);
}

function payload(feed, item, test = false) {
  if (['youtube', 'twitch', 'github', 'tiktok'].includes(feed.type)) {
    return panel.message(feed, item, test);
  }

  const label = labels[feed.type] || feed.type;
  const title = escapeMarkdown(cleanText(item.title || 'Kemas kini baru', 240).replace(/@/g, '@\u200b'));
  const author = escapeMarkdown(cleanText(item.author || feed.source || label, 180).replace(/@/g, '@\u200b'));
  const description = escapeMarkdown(cleanText(item.description || '', 3000).replace(/@/g, '@\u200b'));
  const link = safeUrl(item.link);
  const image = safeUrl(item.image);

  const embed = new EmbedBuilder()
    .setColor(feed.type === 'instagram' ? 0xE1306C : 0x5865F2)
    .setAuthor({ name: label + ' • ' + author })
    .setTitle(title || 'Kemas kini baru')
    .setDescription(
      (description ? description + '\n\n' : '')
      + (link ? '[Buka kandungan asal](' + link + ')' : '')
    )
    .setFooter({ text: test ? 'UJIAN • ' + label : label });

  if (image) embed.setImage(image);

  const timestamp = normal.itemTime(item);
  if (timestamp) embed.setTimestamp(timestamp);

  return { embeds: [embed], allowedMentions: { parse: [] } };
}

async function deliver(channel, feed, item, test = false, guildId = null) {
  const sent = await channel.send(payload(feed, item, test));

  if (!test && guildId && HISTORY_PLATFORMS.has(feed.type)) {
    try {
      history.record({
        platform: feed.type,
        title: item.title || 'Kemas kini baru',
        body: item.description || item.author || '',
        source: item.author || feed.source || feed.url,
        url: item.link,
        imageUrl: item.image,
        publishedAt: normal.itemTime(item),
        key: item.key,
        guildId,
        channelId: feed.channelId,
        status: sent?.queued ? 'queued' : 'sent'
      });
    } catch (error) {
      console.error('Notification feed history could not be saved:', error.message);
    }
  }

  return sent;
}

module.exports = { cleanText, safeUrl, payload, deliver };
