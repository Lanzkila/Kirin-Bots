'use strict';

const { fail } = require('./errors');
const { STORE_ID } = require('./manifest');

function createStoreRegistry(definitions) {
  if (!Array.isArray(definitions)) fail('INVALID_REGISTRY', 'Store registry definitions must be an array.');
  const registry = new Map();
  for (const definition of definitions) {
    if (!definition || typeof definition !== 'object' || Array.isArray(definition)) fail('INVALID_REGISTRY', 'Store registry entry must be an object.');
    const id = definition.storeId;
    if (typeof id !== 'string' || !STORE_ID.test(id)) fail('INVALID_REGISTRY', 'Registry storeId is invalid.');
    if (registry.has(id)) fail('INVALID_REGISTRY', 'Registry contains a duplicate storeId: ' + id);
    if (!Number.isInteger(definition.schemaVersion) || definition.schemaVersion < 1) fail('INVALID_REGISTRY', 'Registry schemaVersion must be positive.');
    if (!['global', 'guild', 'mixed'].includes(definition.scope)) fail('INVALID_REGISTRY', 'Registry scope must be global, guild or mixed.');
    if (!Array.isArray(definition.portableFields) || definition.portableFields.some(v => typeof v !== 'string' || !v.trim())) {
      fail('INVALID_REGISTRY', 'Each store must declare explicit portableFields.');
    }
    if (!Array.isArray(definition.excludedFields) || definition.excludedFields.some(v => typeof v !== 'string' || !v.trim())) {
      fail('INVALID_REGISTRY', 'Each store must declare explicit excludedFields.');
    }
    const portable = new Set(definition.portableFields);
    if (definition.excludedFields.some(v => portable.has(v))) fail('INVALID_REGISTRY', 'A field cannot be both portable and excluded.');
    if (!definition.adapters || typeof definition.adapters !== 'object' ||
        typeof definition.adapters.android !== 'string' || typeof definition.adapters.windows !== 'string') {
      fail('INVALID_REGISTRY', 'Each store must define Android and Windows adapter mappings.');
    }
    registry.set(id, Object.freeze({
      storeId: id,
      schemaVersion: definition.schemaVersion,
      scope: definition.scope,
      required: definition.required === true,
      portableFields: Object.freeze([...definition.portableFields]),
      excludedFields: Object.freeze([...definition.excludedFields]),
      adapters: Object.freeze({ android: definition.adapters.android, windows: definition.adapters.windows })
    }));
  }
  return Object.freeze({
    has: id => registry.has(id),
    get: id => registry.get(id),
    ids: () => [...registry.keys()],
    entries: () => [...registry.values()]
  });
}

function validateStoresAgainstRegistry(stores, registry) {
  if (!registry || typeof registry.get !== 'function') fail('INVALID_REGISTRY', 'A validated store registry is required.');
  for (const store of stores) {
    const registered = registry.get(store.storeId);
    if (!registered) fail('UNKNOWN_STORE', 'Store is not registered: ' + store.storeId);
    if (registered.schemaVersion !== store.schemaVersion) fail('SCHEMA_MISMATCH', 'Store schemaVersion differs from registry: ' + store.storeId);
  }
  return true;
}

module.exports = { createStoreRegistry, validateStoresAgainstRegistry };
