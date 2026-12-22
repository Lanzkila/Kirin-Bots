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
  const DEFAULT_STEP = 47;
  const SATURATION = 0.82;
  const LIGHTNESS = 0.64;

  function normalizeHue(value, fallback = DEFAULT_HUE) {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return fallback;
    return ((numeric % 360) + 360) % 360;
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

  function createHueCycle(initialHue = DEFAULT_HUE, hueStep = DEFAULT_STEP) {
    let hue = normalizeHue(initialHue);
    const numericStep = Number(hueStep);
    const step = Number.isFinite(numericStep) && numericStep !== 0 ? numericStep : DEFAULT_STEP;

    return Object.freeze({
      current() {
        return hueToRgb(hue);
      },
      next() {
        hue = normalizeHue(hue + step, hue);
        return hueToRgb(hue);
      }
    });
  }

  return Object.freeze({ createHueCycle, hueToRgb });
});
