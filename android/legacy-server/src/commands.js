import {
  EmbedBuilder,
  MessageFlags,
  REST,
  Routes,
  SlashCommandBuilder,
} from "discord.js";

export const commandDefinitions = [
  new SlashCommandBuilder()
    .setName("ping")
    .setDescription("Check the bot gateway latency."),
  new SlashCommandBuilder()
    .setName("help")
    .setDescription("Show the available bot commands."),
  new SlashCommandBuilder()
    .setName("server")
    .setDescription("Show information about this server."),
  new SlashCommandBuilder()
    .setName("userinfo")
    .setDescription("Show basic information about a user.")
    .addUserOption((option) =>
      option.setName("user").setDescription("User to inspect").setRequired(false)
    ),
].map((command) => command.toJSON());

export async function registerCommands({ token, clientId, guildId }) {
  const rest = new REST({ version: "10" }).setToken(token);
  const route = guildId
    ? Routes.applicationGuildCommands(clientId, guildId)
    : Routes.applicationCommands(clientId);
  await rest.put(route, { body: commandDefinitions });
}

export async function handleInteraction(interaction, client) {
  if (!interaction.isChatInputCommand()) return;

  switch (interaction.commandName) {
    case "ping":
      await interaction.reply("Pong! Gateway latency: " + Math.round(client.ws.ping) + " ms.");
      return;
    case "help": {
      const embed = new EmbedBuilder()
        .setColor(0x8e78e8)
        .setTitle("Bot commands")
        .setDescription(
          [
            "\`/ping\` — check latency",
            "\`/help\` — show this list",
            "\`/server\` — server information",
            "\`/userinfo\` — user information",
          ].join("\n")
        );
      await interaction.reply({ embeds: [embed], flags: MessageFlags.Ephemeral });
      return;
    }
    case "server": {
      if (!interaction.inGuild()) {
        await interaction.reply({ content: "Use this command inside a server.", flags: MessageFlags.Ephemeral });
        return;
      }
      const guild = interaction.guild;
      await interaction.reply({
        embeds: [
          new EmbedBuilder()
            .setColor(0x8e78e8)
            .setTitle(guild.name)
            .addFields(
              { name: "Members", value: String(guild.memberCount), inline: true },
              { name: "Server ID", value: guild.id, inline: true }
            ),
        ],
      });
      return;
    }
    case "userinfo": {
      const user = interaction.options.getUser("user") || interaction.user;
      await interaction.reply({
        embeds: [
          new EmbedBuilder()
            .setColor(0x8e78e8)
            .setTitle(user.tag)
            .setThumbnail(user.displayAvatarURL({ size: 256 }))
            .addFields(
              { name: "User ID", value: user.id },
              { name: "Created", value: "<t:" + Math.floor(user.createdTimestamp / 1000) + ":R>" }
            ),
        ],
      });
      return;
    }
    default:
      await interaction.reply({ content: "Unknown command.", flags: MessageFlags.Ephemeral });
  }
}
