'use strict';

async function deleteMessage(message) {
  try {
    await message?.delete?.();
  } catch {
    // A previous panel may already have been removed or become inaccessible.
  }
}

async function relocateLyricsPanel({
  session,
  previousMessage = session?.panelMessage || null,
  createReplacement,
  isCurrent = () => true
} = {}) {
  if (!session || typeof createReplacement !== 'function') return false;

  const sequence = Math.max(0, Number(session.panelMoveSequence) || 0) + 1;
  session.panelMoveSequence = sequence;

  const replacement = await createReplacement();
  if (!replacement) return false;

  let current = session.panelMoveSequence === sequence;
  if (current && typeof isCurrent === 'function') {
    try {
      current = Boolean(isCurrent());
    } catch {
      current = false;
    }
  }

  if (!current) {
    await deleteMessage(replacement);
    return false;
  }

  session.panelMessage = replacement;
  if (previousMessage && previousMessage !== replacement) {
    await deleteMessage(previousMessage);
  }
  return true;
}

module.exports = { relocateLyricsPanel };
