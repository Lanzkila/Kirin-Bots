'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {migrateLegacySocial}=require('../src/feeds');
test('moves legacy social subscriptions into notify feeds without losing TikTok checkpoints',()=>{
 const guild={feeds:[{type:'rss',source:'https://example.com/feed',channelId:'123'}],social:[{type:'tiktok',source:'creator',url:'https://www.tiktok.com/@creator',channelId:'456',lastVideoKey:'video-9',lastVideoSeenAt:1700000000000,lastLiveStatus:'live',lastLiveKey:'live-2',lastCheckedAt:1700000001000}]};
 assert.equal(migrateLegacySocial(guild),true);assert.equal(guild.social,undefined);assert.equal(guild.feeds.length,2);
 const tiktok=guild.feeds[1];assert.equal(tiktok.lastVideoKey,'video-9');assert.equal(tiktok.lastLiveStatus,'live');assert.equal(tiktok.lastLiveKey,'live-2');
 assert.equal(migrateLegacySocial(guild),false);assert.equal(guild.feeds.length,2);
});
