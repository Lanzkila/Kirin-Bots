'use strict';
const{parseHttpsUrl}=require('../shared/url'),{readRss}=require('../shared/rss');
async function resolve(v){const u=parseHttpsUrl(v);return{type:'rss',source:u.href,url:u.href,feedUrl:u.href};}
async function fetch(f,o={}){const r=await readRss(f.feedUrl||f.url||f.source,o);return r.items;}
module.exports={resolve,fetch};
