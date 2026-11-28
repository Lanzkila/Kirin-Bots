const { SlashCommandBuilder, PermissionFlagsBits } = require('discord.js');

const imageOption = option => option
  .setName('image')
  .setDescription('Gambar manual untuk override preview link (pilihan)')
  .setRequired(false);

module.exports = [
  new SlashCommandBuilder()
    .setName('adult')
    .setDescription('Manual publisher untuk channel koleksi 18+')
    .setDefaultMemberPermissions(PermissionFlagsBits.ManageGuild)
    .addSubcommand(sub => sub.setName('cosplay').setDescription('Post kad cosplay')
      .addStringOption(o => o.setName('name').setDescription('Nama post / tajuk cosplay').setMaxLength(200).setRequired(true))
      .addStringOption(o => o.setName('description').setDescription('Penerangan post').setMaxLength(1800).setRequired(true))
      .addStringOption(o => o.setName('link').setDescription('Link sumber asal').setMaxLength(500).setRequired(true))
      .addStringOption(o => o.setName('character').setDescription('Nama karakter').setMaxLength(100))
      .addStringOption(o => o.setName('cosplayer').setDescription('Nama cosplayer').setMaxLength(100))
      .addStringOption(o => o.setName('source').setDescription('Credit / sumber gambar').setMaxLength(150))
      .addAttachmentOption(imageOption))
    .addSubcommand(sub => sub.setName('manga').setDescription('Post kad manga')
      .addStringOption(o => o.setName('title').setDescription('Tajuk manga').setMaxLength(200).setRequired(true))
      .addStringOption(o => o.setName('description').setDescription('Sinopsis / penerangan').setMaxLength(1800).setRequired(true))
      .addStringOption(o => o.setName('link').setDescription('Link sumber manga').setMaxLength(500).setRequired(true))
      .addStringOption(o => o.setName('author').setDescription('Nama author').setMaxLength(100))
      .addStringOption(o => o.setName('artist').setDescription('Nama artist').setMaxLength(100))
      .addStringOption(o => o.setName('genre').setDescription('Genre manga').setMaxLength(100))
      .addStringOption(o => o.setName('chapter').setDescription('Chapter / volume').setMaxLength(100))
      .addAttachmentOption(imageOption))
    .addSubcommand(sub => sub.setName('video').setDescription('Post kad video')
      .addStringOption(o => o.setName('title').setDescription('Tajuk video').setMaxLength(200).setRequired(true))
      .addStringOption(o => o.setName('description').setDescription('Penerangan video').setMaxLength(1800).setRequired(true))
      .addStringOption(o => o.setName('link').setDescription('Link video').setMaxLength(500).setRequired(true))
      .addStringOption(o => o.setName('creator').setDescription('Nama creator').setMaxLength(100))
      .addStringOption(o => o.setName('category').setDescription('Kategori video').setMaxLength(100))
      .addStringOption(o => o.setName('duration').setDescription('Durasi video').setMaxLength(50))
      .addAttachmentOption(imageOption))
];
