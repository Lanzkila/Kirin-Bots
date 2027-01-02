'use strict';

const { MessageFlags } = require('discord.js');
const db = require('../storage/advanced-store');
const { providers, labels, resolveNotificationSource } = require('./registry');

function notificationChannelId(guild, feed) {
  return feed?.channelId || guild?.notifyChannelId || null;
}

function migrateLegacySocial(guild) {
  if (guild.socialMigratedAt) return false;

  guild.feeds ||= [];
  const legacy = Array.isArray(guild.social) ? guild.social : [];

  for (const source of legacy) {
    if (!source || !providers[source.type]) continue;

    const existing = guild.feeds.find(feed =>
      feed.type === source.type
      && String(feed.source || '').toLowerCase() === String(source.source || '').toLowerCase()
      && notificationChannelId(guild, feed) === source.channelId
    );

    if (existing) {
      const checkpointFields = [
        'lastKey', 'lastSeenAt', 'lastCheckedAt',
        'lastVideoKey', 'lastVideoSeenAt',
        'lastLiveStatus', 'lastLiveKey', 'lastError', 'roleId'
      ];
      for (const field of checkpointFields) {
        if (existing[field] === undefined || existing[field] === null) {
          existing[field] = source[field];
        }
      }
    } else {
      guild.feeds.push({
        ...source,
        createdAt: source.createdAt || source.lastCheckedAt || Date.now(),
        lastCheckedAt: source.lastCheckedAt || source.lastSeenAt || Date.now()
      });
    }
  }

  delete guild.social;
  guild.socialMigratedAt = Date.now();
  return true;
}

async function interaction(interaction) {
  const guild = db.guild(interaction.guildId);
  if (migrateLegacySocial(guild)) db.write();

  const subcommand = interaction.options.getSubcommand();

  if (subcommand === 'list') {
    const rows = guild.feeds.map((feed, index) => {
      const channelId = notificationChannelId(guild, feed);
      const label = labels[feed.type] || feed.type;
      return (index + 1) + '. **' + label + '** — ' + (feed.url || feed.source)
        + '\n   → ' + (channelId ? '<#' + channelId + '>' : 'channel belum ditetapkan');
    });

    return interaction.reply({
      content: ('Destinasi setiap feed:\n' + (rows.join('\n') || 'Tiada sumber.')).slice(0, 1900),
      flags: MessageFlags.Ephemeral
    });
  }

  if (subcommand === 'remove') {
    const index = interaction.options.getInteger('id', true) - 1;
    if (!guild.feeds[index]) {
      return interaction.reply({ content: '❌ ID tidak dijumpai.', flags: MessageFlags.Ephemeral });
    }

    guild.feeds.splice(index, 1);
    db.write();
    return interaction.reply({ content: '✅ Sumber dibuang.', flags: MessageFlags.Ephemeral });
  }

  const channel = interaction.channel;
  if (!channel?.isTextBased?.() || typeof channel.send !== 'function') {
    return interaction.reply({
      content: '❌ Jalankan /notify add dalam channel teks yang boleh menerima notifikasi.',
      flags: MessageFlags.Ephemeral
    });
  }

  const type = interaction.options.getString('source', true);
  const inputUrl = interaction.options.getString('url', true);
  await interaction.deferReply({ flags: MessageFlags.Ephemeral });

  try {
    const resolved = await resolveNotificationSource(type, inputUrl);
    const duplicate = guild.feeds.some(feed =>
      feed.type === resolved.type
      && String(feed.source || '').toLowerCase() === String(resolved.source || '').toLowerCase()
      && notificationChannelId(guild, feed) === channel.id
    );

    if (duplicate) {
      return interaction.editReply('⚠️ Source ini sudah didaftarkan dalam channel tersebut.');
    }

    const now = Date.now();
    const feed = {
      ...resolved,
      channelId: channel.id,
      lastKey: null,
      lastSeenAt: now,
      createdAt: now,
      lastCheckedAt: now
    };

    if (resolved.type === 'tiktok') {
      Object.assign(feed, {
        lastVideoKey: null,
        lastVideoSeenAt: now,
        lastLiveStatus: null,
        lastLiveKey: null
      });
    }

    guild.feeds.push(feed);
    db.write();

    return interaction.editReply(
      '✅ **' + (labels[feed.type] || feed.type) + '** source berjaya ditambah.\n'
      + 'URL: ' + feed.url + '\n'
      + 'Notifikasi akan dihantar ke <#' + channel.id + '>.'
    );
  } catch (error) {
    return interaction.editReply('❌ ' + error.message);
  }
}

module.exports = { notificationChannelId, migrateLegacySocial, interaction };
