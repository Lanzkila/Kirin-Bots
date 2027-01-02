'use strict';
const{parseHttpsUrl}=require('../shared/url'),{readRss}=require('../shared/rss');
async function resolve(v){const u=parseHttpsUrl(v);if(u.hostname.toLowerCase()!=='bsky.app')throw new Error('Untuk source Bluesky, masukkan link profil bsky.app.');const m=u.pathname.match(/^\/profile\/([A-Za-z0-9.-]{1,253})(?:\/rss)?\/?$/i);if(!m||!m[1].split('.').every(x=>/^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$/.test(x)))throw new Error('URL Bluesky mesti berupa profil seperti https://bsky.app/profile/nama.bsky.social.');const h=m[1].toLowerCase(),feed='https://bsky.app/profile/'+encodeURIComponent(h)+'/rss';return{type:'bluesky',source:h,url:feed,feedUrl:feed};}
async function fetch(f,o={}){const h=String(f.source||''),r=await readRss(f.feedUrl||'https://bsky.app/profile/'+encodeURIComponent(h)+'/rss',{...o,author:h});return r.items;}
module.exports={resolve,fetch};
