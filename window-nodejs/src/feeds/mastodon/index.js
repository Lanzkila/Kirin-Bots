'use strict';
const{parseHttpsUrl}=require('../shared/url'),{readRss}=require('../shared/rss');
async function resolve(v){const u=parseHttpsUrl(v),m=u.pathname.match(/^\/(?:@([A-Za-z0-9_.-]{1,64})|users\/([A-Za-z0-9_.-]{1,64})(?:\.rss)?)\/?$/i),name=m&&(m[1]||m[2]);if(!name)throw new Error('URL Mastodon mesti berupa profil awam seperti https://mastodon.social/@nama.');const feed=u.origin+'/users/'+encodeURIComponent(name)+'.rss';return{type:'mastodon',source:u.origin+'/@'+name,url:u.origin+'/@'+name+'.rss',feedUrl:feed};}
async function fetch(f,o={}){const name=String(f.source||'').split('/@').pop(),origin=new URL(f.url||f.source).origin,r=await readRss(f.feedUrl||origin+'/users/'+encodeURIComponent(name)+'.rss',o);return r.items;}
module.exports={resolve,fetch};
