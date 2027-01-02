const { SlashCommandBuilder, PermissionFlagsBits, ChannelType } = require('discord.js');
const extraCommands = [...require('./feature-commands'), ...require('../l4d2/commands'), ...require('../adult/commands')];

const reason = option => option.setName('reason').setDescription('Sebab tindakan').setRequired(false);
const target = option => option.setName('user').setDescription('Pengguna sasaran').setRequired(true);

const commands = [
  new SlashCommandBuilder().setName('help').setDescription('Lihat semua command bot'),
  new SlashCommandBuilder().setName('ping').setDescription('Semak respons bot'),
  new SlashCommandBuilder().setName('userinfo').setDescription('Maklumat pengguna').addUserOption(o => o.setName('user').setDescription('Kosong = diri sendiri')),
  new SlashCommandBuilder().setName('serverinfo').setDescription('Maklumat server'),
  new SlashCommandBuilder().setName('setup').setDescription('Tetapan bot untuk server ini')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addChannelOption(o => o.setName('welcome_channel').setDescription('Channel welcome').addChannelTypes(ChannelType.GuildText))
    .addChannelOption(o => o.setName('leave_channel').setDescription('Channel leave').addChannelTypes(ChannelType.GuildText))
    .addChannelOption(o => o.setName('log_channel').setDescription('Channel log moderation').addChannelTypes(ChannelType.GuildText))
    .addChannelOption(o => o.setName('error_log_channel').setDescription('Channel khas error bot').addChannelTypes(ChannelType.GuildText))
    .addRoleOption(o => o.setName('auto_role').setDescription('Role automatik untuk ahli baru')),
  new SlashCommandBuilder().setName('warn').setDescription('Beri amaran kepada ahli').setDefaultMemberPermissions(PermissionFlagsBits.ModerateMembers).addUserOption(target).addStringOption(reason),
  new SlashCommandBuilder().setName('warnings').setDescription('Lihat semua amaran ahli').setDefaultMemberPermissions(PermissionFlagsBits.ModerateMembers).addUserOption(target),
  new SlashCommandBuilder().setName('clearwarnings').setDescription('Padam semua amaran ahli').setDefaultMemberPermissions(PermissionFlagsBits.ModerateMembers).addUserOption(target),
  new SlashCommandBuilder().setName('timeout').setDescription('Sekat ahli daripada berinteraksi sementara').setDefaultMemberPermissions(PermissionFlagsBits.ModerateMembers)
    .addUserOption(target).addIntegerOption(o => o.setName('minutes').setDescription('Tempoh 1–40320 minit').setMinValue(1).setMaxValue(40320).setRequired(true)).addStringOption(reason),
  new SlashCommandBuilder().setName('kick').setDescription('Keluarkan ahli daripada server').setDefaultMemberPermissions(PermissionFlagsBits.KickMembers).addUserOption(target).addStringOption(reason),
  new SlashCommandBuilder().setName('ban').setDescription('Sekat ahli daripada masuk server').setDefaultMemberPermissions(PermissionFlagsBits.BanMembers).addUserOption(target).addStringOption(reason),
  new SlashCommandBuilder().setName('unban').setDescription('Buka sekatan ahli melalui User ID').setDefaultMemberPermissions(PermissionFlagsBits.BanMembers)
    .addStringOption(o => o.setName('user_id').setDescription('ID pengguna').setRequired(true)).addStringOption(reason),
  new SlashCommandBuilder().setName('purge').setDescription('Padam beberapa mesej terkini').setDefaultMemberPermissions(PermissionFlagsBits.ManageMessages)
    .addIntegerOption(o => o.setName('amount').setDescription('1–100 mesej').setMinValue(1).setMaxValue(100).setRequired(true)),
  new SlashCommandBuilder().setName('lock').setDescription('Kunci channel daripada mesej baru').setDefaultMemberPermissions(PermissionFlagsBits.ManageChannels),
  new SlashCommandBuilder().setName('unlock').setDescription('Buka semula channel yang dikunci').setDefaultMemberPermissions(PermissionFlagsBits.ManageChannels),
  new SlashCommandBuilder().setName('slowmode').setDescription('Tetapkan jarak masa antara mesej').setDefaultMemberPermissions(PermissionFlagsBits.ManageChannels)
    .addIntegerOption(o => o.setName('seconds').setDescription('0 untuk tutup, maksimum 21600').setMinValue(0).setMaxValue(21600).setRequired(true)),
  new SlashCommandBuilder().setName('ai').setDescription('Tanya Gemini AI').addStringOption(o => o.setName('prompt').setDescription('Soalan untuk AI').setRequired(true)),
  new SlashCommandBuilder().setName('setaichannel').setDescription('Tetapkan channel AI khas').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild).addChannelOption(o => o.setName('channel').setDescription('Channel AI').addChannelTypes(ChannelType.GuildText).setRequired(true)),
  new SlashCommandBuilder().setName('rank').setDescription('Lihat level dan XP').addUserOption(o => o.setName('user').setDescription('Pengguna pilihan')),
  new SlashCommandBuilder().setName('leaderboard').setDescription('Top level server'),
  new SlashCommandBuilder().setName('settempvoice').setDescription('Tetapkan voice pencipta temp channel').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild).addChannelOption(o => o.setName('channel').setDescription('Voice pencipta').addChannelTypes(ChannelType.GuildVoice).setRequired(true)),
  new SlashCommandBuilder().setName('reminder').setDescription('Buat reminder').addIntegerOption(o => o.setName('minutes').setDescription('Minit dari sekarang').setMinValue(1).setMaxValue(525600).setRequired(true)).addStringOption(o => o.setName('text').setDescription('Isi reminder').setRequired(true)),
  new SlashCommandBuilder().setName('serverstats').setDescription('Statistik server dan aktiviti'),
  new SlashCommandBuilder().setName('prefix').setDescription('Lihat atau tukar simbol command bot')
    .addSubcommand(s => s.setName('show').setDescription('Lihat simbol prefix yang sedang digunakan'))
    .addSubcommand(s => s.setName('set').setDescription('Tukar simbol prefix bot').addStringOption(o => o.setName('symbol').setDescription('Contoh: = atau !').setMinLength(1).setMaxLength(3).setRequired(true)))
    .addSubcommand(s => s.setName('reset').setDescription('Kembalikan prefix kepada simbol ~')),
  new SlashCommandBuilder().setName('animeairing').setDescription('Anime yang akan airing').addIntegerOption(o => o.setName('hours').setDescription('Dalam berapa jam').setMinValue(1).setMaxValue(168)),
  new SlashCommandBuilder().setName('anilist').setDescription('Kelola notifikasi anime daripada AniList')
    .addSubcommand(s => s.setName('setchannel').setDescription('Tetapkan channel notifikasi').addChannelOption(o => o.setName('channel').setDescription('Channel tujuan').addChannelTypes(ChannelType.GuildText).setRequired(true)))
    .addSubcommand(s => s.setName('removechannel').setDescription('Matikan channel notifikasi'))
    .addSubcommand(s => s.setName('setrole').setDescription('Tetapkan role yang akan di-ping').addRoleOption(o => o.setName('role').setDescription('Role notifikasi anime').setRequired(true)))
    .addSubcommand(s => s.setName('removerole').setDescription('Buang role ping'))
    .addSubcommand(s => s.setName('add').setDescription('Langgan anime menggunakan ID AniList').addIntegerOption(o => o.setName('id').setDescription('ID anime pada AniList').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('remove').setDescription('Buang anime daripada langganan').addIntegerOption(o => o.setName('id').setDescription('ID anime pada AniList').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('list').setDescription('Lihat tetapan dan senarai langganan'))
    .addSubcommand(s => s.setName('clear').setDescription('Kosongkan semua langganan'))
    .addSubcommand(s => s.setName('test').setDescription('Hantar contoh kad notifikasi'))
    .addSubcommand(s => s.setName('follow').setDescription('Ikut anime untuk reminder per-user').addIntegerOption(o => o.setName('id').setDescription('AniList anime ID').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('unfollow').setDescription('Buang reminder anime per-user').addIntegerOption(o => o.setName('id').setDescription('AniList anime ID').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('mylist').setDescription('Lihat reminder anime per-user kamu'))
    .addSubcommand(s => s.setName('seasonal').setDescription('Senarai anime mengikut musim')
      .addStringOption(o => o.setName('season').setDescription('Musim anime; kosong = musim semasa').addChoices({name:'Winter',value:'WINTER'},{name:'Spring',value:'SPRING'},{name:'Summer',value:'SUMMER'},{name:'Fall',value:'FALL'}))
      .addIntegerOption(o => o.setName('year').setDescription('Tahun anime; kosong = tahun semasa').setMinValue(1940).setMaxValue(2100)))
    .addSubcommand(s => s.setName('schedule').setDescription('Jadual anime untuk satu season')
      .addStringOption(o => o.setName('season').setDescription('Musim anime; kosong = musim semasa').addChoices({name:'Winter',value:'WINTER'},{name:'Spring',value:'SPRING'},{name:'Summer',value:'SUMMER'},{name:'Fall',value:'FALL'}))
      .addIntegerOption(o => o.setName('year').setDescription('Tahun anime; kosong = tahun semasa').setMinValue(1940).setMaxValue(2100)))
    .addSubcommand(s => s.setName('studio').setDescription('Cari studio anime').addStringOption(o => o.setName('name').setDescription('Nama studio').setRequired(true)))
    .addSubcommand(s => s.setName('manga').setDescription('Cari maklumat manga').addStringOption(o => o.setName('name').setDescription('Nama manga').setRequired(true)))
    .addSubcommand(s => s.setName('staff').setDescription('Cari seiyuu atau staff anime').addStringOption(o => o.setName('name').setDescription('Nama staff').setRequired(true)))
    .addSubcommand(s => s.setName('trending').setDescription('Lihat anime atau manga trending').addStringOption(o => o.setName('type').setDescription('Jenis media').addChoices({name:'Anime',value:'ANIME'},{name:'Manga',value:'MANGA'}))),
  new SlashCommandBuilder().setName('presence').setDescription('Tetapkan Discord Activity bot (global semua server)')
    .addSubcommand(s => s.setName('set').setDescription('Tetapkan satu Activity manual')
      .addStringOption(o => o.setName('type').setDescription('Jenis Activity').setRequired(true)
        .addChoices(
          { name: 'Playing', value: 'playing' },
          { name: 'Listening', value: 'listening' },
          { name: 'Watching', value: 'watching' },
          { name: 'Competing', value: 'competing' }
        ))
      .addStringOption(o => o.setName('text').setDescription('Teks yang dipaparkan di bawah nama bot').setMinLength(1).setMaxLength(128).setRequired(true)))
    .addSubcommand(s => s.setName('auto').setDescription('Hidup atau matikan Auto Presence')
      .addStringOption(o => o.setName('state').setDescription('Keadaan Auto').setRequired(true)
        .addChoices({ name: 'ON', value: 'on' }, { name: 'OFF', value: 'off' }))
      .addIntegerOption(o => o.setName('interval').setDescription('Sela pertukaran idle (30–3600 saat)').setMinValue(30).setMaxValue(3600)))
    .addSubcommand(s => s.setName('status').setDescription('Lihat Presence bot sekarang'))
    .addSubcommand(s => s.setName('reset').setDescription('Kembalikan Activity kepada Playing /help')),
  new SlashCommandBuilder().setName('avatar').setDescription('Lihat gambar profil ahli Discord')
    .addUserOption(o => o.setName('user').setDescription('Ahli pilihan; kosong untuk diri sendiri')),
  new SlashCommandBuilder().setName('malnews').setDescription('Kelola berita MyAnimeList')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('setchannel').setDescription('Tetapkan channel berita MAL').addChannelOption(o => o.setName('channel').setDescription('Channel tujuan').addChannelTypes(ChannelType.GuildText).setRequired(true)))
    .addSubcommand(s => s.setName('removechannel').setDescription('Matikan berita MAL'))
    .addSubcommand(s => s.setName('setrole').setDescription('Tetapkan role yang akan di-ping').addRoleOption(o => o.setName('role').setDescription('Role berita MAL').setRequired(true)))
    .addSubcommand(s => s.setName('removerole').setDescription('Buang role ping berita'))
    .addSubcommand(s => s.setName('status').setDescription('Lihat tetapan berita MAL'))
    .addSubcommand(s => s.setName('test').setDescription('Hantar berita MAL terkini sebagai ujian')),
  new SlashCommandBuilder().setName('notify').setDescription('Kelola feed YouTube, Twitch, GitHub, TikTok, Instagram, Bluesky, Mastodon, Medium, Tumblr, Substack dan RSS').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('add').setDescription('Tambah source menggunakan URL channel atau source')
      .addStringOption(o => o.setName('source').setDescription('Platform source').setRequired(true).addChoices(
        { name: 'YouTube channel', value: 'youtube' },
        { name: 'Twitch channel', value: 'twitch' },
        { name: 'GitHub repository releases', value: 'github' },
        { name: 'TikTok public profile', value: 'tiktok' },
        { name: 'Instagram public profile', value: 'instagram' },
        { name: 'Bluesky profile', value: 'bluesky' },
        { name: 'Mastodon profile', value: 'mastodon' },
        { name: 'Medium profile / publication', value: 'medium' },
        { name: 'Tumblr blog', value: 'tumblr' },
        { name: 'Substack publication', value: 'substack' },
        { name: 'RSS / Atom feed', value: 'rss' }
      ))
      .addStringOption(o => o.setName('url').setDescription('Link profil, channel, publication, repository atau RSS').setMaxLength(2048).setRequired(true)))
    .addSubcommand(s => s.setName('list').setDescription('Senarai sumber'))
    .addSubcommand(s => s.setName('remove').setDescription('Buang sumber').addIntegerOption(o => o.setName('id').setDescription('ID dari /notify list').setMinValue(1).setRequired(true))),
  new SlashCommandBuilder().setName('social').setDescription('Notifikasi YouTube, Twitch, GitHub dan TikTok melalui link')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('add').setDescription('Tambah profil, channel, atau repository')
      .addStringOption(o => o.setName('link').setDescription('Link YouTube, Twitch, GitHub, atau profil TikTok').setRequired(true))
      .addChannelOption(o => o.setName('channel').setDescription('Channel notifikasi').addChannelTypes(ChannelType.GuildText).setRequired(true))
      .addRoleOption(o => o.setName('role').setDescription('Role untuk di-ping (pilihan)')))
    .addSubcommand(s => s.setName('list').setDescription('Lihat semua sumber sosial'))
    .addSubcommand(s => s.setName('remove').setDescription('Buang sumber sosial').addIntegerOption(o => o.setName('id').setDescription('ID daripada /social list').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('test').setDescription('Uji sumber sosial').addIntegerOption(o => o.setName('id').setDescription('ID daripada /social list').setMinValue(1).setRequired(true))),
  new SlashCommandBuilder().setName('telegram').setDescription('Bridge Telegram ke Discord dengan late notification 24 jam')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('add').setDescription('Sambungkan Telegram channel/group ke Discord')
      .addStringOption(o => o.setName('source').setDescription('@username, link t.me, atau Chat ID -100...').setRequired(true))
      .addChannelOption(o => o.setName('channel').setDescription('Discord channel tujuan').addChannelTypes(ChannelType.GuildText).setRequired(true))
      .addRoleOption(o => o.setName('role').setDescription('Role untuk di-ping (pilihan)')))
    .addSubcommand(s => s.setName('list').setDescription('Lihat semua Telegram bridge'))
    .addSubcommand(s => s.setName('remove').setDescription('Buang Telegram bridge')
      .addIntegerOption(o => o.setName('id').setDescription('ID daripada /telegram list').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('test').setDescription('Uji Discord channel untuk bridge')
      .addIntegerOption(o => o.setName('id').setDescription('ID daripada /telegram list').setMinValue(1).setRequired(true)))
    .addSubcommand(s => s.setName('discover').setDescription('Lihat Telegram channel/group yang pernah dikesan'))
    .addSubcommand(s => s.setName('status').setDescription('Semak status Telegram bridge dan pending notification')),
  new SlashCommandBuilder().setName('animecompare').setDescription('Banding anime antara MAL dan AniList')
    .addStringOption(o => o.setName('name').setDescription('Nama anime').setRequired(true)),
  new SlashCommandBuilder().setName('status').setDescription('Semak status dan dependency utama bot'),
  new SlashCommandBuilder().setName('history').setDescription('Lihat history muzik dan main semula'),
  new SlashCommandBuilder().setName('favorites').setDescription('Lihat lagu favourite dan main semula'),
  new SlashCommandBuilder().setName('playlist').setDescription('Kelola playlist muzik tersimpan')
    .addSubcommand(s => s.setName('save').setDescription('Simpan current + queue sebagai playlist').addStringOption(o => o.setName('name').setDescription('Nama playlist').setMaxLength(50).setRequired(true)))
    .addSubcommand(s => s.setName('load').setDescription('Tambah playlist tersimpan ke queue').addStringOption(o => o.setName('name').setDescription('Nama playlist').setMaxLength(50).setRequired(true)))
    .addSubcommand(s => s.setName('delete').setDescription('Padam playlist tersimpan').addStringOption(o => o.setName('name').setDescription('Nama playlist').setMaxLength(50).setRequired(true)))
    .addSubcommand(s => s.setName('list').setDescription('Lihat playlist tersimpan')),
  new SlashCommandBuilder().setName('dj').setDescription('Tetapan DJ dan idle disconnect').setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(s => s.setName('mode').setDescription('Hidup/matikan DJ Mode').addStringOption(o => o.setName('state').setDescription('Keadaan').setRequired(true).addChoices({name:'ON',value:'on'},{name:'OFF',value:'off'})))
    .addSubcommand(s => s.setName('role').setDescription('Tetapkan role DJ').addRoleOption(o => o.setName('role').setDescription('Role DJ').setRequired(true)))
    .addSubcommand(s => s.setName('removerole').setDescription('Buang role DJ'))
    .addSubcommand(s => s.setName('idle').setDescription('Minit sebelum auto disconnect; 0 = OFF').addIntegerOption(o => o.setName('minutes').setDescription('0 hingga 30 minit').setMinValue(0).setMaxValue(30).setRequired(true)))
    .addSubcommand(s => s.setName('status').setDescription('Lihat tetapan DJ')),
  new SlashCommandBuilder().setName('play').setDescription('Main atau queue music-only YouTube').addStringOption(o => o.setName('query').setDescription('Nama lagu atau URL terus').setRequired(true)),
  new SlashCommandBuilder().setName('video').setDescription('Tonton video daripada link pelbagai sumber').addStringOption(o => o.setName('link').setDescription('Link video daripada sumber yang disokong yt-dlp').setRequired(true)),
  new SlashCommandBuilder().setName('yt').setDescription('Tonton YouTube melalui player preview Discord').addStringOption(o => o.setName('link').setDescription('Pautan satu video YouTube').setRequired(true)),
  new SlashCommandBuilder().setName('join').setDescription('Masukkan bot ke voice channel'),
  new SlashCommandBuilder().setName('pause').setDescription('Pause muzik'),
  new SlashCommandBuilder().setName('resume').setDescription('Sambung muzik'),
  new SlashCommandBuilder().setName('skip').setDescription('Langkau lagu'),
  new SlashCommandBuilder().setName('stop').setDescription('Hentikan muzik dan kosongkan queue'),
  new SlashCommandBuilder().setName('queue').setDescription('Lihat queue muzik'),
  new SlashCommandBuilder().setName('nowplaying').setDescription('Tampilkan player muzik semasa'),
  new SlashCommandBuilder().setName('lyrics').setDescription('Cari lirik lagu atau buka lirik lagu semasa').addStringOption(o => o.setName('query').setDescription('Carian pilihan: Tajuk Lagu - Nama Artis').setMaxLength(240).setRequired(false)),
  new SlashCommandBuilder().setName('loop').setDescription('Hidup/matikan loop lagu'),
  new SlashCommandBuilder().setName('back').setDescription('Main semula lagu sebelumnya'),
  new SlashCommandBuilder().setName('shuffle').setDescription('Acak susunan queue'),
  new SlashCommandBuilder().setName('autoplay').setDescription('Hidup/matikan autoplay'),
  new SlashCommandBuilder().setName('volume').setDescription('Tetapkan volume muzik')
    .addIntegerOption(o => o.setName('amount').setDescription('Volume 10–150%').setMinValue(10).setMaxValue(150).setRequired(true)),
  new SlashCommandBuilder().setName('radio').setDescription('Mainkan radio internet secara LIVE')
    .addSubcommand(s => s.setName('list').setDescription('Lihat senarai stesen radio server'))
    .addSubcommand(s => s.setName('play').setDescription('Mainkan direct stream atau stesen tersimpan')
      .addStringOption(o => o.setName('source').setDescription('URL HTTP/HTTPS atau Station ID daripada /radio add').setMaxLength(2048).setRequired(true)))
    .addSubcommand(s => s.setName('nowplaying').setDescription('Lihat stesen radio yang sedang dimainkan'))
    .addSubcommand(s => s.setName('reconnect').setDescription('Sambung semula stream radio yang aktif'))
    .addSubcommand(s => s.setName('stop').setDescription('Hentikan radio dan keluar voice channel'))
    .addSubcommand(s => s.setName('add').setDescription('Tambah URL stream radio (Manage Server)')
      .addStringOption(o => o.setName('name').setDescription('Nama stesen radio').setMaxLength(50).setRequired(true))
      .addStringOption(o => o.setName('url').setDescription('URL HTTP/HTTPS stream atau HLS .m3u8').setMaxLength(2048).setRequired(true)))
    .addSubcommand(s => s.setName('remove').setDescription('Buang stesen radio (Manage Server)')
      .addStringOption(o => o.setName('station_id').setDescription('ID daripada /radio list').setMinLength(8).setMaxLength(8).setRequired(true))),
  new SlashCommandBuilder().setName('j').setDescription('Alias pendek /join'),
  new SlashCommandBuilder().setName('p').setDescription('Alias pendek /play').addStringOption(o => o.setName('query').setDescription('Nama lagu atau URL terus').setRequired(true)),
  new SlashCommandBuilder().setName('u').setDescription('Alias pendek /pause'),
  new SlashCommandBuilder().setName('r').setDescription('Alias pendek /resume'),
  new SlashCommandBuilder().setName('k').setDescription('Alias pendek /skip'),
  new SlashCommandBuilder().setName('s').setDescription('Alias pendek /stop'),
  new SlashCommandBuilder().setName('q').setDescription('Alias pendek /queue'),
  new SlashCommandBuilder().setName('l').setDescription('Alias pendek /loop'),
  new SlashCommandBuilder().setName('n').setDescription('Alias pendek /nowplaying'),
  new SlashCommandBuilder().setName('utility').setDescription('Alat saintifik, tukaran dan kalkulator umum')
    .addSubcommand(s => s.setName('calc').setDescription('Kira formula matematik dengan selamat')
      .addStringOption(o => o.setName('expression').setDescription('Contoh: sin(pi/2), log(100), factorial(5), min(2, 3) atau sqrt(81)').setMaxLength(160).setRequired(true)))
    .addSubcommand(s => s.setName('currency').setDescription('Tukar mata wang menggunakan kadar rujukan')
      .addNumberOption(o => o.setName('amount').setDescription('Jumlah mata wang').setMinValue(0.000001).setMaxValue(1000000000000).setRequired(true))
      .addStringOption(o => o.setName('base').setDescription('Kod asal, contoh USD').setMinLength(3).setMaxLength(3).setRequired(true))
      .addStringOption(o => o.setName('quote').setDescription('Kod sasaran, contoh MYR').setMinLength(3).setMaxLength(3).setRequired(true)))
    .addSubcommand(s => s.setName('unit').setDescription('Tukar unit panjang, berat, suhu, kelajuan, isipadu, luas atau data')
      .addStringOption(o => o.setName('category').setDescription('Kategori unit').setRequired(true).addChoices({name:'Length',value:'length'},{name:'Mass',value:'mass'},{name:'Temperature',value:'temperature'},{name:'Speed',value:'speed'},{name:'Volume',value:'volume'},{name:'Area',value:'area'},{name:'Data',value:'data'}))
      .addNumberOption(o => o.setName('amount').setDescription('Nilai asal').setRequired(true))
      .addStringOption(o => o.setName('from_unit').setDescription('Unit asal, contoh km / kg / c').setMaxLength(8).setRequired(true))
      .addStringOption(o => o.setName('to_unit').setDescription('Unit sasaran, contoh mi / lb / f').setMaxLength(8).setRequired(true)))
    .addSubcommand(s => s.setName('percent').setDescription('Kira nilai peratus, kenaikan atau pengurangan')
      .addStringOption(o => o.setName('operation').setDescription('Jenis pengiraan').setRequired(true).addChoices({name:'Percent of',value:'of'},{name:'Increase by',value:'increase'},{name:'Decrease by',value:'decrease'},{name:'Reverse percent',value:'reverse'}))
      .addNumberOption(o => o.setName('percentage').setDescription('Nilai peratus').setMinValue(0).setMaxValue(1000000).setRequired(true))
      .addNumberOption(o => o.setName('amount').setDescription('Jumlah asas').setRequired(true)))
    .addSubcommand(s => s.setName('time').setDescription('Tukar masa ISO 8601 ke zon masa pilihan')
      .addStringOption(o => o.setName('timezone').setDescription('Zon IANA, contoh Asia/Kuala_Lumpur').setMaxLength(64).setRequired(true))
      .addStringOption(o => o.setName('datetime').setDescription('ISO 8601 + UTC offset; kosong = waktu sekarang').setMaxLength(64)))
    .addSubcommand(s => s.setName('bmi').setDescription('Kira BMI dewasa sebagai rujukan umum')
      .addNumberOption(o => o.setName('weight_kg').setDescription('Berat dalam kg').setMinValue(0.1).setMaxValue(500).setRequired(true))
      .addNumberOption(o => o.setName('height_cm').setDescription('Tinggi dalam cm').setMinValue(30).setMaxValue(300).setRequired(true)))
    .addSubcommand(s => s.setName('random').setDescription('Jana nombor rawak, dadu atau coin toss')
      .addStringOption(o => o.setName('mode').setDescription('Jenis rawak').setRequired(true).addChoices({name:'Number',value:'number'},{name:'Dice',value:'dice'},{name:'Coin',value:'coin'}))
      .addIntegerOption(o => o.setName('minimum').setDescription('Minimum untuk mode number (default 1)').setMinValue(-1000000).setMaxValue(1000000))
      .addIntegerOption(o => o.setName('maximum').setDescription('Maximum untuk mode number (default 100)').setMinValue(-1000000).setMaxValue(1000000))
      .addIntegerOption(o => o.setName('sides').setDescription('Bilangan sisi dadu (default 6)').setMinValue(2).setMaxValue(1000))
      .addIntegerOption(o => o.setName('count').setDescription('Bilangan dadu atau coin toss (1–20)').setMinValue(1).setMaxValue(20)))
];

const sourceCommands = [...commands, ...extraCommands];
const sourceByName = new Map(sourceCommands.map(command => [command.name, command]));
const consumedCommands = new Set();
const permissionByLegacyName = new Map();

for (const command of sourceCommands) {
  const data = command.toJSON();
  if (data.default_member_permissions) {
    permissionByLegacyName.set(data.name, data.default_member_permissions);
  }
}

function source(name) {
  const command = sourceByName.get(name);
  if (!command) throw new Error('Missing command family source: ' + name);
  consumedCommands.add(name);
  return command.toJSON();
}

const optionMethods = {
  3: 'addStringOption',
  4: 'addIntegerOption',
  5: 'addBooleanOption',
  6: 'addUserOption',
  7: 'addChannelOption',
  8: 'addRoleOption',
  9: 'addMentionableOption',
  10: 'addNumberOption',
  11: 'addAttachmentOption'
};

function addOptionFromJson(parent, data) {
  const method = optionMethods[data.type];
  if (!method || typeof parent[method] !== 'function') {
    throw new Error('Unsupported command option type: ' + data.type);
  }

  parent[method](option => {
    option.setName(data.name).setDescription(data.description || data.name);
    if (data.required) option.setRequired(true);
    if (data.autocomplete) option.setAutocomplete(true);
    if (data.choices?.length) option.addChoices(...data.choices);
    if (data.min_value !== undefined && typeof option.setMinValue === 'function') option.setMinValue(data.min_value);
    if (data.max_value !== undefined && typeof option.setMaxValue === 'function') option.setMaxValue(data.max_value);
    if (data.min_length !== undefined && typeof option.setMinLength === 'function') option.setMinLength(data.min_length);
    if (data.max_length !== undefined && typeof option.setMaxLength === 'function') option.setMaxLength(data.max_length);
    if (data.channel_types?.length && typeof option.addChannelTypes === 'function') option.addChannelTypes(...data.channel_types);
    return option;
  });
}

function addLeafFromJson(parent, data, name = data.name) {
  parent.addSubcommand(subcommand => {
    subcommand.setName(name).setDescription(data.description || ('Command ' + name));
    for (const option of data.options || []) addOptionFromJson(subcommand, option);
    return subcommand;
  });
}

function addLeaf(parent, name, alias = name) {
  addLeafFromJson(parent, source(name), alias);
}

function addGroup(parent, name, alias = name) {
  const data = source(name);
  parent.addSubcommandGroup(group => {
    group.setName(alias).setDescription(data.description || ('Kumpulan command ' + alias));
    for (const child of data.options || []) {
      if (child.type !== 1) continue;
      addLeafFromJson(group, child);
    }
    return group;
  });
}

function addFlattenedGroup(parent, name) {
  const data = source(name);
  for (const child of data.options || []) {
    if (child.type === 1) addLeafFromJson(parent, child);
  }
}

function family(name, description) {
  return new SlashCommandBuilder().setName(name).setDescription(description);
}

// Music: one family for playback, playlist, DJ, player settings, radio and old shortcuts.
const musicFamily = family('music', 'Kawal music player, playlist, radio dan tetapan audio');
[
  'play', 'join', 'pause', 'resume', 'skip', 'stop', 'queue', 'nowplaying',
  'lyrics', 'loop', 'back', 'shuffle', 'autoplay', 'volume', 'history',
  'favorites', 'voteskip', 'mystats', 'musicstats'
].forEach(name => addLeaf(musicFamily, name));
addGroup(musicFamily, 'playlist');
addGroup(musicFamily, 'dj');
addGroup(musicFamily, 'musicconfig', 'settings');
addGroup(musicFamily, 'radio');
musicFamily.addSubcommandGroup(group => {
  group.setName('shortcuts').setDescription('Alias slash ringkas untuk kawalan muzik');
  for (const name of ['j', 'p', 'u', 'r', 'k', 's', 'q', 'l', 'n']) {
    addLeafFromJson(group, source(name));
  }
  return group;
});

// Video playback is separate from music-only playback.
const videoFamily = family('video', 'Tonton video daripada YouTube dan sumber yt-dlp');
addLeaf(videoFamily, 'video', 'watch');
addLeaf(videoFamily, 'yt', 'youtube');

// AniList: keep its existing root and move every related anime utility beside it.
const anilistFamily = sourceByName.get('anilist');
if (!anilistFamily) throw new Error('Missing /anilist command family');
anilistFamily.setDescription('Carian anime, manga, watak, staff dan notifikasi AniList');
for (const [name, alias] of [
  ['animeairing', 'airing'],
  ['animecompare', 'compare'],
  ['character', 'character'],
  ['seiyuu', 'seiyuu'],
  ['animerandom', 'random'],
  ['countdown', 'countdown']
]) addLeaf(anilistFamily, name, alias);
addGroup(anilistFamily, 'watchlist');

// Notifications: /notify stays as the single entry point for every notification source.
const notifyFamily = sourceByName.get('notify');
if (!notifyFamily) throw new Error('Missing /notify command family');
notifyFamily.setDescription('Urus feed sosial, blog, AniList, MAL News, Telegram dan Quiet Hours');
addGroup(notifyFamily, 'malnews');
source('social');
addGroup(notifyFamily, 'telegram');
addGroup(notifyFamily, 'quiet');
addLeaf(notifyFamily, 'notiftest');
addLeaf(notifyFamily, 'sources');

// Moderation commands and records.
const moderationFamily = family('moderation', 'Urus moderasi ahli, channel dan rekod kes');
[
  'warn', 'warnings', 'clearwarnings', 'timeout', 'kick', 'ban', 'unban',
  'purge', 'lock', 'unlock', 'slowmode', 'case', 'cases', 'temprole'
].forEach(name => addLeaf(moderationFamily, name));
addGroup(moderationFamily, 'caseadmin');
addGroup(moderationFamily, 'automod');

// Server information and configuration.
const serverFamily = family('server', 'Maklumat, konfigurasi dan tetapan server');
[
  'userinfo', 'serverinfo', 'setup', 'setaichannel', 'rank', 'leaderboard',
  'settempvoice', 'reminder', 'serverstats', 'avatar'
].forEach(name => addLeaf(serverFamily, name));
addGroup(serverFamily, 'prefix');
addGroup(serverFamily, 'config');

// Community tools.
const communityFamily = family('community', 'Suggestion, support ticket dan role komuniti');
addLeaf(communityFamily, 'suggest');
addLeaf(communityFamily, 'suggeststatus');
addGroup(communityFamily, 'suggestconfig');
addGroup(communityFamily, 'ticket');
addGroup(communityFamily, 'rolemenu');

// Bot status and owner utilities.
const botFamily = family('bot', 'Bantuan, status dan pengurusan Kirin Bot');
[
  'help', 'ping', 'status', 'backup', 'owner', 'changelog', 'ai'
].forEach(name => addLeaf(botFamily, name));
addGroup(botFamily, 'presence');
addFlattenedGroup(botFamily, 'bot');

// Keep the existing notification and AniList parent commands and remove old standalone registrations.
const groupedFamilies = [
  musicFamily, videoFamily, moderationFamily, serverFamily, communityFamily, botFamily
];
const allGrouped = new Set(consumedCommands);
const finalCommands = sourceCommands.filter(command => !allGrouped.has(command.name));
finalCommands.push(...groupedFamilies);

function resolveRoute(interaction) {
  const root = interaction.commandName;
  const group = interaction.options.getSubcommandGroup(false);
  const sub = interaction.options.getSubcommand(false);
  let name = root;
  let subcommand = sub;

  if (root === 'music') {
    name = group === 'shortcuts' ? sub : (group === 'settings' ? 'musicconfig' : (group || sub));
    subcommand = group && group !== 'shortcuts' ? sub : null;
  } else if (root === 'video') {
    name = sub === 'youtube' ? 'yt' : 'video';
    subcommand = null;
  } else if (root === 'anilist') {
    if (group === 'watchlist') {
      name = 'watchlist';
      subcommand = sub;
    } else {
      const aliases = {
        airing: 'animeairing',
        compare: 'animecompare',
        character: 'character',
        seiyuu: 'seiyuu',
        random: 'animerandom',
        countdown: 'countdown'
      };
      if (aliases[sub]) {
        name = aliases[sub];
        subcommand = null;
      }
    }
  } else if (root === 'notify') {
    if (group) {
      name = group;
      subcommand = sub;
    } else if (sub === 'notiftest' || sub === 'sources') {
      name = sub;
      subcommand = null;
    }
  } else if (root === 'moderation' || root === 'server' || root === 'community') {
    name = group || sub;
    subcommand = group ? sub : null;
  } else if (root === 'bot') {
    if (group) {
      name = group;
      subcommand = sub;
    } else if (['diagnostics', 'cleanup', 'cache', 'reload'].includes(sub)) {
      name = 'bot';
      subcommand = sub;
    } else {
      name = sub;
      subcommand = null;
    }
  }

  return {
    name,
    subcommand: subcommand || null,
    permission: permissionByLegacyName.get(name) || null
  };
}

function adaptInteraction(interaction, route) {
  const options = new Proxy(interaction.options, {
    get(target, property) {
      if (property === 'getSubcommand') return () => route.subcommand;
      if (property === 'getSubcommandGroup') return () => null;
      const value = Reflect.get(target, property, target);
      return typeof value === 'function' ? value.bind(target) : value;
    }
  });
  return new Proxy(interaction, {
    get(target, property) {
      if (property === 'commandName') return route.name;
      if (property === 'options') return options;
      const value = Reflect.get(target, property, target);
      return typeof value === 'function' ? value.bind(target) : value;
    }
  });
}

Object.defineProperties(finalCommands, {
  resolveRoute: { value: resolveRoute },
  adaptInteraction: { value: adaptInteraction },
  permissionByLegacyName: { value: permissionByLegacyName },
  legacyRootNames: { value: new Set(consumedCommands) }
});

module.exports = finalCommands;
