const {
  EmbedBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  MessageFlags,
  PermissionsBitField
} = require('discord.js');
const { ADULT_HOSTS, fetchPageInfo } = require('./adult-link-preview');

const COLORS = { cosplay: 0xD66BA0, manga: 0x9B7AE6, video: 0x4D8DCC };

function clean(value, max = 1000) {
  return String(value || '').trim().slice(0, max);
}

function readUrl(value, label) {
  let parsed;
  try { parsed = new URL(String(value || '').trim()); }
  catch { throw new Error(label + ' mesti URL yang sah.'); }
  if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) {
    throw new Error(label + ' mesti menggunakan URL http atau https yang sah.');
  }
  return parsed.href;
}

function imageUrl(interaction) {
  const file = interaction.options.getAttachment('image');
  if (!file) return null;
  if (!String(file.contentType || '').toLowerCase().startsWith('image/')) {
    throw new Error('Preview mesti fail gambar seperti PNG, JPG atau WEBP.');
  }
  return file.url;
}

function linkButton(url, label) {
  return [new ActionRowBuilder().addComponents(
    new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(label).setURL(url)
  )];
}

function details(fields) {
  const value = fields
    .filter(([, item]) => item)
    .map(([label, item]) => '**' + label + '**\n' + item)
    .join('\n\n');
  return value ? [{ name: 'CONTENT INFORMATION', value: value.slice(0, 1024), inline: false }] : [];
}

function baseCard(kind, title, description, image, fields, link) {
  const embed = new EmbedBuilder()
    .setColor(COLORS[kind])
    .setAuthor({ name: 'KIRIN • ADULT COLLECTION • 18+' })
    .setTitle(title)
    .setDescription(description)
    .addFields(details(fields))
    .setFooter({ text: 'Kirin Bots • 18+ Age-Restricted Channel' })
    .setTimestamp()
    .setURL(link);
  if (image) embed.setImage(image);
  return embed;
}

function cosplayCard(data) {
  return baseCard('cosplay', data.name, data.description, data.image, [
    ['Character', data.character], ['Cosplayer', data.cosplayer], ['Source / Credit', data.source]
  ], data.link);
}

function mangaCard(data) {
  return baseCard('manga', data.title, data.description, data.image, [
    ['Author', data.author], ['Artist', data.artist], ['Genre', data.genre], ['Chapter / Volume', data.chapter]
  ], data.link);
}

function videoCard(data) {
  return baseCard('video', data.title, data.description, data.image, [
    ['Creator', data.creator], ['Category', data.category], ['Duration', data.duration]
  ], data.link);
}

async function publish(interaction, embed, url, label, alreadyDeferred = false) {
  const channel = interaction.channel;
  if (!channel?.isTextBased() || !channel.nsfw) {
    throw new Error('Untuk keselamatan, /adult hanya boleh digunakan terus dalam channel yang ditetapkan sebagai Age-Restricted (18+).');
  }
  const permissions = channel.permissionsFor(interaction.guild.members.me);
  const required = [
    PermissionsBitField.Flags.ViewChannel,
    PermissionsBitField.Flags.SendMessages,
    PermissionsBitField.Flags.EmbedLinks
  ];
  if (!permissions?.has(required)) throw new Error('Bot perlukan View Channel, Send Messages dan Embed Links dalam channel ini.');
  if (!alreadyDeferred) await interaction.deferReply({ flags: MessageFlags.Ephemeral });
  const message = await channel.send({
    embeds: [embed],
    components: linkButton(url, label),
    allowedMentions: { parse: [] }
  });
  await interaction.editReply({ content: '✅ Kad ' + label + ' berjaya dipost dalam channel ini.\n' + message.url });
}

async function interaction(interaction) {
  const kind = interaction.options.getSubcommand();
  const image = imageUrl(interaction);
  let data;

  if (kind === 'cosplay') {
    data = {
      name: clean(interaction.options.getString('name', true), 200),
      description: clean(interaction.options.getString('description', true), 1800),
      character: clean(interaction.options.getString('character'), 100),
      cosplayer: clean(interaction.options.getString('cosplayer'), 100),
      source: clean(interaction.options.getString('source'), 150),
      link: readUrl(interaction.options.getString('link', true), 'Cosplay link'),
      image
    };
  } else if (kind === 'manga') {
    data = {
      title: clean(interaction.options.getString('title', true), 200),
      description: clean(interaction.options.getString('description', true), 1800),
      author: clean(interaction.options.getString('author'), 100),
      artist: clean(interaction.options.getString('artist'), 100),
      genre: clean(interaction.options.getString('genre'), 100),
      chapter: clean(interaction.options.getString('chapter'), 100),
      link: readUrl(interaction.options.getString('link', true), 'Manga link'),
      image
    };
  } else if (kind === 'video') {
    data = {
      title: clean(interaction.options.getString('title', true), 200),
      description: clean(interaction.options.getString('description', true), 1800),
      creator: clean(interaction.options.getString('creator'), 100),
      category: clean(interaction.options.getString('category'), 100),
      duration: clean(interaction.options.getString('duration'), 50),
      link: readUrl(interaction.options.getString('link', true), 'Video link'),
      image
    };
  } else {
    throw new Error('Kategori Adult tidak dikenali.');
  }

  // Defer before network access so slow source websites cannot expire the slash interaction.
  await interaction.deferReply({ flags: MessageFlags.Ephemeral });
  const preview = await fetchPageInfo(data.link, ADULT_HOSTS);
  if (!data.image && preview.image) data.image = preview.image;

  const embed = kind === 'cosplay' ? cosplayCard(data)
    : kind === 'manga' ? mangaCard(data)
      : videoCard(data);
  const label = kind === 'cosplay' ? 'Cosplay' : kind === 'manga' ? 'Manga' : 'Video';
  return publish(interaction, embed, data.link, label, true);
}

module.exports = { interaction, cosplayCard, mangaCard, videoCard };
