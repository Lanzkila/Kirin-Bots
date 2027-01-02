const assert = require('node:assert/strict');
const test = require('node:test');
const commands = require('../src/commands/registry');
const help = require('../src/commands/help');

const serialized = new Map(commands.map(command => [command.name, command.toJSON()]));
const option = (root, path) => {
  let current = serialized.get(root);
  for (const name of path.split(' ')) {
    current = current?.options?.find(item => item.name === name && [1, 2].includes(item.type));
  }
  return current;
};
const fakeInteraction = (commandName, group, subcommand) => ({
  commandName,
  options: {
    getSubcommandGroup: () => group,
    getSubcommand: () => subcommand
  }
});

test('slash command registry does not contain duplicate top-level names', () => {
  const names = commands.map(command => command.name);
  const duplicates = [...new Set(names.filter((name, index) => names.indexOf(name) !== index))];
  assert.deepEqual(duplicates, []);
});

test('every slash command family stays within Discord 25-child limit', () => {
  for (const command of serialized.values()) {
    assert.ok((command.options || []).length <= 25, '/' + command.name + ' exceeds Discord child limit');
  }
  assert.equal(serialized.get('music').options.length, 24);
  assert.equal(serialized.get('anilist').options.length, 25);
});

test('legacy standalone commands are consolidated into their families', () => {
  for (const name of ['play', 'pause', 'playlist', 'dj', 'musicconfig', 'warn', 'kick', 'userinfo',
    'prefix', 'malnews', 'social', 'telegram', 'suggest', 'ticket', 'watchlist', 'character']) {
    assert.equal(serialized.has(name), false, '/' + name + ' should no longer be a top-level command');
  }
  for (const path of ['music play', 'music playlist save', 'music settings status', 'anilist character',
    'anilist watchlist add', 'notify add', 'notify malnews status', 'moderation warn',
    'server userinfo', 'community ticket panel', 'bot diagnostics']) {
    assert.ok(option(path.split(' ')[0], path.split(' ').slice(1).join(' ')), '/' + path + ' should be registered');
  }
  assert.equal(serialized.has('notifsetchannel'), false);
});

test('/notify add keeps the existing source dropdown and URL option for public feed platforms', () => {
  const add = option('notify', 'add');
  assert.ok(add, '/notify add must stay in the notification family');
  const source = add.options.find(item => item.name === 'source');
  const url = add.options.find(item => item.name === 'url');
  const values = new Set((source?.choices || []).map(choice => choice.value));
  for (const platform of ['youtube', 'twitch', 'github', 'tiktok', 'instagram', 'bluesky', 'mastodon', 'medium', 'tumblr', 'substack', 'rss']) {
    assert.ok(values.has(platform), 'missing /notify add source choice: ' + platform);
  }
  assert.ok(url?.required, 'URL must remain the next required option after choosing source');
  assert.equal(serialized.has('bluesky'), false, 'new feeds must not create separate root commands');
  assert.equal(commands.resolveRoute(fakeInteraction('notify', null, 'add')).name, 'notify');
  assert.equal(option('notify', 'social add'), undefined, 'all providers use /notify add');
});

test('legacy routing resolves each family back to its existing handler', () => {
  const routes = [
    [fakeInteraction('music', null, 'play'), 'play', null],
    [fakeInteraction('music', 'playlist', 'save'), 'playlist', 'save'],
    [fakeInteraction('music', 'settings', 'status'), 'musicconfig', 'status'],
    [fakeInteraction('music', 'shortcuts', 'p'), 'p', null],
    [fakeInteraction('video', null, 'youtube'), 'yt', null],
    [fakeInteraction('anilist', null, 'character'), 'character', null],
    [fakeInteraction('anilist', 'watchlist', 'add'), 'watchlist', 'add'],
    [fakeInteraction('notify', 'malnews', 'status'), 'malnews', 'status'],
    [fakeInteraction('moderation', null, 'warn'), 'warn', null],
    [fakeInteraction('server', 'prefix', 'set'), 'prefix', 'set'],
    [fakeInteraction('community', 'ticket', 'panel'), 'ticket', 'panel'],
    [fakeInteraction('bot', 'presence', 'set'), 'presence', 'set'],
    [fakeInteraction('bot', null, 'diagnostics'), 'bot', 'diagnostics']
  ];
  for (const [interaction, expectedName, expectedSubcommand] of routes) {
    const route = commands.resolveRoute(interaction);
    assert.equal(route.name, expectedName);
    assert.equal(route.subcommand, expectedSubcommand);
  }
});

test('moved commands retain their legacy permission requirements', () => {
  assert.ok(commands.resolveRoute(fakeInteraction('moderation', null, 'warn')).permission);
  assert.ok(commands.resolveRoute(fakeInteraction('server', null, 'settempvoice')).permission);
  assert.ok(commands.resolveRoute(fakeInteraction('notify', null, 'add')).permission);
});

