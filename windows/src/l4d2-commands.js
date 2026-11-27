const { SlashCommandBuilder, PermissionFlagsBits, ChannelType } = require('discord.js');

const channelOption = option => option
  .setName('channel')
  .setDescription('Channel tujuan; kosong = channel command ini')
  .addChannelTypes(ChannelType.GuildText);

const imageOption = option => option
  .setName('image')
  .setDescription('Gambar preview / cover (pilihan)')
  .setRequired(false);

module.exports = [
  new SlashCommandBuilder()
    .setName('l4d2')
    .setDescription('Manual publisher untuk map dan addon Left 4 Dead 2')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(sub => sub.setName('map').setDescription('Post map L4D2 dengan kad Kirin')
      .addStringOption(option => option.setName('name').setDescription('Nama map yang dipaparkan').setMaxLength(100).setRequired(true))
      .addStringOption(option => option.setName('description').setDescription('Penerangan map').setMaxLength(1800).setRequired(true))
      .addStringOption(option => option.setName('campaign').setDescription('Nama campaign (pilihan)').setMaxLength(100))
      .addStringOption(option => option.setName('map_code').setDescription('Map ID, contoh c1m1_hotel (pilihan)').setMaxLength(100))
      .addIntegerOption(option => option.setName('map_count').setDescription('Bilangan map dalam campaign / pack (pilihan)').setMinValue(1).setMaxValue(100))
      .addStringOption(option => option.setName('creator').setDescription('Nama pembuat map (pilihan)').setMaxLength(100))
      .addStringOption(option => option.setName('link').setDescription('Link Workshop / sumber map (pilihan)').setMaxLength(500))
      .addAttachmentOption(imageOption)
      .addChannelOption(channelOption))
    .addSubcommand(sub => sub.setName('addon').setDescription('Post addon L4D2 dengan kad Kirin')
      .addStringOption(option => option.setName('name').setDescription('Nama addon').setMaxLength(100).setRequired(true))
      .addStringOption(option => option.setName('description').setDescription('Penerangan addon').setMaxLength(1800).setRequired(true))
      .addStringOption(option => option.setName('link').setDescription('Link Workshop / download').setMaxLength(500).setRequired(true))
      .addStringOption(option => option.setName('category').setDescription('Jenis addon, contoh Character, Weapon, Map').setMaxLength(100))
      .addStringOption(option => option.setName('author').setDescription('Nama creator (pilihan)').setMaxLength(100))
      .addStringOption(option => option.setName('version').setDescription('Versi addon (pilihan)').setMaxLength(50))
      .addStringOption(option => option.setName('updated').setDescription('Tarikh kemas kini (pilihan)').setMaxLength(50))
      .addAttachmentOption(imageOption)
      .addChannelOption(channelOption))
];
