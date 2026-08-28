const {
  EmbedBuilder,
  ActionRowBuilder,
  StringSelectMenuBuilder,
  MessageFlags
} = require('discord.js');
const prefixManager = require('./prefix');

const categories = {
  music: {
    label: 'Music', emoji: '🎵',
    text: guildId => [
      '`/play` / `'+prefixManager.get(guildId)+'p` cari music-only atau main direct link',
      '`/join` `/pause` `/resume` `/skip` `/stop` `/queue` `/nowplaying`',
      '`/back` `/shuffle` `/autoplay` `/volume` `/voteskip`',
      '`/playlist` simpan/load playlist per-user',
      '`/history` lagu yang baru dimainkan + Play Again',
      '`/favorites` lagu favourite + Play Again',
      '`/dj` DJ mode, role DJ dan idle disconnect',
      '`/musicconfig` request-channel, 24/7, vote-skip, filter, equalizer, skin HEX, Karaoke dan resume session',
      '`'+prefixManager.get(guildId)+'eq` equalizer • `'+prefixManager.get(guildId)+'skin #HEX` warna player • `'+prefixManager.get(guildId)+'karaoke on|off`',
      '`/mystats` statistik muzik pengguna dan `/musicstats` statistik server'
    ]
  },
  anime: {
    label: 'Anime', emoji: '🌸',
    text: () => [
      '`/anilist seasonal|schedule|studio|manga|staff|trending`',
      '`/anilist follow|unfollow|mylist` reminder airing per-user',
      '`/character` cari character AniList',
      '`/seiyuu` cari voice actor / seiyuu AniList',
      '`/animerandom` gacha anime ikut genre/score/status',
      '`/watchlist` Plan to Watch / Watching / Completed per-user',
      '`/countdown` masa ke episod seterusnya',
      '`/animecompare` banding data MAL dan AniList',
      '`/animeairing` jadual anime akan datang'
    ]
  },
  notify: {
    label: 'Notification', emoji: '🔔',
    text: () => [
      '`/anilist setchannel` notifikasi airing server',
      '`/malnews` berita MyAnimeList (command MAL lain tidak digunakan)',
      '`/social` YouTube/Twitch/GitHub',
      '`/notify` RSS dan sumber lain',
      '`/video` preview link video pelbagai sumber',
      'Health Watch akan beri amaran/recovery di error-log bila AniList, MAL News, yt-dlp atau FFmpeg bermasalah'
    ]
  },
  community: {
    label: 'Community', emoji: '💬',
    text: () => [
      '`/suggest` hantar suggestion + vote 👍/👎',
      '`/suggestconfig` set/remove channel suggestion',
      '`/suggeststatus` Pending / Accepted / Rejected',
      '`/ticket panel` buat panel support dan `/ticket close` tutup ticket',
      '`/rolemenu create` self-role melalui button',
      '`/temprole` role sementara dengan auto-remove'
    ]
  },
  moderation: {
    label: 'Moderation', emoji: '🛡️',
    text: () => [
      '`/warn` `/warnings` `/clearwarnings`',
      '`/timeout` `/kick` `/ban` `/unban`',
      '`/purge` `/lock` `/unlock` `/slowmode`',
      '`/case` `/cases` `/caseadmin delete` moderation case ID',
      '`/automod` anti-spam, duplicate, mention-spam, invite dan excessive caps',
      '`/setup` welcome/leave/log/error-log/auto-role'
    ]
  },
  utility: {
    label: 'Utility', emoji: '🧰',
    text: () => [
      '`/status` kesihatan bot, Node, Discord voice, yt-dlp dan FFmpeg',
      '`/ping` `/userinfo` `/serverinfo` `/avatar`',
      '`/rank` `/leaderboard` `/serverstats`',
      '`/reminder` reminder biasa',
      '`/ai` dan `/setaichannel`',
      '`/prefix` tukar prefix command teks',
      '`/config export|import` backup/restore tetapan server',
      '`/changelog` perubahan versi Kirin Bot'
    ]
  },
  admin: {
    label: 'Admin/Owner', emoji: '⚙️',
    text: () => [
      '`/musicconfig` request channel, 24/7, vote-skip, filter, equalizer, skin HEX, Karaoke dan resume',
      '`/suggestconfig` sistem suggestion',
      '`/automod` tetapan AutoMod Kirin',
      '`/config export|import` backup/restore config',
      '`/bot diagnostics|cleanup|cache|reload` owner console',
      'Owner console hanya boleh digunakan owner bot/server yang dibenarkan'
    ]
  }
};

function row(userId, selected = 'music') {
  const menu = new StringSelectMenuBuilder()
    .setCustomId(`help_category_${userId}`)
    .setPlaceholder('Pilih kategori command')
    .addOptions(Object.entries(categories).map(([value, item]) => ({
      label: item.label,
      value,
      emoji: item.emoji,
      default: value === selected
    })));
  return new ActionRowBuilder().addComponents(menu);
}

function payload(guildId, userId, category = 'music') {
  const item = categories[category] || categories.music;
  return {
    embeds: [new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle(`${item.emoji} Kirin Bot • ${item.label}`)
      .setDescription(item.text(guildId).join('\n'))
      .setFooter({ text: `Prefix server: ${prefixManager.get(guildId)} • Pilih kategori di bawah` })],
    components: [row(userId, category)]
  };
}

async function component(i) {
  const match = /^help_category_(\d+)$/.exec(i.customId);
  if (!match) return false;
  if (i.user.id !== match[1]) {
    await i.reply({ content: '❌ Menu help ini milik pengguna lain.', flags: MessageFlags.Ephemeral });
    return true;
  }
  const category = i.values?.[0] || 'music';
  await i.update(payload(i.guildId, i.user.id, category));
  return true;
}

module.exports = { payload, component };
