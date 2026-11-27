const {
  EmbedBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  MessageFlags,
  PermissionsBitField
} = require('discord.js');

const CARDS = {
  cosplay: {
    label: 'COSPLAY',
    color: 0xE96BA8,
    footer: 'Kirin Bots • Adult Cosplay Post',
    button: 'View Cosplay Source',
    fields: data => [
      ['Cosplayer', data.cosplayer],
      ['Character', data.character],
      ['Series', data.series],
      ['Photographer', data.photographer]
    ]
  },
  manga: {
    label: 'MANGA',
    color: 0x8B6CE8,
    footer: 'Kirin Bots • Adult Manga Post',
    button: 'Read Manga / Source',
    fields: data => [
      ['Author', data.author],
      ['Artist', data.artist],
      ['Genre', data.genre],
      ['Chapter / Volume', data.chapter],
      ['Status', data.status]
    ]
  },
  video: {
    label: 'VIDEO',
    color: 0xD94B5B,
    footer: 'Kirin Bots • Adult Video Post',
    button: 'Open Video Source',
    fields: data => [
      ['Creator', data.creator],
      ['Duration', data.duration],
      ['Resolution', data.resolution],
      ['Platform', data.platform]
    ]
  }
};

function clean(value, maxLength) {
  return String(value || '').trim().slice(0, maxLength);
}

function requiredText(value, label, maxLength) {
  const result = clean(value, maxLength);
  if (!result) throw new Error(label + ' wajib diisi.');
  return result;
}

function readUrl(value) {
  const input = String(value || '').trim();
  let parsed;
  try { parsed = new URL(input); }
  catch { throw new Error('Source link mesti URL yang sah.'); }
  if (!['http:', 'https:'].includes(parsed.protocol)) {
    throw new Error('Source link mesti menggunakan http atau https.');
  }
  return parsed.href;
}

function readImage(interaction) {
  const file = interaction.options.getAttachment('image');
  if (!file) return null;
  if (!String(file.contentType || '').toLowerCase().startsWith('image/')) {
    throw new Error('Preview mesti berupa fail gambar (PNG, JPG, WEBP dan seumpamanya).');
  }
  return file.url;
}

function detailsBlock(items) {
  return items
    .filter(([, value]) => value)
    .map(([label, value]) => '**' + label + '**\n' + value)
    .join('\n\n');
}

function adultCard(type, data) {
  const config = CARDS[type];
  if (!config) throw new Error('Jenis Adult post tidak dikenali.');

  const embed = new EmbedBuilder()
    .setColor(config.color)
    .setAuthor({ name: 'KIRIN • ADULT ' + config.label + ' • 18+' })
    .setTitle(data.name)
    .setURL(data.link)
    .setDescription(data.description)
    .setFooter({ text: config.footer + ' • Age-restricted channel' })
    .setTimestamp();

  const details = detailsBlock(config.fields(data));
  if (details) embed.addFields({ name: config.label + ' INFORMATION', value: details, inline: false });
  if (data.image) embed.setImage(data.image);
  return embed;
}

async function resolveTargetChannel(interaction) {
  const selected = interaction.options.getChannel('channel');
  const channel = selected || interaction.channel;
  if (!channel?.isTextBased() || typeof channel.send !== 'function') {
    throw new Error('Pilih text channel Discord yang boleh menerima post.');
  }
  if (channel.nsfw !== true) {
    throw new Error('Adult post hanya boleh diterbitkan dalam channel Discord age-restricted (NSFW).');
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

function postButton(url, label) {
  return [new ActionRowBuilder().addComponents(
    new ButtonBuilder().setLabel(label).setStyle(ButtonStyle.Link).setURL(url)
  )];
}

async function publish(interaction, type, data) {
  const channel = await resolveTargetChannel(interaction);
  const config = CARDS[type];
  await interaction.deferReply({ flags: MessageFlags.Ephemeral });
  const message = await channel.send({
    embeds: [adultCard(type, data)],
    components: postButton(data.link, config.button),
    allowedMentions: { parse: [] }
  });
  await interaction.editReply({
    content: '✅ Adult ' + config.label + ' post berjaya diterbitkan dalam ' + channel + '.\n[ Buka post ](' + message.url + ')'
  });
  return message;
}

async function interaction(interaction) {
  const type = interaction.options.getSubcommand();
  if (!CARDS[type]) throw new Error('Jenis Adult post tidak dikenali.');

  const data = {
    name: requiredText(interaction.options.getString('name', true), 'Nama post', 100),
    description: requiredText(interaction.options.getString('description', true), 'Penerangan', 1700),
    link: readUrl(interaction.options.getString('link', true)),
    image: readImage(interaction)
  };

  if (type === 'cosplay') {
    data.cosplayer = clean(interaction.options.getString('cosplayer'), 100);
    data.character = clean(interaction.options.getString('character'), 100);
    data.series = clean(interaction.options.getString('series'), 100);
    data.photographer = clean(interaction.options.getString('photographer'), 100);
  } else if (type === 'manga') {
    data.author = clean(interaction.options.getString('author'), 100);
    data.artist = clean(interaction.options.getString('artist'), 100);
    data.genre = clean(interaction.options.getString('genre'), 100);
    data.chapter = clean(interaction.options.getString('chapter'), 100);
    data.status = interaction.options.getString('status');
  } else if (type === 'video') {
    data.creator = clean(interaction.options.getString('creator'), 100);
    data.duration = clean(interaction.options.getString('duration'), 50);
    data.resolution = clean(interaction.options.getString('resolution'), 50);
    data.platform = clean(interaction.options.getString('platform'), 100);
  }

  return publish(interaction, type, data);
}

module.exports = { interaction, adultCard };
