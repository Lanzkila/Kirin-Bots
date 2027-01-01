const {
  EmbedBuilder, ActionRowBuilder, StringSelectMenuBuilder, ButtonBuilder,
  ButtonStyle, MessageFlags, ModalBuilder, TextDisplayBuilder, LabelBuilder
} = require('discord.js');
const prefixManager = require('./prefix');
const definitions = require('./registry');

const PANEL = 'help_panel';
const PAGE_SIZE = 6;
const registry = new Map(definitions.map(command => {
  const data = typeof command.toJSON === 'function' ? command.toJSON() : command;
  return [data.name, data];
}));

const categories = {
  music: {
    label: 'Music', emoji: '🎵', description: 'Playback, queue, playlist, DJ, radio dan tetapan player.',
    items: [
      [['music play', 'music join'], 'Main lagu atau bawa bot masuk ke voice channel.'],
      [['music pause', 'music resume', 'music skip', 'music stop'], 'Jeda, sambung, langkau atau hentikan playback.'],
      [['music queue', 'music nowplaying'], 'Lihat queue dan player semasa.'],
      [['music loop', 'music back', 'music shuffle', 'music autoplay'], 'Urus loop, history playback dan autoplay.'],
      [['music volume', 'music lyrics'], 'Laraskan volume atau cari lirik lagu.'],
      [['music playlist save', 'music playlist load', 'music playlist delete', 'music playlist list'], 'Simpan, muatkan dan urus playlist.'],
      [['music dj status', 'music dj mode', 'music dj role', 'music dj removerole', 'music dj idle'], 'Urus DJ Mode, role DJ dan idle disconnect.'],
      [['music settings status', 'music settings requestchannel', 'music settings removechannel', 'music settings 247', 'music settings voteskip', 'music settings filter', 'music settings equalizer', 'music settings skin', 'music settings karaoke', 'music settings resume'], 'Tetapan request channel, 24/7, filter audio, equalizer dan player.'],
      [['music radio list', 'music radio play', 'music radio nowplaying', 'music radio reconnect', 'music radio stop', 'music radio add', 'music radio remove'], 'Mainkan dan urus internet radio.'],
      [['music voteskip', 'music history', 'music favorites', 'music mystats', 'music musicstats'], 'Vote skip dan statistik muzik.'],
      [['music shortcuts j', 'music shortcuts p', 'music shortcuts u', 'music shortcuts r', 'music shortcuts k', 'music shortcuts s', 'music shortcuts q', 'music shortcuts l', 'music shortcuts n'], 'Alias slash ringkas untuk kawalan muzik.']
    ],
    examples: [
      ['/music play query:Gurenge', 'Cari lagu menggunakan slash command.'],
      ['/music volume amount:80', 'Tetapkan kelantangan kepada 80%.'],
      ['/music playlist list', 'Lihat playlist tersimpan.']
    ],
    guide: 'Masuk voice channel sebelum memainkan lagu. Kawalan tertentu mengikuti tetapan DJ server.'
  },
  anime: {
    label: 'Anime', emoji: '🌸', description: 'AniList, airing, manga, watak, seiyuu dan watchlist.',
    items: [
      [['anilist seasonal', 'anilist schedule', 'anilist trending', 'anilist studio', 'anilist manga', 'anilist staff'], 'Terokai anime bermusim, jadual, trending, studio, manga dan staff.'],
      [['anilist setchannel', 'anilist removechannel', 'anilist setrole', 'anilist removerole', 'anilist add', 'anilist remove', 'anilist list', 'anilist clear', 'anilist test', 'anilist follow', 'anilist unfollow', 'anilist mylist'], 'Urus langganan dan reminder airing AniList.'],
      [['anilist airing', 'anilist compare', 'anilist character', 'anilist seiyuu', 'anilist random', 'anilist countdown'], 'Carian anime, watak, seiyuu, perbandingan dan countdown.'],
      [['anilist watchlist add', 'anilist watchlist remove', 'anilist watchlist status', 'anilist watchlist list'], 'Urus Plan to Watch, Watching, Completed dan status lain.']
    ],
    examples: [
      ['/anilist character name:Frieren', 'Cari maklumat watak.'],
      ['/anilist trending type:ANIME', 'Lihat anime trending.'],
      ['/anilist watchlist add id:12345', 'Simpan anime ke watchlist.']
    ],
    guide: 'Gunakan nama atau AniList ID yang diminta oleh pilihan command. Watchlist dan reminder peribadi disimpan untuk akaun masing-masing.'
  },
  adult: {
    label: 'Adult 18+', emoji: '🔞', description: 'Manual publisher cosplay, manga dan video untuk channel age-restricted.',
    items: [
      [['adult cosplay'], 'Post kad koleksi cosplay dengan maklumat karakter, cosplayer dan credit.'],
      [['adult manga'], 'Post kad manga dengan sinopsis, author, artist, genre dan chapter.'],
      [['adult video'], 'Post kad video dengan creator, kategori dan durasi.']
    ],
    examples: [
      ['/adult cosplay name:Tajuk description:Penerangan link:https://example.com', 'Post kad cosplay dalam channel 18+.'],
      ['/adult manga title:Tajuk description:Sinopsis link:https://example.com', 'Post kad manga dalam channel 18+.'],
      ['/adult video title:Tajuk description:Penerangan link:https://example.com', 'Post kad video dalam channel 18+.']
    ],
    guide: 'Keluarga ini kekal berasingan daripada command umum. Ia memerlukan Manage Server dan hanya boleh menerbitkan kad terus dalam channel yang ditandakan Age-Restricted (18+).'
  },
  video: {
    label: 'Video', emoji: '🎬', description: 'Player video YouTube dan sumber lain yang disokong yt-dlp.',
    items: [
      [['video watch', 'video youtube'], 'Buka player untuk pautan video daripada sumber yang disokong.']
    ],
    examples: [
      ['/video watch link:https://example.com/video', 'Mainkan video daripada sumber yang disokong.'],
      ['/video youtube link:https://youtube.com/watch?v=...', 'Buka player preview YouTube.']
    ],
    guide: 'Gunakan /video watch untuk pautan yt-dlp dan /video youtube untuk player preview YouTube.'
  },
  notify: {
    label: 'Notification', emoji: '🔔', description: 'Feed, MAL News, Social, Telegram dan notifikasi tertangguh.',
    items: [
      [['notify add', 'notify list', 'notify remove'], 'Tambah, senaraikan dan buang feed YouTube, Twitch, GitHub atau RSS.'],
      [['notify malnews setchannel', 'notify malnews removechannel', 'notify malnews setrole', 'notify malnews removerole', 'notify malnews status', 'notify malnews test'], 'Urus berita MyAnimeList dan role ping.'],
      [['notify social add', 'notify social list', 'notify social remove', 'notify social test'], 'Urus notifikasi YouTube, Twitch dan GitHub.'],
      [['notify telegram add', 'notify telegram list', 'notify telegram remove', 'notify telegram test', 'notify telegram discover', 'notify telegram status'], 'Urus bridge dan notifikasi Telegram.'],
      [['notify quiet set', 'notify quiet status', 'notify quiet off', 'notify quiet flush'], 'Tetapkan Quiet Hours dan urus notifikasi yang menunggu.'],
      [['notify notiftest', 'notify sources'], 'Uji penghantaran dan semak kesihatan source.'],
    ],
    examples: [
      ['/notify add source:YouTube channel url:https://youtube.com/@channel', 'Tambah feed dalam channel tempat command dijalankan.'],
      ['/notify malnews status', 'Semak tetapan feed MAL News.'],
      ['/notify quiet status', 'Semak tetapan Quiet Hours server.']
    ],
    guide: 'Pilih subcommand untuk sumber yang mahu diurus. Tetapan channel dan role memerlukan permission server yang sesuai.'
  },
  community: {
    label: 'Community', emoji: '💬', description: 'Suggestion, ticket dan role komuniti.',
    items: [
      [['community suggest'], 'Hantar cadangan untuk komuniti mengundi.'],
      [['community suggeststatus'], 'Tandakan cadangan sebagai Pending, Accepted atau Rejected.'],
      [['community suggestconfig setchannel', 'community suggestconfig removechannel'], 'Tetapkan atau buang channel suggestion.'],
      [['community ticket panel', 'community ticket close'], 'Sediakan panel support dan tutup ticket.'],
      [['community rolemenu create'], 'Sediakan pilihan role melalui butang.']
    ],
    examples: [
      ['/community suggest text:Tambah malam movie anime', 'Hantar cadangan kepada komuniti.'],
      ['/community ticket panel', 'Sediakan panel support dalam channel.'],
      ['/community ticket close', 'Tutup ticket semasa.']
    ],
    guide: 'Gunakan ticket dan suggestion untuk urusan komuniti. Tetapan panel, status dan role mengikuti permission server.'
  },
  moderation: {
    label: 'Moderation', emoji: '🛡️', description: 'Amaran, sekatan, AutoMod dan rekod kes.',
    items: [
      [['moderation warn', 'moderation warnings', 'moderation clearwarnings'], 'Beri, semak dan kosongkan amaran ahli.'],
      [['moderation timeout'], 'Hadkan interaksi ahli buat sementara waktu.'],
      [['moderation kick', 'moderation ban', 'moderation unban'], 'Urus akses ahli ke server.'],
      [['moderation purge', 'moderation lock', 'moderation unlock', 'moderation slowmode'], 'Padam mesej dan kawal akses atau kadar mesej channel.'],
      [['moderation case', 'moderation cases', 'moderation caseadmin delete'], 'Semak dan urus rekod kes moderasi.'],
      [['moderation automod status', 'moderation automod spam', 'moderation automod duplicates', 'moderation automod mentions', 'moderation automod invites', 'moderation automod caps'], 'Urus perlindungan spam, invite dan mention berlebihan.'],
      [['moderation temprole'], 'Beri role sementara dengan tempoh tamat.']
    ],
    examples: [
      ['/moderation warn user:@Ahli reason:Spam', 'Beri amaran berserta sebab.'],
      ['/moderation warnings user:@Ahli', 'Semak amaran seorang ahli.']
    ],
    guide: 'Tindakan mengikuti permission dan hierarki role. Pilih ahli atau channel melalui pilihan slash command.'
  },
  utility: {
    label: 'Utility', emoji: '🧰', description: 'Maklumat ahli, server, status bot dan alat tambahan.',
    items: [
      [['server userinfo', 'server serverinfo', 'server avatar'], 'Lihat maklumat pengguna, server dan gambar profil.'],
      [['server rank', 'server leaderboard', 'server serverstats'], 'Semak level, kedudukan dan statistik server.'],
      [['server reminder'], 'Tetapkan reminder peribadi.'],
      [['bot help', 'bot ping', 'bot status'], 'Buka pusat bantuan dan semak status atau respons bot.'],
      [['bot ai'], 'Tanya Gemini AI.'],
      [['server prefix show', 'server prefix set', 'server prefix reset'], 'Semak atau ubah prefix command teks server.'],
      [['bot changelog'], 'Lihat perubahan versi Kirin.']
    ],
    examples: [
      ['/server userinfo', 'Semak maklumat akaun sendiri.'],
      ['/bot status', 'Buka laporan status bot.'],
      ['/bot changelog', 'Lihat perubahan versi bot.']
    ],
    guide: 'Command maklumat boleh digunakan terus. Sesetengah tetapan memerlukan permission pengurusan server.'
  },
  admin: {
    label: 'Admin / Owner', emoji: '⚙️', description: 'Tetapan server dan pengurusan Kirin Bot.',
    items: [
      [['server setup', 'server setaichannel', 'server settempvoice'], 'Tetapkan welcome, leave, log, AI channel dan temporary voice.'],
      [['server config export', 'server config import'], 'Simpan dan pulihkan tetapan server.'],
      [['notify notiftest', 'notify sources'], 'Uji notification dan semak keadaan semua source.'],
      [['music settings requestchannel', 'music settings 247', 'music settings filter', 'music settings equalizer', 'music settings skin'], 'Urus channel request dan tetapan audio lanjutan.'],
      [['community suggestconfig setchannel', 'moderation automod status'], 'Tetapan komuniti dan AutoMod.'],
      [['bot diagnostics', 'bot cleanup', 'bot cache', 'bot reload'], 'Diagnostik dan pengurusan dalaman untuk owner.'],
      [['bot backup', 'bot owner'], 'Backup data dan Owner Dashboard Kirin.'],
      [['bot presence set', 'bot presence auto', 'bot presence status', 'bot presence reset'], 'Tetapkan Activity Discord secara manual atau automatik.'],
    ],
    examples: [
      ['/server config export', 'Eksport tetapan untuk simpanan backup.'],
      ['/bot diagnostics', 'Semak diagnostik melalui owner console.']
    ],
    guide: 'Tetapan pentadbiran mengikuti permission server. Owner console dan backup hanya untuk pemilik bot.'
  }
};

