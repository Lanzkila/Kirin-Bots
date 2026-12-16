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

if (duplicates.length || missing.length) {
  if (duplicates.length) console.error('Duplicate HTML IDs:', [...new Set(duplicates)].join(', '));
  if (missing.length) console.error('JavaScript references missing HTML IDs:', missing.join(', '));
  process.exitCode = 1;
} else {
  console.log(`Desktop UI check passed (${ids.length} unique IDs, ${references.length} references).`);
}
