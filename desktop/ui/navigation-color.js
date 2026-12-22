'use strict';

(function registerNavigationColor(root, factory) {
  const navigationColor = factory();

  if (typeof module === 'object' && module.exports) {
    module.exports = navigationColor;
  } else {
    root.KirinNavigationColor = navigationColor;
  }
})(globalThis, function createNavigationColor() {
  const DEFAULT_HUE = 265;
  const SATURATION = 0.82;
  const LIGHTNESS = 0.64;
  const MIN_HUE_DISTANCE = 42;
  const FALLBACK_HUE_STEP = 137.508;
  const MAX_RANDOM_ATTEMPTS = 12;

  function normalizeHue(value, fallback = DEFAULT_HUE) {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return fallback;
    return ((numeric % 360) + 360) % 360;
  }

  function hueDistance(first, second) {
    const difference = Math.abs(normalizeHue(first) - normalizeHue(second));
    return Math.min(difference, 360 - difference);
  }

  function hueToRgb(hue) {
    const normalizedHue = normalizeHue(hue);
    const chroma = (1 - Math.abs(2 * LIGHTNESS - 1)) * SATURATION;
    const section = normalizedHue / 60;
    const secondary = chroma * (1 - Math.abs((section % 2) - 1));
    let channels;

    if (section < 1) channels = [chroma, secondary, 0];
    else if (section < 2) channels = [secondary, chroma, 0];
    else if (section < 3) channels = [0, chroma, secondary];
    else if (section < 4) channels = [0, secondary, chroma];
    else if (section < 5) channels = [secondary, 0, chroma];
    else channels = [chroma, 0, secondary];

    const offset = LIGHTNESS - chroma / 2;
    return channels.map(channel => Math.max(0, Math.min(255, Math.round((channel + offset) * 255))));
  }

  function createRandomColorPicker(randomSource = Math.random, initialHue = DEFAULT_HUE) {
    const random = typeof randomSource === 'function' ? randomSource : Math.random;
    let hue = normalizeHue(initialHue);

    function pickNextHue() {
      for (let attempt = 0; attempt < MAX_RANDOM_ATTEMPTS; attempt += 1) {
        let sample;
        try {
          sample = Number(random());
        } catch {
          break;
        }

        if (!Number.isFinite(sample) || sample < 0 || sample >= 1) continue;
        const candidate = sample * 360;
        if (hueDistance(candidate, hue) >= MIN_HUE_DISTANCE) {
          hue = candidate;
          return hue;
        }
      }

      // A bounded fallback prevents a broken or repetitive random source from looping forever.
      hue = normalizeHue(hue + FALLBACK_HUE_STEP);
      return hue;
    }

    return Object.freeze({
      current() {
        return hueToRgb(hue);
      },
      next() {
        return hueToRgb(pickNextHue());
      }
    });
  }

  return Object.freeze({ createRandomColorPicker, hueToRgb });
});
