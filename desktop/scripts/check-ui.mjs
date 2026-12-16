import { readFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const [html, js] = await Promise.all([
  readFile(resolve(root, 'ui/index.html'), 'utf8'),
  readFile(resolve(root, 'ui/main.js'), 'utf8')
]);

const ids = [...html.matchAll(/\bid=["']([^"']+)["']/g)].map(match => match[1]);
const seen = new Set();
const duplicates = [];
for (const id of ids) {
  if (seen.has(id)) duplicates.push(id);
  seen.add(id);
}

const references = [...js.matchAll(/document\.getElementById\(['"]([^'"]+)['"]\)/g)]
  .map(match => match[1]);
const missing = [...new Set(references.filter(id => !seen.has(id)))];

const presenceIds = [
  'view-presence',
  'presence-engine-state',
  'presence-effective-type',
  'presence-effective-text',
  'presence-source-label',
  'presence-mode-label',
  'presence-runtime-label',
  'presence-auto-label',
  'presence-rotation-badge',
  'presence-rotation-list',
  'presence-manual-form',
  'presence-manual-type',
  'presence-manual-text',
  'presence-manual-count',
  'presence-save-manual',
  'presence-interval',
  'presence-enable-auto',
  'presence-disable-auto',
  'presence-reset',
  'presence-load-state',
  'presence-refresh'
];
const missingPresenceIds = presenceIds.filter(id => !seen.has(id));
const missingCommands = [
  'bot_presence_status',
  'bot_presence_set',
  'bot_presence_auto',
  'bot_presence_reset'
].filter(command => !js.includes(command));
const missingNavigation = !/data-view-target=["']presence["']/.test(html)
  || !/data-view=["']presence["']/.test(html);
const missingHandlers = !js.includes("presenceManualForm?.addEventListener('submit'")
  || !js.includes("presenceTimer = setInterval")
  || !js.includes("clearInterval(presenceTimer)");

const failures = [];
if (duplicates.length) failures.push('Duplicate HTML IDs: ' + [...new Set(duplicates)].join(', '));
if (missing.length) failures.push('JavaScript references missing HTML IDs: ' + missing.join(', '));
if (missingPresenceIds.length) failures.push('Missing Presence UI IDs: ' + missingPresenceIds.join(', '));
if (missingCommands.length) failures.push('Missing Tauri Presence command bindings: ' + missingCommands.join(', '));
if (missingNavigation) failures.push('Presence navigation or full-page view is missing.');
if (missingHandlers) failures.push('Presence form or polling lifecycle handlers are missing.');

if (failures.length) {
  for (const failure of failures) console.error(failure);
  process.exitCode = 1;
} else {
  console.log(
    'Desktop UI check passed (' + ids.length + ' unique IDs, ' +
    references.length + ' DOM references, Presence page and four command bindings).'
  );
}
