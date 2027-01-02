'use strict';
// Compatibility entry; provider rules live under src/feeds/<platform>.
const feeds=require('../feeds');
const youtube=require('../feeds/youtube');
module.exports={
 resolveNotificationSource:feeds.resolveNotificationSource,
 notificationChannelId:feeds.notificationChannelId,
 extractYoutubeChannelId:youtube.extractChannelId
};
