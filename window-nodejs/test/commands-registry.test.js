const assert = require('node:assert/strict');
const test = require('node:test');
const commands = require('../src/commands');

test('slash command registry does not contain duplicate top-level names', () => {
  const names = commands.map(command => command.name);
  const duplicates = [...new Set(names.filter((name, index) => names.indexOf(name) !== index))];

  assert.deepEqual(duplicates, []);
});

test('notification slash commands are registered exactly once', () => {
  const names = commands.map(command => command.name);

  assert.equal(names.filter(name => name === 'notify').length, 1);
  assert.equal(names.filter(name => name === 'notifsetchannel').length, 1);
});
