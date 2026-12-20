"""Atomic Telegram bridge state and durable pending queue."""
from __future__ import annotations
import copy
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from .json_store import JsonStore
MAX_PENDING=1000
def _int(value:object,default:int=0)->int:
    if isinstance(value,bool): return default
    try: return int(value)
    except (TypeError,ValueError,OverflowError): return default
def _txt(value:object,limit:int=200)->str: return " ".join(str(value or "").split())[:limit]
def _id(value:object)->str|None:
    raw=str(value or ""); number=_int(raw,-1)
    return raw if raw.isdigit() and 0<number<10**22 else None
def _default()->dict[str,Any]:
    return {"version":1,"lastUpdateId":None,"seenChats":[],"pending":[],"guilds":{},"lastPollAt":None,"lastError":None}
def _validate(root:object)->dict[str,Any]:
    if not isinstance(root,Mapping) or root.get("version",1)!=1: raise ValueError("Format telegram.json tidak disokong.")
    last=root.get("lastUpdateId")
    if last is not None and (isinstance(last,bool) or not isinstance(last,int) or last<0): raise ValueError("lastUpdateId tidak sah.")
    chats=[]
    for row in (root.get("seenChats") if isinstance(root.get("seenChats"),list) else [])[-30:]:
        if isinstance(row,Mapping) and _txt(row.get("id"),40):
            chats.append({"id":_txt(row.get("id"),40),"title":_txt(row.get("title"),160),"username":_txt(row.get("username"),80).lstrip("@") or None,"type":_txt(row.get("type"),30),"lastSeenAt":max(0,_int(row.get("lastSeenAt")))})
    guilds={}
    raw_guilds=root.get("guilds",{})
    if not isinstance(raw_guilds,Mapping): raise ValueError("guilds Telegram mesti objek.")
    for gid,guild in list(raw_guilds.items())[:10000]:
        if not isinstance(guild,Mapping): continue
        bridges=[]
        for row in (guild.get("bridges") if isinstance(guild.get("bridges"),list) else [])[:100]:
            if not isinstance(row,Mapping): continue
            channel=_id(row.get("discordChannelId")); bid=_txt(row.get("id"),80); cid=_txt(row.get("telegramChatId"),40)
            if not channel or not bid or not cid: continue
            bridges.append({"id":bid,"telegramChatId":cid,"chatTitle":_txt(row.get("chatTitle"),160),"chatUsername":_txt(row.get("chatUsername"),80).lstrip("@") or None,"chatType":_txt(row.get("chatType"),30),"discordChannelId":channel,"roleId":_id(row.get("roleId")),"enabled":row.get("enabled",True) is not False,"lastDeliveredUpdateId":_int(row.get("lastDeliveredUpdateId"),-1),"createdAt":max(0,_int(row.get("createdAt")))})
        guilds[str(gid)]={"bridges":bridges}
    pending=[]
    for row in (root.get("pending") if isinstance(root.get("pending"),list) else [])[:MAX_PENDING]:
        if not isinstance(row,Mapping) or not isinstance(row.get("message"),Mapping): continue
        if any(key not in row for key in ("id","updateId","guildId","bridgeId","createdAt","expiresAt")): continue
        pending.append({"id":_txt(row["id"],200),"updateId":max(0,_int(row["updateId"])),"guildId":_txt(row["guildId"],30),"bridgeId":_txt(row["bridgeId"],80),"createdAt":max(0,_int(row["createdAt"])),"expiresAt":max(0,_int(row["expiresAt"])),"message":copy.deepcopy(dict(row["message"])),"attempts":max(0,_int(row.get("attempts")))})
    result=_default(); result.update({"lastUpdateId":last,"seenChats":chats,"pending":pending,"guilds":guilds,"lastPollAt":_int(root.get("lastPollAt")) or None,"lastError":_txt(root.get("lastError"),300) or None})
    return result
def _media(message:Mapping[str,Any])->dict[str,Any]|None:
    photo=message.get("photo")
    if isinstance(photo,list):
        images=[x for x in photo if isinstance(x,Mapping) and x.get("file_id")]
        if images:
            chosen=max(images,key=lambda x:_int(x.get("file_size")))
            return {"kind":"photo","fileId":str(chosen["file_id"]),"fileName":"telegram-photo.jpg"}
    for kind,name in (("video","telegram-video.mp4"),("animation","telegram-animation.mp4"),("document","telegram-document.bin"),("audio","telegram-audio.mp3"),("voice","telegram-voice.ogg"),("video_note","telegram-video-note.mp4"),("sticker","telegram-sticker.webp")):
        x=message.get(kind)
        if isinstance(x,Mapping) and x.get("file_id"): return {"kind":kind,"fileId":str(x["file_id"]),"fileName":_txt(x.get("file_name") or name,120)}
    return None
