import { Client, Events, GatewayIntentBits } from "discord.js";
import { handleInteraction, registerCommands } from "./commands.js";

export class BotRuntime {
  constructor(config, logger) {
    this.config = config;
    this.logger = logger;
    this.client = null;
    this.state = "offline";
    this.startedAt = null;
    this.lastError = null;
    this.startPromise = null;
    this.stopRequested = false;
  }

  get configured() {
    return Boolean(this.config.discordToken && this.config.discordClientId);
  }

  status() {
    const client = this.client;
    return {
      state: this.state,
      configured: this.configured,
      username: client?.user?.tag || null,
      guilds: client?.guilds?.cache?.size || 0,
      ping: Number.isFinite(client?.ws?.ping) ? Math.round(client.ws.ping) : -1,
      uptimeSeconds: this.startedAt && this.state === "online"
        ? Math.max(0, Math.floor((Date.now() - this.startedAt) / 1000))
        : 0,
      lastError: this.lastError,
    };
  }

  async start() {
    if (this.state === "online") return this.status();
    if (this.startPromise) return this.startPromise;
    if (!this.configured) {
      throw new Error("Set DISCORD_TOKEN and DISCORD_CLIENT_ID on the bot server first.");
    }

    this.startPromise = this.startInternal();
    try {
      return await this.startPromise;
    } finally {
      this.startPromise = null;
    }
  }

  async startInternal() {
    this.stopRequested = false;
    this.state = "connecting";
    this.lastError = null;
    this.logger.add("info", "Starting the Discord bot.");

    const client = new Client({
      intents: [GatewayIntentBits.Guilds],
    });
    this.client = client;

    client.once(Events.ClientReady, (readyClient) => {
      if (this.stopRequested) return;
      this.state = "online";
      this.startedAt = Date.now();
      this.logger.add(
        "info",
        "Connected as " + readyClient.user.tag + " in " + readyClient.guilds.cache.size + " server(s)."
      );
    });

    client.on(Events.InteractionCreate, async (interaction) => {
      try {
        await handleInteraction(interaction, client);
      } catch (error) {
        this.logger.add("error", "Command failed: " + (error?.message || "unknown error"));
        if (interaction.isRepliable() && !interaction.replied && !interaction.deferred) {
          await interaction.reply({
            content: "The command failed. Check the bot console.",
            flags: 64,
          }).catch(() => {});
        }
      }
    });

    client.on(Events.Error, (error) => {
      this.lastError = error.message;
      this.logger.add("error", "Discord client error: " + error.message);
    });

    try {
      await registerCommands({
        token: this.config.discordToken,
        clientId: this.config.discordClientId,
        guildId: this.config.discordGuildId,
      });

      if (this.stopRequested) {
        client.destroy();
        if (this.client === client) this.client = null;
        this.state = "offline";
        return this.status();
      }

      await client.login(this.config.discordToken);
      if (this.stopRequested) {
        if (this.client === client) this.client = null;
        this.state = "offline";
      }
      return this.status();
    } catch (error) {
      if (this.stopRequested) {
        if (this.client === client) this.client = null;
        this.state = "offline";
        this.startedAt = null;
        return this.status();
      }
      this.lastError = error?.message || "Discord connection failed.";
      this.state = "offline";
      client.destroy();
      if (this.client === client) this.client = null;
      this.startedAt = null;
      this.logger.add("error", "Bot start failed: " + this.lastError);
      throw new Error(this.lastError);
    }
  }

  stop() {
    this.stopRequested = true;
    if (this.client) {
      this.logger.add("info", "Stopping the Discord bot.");
      this.client.destroy();
    }
    this.client = null;
    this.startedAt = null;
    this.state = "offline";
    this.lastError = null;
    return this.status();
  }
}
