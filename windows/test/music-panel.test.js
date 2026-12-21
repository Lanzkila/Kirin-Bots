'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { panelPayload } = require('../src/music-panel');

const ICONS = {
  duration: 'https://discord.com/assets/741452e67010d534.svg',
  volume: 'https://discord.com/assets/6446faea65f88f9b.svg',
  queue: 'https://discord.com/assets/9b50a2e1be3cd515.svg',
  voice: 'https://discord.com/assets/3da910354aae5c93.svg'
};
const GAP = '\u2002•\u2002';

function collectText(value, output = []) {
  if (Array.isArray(value)) {
    for (const item of value) collectText(item, output);
    return output;
  }
  if (!value || typeof value !== 'object') return output;
  if (typeof value.content === 'string') output.push(value.content);
  for (const child of Object.values(value)) {
    if (child && typeof child === 'object') collectText(child, output);
  }
  return output;
}

test('player metadata uses linked Discord icons and readable spacing', () => {
  const payload = panelPayload({
    current: {
      title: 'Example Track',
      author: 'Example Artist',
      url: 'https://example.com/track',
      duration: 294,
      requester: '123456789012345678',
      source: 'Direct Link'
    },
    queue: [],
    volume: 70,
    loop: false,
    autoplay: false,
    history: [],
    connection: { state: { status: 'ready' } },
    voiceChannelId: '987654321098765432'
  }, { phase: 'playing' });

  const contents = collectText(payload.components);
  const metadata = contents.find(content => content.includes('Tempoh lagu'));
  const voice = contents.find(content => content.startsWith(`[🔈](${ICONS.voice})`));

  assert.ok(metadata, 'duration/volume/queue metadata should be rendered');
  assert.ok(metadata.includes(`[🕒](${ICONS.duration})`));
  assert.ok(metadata.includes(`**4:54**${GAP}[🔊](${ICONS.volume}) 70%`));
  assert.ok(metadata.includes(`${GAP}[📜](${ICONS.queue}) 0 lagu`));
  assert.ok(metadata.includes(`${GAP}Direct Link`));

  assert.ok(voice, 'voice channel status should be rendered on its own row');
  assert.ok(voice.includes(`**<#987654321098765432>**${GAP}Bersambung`));
});
