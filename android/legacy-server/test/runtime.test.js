import test from "node:test";
import assert from "node:assert/strict";
import { BotRuntime } from "../src/bot-runtime.js";

const silentLogger = { add() {} };

test("reports an unconfigured bot as offline", () => {
  const runtime = new BotRuntime({}, silentLogger);
  assert.equal(runtime.status().state, "offline");
  assert.equal(runtime.status().configured, false);
  assert.equal(runtime.status().username, null);
});

test("refuses to start until Discord credentials are configured", async () => {
  const runtime = new BotRuntime({}, silentLogger);
  await assert.rejects(
    runtime.start(),
    /Set DISCORD_TOKEN and DISCORD_CLIENT_ID/
  );
});
