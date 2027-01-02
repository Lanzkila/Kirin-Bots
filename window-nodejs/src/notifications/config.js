'use strict';
// Compatibility entry; all provider URL resolution is maintained under src/feeds/<platform>.
const feeds=require('../feeds');
module.exports={resolveNotificationSource:feeds.resolveNotificationSource,notificationChannelId:feeds.notificationChannelId};
