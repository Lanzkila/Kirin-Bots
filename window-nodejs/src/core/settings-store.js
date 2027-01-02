const fs = require('node:fs');
const path = require('node:path');

const dataDir = path.join(__dirname, '..', '..', 'data');
const settingsPath = path.join(dataDir, 'settings.json');
const warningsPath = path.join(dataDir, 'warnings.json');

function load(file, fallback = {}) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); }
  catch { return fallback; }
}

function save(file, value) {
  fs.mkdirSync(dataDir, { recursive: true });
  const temp = `${file}.tmp`;
  fs.writeFileSync(temp, JSON.stringify(value, null, 2));
  fs.renameSync(temp, file);
}

function getSettings(guildId) {
  return load(settingsPath)[guildId] || {};
}

function updateSettings(guildId, patch) {
  const all = load(settingsPath);
  all[guildId] = { ...(all[guildId] || {}), ...patch };
  save(settingsPath, all);
  return all[guildId];
}

function addWarning(guildId, userId, warning) {
  const all = load(warningsPath);
  all[guildId] ||= {};
  all[guildId][userId] ||= [];
  all[guildId][userId].push(warning);
  save(warningsPath, all);
  return all[guildId][userId];
}

function getWarnings(guildId, userId) {
  return load(warningsPath)[guildId]?.[userId] || [];
}

function clearWarnings(guildId, userId) {
  const all = load(warningsPath);
  if (all[guildId]) delete all[guildId][userId];
  save(warningsPath, all);
}

module.exports = { getSettings, updateSettings, addWarning, getWarnings, clearWarnings };
