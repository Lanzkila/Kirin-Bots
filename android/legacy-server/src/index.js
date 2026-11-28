import "dotenv/config";
import express from "express";
import helmet from "helmet";
import { rateLimit } from "express-rate-limit";
import { apiKeyAuth } from "./auth.js";
import { BotRuntime } from "./bot-runtime.js";
import { logger } from "./logger.js";

const config = {
  host: process.env.HOST || "0.0.0.0",
  port: Number.parseInt(process.env.PORT || "3000", 10),
  managerApiKey: process.env.BOT_MANAGER_API_KEY || "",
  discordToken: process.env.DISCORD_TOKEN || "",
  discordClientId: process.env.DISCORD_CLIENT_ID || "",
  discordGuildId: process.env.DISCORD_GUILD_ID || "",
};

if (config.managerApiKey.length < 32) {
  console.error("BOT_MANAGER_API_KEY must be at least 32 characters. Generate one with: openssl rand -hex 32");
  process.exit(1);
}

const runtime = new BotRuntime(config, logger);
const app = express();

app.disable("x-powered-by");
app.use(helmet());
app.use(express.json({ limit: "16kb" }));

app.get("/health", (_req, res) => {
  res.json({ ok: true, service: "kirin-bots-legacy-controller" });
});

const apiLimiter = rateLimit({
  windowMs: 15 * 60 * 1000,
  limit: 300,
  standardHeaders: "draft-8",
  legacyHeaders: false,
});
app.use("/api", apiLimiter, apiKeyAuth(config.managerApiKey));

app.get("/api/status", (_req, res) => {
  res.json(runtime.status());
});

app.post("/api/start", async (_req, res) => {
  try {
    res.json(await runtime.start());
  } catch (error) {
    res.status(503).json({ error: error?.message || "Bot could not be started." });
  }
});

app.post("/api/stop", (_req, res) => {
  res.json(runtime.stop());
});

app.get("/api/logs", (_req, res) => {
  res.json({ items: logger.list() });
});

app.use((error, _req, res, _next) => {
  logger.add("error", "API error: " + (error?.message || "unknown error"));
  res.status(500).json({ error: "Internal server error" });
});

const server = app.listen(config.port, config.host, () => {
  logger.add("info", "Kirin Bots legacy controller server listening on " + config.host + ":" + config.port);
  if (!runtime.configured) {
    logger.add("warn", "Discord credentials are not configured; bot start will remain unavailable.");
  }
});

function shutdown(signal) {
  logger.add("info", "Received " + signal + "; shutting down.");
  runtime.stop();
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 10_000).unref();
}

process.on("SIGINT", () => shutdown("SIGINT"));
process.on("SIGTERM", () => shutdown("SIGTERM"));
