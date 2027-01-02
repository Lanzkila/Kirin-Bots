'use strict';

const normal = require('./shared/normalize');
const registry = require('./registry');
const subscriptions = require('./subscriptions');
const poller = require('./poller');

module.exports = {
  ...registry,
  ...subscriptions,
  ...poller,
  feedItem: normal.feedItem,
  unseenFeedItems: normal.unseenFeedItems
};
