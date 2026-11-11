require('dotenv').config();
const { REST, Routes } = require('discord.js');
const commands = require('./commands');

if (!process.env.DISCORD_TOKEN || !process.env.CLIENT_ID) {
  throw new Error('DISCORD_TOKEN dan CLIENT_ID wajib diisi dalam .env');
}

const rest = new REST({ version: '10' }).setToken(process.env.DISCORD_TOKEN);
const route = process.env.GUILD_ID
  ? Routes.applicationGuildCommands(process.env.CLIENT_ID, process.env.GUILD_ID)
  : Routes.applicationCommands(process.env.CLIENT_ID);

(async () => {
  await rest.put(route, { body: commands.map(command => command.toJSON()) });
  console.log(`Berjaya mendaftarkan ${commands.length} slash commands ${process.env.GUILD_ID ? 'ke server ujian' : 'secara global'}.`);
})().catch(error => { console.error(error); process.exitCode = 1; });
