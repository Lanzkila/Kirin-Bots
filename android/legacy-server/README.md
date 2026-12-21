# Kirin Bots Legacy Hosted Controller

This folder preserves the original BotsApp hosted-controller prototype for reference and regression tests.

**It is not required by the current Kirin Bots Android app.** The app in android/ runs its own Kotlin/Kord bot locally through its foreground service. Do not deploy this service as a prerequisite for the Android APK and do not enter its manager key in the current Android app.

<details>
<summary>What this legacy service does</summary>

- Runs one separate Discord.js bot process.
- Exposes authenticated status, start, stop and log endpoints.
- Uses BOT_MANAGER_API_KEY to protect the control API.
- Keeps the Discord token on the host server rather than on a client device.

</details>

<details>
<summary>Run only when intentionally testing the legacy prototype</summary>

1. Copy .env.example to .env.
2. Generate BOT_MANAGER_API_KEY with openssl rand -hex 32.
3. Set DISCORD_TOKEN and DISCORD_CLIENT_ID.
4. Run npm install, npm test and npm start.

For Docker, use docker compose up -d --build after configuring .env. The compose file binds the service to loopback (127.0.0.1:3000); use a trusted HTTPS reverse proxy when remote access is deliberately required. Never expose the raw HTTP API directly to the public internet.

The service is retained as legacy source only. New Android-local runtime features belong in android/app and must not depend on this controller.

</details>
