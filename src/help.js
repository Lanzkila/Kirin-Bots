const {
  EmbedBuilder, ActionRowBuilder, StringSelectMenuBuilder, ButtonBuilder,
  ButtonStyle, MessageFlags, ModalBuilder, TextDisplayBuilder, LabelBuilder
} = require('discord.js');
const prefixManager = require('./prefix');
const definitions = require('./commands');

const PANEL = 'help_panel';
const PAGE_SIZE = 6;
const registry = new Map(definitions.map(command => {
  const data = typeof command.toJSON === 'function' ? command.toJSON() : command;
  return [data.name, data];
}));

const categories = {
  music: {
    label: 'Music', emoji: '🎵', description: 'Main lagu, urus queue dan playlist.',
    items: [
      [['play'], 'Cari lagu atau mainkan pautan audio.'],
      [['join'], 'Bawa bot masuk ke voice channel.'],
      [['pause', 'resume'], 'Jeda dan sambung lagu semasa.'],
      [['skip', 'stop'], 'Langkau lagu atau hentikan playback.'],
      [['queue', 'nowplaying'], 'Lihat senarai lagu dan player semasa.'],
      [['loop', 'back', 'shuffle', 'autoplay'], 'Ulang lagu, main semula, rawakkan queue dan sambung secara automatik.'],
      [['volume'], 'Laraskan kelantangan player.'],
      [['playlist'], 'Simpan, muatkan dan urus playlist sendiri.'],
      [['history', 'favorites'], 'Lihat sejarah lagu dan lagu kegemaran.'],
      [['voteskip'], 'Undi untuk melangkau lagu.'],
      [['mystats', 'musicstats'], 'Lihat statistik muzik sendiri dan server.'],
      [['dj', 'musicconfig'], 'Tetapan DJ dan player untuk pentadbir.'],
      [['j', 'p', 'u', 'r', 'k', 's', 'q', 'l', 'n'], 'Alias pendek untuk join, play, pause, resume, skip, stop, queue, loop dan nowplaying.']
    ],
    examples: [
      ['/play query:Gurenge', 'Cari lagu menggunakan slash command.'],
      ['{prefix}p Gurenge', 'Main lagu menggunakan prefix server.'],
      ['/volume amount:80', 'Tetapkan kelantangan kepada 80%.']
    ],
    guide: 'Masuk voice channel sebelum memainkan lagu. Kawalan tertentu mengikuti tetapan DJ server.'
  },
  anime: {
    label: 'Anime', emoji: '🌸', description: 'Carian anime, watak, seiyuu dan watchlist.',
    items: [
      [['anilist'], 'Terokai anime bermusim, trending, studio, manga dan staff; urus reminder airing sendiri.'],
      [['character'], 'Cari maklumat watak daripada AniList.'],
      [['seiyuu'], 'Cari pelakon suara dan watak lakonannya.'],
      [['animerandom'], 'Dapatkan anime rawak mengikut pilihan carian.'],
      [['watchlist'], 'Urus Plan to Watch, Watching dan Completed sendiri.'],
      [['countdown'], 'Semak masa ke episod anime seterusnya.'],
      [['animecompare'], 'Bandingkan maklumat MAL dengan AniList.'],
      [['animeairing'], 'Lihat jadual anime akan datang.']
    ],
    examples: [
      ['{prefix}character Frieren', 'Cari maklumat watak Frieren.'],
      ['{prefix}seiyuu Kana Hanazawa', 'Cari maklumat seiyuu.'],
      ['{prefix}compare Frieren', 'Buka perbandingan MAL dan AniList.']
    ],
    guide: 'Gunakan nama anime, watak atau seiyuu yang mahu dicari. Watchlist dan reminder peribadi disimpan untuk akaun kau.'
  },
  notify: {
    label: 'Notification', emoji: '🔔', description: 'AniList, MAL News, feed dan video.',
    items: [
      [['anilist setchannel'], 'Tetapkan channel notifikasi airing server.'],
      [['malnews'], 'Urus feed berita MyAnimeList dan role ping.'],
      [['social'], 'Urus notifikasi YouTube, Twitch dan GitHub.'],
      [['notify'], 'Urus RSS dan sumber notifikasi lain.'],
      [['video'], 'Paparkan kad video daripada pautan yang disokong.'],
      [['telegram'], 'Urus bridge dan notifikasi daripada Telegram.'],
      [['notiftest'], 'Uji rupa dan penghantaran notifikasi.'],
      [['sources'], 'Semak kesihatan sumber notifikasi.'],
      [['quiet'], 'Tetapkan Quiet Hours dan urus notifikasi yang menunggu.']
    ],
    examples: [
      ['/malnews status', 'Semak tetapan feed MAL News.'],
      ['{prefix}video https://www.youtube.com/watch?v=DknvOzqQCTo', 'Paparkan kad untuk pautan video.'],
      ['/quiet status', 'Semak tetapan Quiet Hours server.']
    ],
    guide: 'Pilih subcommand untuk sumber yang mahu diurus. Tetapan channel dan role memerlukan permission yang sesuai.'
  },
  community: {
    label: 'Community', emoji: '💬', description: 'Suggestion, ticket dan role komuniti.',
    items: [
      [['suggest'], 'Hantar cadangan untuk komuniti mengundi.'],
      [['suggestconfig'], 'Tetapkan channel suggestion server.'],
      [['suggeststatus'], 'Tandakan cadangan sebagai Pending, Accepted atau Rejected.'],
      [['ticket'], 'Sediakan panel support dan tutup ticket.'],
      [['rolemenu'], 'Sediakan pilihan role melalui butang.'],
      [['temprole'], 'Beri role sementara dengan tempoh tamat.']
    ],
    examples: [
      ['/suggest text:Tambah malam movie anime', 'Hantar cadangan kepada komuniti.'],
      ['/ticket panel', 'Sediakan panel support dalam channel.'],
      ['/ticket close', 'Tutup ticket semasa.']
    ],
    guide: 'Gunakan ticket dan suggestion untuk urusan komuniti. Tetapan panel, status dan role mengikuti permission server.'
  },
  moderation: {
    label: 'Moderation', emoji: '🛡️', description: 'Amaran, sekatan dan rekod kes.',
    items: [
      [['warn', 'warnings', 'clearwarnings'], 'Beri, semak dan kosongkan amaran ahli.'],
      [['timeout'], 'Hadkan interaksi ahli buat sementara waktu.'],
      [['kick', 'ban', 'unban'], 'Urus akses ahli ke server.'],
      [['purge'], 'Padam kumpulan mesej.'],
      [['lock', 'unlock', 'slowmode'], 'Kawal akses dan kadar mesej dalam channel.'],
      [['case', 'cases', 'caseadmin'], 'Semak dan urus rekod kes moderasi.'],
      [['automod'], 'Urus perlindungan spam, invite dan mention berlebihan.']
    ],
    examples: [
      ['/warn user:@Ahli reason:Spam', 'Beri amaran berserta sebab.'],
      ['/warnings user:@Ahli', 'Semak amaran seorang ahli.']
    ],
    guide: 'Tindakan mengikuti permission dan hierarki role. Pilih ahli atau channel melalui pilihan slash command.'
  },
  utility: {
    label: 'Utility', emoji: '🧰', description: 'Maklumat pengguna, reminder dan statistik.',
    items: [
      [['help'], 'Buka pusat command Kirin.'],
      [['status', 'ping'], 'Semak status bot dan respons sambungan.'],
      [['userinfo', 'serverinfo', 'avatar'], 'Lihat maklumat pengguna, server dan gambar profil.'],
      [['rank', 'leaderboard', 'serverstats'], 'Semak level, kedudukan dan statistik server.'],
      [['reminder'], 'Tetapkan reminder peribadi.'],
      [['ai', 'setaichannel'], 'Gunakan AI dan tetapkan channelnya.'],
      [['prefix'], 'Semak atau ubah prefix command teks server.'],
      [['config'], 'Eksport atau import tetapan server.'],
      [['changelog'], 'Lihat perubahan versi Kirin.']
    ],
    examples: [
      ['/userinfo', 'Semak maklumat akaun sendiri.'],
      ['/status', 'Buka laporan status bot.'],
      ['/changelog', 'Lihat perubahan versi bot.']
    ],
    guide: 'Command maklumat boleh digunakan terus. Sesetengah tetapan memerlukan permission pengurusan server.'
  },
  admin: {
    label: 'Admin / Owner', emoji: '⚙️', description: 'Tetapan server dan pengurusan bot.',
    items: [
      [['setup'], 'Tetapkan welcome, leave, log, error-log dan auto-role.'],
      [['musicconfig'], 'Urus channel request, 24/7, filter dan rupa player.'],
      [['suggestconfig'], 'Urus channel sistem suggestion.'],
      [['automod'], 'Tetapkan perlindungan automatik komuniti.'],
      [['config export', 'config import'], 'Simpan dan pulihkan tetapan server.'],
      [['bot'], 'Diagnostics, cleanup, cache dan reload untuk owner.'],
      [['settempvoice'], 'Tetapkan voice channel pencipta temp channel.'],
      [['backup'], 'Sediakan backup data bot untuk owner.'],
      [['owner'], 'Buka Owner Dashboard Kirin.']
    ],
    examples: [
      ['/config export', 'Eksport tetapan untuk simpanan backup.'],
      ['/bot diagnostics', 'Semak diagnostik melalui owner console.']
    ],
    guide: 'Tetapan pentadbiran mengikuti permission server. Owner console hanya untuk owner bot atau server yang dibenarkan.'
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

// Keep curated descriptions, but never omit a newly registered command from the help panel.
const entries = Object.fromEntries(Object.entries(categories).map(([key, category]) => [key,
  category.items.map(([names, description]) => ({ names: names.filter(validCommand), description })).filter(item => item.names.length)
]));
const covered = new Set(Object.values(entries).flatMap(items => items.flatMap(item => item.names.map(name => name.split(' ')[0]))));
for (const command of registry.values()) {
  if (!covered.has(command.name)) entries.utility.push({ names: [command.name], description: command.description });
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
  const button = /^help_panel:(prev|next|page|menu|info):(\d{17,20}):(home|music|anime|notify|community|moderation|utility|admin):(\d{1,4})$/.exec(customId);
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
    const destination = /^(home|music|anime|notify|community|moderation|utility|admin):(\d{1,4})$/.exec(String(value || ''));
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
