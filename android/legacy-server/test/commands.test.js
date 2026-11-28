import test from "node:test";
import assert from "node:assert/strict";
import { commandDefinitions } from "../src/commands.js";

test("registers only the four starter slash commands", () => {
  const names = commandDefinitions.map((command) => command.name).sort();
  assert.deepEqual(names, ["help", "ping", "server", "userinfo"]);
});
