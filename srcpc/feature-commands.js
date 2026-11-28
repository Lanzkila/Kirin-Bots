const { SlashCommandBuilder, PermissionFlagsBits, ChannelType } = require('discord.js');

const onOff = o => o.setName('state').setDescription('ON atau OFF').setRequired(true).addChoices({ name: 'ON', value: 'on' }, { name: 'OFF', value: 'off' });
const watchStatus = o => o.setName('status').setDescription('Status watchlist').setRequired(true).addChoices(
  { name: 'Plan to Watch', value: 'PLANNING' },
  { name: 'Watching', value: 'WATCHING' },
  { name: 'Completed', value: 'COMPLETED' },
  { name: 'Paused', value: 'PAUSED' },
  { name: 'Dropped', value: 'DROPPED' }
);

module.exports = [
  new SlashCommandBuilder().setName('musicconfig').setDescription('Tetapan tambahan sistem muzik').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('requestchannel').setDescription('Tetapkan channel khas request muzik').addChannelOption(o => o.setName('channel').setDescription('Channel request').addChannelTypes(ChannelType.GuildText).setRequired(true)))
    .addSubcommand(s => s.setName('removechannel').setDescription('Buang had channel request muzik'))
    .addSubcommand(s => s.setName('247').setDescription('Kekalkan bot dalam voice walaupun queue kosong').addStringOption(onOff))
    .addSubcommand(s => s.setName('voteskip').setDescription('Benarkan vote skip untuk pengguna biasa').addStringOption(onOff))
    .addSubcommand(s => s.setName('filter').setDescription('Tetapkan filter FFmpeg untuk lagu seterusnya').addStringOption(o => o.setName('preset').setDescription('Preset audio').setRequired(true).addChoices(
      { name: 'Off', value: 'off' }, { name: 'Bass Boost', value: 'bass' }, { name: 'Nightcore', value: 'nightcore' }, { name: 'Vaporwave', value: 'vaporwave' }, { name: 'Karaoke', value: 'karaoke' }
    )))
    .addSubcommand(s => s.setName('status').setDescription('Lihat semua tetapan muzik tambahan'))
    .addSubcommand(s => s.setName('resume').setDescription('Pulihkan sesi muzik sebelum restart jika ada')),
  new SlashCommandBuilder().setName('voteskip').setDescription('Vote untuk skip lagu semasa'),
  new SlashCommandBuilder().setName('mystats').setDescription('Lihat statistik muzik per-user').addUserOption(o => o.setName('user').setDescription('Pengguna pilihan; kosong = diri sendiri')),
  new SlashCommandBuilder().setName('musicstats').setDescription('Lihat statistik muzik server'),

  new SlashCommandBuilder().setName('character').setDescription('Cari character anime/manga di AniList').addStringOption(o => o.setName('name').setDescription('Nama character').setRequired(true)),
  new SlashCommandBuilder().setName('seiyuu').setDescription('Cari seiyuu / voice actor di AniList').addStringOption(o => o.setName('name').setDescription('Nama seiyuu').setRequired(true)),
  new SlashCommandBuilder().setName('animerandom').setDescription('Gacha anime rawak daripada AniList')
    .addStringOption(o => o.setName('genre').setDescription('Genre, contoh: Action, Romance, Comedy'))
    .addIntegerOption(o => o.setName('min_score').setDescription('Minimum score 0–100').setMinValue(0).setMaxValue(100))
    .addStringOption(o => o.setName('status').setDescription('Status anime').addChoices({ name: 'Airing', value: 'RELEASING' }, { name: 'Finished', value: 'FINISHED' }, { name: 'Not Yet Released', value: 'NOT_YET_RELEASED' })),
  new SlashCommandBuilder().setName('watchlist').setDescription('Watchlist anime per-user')
    .addSubcommand(s => s.setName('add').setDescription('Tambah anime menggunakan AniList ID').addIntegerOption(o => o.setName('id').setDescription('AniList anime ID').setMinValue(1).setRequired(true)).addStringOption(o => o.setName('status').setDescription('Status watchlist').addChoices({ name: 'Plan to Watch', value: 'PLANNING' }, { name: 'Watching', value: 'WATCHING' }, { name: 'Completed', value: 'COMPLETED' }, { name: 'Paused', value: 'PAUSED' }, { name: 'Dropped', value: 'DROPPED' })))
    .addSubcommand(s => s.setName('remove').setDescription('Buang anime daripada watchlist').addIntegerOption(o => o.setName('id').setDescription('AniList anime ID').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('status').setDescription('Tukar status anime dalam watchlist').addIntegerOption(o => o.setName('id').setDescription('AniList anime ID').setMinValue(1).setRequired(true)).addStringOption(watchStatus))
    .addSubcommand(s => s.setName('list').setDescription('Lihat watchlist sendiri')),
  new SlashCommandBuilder().setName('countdown').setDescription('Countdown episod anime seterusnya').addStringOption(o => o.setName('name').setDescription('Nama anime').setRequired(true)),

  new SlashCommandBuilder().setName('suggest').setDescription('Hantar cadangan kepada server').addStringOption(o => o.setName('text').setDescription('Cadangan').setMaxLength(1500).setRequired(true)),
  new SlashCommandBuilder().setName('suggestconfig').setDescription('Tetapan sistem suggestion').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('setchannel').setDescription('Tetapkan channel suggestion').addChannelOption(o => o.setName('channel').setDescription('Channel suggestion').addChannelTypes(ChannelType.GuildText).setRequired(true)))
    .addSubcommand(s => s.setName('removechannel').setDescription('Buang channel suggestion')),
  new SlashCommandBuilder().setName('suggeststatus').setDescription('Ubah status suggestion').setDefaultMemberPermissions(PermissionFlagsBits.ManageMessages)
    .addIntegerOption(o => o.setName('id').setDescription('Suggestion ID').setMinValue(1).setRequired(true))
    .addStringOption(o => o.setName('status').setDescription('Status baru').setRequired(true).addChoices({ name: 'Pending', value: 'pending' }, { name: 'Accepted', value: 'accepted' }, { name: 'Rejected', value: 'rejected' })),

  new SlashCommandBuilder().setName('ticket').setDescription('Sistem ticket/support')
    .addSubcommand(s => s.setName('panel').setDescription('Buat panel Open Ticket').addChannelOption(o => o.setName('channel').setDescription('Channel panel; kosong = channel semasa').addChannelTypes(ChannelType.GuildText)).addChannelOption(o => o.setName('category').setDescription('Category tempat ticket dibuat').addChannelTypes(ChannelType.GuildCategory)))
    .addSubcommand(s => s.setName('close').setDescription('Tutup ticket semasa')),

  new SlashCommandBuilder().setName('case').setDescription('Lihat moderation case').setDefaultMemberPermissions(PermissionFlagsBits.ModerateMembers).addIntegerOption(o => o.setName('id').setDescription('Case ID').setMinValue(1).setRequired(true)),
  new SlashCommandBuilder().setName('cases').setDescription('Lihat moderation cases seorang user').setDefaultMemberPermissions(PermissionFlagsBits.ModerateMembers).addUserOption(o => o.setName('user').setDescription('Pengguna sasaran').setRequired(true)),
  new SlashCommandBuilder().setName('caseadmin').setDescription('Kelola moderation case').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('delete').setDescription('Padam satu case').addIntegerOption(o => o.setName('id').setDescription('Case ID').setMinValue(1).setRequired(true))),

  new SlashCommandBuilder().setName('automod').setDescription('Tetapan AutoMod Kirin').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('status').setDescription('Lihat tetapan AutoMod'))
    .addSubcommand(s => s.setName('spam').setDescription('Anti spam').addStringOption(onOff))
    .addSubcommand(s => s.setName('duplicates').setDescription('Anti mesej duplicate').addStringOption(onOff))
    .addSubcommand(s => s.setName('mentions').setDescription('Anti mention spam').addStringOption(onOff))
    .addSubcommand(s => s.setName('invites').setDescription('Sekat Discord invite').addStringOption(onOff))
    .addSubcommand(s => s.setName('caps').setDescription('Anti excessive caps').addStringOption(onOff)),

  new SlashCommandBuilder().setName('temprole').setDescription('Beri role sementara').setDefaultMemberPermissions(PermissionFlagsBits.ManageRoles)
    .addUserOption(o => o.setName('user').setDescription('Pengguna').setRequired(true))
    .addRoleOption(o => o.setName('role').setDescription('Role sementara').setRequired(true))
    .addIntegerOption(o => o.setName('minutes').setDescription('Tempoh dalam minit').setMinValue(1).setMaxValue(525600).setRequired(true)),

  new SlashCommandBuilder().setName('rolemenu').setDescription('Buat button role menu').setDefaultMemberPermissions(PermissionFlagsBits.ManageRoles)
    .addSubcommand(s => s.setName('create').setDescription('Buat role menu di channel semasa')
      .addStringOption(o => o.setName('title').setDescription('Tajuk menu').setMaxLength(100).setRequired(true))
      .addRoleOption(o => o.setName('role1').setDescription('Role 1').setRequired(true))
      .addRoleOption(o => o.setName('role2').setDescription('Role 2'))
      .addRoleOption(o => o.setName('role3').setDescription('Role 3'))
      .addRoleOption(o => o.setName('role4').setDescription('Role 4'))
      .addRoleOption(o => o.setName('role5').setDescription('Role 5'))),

  new SlashCommandBuilder().setName('config').setDescription('Backup/restore tetapan bot').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('export').setDescription('Export config server sebagai JSON'))
    .addSubcommand(s => s.setName('import').setDescription('Import config JSON').addAttachmentOption(o => o.setName('file').setDescription('Fail JSON daripada /config export').setRequired(true))),

  new SlashCommandBuilder().setName('notiftest').setDescription('Uji rupa dan penghantaran notification')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addStringOption(o => o.setName('source').setDescription('Jenis notification untuk diuji').setRequired(true).addChoices(
      { name: 'Semua', value: 'all' },
      { name: 'AniList', value: 'anilist' },
      { name: 'MAL News', value: 'mal' },
      { name: 'Social', value: 'social' },
      { name: 'Telegram', value: 'telegram' },
      { name: 'Notify / RSS', value: 'notify' }
    ))
    .addChannelOption(o => o.setName('channel').setDescription('Channel test; kosong = channel semasa').addChannelTypes(ChannelType.GuildText)),

  new SlashCommandBuilder().setName('sources').setDescription('Source Health Dashboard semua notification')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild),

  new SlashCommandBuilder().setName('quiet').setDescription('Quiet Hours notification server')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('set').setDescription('Tetapkan waktu notification disimpan dahulu')
      .addStringOption(o => o.setName('start').setDescription('Mula HH:MM, contoh 23:00').setRequired(true))
      .addStringOption(o => o.setName('end').setDescription('Tamat HH:MM, contoh 07:00').setRequired(true))
      .addStringOption(o => o.setName('timezone').setDescription('Timezone IANA, contoh Asia/Kuala_Lumpur')))
    .addSubcommand(s => s.setName('status').setDescription('Lihat Quiet Hours dan jumlah pending'))
    .addSubcommand(s => s.setName('off').setDescription('Matikan Quiet Hours'))
    .addSubcommand(s => s.setName('flush').setDescription('Hantar pending sekarang walaupun masih Quiet Hours')),

  new SlashCommandBuilder().setName('backup').setDescription('Owner: ZIP semua data persistent Kirin Bot'),
  new SlashCommandBuilder().setName('owner').setDescription('Owner Dashboard Kirin Bot'),

  new SlashCommandBuilder().setName('changelog').setDescription('Lihat perubahan versi Kirin Bot'),
  new SlashCommandBuilder().setName('bot').setDescription('Owner console Kirin Bot')
    .addSubcommand(s => s.setName('diagnostics').setDescription('Diagnostik dependency dan health'))
    .addSubcommand(s => s.setName('cleanup').setDescription('Bersihkan cache/data lama yang selamat'))
    .addSubcommand(s => s.setName('cache').setDescription('Lihat ringkasan cache/memory'))
    .addSubcommand(s => s.setName('reload').setDescription('Reload config store tanpa restart'))
];