class TelegramStore:
    def __init__(self,path:Path|str)->None: self._store=JsonStore(path,_default,validator=_validate,max_bytes=32*1024*1024)
    def read(self)->dict[str,Any]: return self._store.load()
    def remember_chat(self,chat:Mapping[str,Any])->None:
        cid=str(chat.get("id") or "")
        if not cid:return
        row={"id":cid,"title":_txt(chat.get("title") or chat.get("first_name") or chat.get("username"),160),"username":_txt(chat.get("username"),80).lstrip("@") or None,"type":_txt(chat.get("type"),30),"lastSeenAt":int(time.time()*1000)}
        def mutate(root):
            root["seenChats"]=([x for x in root["seenChats"] if x["id"]!=cid]+[row])[-30:]
            return root
        self._store.update(mutate)
    def set_baseline(self,update_id:int|None)->None:
        def mutate(root):
            if update_id is not None: root["lastUpdateId"]=max(int(root["lastUpdateId"] or 0),int(update_id))
            root["lastPollAt"]=int(time.time()*1000);root["lastError"]=None;return root
        self._store.update(mutate)
    def add_bridge(self,guild_id:object,bridge:Mapping[str,Any])->dict[str,Any]:
        result={}; gid=str(guild_id)
        def mutate(root):
            guild=root["guilds"].setdefault(gid,{"bridges":[]})
            if any(x["telegramChatId"]==str(bridge["telegramChatId"]) for x in guild["bridges"]): raise ValueError("Telegram chat sudah disambungkan.")
            if len(guild["bridges"])>=100: raise ValueError("Had Telegram bridge sudah penuh.")
            row=copy.deepcopy(dict(bridge));guild["bridges"].append(row);result.update(row);return root
        self._store.update(mutate);return result
    def remove_bridge(self,guild_id:object,bridge_id:object)->dict[str,Any]|None:
        gid,bid,result=str(guild_id),str(bridge_id),{}
        def mutate(root):
            guild=root["guilds"].get(gid)
            if isinstance(guild,Mapping):
                kept=[]
                for row in guild["bridges"]:
                    if row["id"]==bid: result.update(row)
                    else: kept.append(row)
                guild["bridges"]=kept
            root["pending"]=[x for x in root["pending"] if not(x["guildId"]==gid and x["bridgeId"]==bid)]
            return root
        self._store.update(mutate);return result or None
    def advance_update(self,update_id:int)->None:
        def mutate(root):
            root['lastUpdateId']=max(int(root['lastUpdateId'] or 0),int(update_id))
            return root
        self._store.update(mutate)
    def enqueue_update(self,update:Mapping[str,Any],*,now_ms:int|None=None)->int:
        uid=_int(update.get("update_id"),-1);msg=update.get("channel_post") or update.get("message")
        if uid<0:return 0
        if not isinstance(msg,Mapping) or not isinstance(msg.get("chat"),Mapping):
            self.advance_update(uid)
            return 0
        chat=msg["chat"];self.remember_chat(chat)
        stamp=int(time.time()*1000) if now_ms is None else int(now_ms);date=_int(msg.get("date"));created=date*1000
        if created<=0 or created<stamp-48*60*60*1000:
            self.advance_update(uid)
            return 0
        chat_id=str(chat.get("id"))
        snapshot={"message_id":_int(msg.get("message_id")),"date":date,"chat":{"id":chat_id,"type":_txt(chat.get("type"),30),"title":_txt(chat.get("title") or chat.get("username"),160),"username":_txt(chat.get("username"),80).lstrip("@") or None},"text":_txt(msg.get("text") or msg.get("caption"),4000),"media":_media(msg)}
        added=0
        overflow=False
        def mutate(root):
            nonlocal added,overflow
            for gid,guild in root["guilds"].items():
                for bridge in guild["bridges"]:
                    if not bridge["enabled"] or bridge["telegramChatId"]!=chat_id or uid<=bridge["lastDeliveredUpdateId"]:continue
                    identity=f"{gid}:{bridge['id']}:{uid}"
                    if any(x["id"]==identity for x in root["pending"]):continue
                    if len(root["pending"])>=MAX_PENDING:
                        overflow=True
                        break
                    root["pending"].append({"id":identity,"updateId":uid,"guildId":gid,"bridgeId":bridge["id"],"createdAt":stamp,"expiresAt":stamp+48*60*60*1000,"message":copy.deepcopy(snapshot),"attempts":0});added+=1
            if not overflow:root["lastUpdateId"]=max(int(root["lastUpdateId"] or 0),uid)
            return root
        self._store.update(mutate);return added
    def pending(self)->list[dict[str,Any]]:
        return sorted(self.read()["pending"],key=lambda x:(x["createdAt"],x["updateId"]))
    def update_pending(self,identity:str,*,attempts:int|None=None,remove:bool=False)->None:
        def mutate(root):
            row=next((x for x in root["pending"] if x["id"]==identity),None)
            if row is not None:
                if remove:root["pending"].remove(row)
                elif attempts is not None:row["attempts"]=max(0,int(attempts))
            return root
        self._store.update(mutate)
    def mark_delivered(self,identity:str)->None:
        def mutate(root):
            row=next((x for x in root["pending"] if x["id"]==identity),None)
            if row is None:return root
            guild=root["guilds"].get(row["guildId"],{})
            bridge=next((x for x in guild.get("bridges",[]) if x["id"]==row["bridgeId"]),None)
            if bridge is not None:bridge["lastDeliveredUpdateId"]=max(int(bridge.get("lastDeliveredUpdateId") or -1),int(row["updateId"]))
            root["pending"].remove(row);return root
        self._store.update(mutate)
    def set_poll_status(self,*,last_poll_at:int|None=None,last_error:str|None=None)->None:
        def mutate(root):
            if last_poll_at is not None:root["lastPollAt"]=int(last_poll_at)
            root["lastError"]=_txt(last_error,300) or None;return root
        self._store.update(mutate)