function crop(value, limit) {
  const text = String(value ?? '');
  return text.length <= limit ? text : text.slice(0, limit - 1).replace(/[\uD800-\uDBFF]$/, '').replace(/\\$/, '') + '…';
}

function safe(value, limit = 1000) {
  return crop(String(value ?? '').replace(/[\u0000-\u001f]/g, ' ').replace(/@/g, '@\u200b').replace(/([\\`*_{}\[\]()<>#+\-.!|~])/g, '\\$1'), limit);
}

function validCommand(name) {
  const [root, ...parts] = name.split(' ');
  let command = registry.get(root);
  if (!command) return false;
  for (const part of parts) {
    command = command.options?.find(option => [1, 2].includes(option.type) && option.name === part);
    if (!command) return false;
  }
  return true;
}

// Keep curated descriptions, but never omit a newly registered command or subcommand.
const entries = Object.fromEntries(Object.entries(categories).map(([key, category]) => [key,
  category.items.map(([names, description]) => ({ names: names.filter(validCommand), description })).filter(item => item.names.length)
]));
const covered = new Set(Object.values(entries).flatMap(items => items.flatMap(item => item.names)));

function registeredCommandPaths(command) {
  const nested = (command.options || []).filter(option => [1, 2].includes(option.type));
  if (!nested.length) return [{ name: command.name, description: command.description }];
  const paths = [];
  for (const option of nested) {
    if (option.type === 1) {
      paths.push({ name: command.name + ' ' + option.name, description: option.description || command.description });
    } else {
      for (const child of option.options || []) {
        if (child.type === 1) {
          paths.push({
            name: command.name + ' ' + option.name + ' ' + child.name,
            description: child.description || option.description || command.description
          });
        }
      }
    }
  }
  return paths;
}

for (const command of registry.values()) {
  for (const path of registeredCommandPaths(command)) {
    if (!covered.has(path.name)) {
      entries.utility.push({ names: [path.name], description: path.description || 'Command tambahan.' });
    }
  }
}

function state(category = 'home', page = 0) {
  const key = Object.hasOwn(categories, category) ? category : 'home';
  const pages = key === 'home' ? 1 : Math.max(1, Math.ceil(entries[key].length / PAGE_SIZE));
  const number = Number(page);
  return { key, pages, page: Number.isSafeInteger(number) ? Math.max(0, Math.min(number, pages - 1)) : 0 };
}

function controlId(action, userId, current) { return `${PANEL}:${action}:${userId}:${current.key}:${current.page}`; }

function menuModal(userId, current) {
  const options = [
    { label: 'Semua kategori', value: 'home:0', emoji: '📖', default: current.key === 'home' },
    ...Object.entries(categories).map(([key, category]) => {
      const destination = state(key, key === current.key ? current.page : 0);
      return {
        label: category.label, value: `${key}:${destination.page}`, emoji: category.emoji,
        description: `Halaman ${destination.page + 1}/${destination.pages} · ${category.description}`.slice(0, 100),
        default: key === current.key
      };
    })
  ];
  if (current.page > 0) options.push({
    label: 'Halaman sebelumnya', value: `${current.key}:${current.page - 1}`, emoji: '◀️',
    description: `${categories[current.key].label} · Halaman ${current.page}/${current.pages}`
  });
  if (current.page + 1 < current.pages) options.push({
    label: 'Halaman seterusnya', value: `${current.key}:${current.page + 1}`, emoji: '▶️',
    description: `${categories[current.key].label} · Halaman ${current.page + 2}/${current.pages}`
  });
  const select = new StringSelectMenuBuilder().setCustomId('help_destination')
    .setPlaceholder('Pilih kategori atau halaman').setMinValues(1).setMaxValues(1).addOptions(options);
  return new ModalBuilder().setCustomId(`${PANEL}:choose:${userId}`).setTitle('Menu command')
    .addLabelComponents(new LabelBuilder().setLabel('Kategori dan halaman')
      .setDescription('Pilih kategori, atau tukar halaman kategori semasa.').setStringSelectMenuComponent(select));
}

function actions(userId, current) {
  return new ActionRowBuilder().addComponents(
    new ButtonBuilder().setStyle(ButtonStyle.Secondary).setLabel('Menu').setEmoji('📖').setCustomId(controlId('menu', userId, current)),
    new ButtonBuilder().setStyle(ButtonStyle.Secondary).setLabel('More Info').setEmoji('ℹ️').setCustomId(controlId('info', userId, current))
  );
}

function visible(current) { return current.key === 'home' ? [] : entries[current.key].slice(current.page * PAGE_SIZE, (current.page + 1) * PAGE_SIZE); }

function payload(guildId, userId, category = 'home', page = 0) {
  const current = state(category, page);
  const prefix = crop(prefixManager.get(guildId), 40);
  const embed = new EmbedBuilder().setColor(0x5865F2).setAuthor({ name: 'Kirin Help' });
  if (current.key === 'home') {
    embed.setTitle('📖 Pusat Command').setDescription([
      'Pilih kategori untuk lihat command yang kau perlukan.',
      ...Object.values(categories).map(item => `${item.emoji} **${item.label}**\n${item.description}`)
    ].join('\n\n')).setFooter({ text: `${Object.keys(categories).length} kategori · Prefix server: ${prefix}` });
  } else {
    const item = categories[current.key];
    embed.setTitle(`${item.emoji} ${item.label}`).setDescription([
      item.description,
      ...visible(current).map(entry => `${entry.names.map(name => `\`/${name}\``).join(' ')}\n${safe(entry.description, 350)}`)
    ].join('\n\n')).setFooter({ text: `${item.label} · Halaman ${current.page + 1}/${current.pages} · Prefix server: ${prefix}` });
  }
  return { embeds: [embed], components: [actions(userId, current)], allowedMentions: { parse: [], repliedUser: false } };
}

function infoModal(guildId, userId, current) {
  const item = current.key === 'home' ? {
    emoji: '📖', label: 'Pusat Command', description: 'Pilih kategori untuk lihat command dan contoh penggunaan.',
    examples: [['/help', 'Buka panel bantuan Kirin.'], ['/play query:Gurenge', 'Cari lagu melalui slash command.'], ['{prefix}p Gurenge', 'Main lagu menggunakan prefix server.']],
    guide: 'Taip / dalam channel, pilih command dan isi pilihan yang diminta. Pilih kategori di panel untuk meneroka command lain.'
  } : categories[current.key];
  const prefix = crop(prefixManager.get(guildId), 40);
  const blocks = [
    `### ${item.emoji} ${item.label}\n${item.description}`,
    '**Contoh penggunaan**\n' + item.examples.map(([command, description]) => `\`${command.replaceAll('{prefix}', prefix).replace(/`/g, '')}\`\n${description}`).join('\n\n')
  ];
  const names = [...new Set(visible(current).flatMap(entry => entry.names.map(name => name.split(' ')[0])))];
  const subcommands = names.flatMap(name => {
    const command = registry.get(name);
    const options = (command?.options || []).filter(option => [1, 2].includes(option.type));
    return options.length ? [`**/${name}** · ${options.map(option => option.name).join(', ')}`] : [];
  });
  if (subcommands.length) blocks.push('**Subcommand pada halaman ini**\n' + crop(subcommands.join('\n'), 2000));
  blocks.push('**Cara guna**\n' + item.guide + '\n\n**Prefix server** · ' + safe(prefix, 100));
  const modal = new ModalBuilder().setCustomId(`${PANEL}:modal:${userId}`).setTitle('Panduan command');
  let remaining = 3900;
  for (const block of blocks) {
    if (remaining <= 0) break;
    const content = crop(block, remaining);
    modal.addTextDisplayComponents(new TextDisplayBuilder().setContent(content));
    remaining -= content.length;
  }
  return modal;
}

async function component(i) {
  const customId = String(i.customId || '');
  const legacy = /^help_category_(\d{17,20})$/.exec(customId);
  const submit = /^help_panel:modal:(\d{17,20})$/.exec(customId);
  const choose = /^help_panel:choose:(\d{17,20})$/.exec(customId);
  const button = /^help_panel:(prev|next|page|menu|info):(\d{17,20}):(home|music|anime|adult|video|notify|community|moderation|utility|admin):(\d{1,4})$/.exec(customId);
  if (!customId.startsWith('help_category_') && !customId.startsWith(`${PANEL}:`)) return false;
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  const owner = legacy?.[1] || submit?.[1] || choose?.[1] || button?.[2];
  if (!owner || owner !== i.user.id) { await reply('❌ Menu help ini milik pengguna lain atau sudah tidak sah.'); return true; }
  if (!i.inGuild()) { await reply('❌ Gunakan menu help dalam server.'); return true; }
  if (submit && i.isModalSubmit()) { await i.deferUpdate(); return true; }
  if (i.message?.author?.id !== i.client.user.id) { await reply('❌ Kawalan ini bukan daripada panel Kirin.'); return true; }
  if (choose && i.isModalSubmit()) {
    let value;
    try { value = i.fields.getStringSelectValues('help_destination')?.[0]; }
    catch { await reply('❌ Pilihan menu tidak dapat dibaca. Cuba buka Menu semula.'); return true; }
    const destination = /^(home|music|anime|adult|video|notify|community|moderation|utility|admin):(\d{1,4})$/.exec(String(value || ''));
    if (!destination) { await reply('❌ Kategori atau halaman ini tidak tersedia.'); return true; }
    const current = state(destination[1], Number(destination[2]));
    if (current.page !== Number(destination[2])) { await reply('❌ Halaman ini tidak tersedia.'); return true; }
    await i.update(payload(i.guildId, i.user.id, current.key, current.page)); return true;
  }
  if (legacy && i.isStringSelectMenu()) {
    const category = i.values?.[0];
    if (category !== 'home' && !Object.hasOwn(categories, category)) { await reply('❌ Kategori ini tidak tersedia.'); return true; }
    await i.update(payload(i.guildId, i.user.id, category)); return true;
  }
  if (button && i.isButton()) {
    const current = state(button[3], Number(button[4]));
    if (button[1] === 'menu') await i.showModal(menuModal(i.user.id, current));
    else if (button[1] === 'info') await i.showModal(infoModal(i.guildId, i.user.id, current));
    else if (button[1] === 'page') await i.deferUpdate();
    else await i.update(payload(i.guildId, i.user.id, current.key, current.page + (button[1] === 'next' ? 1 : -1)));
    return true;
  }
  await reply('❌ Kawalan help ini tidak tersedia.'); return true;
}

module.exports = { payload, component };
