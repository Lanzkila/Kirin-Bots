'use strict';

const db = require('../storage/advanced-store');
const normal = require('./shared/normalize');
const { providers } = require('./registry');
const { notificationChannelId, migrateLegacySocial } = require('./subscriptions');
const { deliver } = require('./delivery');

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
let polling = false;

async function pollTikTok(guildId, feed, channel) {
  const snapshot = await providers.tiktok.fetch(feed);
  const errors = [...(snapshot.errors || [])];
  const videos = [...(snapshot.videos || [])].sort((a, b) =>
    (normal.itemTime(b) || 0) - (normal.itemTime(a) || 0)
  );

  if (videos.length) {
    const newest = videos[0];

    if (!feed.lastVideoKey) {
      feed.lastVideoKey = newest.key;
      feed.lastVideoSeenAt = normal.itemTime(newest) || Date.now();
    } else {
      const unseen = normal.unseenFeedItems({
        lastKey: feed.lastVideoKey,
        lastSeenAt: feed.lastVideoSeenAt,
        lastCheckedAt: feed.lastCheckedAt
      }, videos);

      for (const item of unseen) {
        await deliver(channel, feed, item, false, guildId);
        feed.lastVideoKey = item.key;
        feed.lastVideoSeenAt = normal.itemTime(item) || Date.now();
        feed.lastKey = feed.lastVideoKey;
        feed.lastSeenAt = feed.lastVideoSeenAt;
        db.write();
        await wait(750);
      }

      if (!unseen.length && feed.lastVideoKey !== newest.key) {
        feed.lastVideoKey = newest.key;
        feed.lastVideoSeenAt = normal.itemTime(newest) || Date.now();
      }
    }

    feed.lastKey = feed.lastVideoKey;
    feed.lastSeenAt = feed.lastVideoSeenAt;
  }

  const live = snapshot.live;
  if (live) {
    if (feed.lastLiveStatus === undefined || feed.lastLiveStatus === null) {
      feed.lastLiveStatus = live.liveStatus;
      feed.lastLiveKey = live.key;
    } else {
      const statusChanged = feed.lastLiveStatus !== live.liveStatus;
      const newLiveSession = live.liveStatus === 'live'
        && feed.lastLiveStatus === 'live'
        && feed.lastLiveKey
        && feed.lastLiveKey !== live.key;

      if (statusChanged || newLiveSession) {
        const event = {
          ...live,
          date: live.liveStatus === 'live' ? live.date : null,
          liveEvent: live.liveStatus === 'live' ? 'started' : 'ended',
          title: live.liveStatus === 'live' ? live.title : 'Siaran LIVE telah tamat'
        };
        await deliver(channel, feed, event, false, guildId);
        await wait(750);
      }

      feed.lastLiveStatus = live.liveStatus;
      feed.lastLiveKey = live.key;
    }
  }

  feed.lastError = errors.length ? errors.join(' | ').slice(0, 300) : null;
  feed.lastCheckedAt = Date.now();
  db.write();

  if (errors.length) {
    require('../core/error-log')
      .report(guildId, 'TikTok partial feed', new Error(feed.lastError), feed.source)
      .catch(() => {});
  }
}

async function poll(client) {
  if (polling) return;
  polling = true;

  try {
    for (const [guildId, guild] of Object.entries(db.read().guilds || {})) {
      if (migrateLegacySocial(guild)) db.write();
      guild.feeds ||= [];

      for (let index = 0; index < guild.feeds.length; index++) {
        const feed = guild.feeds[index];
        if (!providers[feed.type]) continue;

        try {
          if (normal.migrateFeedState(guild, index, feed)) db.write();

          const channelId = notificationChannelId(guild, feed);
          const channel = channelId
            && client.guilds.cache.get(guildId)?.channels.cache.get(channelId);

          if (!channel?.isTextBased()) continue;

          if (feed.type === 'tiktok') {
            await pollTikTok(guildId, feed, channel);
            continue;
          }

          let items = await providers[feed.type].fetch(feed);
          items = [...items]
            .filter(item => item?.key)
            .sort((a, b) => (normal.itemTime(b) || 0) - (normal.itemTime(a) || 0));

          const now = Date.now();

          if (!items.length) {
            if (feed.type === 'twitch') {
              feed.lastKey = 'offline';
              feed.lastSeenAt = now;
              feed.lastCheckedAt = now;
              db.write();
            }
            continue;
          }

          const newest = items[0];
          if (!feed.lastKey && !feed.lastSeenAt) {
            feed.lastKey = newest.key;
            feed.lastSeenAt = normal.itemTime(newest) || now;
            feed.lastCheckedAt = now;
            db.write();
            continue;
          }

          let unseen;
          if (feed.type === 'twitch') {
            const startedAt = normal.itemTime(newest);
            unseen = feed.lastKey !== newest.key
              && startedAt !== null
              && startedAt >= now - normal.CATCHUP_WINDOW_MS
              && (!feed.lastSeenAt || startedAt > feed.lastSeenAt)
              ? [newest]
              : [];
          } else {
            unseen = normal.unseenFeedItems(feed, items, now);
          }

          if (!unseen.length) {
            if (feed.lastKey !== newest.key) {
              feed.lastKey = newest.key;
              feed.lastSeenAt = normal.itemTime(newest) || now;
            }
            feed.lastCheckedAt = now;
            db.write();
            continue;
          }

          for (const item of unseen) {
            await deliver(channel, feed, item, false, guildId);
            feed.lastKey = item.key;
            feed.lastSeenAt = normal.itemTime(item) || Date.now();
            feed.lastCheckedAt = Date.now();
            db.write();
            await wait(750);
          }

          feed.lastCheckedAt = Date.now();
          feed.lastError = null;
          db.write();
        } catch (error) {
          feed.lastCheckedAt = Date.now();
          feed.lastError = String(error.message || error).slice(0, 300);
          db.write();
          console.error('Feed ' + feed.type + ' ' + feed.source + ':', error.message);

          try {
            require('../core/error-log')
              .report(guildId, 'Feed poll: ' + feed.type, error, feed.source)
              .catch(() => {});
          } catch {}
        }
      }
    }
  } finally {
    polling = false;
  }
}

async function testSource(feed, channel) {
  if (feed.type === 'tiktok') {
    const snapshot = await providers.tiktok.fetch(feed);
    const items = [];
    if (snapshot.videos?.[0]) items.push(snapshot.videos[0]);
    if (snapshot.live) items.push({ ...snapshot.live, liveEvent: 'status' });
    for (const item of items) await deliver(channel, feed, item, true);
    return items.length;
  }

  const items = await providers[feed.type].fetch(feed);
  const latest = [...items].sort((a, b) =>
    (normal.itemTime(b) || 0) - (normal.itemTime(a) || 0)
  )[0];

  if (!latest) return 0;
  await deliver(channel, feed, latest, true);
  return 1;
}

module.exports = { poll, pollTikTok, testSource };
