'use strict';
const fs=require('node:fs');const path=require('node:path');const crypto=require('node:crypto');
const DATA_DIR=path.join(__dirname,'..','data');const DATA_FILE=path.join(DATA_DIR,'notification-feed.json');
const MAX_ENTRIES=120,MAX_TEXT=1600;const PLATFORMS=new Set(['youtube','twitch','github','telegram']);
const LINK_HOSTS={youtube:new Set(['youtube.com','www.youtube.com','m.youtube.com','youtu.be']),twitch:new Set(['twitch.tv','www.twitch.tv','m.twitch.tv']),github:new Set(['github.com','www.github.com']),telegram:new Set(['t.me','www.t.me','telegram.me','www.telegram.me'])};
const IMAGE_HOSTS=new Set(['i.ytimg.com','static-cdn.jtvnw.net','avatars.githubusercontent.com','user-images.githubusercontent.com']);
function cleanText(value,max=MAX_TEXT){return String(value??'').replace(/<[^>]*>/g,' ').replace(/[\u0000-\u001f\u007f]/g,' ').replace(/\s+/g,' ').trim().slice(0,max);}
function safeUrl(value,hosts){if(typeof value!=='string'||value.length>2048)return null;try{const u=new URL(value);if(u.protocol!=='https:'||u.username||u.password||u.port||!hosts.has(u.hostname.toLowerCase()))return null;return u.href;}catch{return null;}}
function timestamp(value,now){const n=typeof value==='number'?value:Date.parse(String(value??''));return!Number.isFinite(n)||n<=0?now:Math.min(n,now+300000);}
function createStore(file=DATA_FILE,clock=Date.now){
 function read(){fs.mkdirSync(path.dirname(file),{recursive:true});try{const v=JSON.parse(fs.readFileSync(file,'utf8'));return{version:1,notifications:Array.isArray(v.notifications)?v.notifications:[]};}catch(e){if(e.code!=='ENOENT'&&!(e instanceof SyntaxError))throw e;return{version:1,notifications:[]};}}
 function write(state){const temp=file+'.'+process.pid+'.tmp';try{fs.writeFileSync(temp,JSON.stringify(state,null,2),{mode:0o600});fs.renameSync(temp,file);}catch(e){try{if(fs.existsSync(temp))fs.unlinkSync(temp);}catch{}throw e;}}
 function normalize(e){const platform=String(e?.platform||'').toLowerCase();if(!PLATFORMS.has(platform))throw new Error('Unsupported notification platform.');const title=cleanText(e.title,180);if(!title)throw new Error('Notification title cannot be empty.');const source=cleanText(e.source,180),body=cleanText(e.body,MAX_TEXT),url=safeUrl(e.url,LINK_HOSTS[platform]),imageUrl=safeUrl(e.imageUrl,IMAGE_HOSTS),now=clock(),publishedAt=timestamp(e.publishedAt,now),key=cleanText(e.key,240),identity=[platform,source,key||url||'',title,publishedAt].join('|'),id=crypto.createHash('sha256').update(identity).digest('hex').slice(0,32);return{id,platform,title,body,source,url,imageUrl,publishedAt,recordedAt:now,guildId:cleanText(e.guildId,24),channelId:cleanText(e.channelId,24),status:e.status==='queued'?'queued':'sent'};}
 function record(entry){const item=normalize(entry),state=read(),i=state.notifications.findIndex(x=>x?.id===item.id);if(i>=0){if(state.notifications[i].status==='sent')item.status='sent';state.notifications.splice(i,1);}state.notifications.push(item);state.notifications.sort((a,b)=>Number(b.recordedAt||b.publishedAt||0)-Number(a.recordedAt||a.publishedAt||0));state.notifications=state.notifications.slice(0,MAX_ENTRIES);write(state);return item;}
 function list(limit=MAX_ENTRIES){const n=Math.max(1,Math.min(MAX_ENTRIES,Number.isInteger(limit)?limit:MAX_ENTRIES));return read().notifications.filter(x=>x&&PLATFORMS.has(x.platform)).sort((a,b)=>Number(b.recordedAt||b.publishedAt||0)-Number(a.recordedAt||a.publishedAt||0)).slice(0,n);}
 return{record,list};
}
const store=createStore();module.exports={record:store.record,list:store.list,createStore,MAX_ENTRIES};