test('deploy registry exposes all migrated legacy roots for stale-command cleanup', () => {
  for (const name of ['play', 'playlist', 'dj', 'musicconfig', 'radio', 'yt', 'character',
    'watchlist', 'malnews', 'social', 'telegram', 'warn', 'kick', 'userinfo', 'prefix',
    'suggest', 'ticket', 'help', 'ping', 'presence', 'config']) {
    assert.ok(commands.legacyRootNames.has(name), '/' + name + ' must be cleaned from old scopes');
  }
});

test('adult remains a dedicated 18+ command family with its original subcommands', () => {
  const adult = serialized.get('adult');
  assert.ok(adult, '/adult must remain registered as its own family');
  assert.deepEqual(adult.options.map(item => item.name), ['cosplay', 'manga', 'video']);
  for (const name of ['cosplay', 'manga', 'video']) {
    assert.ok(option('adult', name), '/adult ' + name + ' must be registered');
  }
  assert.ok(adult.default_member_permissions, '/adult must retain Manage Server restriction');
  assert.ok(commands.resolveRoute(fakeInteraction('adult', null, 'cosplay')).permission);
  assert.ok(commands.resolveRoute(fakeInteraction('adult', null, 'manga')).permission);
  assert.ok(commands.resolveRoute(fakeInteraction('adult', null, 'video')).permission);
  assert.equal(commands.legacyRootNames.has('adult'), false, '/adult must not be removed during legacy cleanup');
});

test('help panel exposes and accepts the Adult 18+ command family', async () => {
  const userId = '12345678901234567';
  let updated;
  const interaction = {
    customId: 'help_panel:choose:' + userId,
    user: { id: userId },
    guildId: 'guild-test',
    client: { user: { id: 'bot-test' } },
    message: { author: { id: 'bot-test' } },
    inGuild: () => true,
    isModalSubmit: () => true,
    fields: { getStringSelectValues: () => ['adult:0'] },
    update: async payload => { updated = payload; },
    reply: async payload => { throw new Error('Unexpected help reply: ' + JSON.stringify(payload)); }
  };

  await help.component(interaction);
  assert.ok(updated, 'Adult category selection should update the help panel');
  assert.match(updated.embeds[0].data.title, /Adult 18\+/);
  assert.match(updated.embeds[0].data.description, /adult cosplay/);
  assert.match(updated.embeds[0].data.description, /adult manga/);
  assert.match(updated.embeds[0].data.description, /adult video/);
});

test('help panel lists Video commands under Video, not Notification', async () => {
  async function selectCategory(category) {
    const userId = '12345678901234567';
    let updated;
    const interaction = {
      customId: 'help_panel:choose:' + userId,
      user: { id: userId },
      guildId: 'guild-test',
      client: { user: { id: 'bot-test' } },
      message: { author: { id: 'bot-test' } },
      inGuild: () => true,
      isModalSubmit: () => true,
      fields: { getStringSelectValues: () => [category + ':0'] },
      update: async payload => { updated = payload; },
      reply: async payload => { throw new Error('Unexpected help reply: ' + JSON.stringify(payload)); }
    };
    await help.component(interaction);
    assert.ok(updated, category + ' category selection should update the help panel');
    return updated.embeds[0].data;
  }

  const video = await selectCategory('video');
  assert.match(video.title, /Video/);
  assert.match(video.description, /video watch/);
  assert.match(video.description, /video youtube/);

  const notification = await selectCategory('notify');
  assert.doesNotMatch(notification.description, /video watch|video youtube/);
});

test('help panel exposes every Bot Presence subcommand in Admin', async () => {
  const userId = '12345678901234567';
  let updated;
  const interaction = {
    customId: 'help_panel:choose:' + userId,
    user: { id: userId },
    guildId: 'guild-test',
    client: { user: { id: 'bot-test' } },
    message: { author: { id: 'bot-test' } },
    inGuild: () => true,
    isModalSubmit: () => true,
    fields: { getStringSelectValues: () => ['admin:1'] },
    update: async payload => { updated = payload; },
    reply: async payload => { throw new Error('Unexpected help reply: ' + JSON.stringify(payload)); }
  };

  await help.component(interaction);
  assert.ok(updated, 'Admin page 2 should update the help panel');
  assert.match(updated.embeds[0].data.title, /Admin \/ Owner/);
  for (const path of ['bot presence set', 'bot presence auto', 'bot presence status', 'bot presence reset']) {
    assert.match(updated.embeds[0].data.description, new RegExp(path.replace(/ /g, '\\s+')));
  }
});
