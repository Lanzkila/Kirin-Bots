const fs = require('node:fs');
const path = require('node:path');
const file = path.join(__dirname, '..', 'data', 'advanced.json');
let db;
function read() { if (db) return db; try { db = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { db = { guilds:{}, reminders:[] }; } return db; }
function write() { fs.mkdirSync(path.dirname(file), { recursive:true }); const t=`${file}.tmp`; fs.writeFileSync(t, JSON.stringify(read(),null,2)); fs.renameSync(t,file); }
function guild(id) { const d=read(); return d.guilds[id] ||= { users:{}, feeds:[], seen:{}, stats:{messages:0,voiceMinutes:0} }; }
function user(gid,uid) { const g=guild(gid); return g.users[uid] ||= {xp:0,chatXp:0,voiceXp:0,lastChat:0}; }
function addXp(gid,uid,amount,type) { const u=user(gid,uid); u.xp+=amount; u[type==='voice'?'voiceXp':'chatXp']+=amount; if(type==='chat') guild(gid).stats.messages++; else guild(gid).stats.voiceMinutes++; write(); return u; }
function level(xp){ return Math.floor(Math.sqrt(xp/100)); }
module.exports={read,write,guild,user,addXp,level};
