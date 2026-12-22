'use strict';

(function registerAppUpdatePolicy(root, factory) {
  const policy = factory();

  if (typeof module === 'object' && module.exports) {
    module.exports = policy;
  } else {
    root.KirinAppUpdatePolicy = policy;
  }
})(globalThis, function createAppUpdatePolicy() {
  function shouldInstallAutomatically(manualCheck, automaticUpdatesEnabled) {
    return manualCheck !== true && automaticUpdatesEnabled === true;
  }

  return Object.freeze({ shouldInstallAutomatically });
});
