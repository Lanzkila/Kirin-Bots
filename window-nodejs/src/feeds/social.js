'use strict';
const panel=require('./shared/social-panel');
const {parseTikTokProfileUrl}=require('./tiktok');

function parseLink(value){
 let url;
 try{url=new URL(String(value||'').trim());}catch{throw new Error('Masukkan link penuh yang bermula dengan https://');}
 const host=url.hostname.toLowerCase().replace(/^www\./,'');
 const tiktok=parseTikTokProfileUrl(url);
 if(tiktok)return tiktok;
 if(host==='tiktok.com'||host==='m.tiktok.com')throw new Error('Masukkan pautan profil TikTok, bukan pautan video.');
 throw new Error('Link itu bukan profil TikTok awam.');
}

module.exports={...panel,parseLink};
