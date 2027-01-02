'use strict';
const{parseHttpsUrl}=require('../shared/url'),{readRss}=require('../shared/rss');
async function resolve(v){const u=parseHttpsUrl(v),h=u.hostname.toLowerCase(),publication=h.endsWith('.substack.com')&&h!=='substack.com',p=u.pathname.replace(/\/+$/,'');if(!publication&&p!=='/feed'&&p!=='')throw new Error('URL Substack mesti berupa publication seperti https://nama.substack.com.');const feed=u.origin+'/feed';return{type:'substack',source:u.origin,url:feed,feedUrl:feed};}
async function fetch(f,o={}){const r=await readRss(f.feedUrl||String(f.source||'').replace(/\/+$/,'')+'/feed',o);return r.items;}
module.exports={resolve,fetch};
