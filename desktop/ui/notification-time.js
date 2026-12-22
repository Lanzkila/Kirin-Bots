'use strict';

(function registerKirinNotificationTime(root, factory) {
  const api = factory();

  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.KirinNotificationTime = api;
  }
})(globalThis, function createKirinNotificationTime() {
  const TIME_UNITS = Object.freeze([
    { seconds: 365 * 24 * 60 * 60, singular: 'Year', plural: 'Years' },
    { seconds: 30 * 24 * 60 * 60, singular: 'Month', plural: 'Months' },
    { seconds: 7 * 24 * 60 * 60, singular: 'Week', plural: 'Weeks' },
    { seconds: 24 * 60 * 60, singular: 'Day', plural: 'Days' },
    { seconds: 60 * 60, singular: 'Hour', plural: 'Hours' },
    { seconds: 60, singular: 'Minute', plural: 'Minutes' }
  ]);

  function formatRelativeTime(timestamp, now = Date.now()) {
    const updatedAt = Number(timestamp);
    const currentTime = Number(now);
    if (!Number.isFinite(updatedAt) || updatedAt <= 0 || !Number.isFinite(currentTime) || currentTime <= 0) {
      return 'Time unavailable';
    }

    const elapsedSeconds = Math.max(0, Math.floor((currentTime - updatedAt) / 1000));
    if (elapsedSeconds < 60) {
      return Math.max(1, elapsedSeconds) + 's ago';
    }

    for (const unit of TIME_UNITS) {
      if (elapsedSeconds >= unit.seconds) {
        const amount = Math.floor(elapsedSeconds / unit.seconds);
        return amount + ' ' + (amount === 1 ? unit.singular : unit.plural) + ' Ago';
      }
    }

    return Math.max(1, elapsedSeconds) + 's ago';
  }

  return Object.freeze({ formatRelativeTime });
});
