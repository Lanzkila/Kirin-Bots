const {
  EmbedBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  MessageFlags,
  PermissionsBitField
} = require('discord.js');

const COLORS = { map: 0xE67E22, addon: 0x5865F2 };

function clean(value, maxLength) {
  return String(value || '').trim().slice(0, maxLength);
}

function readUrl(value, label, required = false) {
  const input = String(value || '').trim();
  if (!input) {
    if (required) throw new Error(label + ' wajib diisi.');
    return null;
  }
  let parsed;
  try { parsed = new URL(input); }
  catch { throw new Error(label + ' mesti URL yang sah.'); }
  if (!['http:', 'https:'].includes(parsed.protocol)) {
    throw new Error(label + ' mesti menggunakan http atau https.');
  }
  return parsed.href;
}

function readImage(interaction) {
  const file = interaction.options.getAttachment('image');
  if (!file) return null;
  if (!String(file.contentType || '').toLowerCase().startsWith('image/')) {
    throw new Error('Fail preview mesti berupa gambar (PNG, JPG, WEBP dan seumpamanya).');
  }
  return file.url;
}

function postButton(url, label) {
  if (!url) return [];
  return [new ActionRowBuilder().addComponents(
    new ButtonBuilder().setLabel(label).setStyle(ButtonStyle.Link).setURL(url)
  )];
}

function metadataBlock(items) {
  const lines = items
    .filter(([, value]) => value !== null && value !== undefined && value !== '')
    .map(([label, value]) => '**' + label + '**\n' + value);
  return lines.join('\n\n');
}

function mapCard(data) {
  const embed = new EmbedBuilder()
    .setColor(COLORS.map)
    .setAuthor({ name: 'KIRIN • LEFT 4 DEAD 2 MAP' })
    .setTitle(data.name)
    .setDescription(data.description)
    .setFooter({ text: 'Kirin Bots • Community Map Post' })
    .setTimestamp();

  const details = metadataBlock([
    ['Campaign', data.campaign],
    ['Map ID', data.mapCode],
    ['Map Count', data.mapCount ? data.mapCount + (data.mapCount === 1 ? ' map' : ' maps') : null],
    ['Creator', data.creator]
  ]);
  if (details) embed.addFields({ name: 'MAP INFORMATION', value: details, inline: false });
  if (data.link) embed.setURL(data.link);
  if (data.image) embed.setImage(data.image);
  return embed;
}

function addonCard(data) {
  const embed = new EmbedBuilder()
    .setColor(COLORS.addon)
    .setAuthor({ name: 'KIRIN • LEFT 4 DEAD 2 ADDON' })
    .setTitle(data.name)
    .setURL(data.link)
    .setDescription(data.description)
    .setFooter({ text: 'Kirin Bots • Community Add-on Post' })
    .setTimestamp();

  const details = metadataBlock([
    ['Category', data.category],
    ['Creator', data.author],
    ['Version', data.version],
    ['Last Updated', data.updated]
  ]);
  if (details) embed.addFields({ name: 'ADD-ON INFORMATION', value: details, inline: false });
  if (data.image) embed.setImage(data.image);
  return embed;
}

async function resolveTargetChannel(interaction) {
  const selected = interaction.options.getChannel('channel');
  const channel = selected || interaction.channel;
  if (!channel?.isTextBased() || typeof channel.send !== 'function') {
    throw new Error('Pilih text channel Discord yang boleh menerima post.');
  }
  const botMember = interaction.guild.members.me;
  const permissions = botMember && channel.permissionsFor(botMember);
  const required = [
    PermissionsBitField.Flags.ViewChannel,
    PermissionsBitField.Flags.SendMessages,
    PermissionsBitField.Flags.EmbedLinks
  ];
  if (!permissions?.has(required)) {
    throw new Error('Bot perlukan permission View Channel, Send Messages dan Embed Links dalam channel itu.');
  }
  return channel;
}

async function publish(interaction, embed, buttonRows, kind) {
  const channel = await resolveTargetChannel(interaction);
  await interaction.deferReply({ flags: MessageFlags.Ephemeral });
  const message = await channel.send({
    embeds: [embed],
    components: buttonRows,
    allowedMentions: { parse: [] }
  });
  await interaction.editReply({
    content: '✅ ' + kind + ' berjaya dipost dalam ' + channel + '.\\n[ Buka post ](' + message.url + ')'
  });
  return message;
}

async function postMap(interaction) {
  const data = {
    name: clean(interaction.options.getString('name', true), 256),
    description: clean(interaction.options.getString('description', true), 1800),
    campaign: clean(interaction.options.getString('campaign'), 100),
    mapCode: clean(interaction.options.getString('map_code'), 100),
    mapCount: interaction.options.getInteger('map_count'),
    creator: clean(interaction.options.getString('creator'), 100),
    link: readUrl(interaction.options.getString('link'), 'Map link'),
    image: readImage(interaction)
  };
  await publish(interaction, mapCard(data), postButton(data.link, 'View Map / Workshop'), 'Map');
}

async function postAddon(interaction) {
  const data = {
    name: clean(interaction.options.getString('name', true), 256),
    description: clean(interaction.options.getString('description', true), 1800),
    link: readUrl(interaction.options.getString('link', true), 'Addon link', true),
    category: clean(interaction.options.getString('category'), 100),
    author: clean(interaction.options.getString('author'), 100),
    version: clean(interaction.options.getString('version'), 50),
    updated: clean(interaction.options.getString('updated'), 50),
    image: readImage(interaction)
  };
  await publish(interaction, addonCard(data), postButton(data.link, 'Open Addon / Workshop'), 'Addon');
}

async function interaction(interaction) {
  const type = interaction.options.getSubcommand();
  if (type === 'map') return postMap(interaction);
  if (type === 'addon') return postAddon(interaction);
  throw new Error('Jenis post L4D2 tidak dikenali.');
}

module.exports = { interaction, mapCard, addonCard };
