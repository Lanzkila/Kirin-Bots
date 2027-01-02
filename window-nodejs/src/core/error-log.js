const { EmbedBuilder } = require('discord.js');
const { getSettings } = require('./settings-store');

let clientRef = null;
const recent = new Map();
const THROTTLE_MS = 10 * 60_000;

function setClient(client) {
  clientRef = client;
}

function text(error) {
  if (!error) return 'Ralat tidak diketahui';
  return String(error.stack || error.message || error).slice(0, 3500);
}

async function report(guildId, source, error, details = null) {
  try {
    if (!clientRef || !guildId) return false;
    const signature = `${guildId}:${source}:${String(error?.message || error).slice(0, 160)}`;
    const last = recent.get(signature) || 0;
    if (Date.now() - last < THROTTLE_MS) return false;
    recent.set(signature, Date.now());
    if (recent.size > 500) {
      const cutoff = Date.now() - THROTTLE_MS;
      for (const [key, time] of recent) if (time < cutoff) recent.delete(key);
    }
    const guild = clientRef.guilds.cache.get(guildId);
    if (!guild) return false;
    const id = getSettings(guildId).errorLogChannelId;
    const channel = id && guild.channels.cache.get(id);
    if (!channel?.isTextBased()) return false;

    const embed = new EmbedBuilder()
      .setColor(0xED4245)
      .setTitle('⚠️ Bot Error')
      .addFields(
        { name: 'Source', value: String(source || 'Unknown').slice(0, 1024), inline: true },
        { name: 'Error', value: `\`\`\`\n${text(error)}\n\`\`\`` }
      )
      .setTimestamp();

    if (details) embed.addFields({ name: 'Context', value: String(details).slice(0, 1024) });
    await channel.send({ embeds: [embed] }).catch(() => {});
    return true;
  } catch {
    return false;
  }
}

module.exports = { setClient, report };
