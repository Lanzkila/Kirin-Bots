require('dotenv').config();
const { Client, GatewayIntentBits, Events, REST, Routes } = require('discord.js');
const { once } = require('node:events');
const commands = require('./registry');

const { DISCORD_TOKEN, CLIENT_ID, GUILD_ID } = process.env;

if (!DISCORD_TOKEN || !CLIENT_ID) {
  throw new Error('DISCORD_TOKEN dan CLIENT_ID wajib diisi dalam .env');
}

const commandPayload = commands.map(command => command.toJSON());
const commandNames = commandPayload.map(command => command.name);
const duplicateNames = [...new Set(commandNames.filter((name, index) => commandNames.indexOf(name) !== index))];

if (duplicateNames.length) {
  throw new Error(`Nama slash command berganda dalam registry: ${duplicateNames.join(', ')}`);
}

const deprecatedCommandNames = new Set(['notifsetchannel', ...commands.legacyRootNames]);
const managedCommandNames = new Set([...commandNames, ...deprecatedCommandNames]);
const rest = new REST({ version: '10' }).setToken(DISCORD_TOKEN);
const globalRoute = Routes.applicationCommands(CLIENT_ID);

async function removeManagedCommands(route) {
  const registeredCommands = await rest.get(route);
  const remainingCommands = registeredCommands.filter(command => !managedCommandNames.has(command.name));
  const removedCount = registeredCommands.length - remainingCommands.length;

  if (removedCount > 0) {
    await rest.put(route, { body: remainingCommands });
  }

  return removedCount;
}

(async () => {
  const client = new Client({ intents: [GatewayIntentBits.Guilds] });

  try {
    const ready = once(client, Events.ClientReady);
    await client.login(DISCORD_TOKEN);
    await ready;

    const guildIds = [...client.guilds.cache.keys()];
    let removedGlobal = 0;
    let removedGuild = 0;

    if (GUILD_ID) {
      await rest.put(Routes.applicationGuildCommands(CLIENT_ID, GUILD_ID), { body: commandPayload });
      removedGlobal = await removeManagedCommands(globalRoute);
    } else {
      await rest.put(globalRoute, { body: commandPayload });
    }

    for (const guildId of guildIds) {
      if (GUILD_ID && guildId === GUILD_ID) continue;
      removedGuild += await removeManagedCommands(Routes.applicationGuildCommands(CLIENT_ID, guildId));
    }

    const scope = GUILD_ID ? `server ${GUILD_ID}` : 'global';
    console.log(
      `Berjaya sync ${commandPayload.length} slash commands ke ${scope}. ` +
      `Pendaftaran lama dibersihkan: ${removedGlobal} global, ${removedGuild} server.`
    );
  } finally {
    client.destroy();
  }
})().catch(error => {
  console.error('Gagal sync slash commands:', error);
  process.exitCode = 1;
});
