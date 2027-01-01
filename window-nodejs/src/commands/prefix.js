const { MessageFlags, PermissionFlagsBits } = require('discord.js');
const db = require('../storage/advanced-store');

const DEFAULT = '~';

function get(guildId) {
  return db.guild(guildId).prefix || DEFAULT;
}

function escape(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function valid(value) {
  return typeof value === 'string'
    && value.length >= 1
    && value.length <= 3
    && !/\s|[a-z0-9/@#<>`]/i.test(value);
}

function match(content, prefix = DEFAULT) {
  return content.trim().match(new RegExp(`^${escape(prefix)}\\s*([a-z]+)(?:\\s+(.+))?$`, 'i'));
}

function set(guildId, prefix) {
  db.guild(guildId).prefix = prefix;
  db.write();
}

async function message(message) {
  const oldPrefix = get(message.guildId);
  const change = message.content.trim().match(new RegExp(`^${escape(oldPrefix)}\\s+ke\\s+(\\S{1,3})$`, 'i'));
  if (!change) return false;
  if (!message.member.permissions.has(PermissionFlagsBits.ManageGuild)) {
    await message.reply('❌ Hanya ahli dengan permission Manage Server boleh menukar prefix.');
    return true;
  }
  const nextPrefix = change[1];
  if (!valid(nextPrefix)) {
    await message.reply('❌ Gunakan 1–3 simbol tanpa huruf, nombor atau ruang. Contoh: `=` atau `!!`.');
    return true;
  }
  set(message.guildId, nextPrefix);
  await message.reply(`✅ Prefix bot ditukar daripada \`${oldPrefix}\` kepada \`${nextPrefix}\`. Contoh command muzik: \`${nextPrefix}p nama lagu\`.`);
  return true;
}

async function interaction(i) {
  const sub = i.options.getSubcommand();
  const oldPrefix = get(i.guildId);
  if (sub === 'show') return i.reply({ content: `ℹ️ Prefix server ini ialah \`${oldPrefix}\`. Contoh: \`${oldPrefix}p nama lagu\`.`, flags: MessageFlags.Ephemeral });
  if (!i.memberPermissions.has(PermissionFlagsBits.ManageGuild)) {
    return i.reply({ content: '❌ Command ini memerlukan permission Manage Server.', flags: MessageFlags.Ephemeral });
  }
  if (sub === 'reset') {
    set(i.guildId, DEFAULT);
    return i.reply({ content: '✅ Prefix dikembalikan kepada `~`.', flags: MessageFlags.Ephemeral });
  }
  const nextPrefix = i.options.getString('symbol', true);
  if (!valid(nextPrefix)) return i.reply({ content: '❌ Gunakan 1–3 simbol tanpa huruf, nombor atau ruang.', flags: MessageFlags.Ephemeral });
  set(i.guildId, nextPrefix);
  return i.reply({ content: `✅ Prefix ditukar daripada \`${oldPrefix}\` kepada \`${nextPrefix}\`.`, flags: MessageFlags.Ephemeral });
}

module.exports = { DEFAULT, get, match, message, interaction, valid };
