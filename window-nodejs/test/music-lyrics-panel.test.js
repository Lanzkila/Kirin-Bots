'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { relocateLyricsPanel } = require('../src/music-lyrics-panel');

test('moves the lyrics panel only after the replacement has been created', async () => {
  const events = [];
  const previous = {
    id: 'lyrics-old',
    async delete() { events.push('delete-old'); }
  };
  const replacement = { id: 'lyrics-new' };
  const session = { panelMessage: previous, page: 2, displayMode: 'translated' };

  const moved = await relocateLyricsPanel({
    session,
    previousMessage: previous,
    createReplacement: async () => {
      events.push('send-new');
      return replacement;
    },
    isCurrent: () => true
  });

  assert.equal(moved, true);
  assert.deepEqual(events, ['send-new', 'delete-old']);
  assert.equal(session.panelMessage, replacement);
  assert.equal(session.page, 2);
  assert.equal(session.displayMode, 'translated');
});

test('keeps the current lyrics panel when replacement delivery fails', async () => {
  const previous = { id: 'lyrics-old' };
  const session = { panelMessage: previous };

  await assert.rejects(
    relocateLyricsPanel({
      session,
      previousMessage: previous,
      createReplacement: async () => {
        throw new Error('Discord send failed');
      }
    }),
    /Discord send failed/
  );

  assert.equal(session.panelMessage, previous);
});

test('does not delete the old panel when the destination is no longer current', async () => {
  let oldDeleted = false;
  let replacementDeleted = false;
  const previous = {
    id: 'lyrics-old',
    async delete() { oldDeleted = true; }
  };
  const replacement = {
    id: 'lyrics-stale',
    async delete() { replacementDeleted = true; }
  };
  const session = { panelMessage: previous };

  const moved = await relocateLyricsPanel({
    session,
    previousMessage: previous,
    createReplacement: async () => replacement,
    isCurrent: () => false
  });

  assert.equal(moved, false);
  assert.equal(session.panelMessage, previous);
  assert.equal(oldDeleted, false);
  assert.equal(replacementDeleted, true);
});

test('a newer relocation wins when two replacements finish out of order', async () => {
  let releaseFirst;
  const firstGate = new Promise(resolve => { releaseFirst = resolve; });
  let staleDeleted = false;
  let oldDeleted = false;
  const previous = {
    id: 'lyrics-old',
    async delete() { oldDeleted = true; }
  };
  const staleReplacement = {
    id: 'lyrics-stale',
    async delete() { staleDeleted = true; }
  };
  const currentReplacement = { id: 'lyrics-current' };
  const session = { panelMessage: previous };

  const first = relocateLyricsPanel({
    session,
    previousMessage: previous,
    createReplacement: async () => {
      await firstGate;
      return staleReplacement;
    }
  });

  const second = await relocateLyricsPanel({
    session,
    previousMessage: previous,
    createReplacement: async () => currentReplacement
  });

  releaseFirst();
  const firstResult = await first;

  assert.equal(second, true);
  assert.equal(firstResult, false);
  assert.equal(session.panelMessage, currentReplacement);
  assert.equal(oldDeleted, true);
  assert.equal(staleDeleted, true);
});
