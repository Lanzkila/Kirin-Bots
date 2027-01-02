'use strict';
const{parseHttpsUrl}=require('../shared/url'),{readRss}=require('../shared/rss');
async function resolve(v){const u=parseHttpsUrl(v),h=u.hostname.toLowerCase(),p=u.pathname.replace(/\/+$/,''),blog=h.endsWith('.tumblr.com')&&h!=='www.tumblr.com';let fp;if(p==='/rss'||p.endsWith('/rss'))fp=p;else if(!p||p==='/')fp='/rss';else if(blog&&p.startsWith('/tagged/'))fp=p+'/rss';else throw new Error('URL Tumblr mesti berupa blog awam, contoh https://nama.tumblr.com.');const base=p==='/rss'?'':p,feed=new URL(fp,u.origin).href;return{type:'tumblr',source:u.origin+base,url:feed,feedUrl:feed};}
async function fetch(f,o={}){const r=await readRss(f.feedUrl||String(f.source||'').replace(/\/+$/,'')+'/rss',o);return r.items;}
module.exports={resolve,fetch};
