"""Telegram bridge lifecycle, command adapter and durable Discord delivery."""
from __future__ import annotations
import asyncio
import logging
import time
import uuid
from collections.abc import Mapping
from datetime import datetime,timezone
from pathlib import Path
from typing import Any
from runtime.commands import _is_manage_guild,_respond
from services.telegram_api import MAX_DOWNLOAD_BYTES,TelegramApiError,TelegramBotApi,normalize_telegram_source
from storage.notification_feed_store import NotificationFeedStore
from storage.telegram_store import TelegramStore
POLL_INTERVAL=15.0
MAX_PER_POLL=20
COLOR=0x229ED9
def _short(value:object,limit:int=200)->str:
    text=" ".join(str(value or "").split());return text if len(text)<=limit else text[:limit-1].rstrip()+"…"
def _valid_chat(chat:Mapping[str,Any])->bool:
    return str(chat.get('type') or '').lower() in {'channel','supergroup','group'}
def _post_url(chat:Mapping[str,Any],message_id:object)->str|None:
    username=str(chat.get("username") or "").lstrip("@")
    try:mid=int(message_id)
    except (TypeError,ValueError,OverflowError):return None
    return f"https://t.me/{username}/{mid}" if username and username.replace("_","").isalnum() and mid>0 else None
def _file_name(value:object)->str:
    name=Path(str(value or "telegram.bin").replace("\\\\","/")).name
    return "".join(x for x in name if x.isalnum() or x in "._-")[:100] or "telegram.bin"
class TelegramBridgeRuntime:
    def __init__(self,store:TelegramStore,api:TelegramBotApi,feed:NotificationFeedStore,logger:logging.Logger,*,discord_module:Any,notification_runtime:Any=None,poll_interval:float=POLL_INTERVAL)->None:
        self.store,self.api,self.feed=store,api,feed;self.logger,self.discord=logger,discord_module
        self.notifications=notification_runtime;self.poll_interval=max(5.0,min(float(poll_interval),300.0))
        self.client=None;self.bot=None;self.task=None;self.lock=asyncio.Lock();self.closing=False
        self.me=None;self.me_expiry=0.0;self.baseline_complete=False
    def redact(self,value:object)->str:
        text=_short(value,240);return text.replace(self.api.token,"[redacted]") if self.api.token else text
    async def on_ready(self,client:Any)->None:
        self.client=client;self.closing=False
        if self.api.configured and (self.task is None or self.task.done()):self.task=asyncio.create_task(self.poll_loop(),name="kirin-telegram")
    async def on_resumed(self)->None:
        if self.client is not None and (self.task is None or self.task.done()):await self.on_ready(self.client)
    async def shutdown(self)->None:
        self.closing=True;task,self.task=self.task,None
        if task is not None and not task.done():task.cancel();await asyncio.gather(task,return_exceptions=True)
    async def poll_loop(self)->None:
        try:
            while not self.closing:
                try:await self.poll_once()
                except asyncio.CancelledError:raise
                except Exception as error:
                    self.logger.warning("[Telegram] Poll gagal: %s",self.redact(error))
                    await asyncio.to_thread(self.store.set_poll_status,last_error=self.redact(error))
                await asyncio.sleep(self.poll_interval)
        except asyncio.CancelledError:raise
    async def baseline(self)->None:
        latest=None
        for _ in range(20):
            updates=await self.api.get_updates(None if latest is None else latest+1)
            if not updates:break
            for update in updates:
                try:latest=max(latest or 0,int(update["update_id"]))
                except (KeyError,TypeError,ValueError,OverflowError):continue
                message=update.get("channel_post") or update.get("message")
                if isinstance(message,Mapping) and isinstance(message.get("chat"),Mapping):self.store.remember_chat(message["chat"])
            self.store.set_baseline(latest)
            if len(updates)<100:break
        self.store.set_baseline(latest);self.baseline_complete=True
    async def poll_once(self)->None:
        if not self.api.configured or self.lock.locked():return
        async with self.lock:
            state=await asyncio.to_thread(self.store.read)
            if state["lastUpdateId"] is None and not self.baseline_complete:await self.baseline()
            else:
                offset=None if state["lastUpdateId"] is None else state["lastUpdateId"]+1
                updates=await self.api.get_updates(offset)
                for update in sorted(updates,key=lambda x:int(x.get("update_id",-1))):self.store.enqueue_update(update)
                self.baseline_complete=True
            await self.deliver_pending()
            await asyncio.to_thread(self.store.set_poll_status,last_poll_at=int(time.time()*1000),last_error=None)
    async def bot_info(self,force:bool=False)->dict[str,Any]:
        if not force and self.me is not None and time.monotonic()<self.me_expiry:return dict(self.me)
        self.me=await self.api.get_me();self.me_expiry=time.monotonic()+600;return dict(self.me)
    async def channel(self,guild_id:object,channel_id:object)->Any:
        try:guild=self.client.get_guild(int(guild_id));cid=int(channel_id)
        except (TypeError,ValueError,OverflowError,AttributeError):return None
        if guild is None:return None
        result=guild.get_channel(cid) if callable(getattr(guild,"get_channel",None)) else None
        if result is None and callable(getattr(self.client,"get_channel",None)):result=self.client.get_channel(cid)
        return result if callable(getattr(result,"send",None)) else None
    def make_embed(self,message:Mapping[str,Any],test:bool=False)->Any:
        chat=message.get("chat") if isinstance(message.get("chat"),Mapping) else {}
        text=_short(message.get("text") or "Kandungan media Telegram",3900);stamp=int(message.get("date") or 0)
        late=stamp>0 and int(time.time())-stamp>=3600
        embed=self.discord.Embed(title=_short(chat.get("title") or chat.get("username") or "Telegram",240),description=text,colour=COLOR)
        embed.set_author(name="Telegram Bridge · TEST" if test else "Telegram Bridge · Late Notification" if late else "Telegram Bridge")
        if stamp>0:embed.timestamp=datetime.fromtimestamp(stamp,tz=timezone.utc)
        embed.set_footer(text="Telegram · 24 jam upstream / 48 jam pending");return embed
    def link_view(self,url:str|None)->Any:
        """Build the public-post action button used by the Node.js bridge."""
        if not url:
            return None
        ui=getattr(self.discord,"ui",None)
        view_type=getattr(ui,"View",None)
        button_type=getattr(ui,"Button",None)
        style=getattr(getattr(self.discord,"ButtonStyle",None),"link",None)
        if not callable(view_type) or not callable(button_type) or style is None:
            return None
        view=view_type(timeout=180)
        view.add_item(button_type(style=style,label="Buka di Telegram",url=url))
        return view

    async def _deliver_payload(self,channel:Any,payload:Mapping[str,Any],source:str)->Any:
        body=dict(payload)
        if self.notifications is None:
            return await channel.send(**body)
        try:
            return await self.notifications.send_or_queue(channel,body,source)
        except ValueError as error:
            # Quiet Hours cannot serialize live callbacks. Keep the post clickable
            # through its embed URL while queueing the non-interactive fallback.
            if body.get("view") is None or "interaktif" not in str(error).lower():
                raise
            fallback=dict(body)
            fallback.pop("view",None)
            return await self.notifications.send_or_queue(channel,fallback,source)
    async def make_payload(self,item:Mapping[str,Any],bridge:Mapping[str,Any])->tuple[dict[str,Any],str|None]:
        message=item["message"];chat=message.get("chat",{});embed=self.make_embed(message);url=_post_url(chat,message.get("message_id"))
        if url:embed.url=url
        role=bridge.get("roleId")
        payload={"embed":embed,"allowed_mentions":{"parse":[],"roles":[str(role)] if role else []}}
        if role:payload["content"]=f"<@&{role}>"
        view=self.link_view(url)
        if view is not None:payload["view"]=view
        media=message.get("media")
        if isinstance(media,Mapping) and media.get("fileId"):
            try:
                data,name=await self.api.download_media(str(media["fileId"]),maximum=MAX_DOWNLOAD_BYTES)
                name=_file_name(name or media.get("fileName"));payload["files"]=[{"name":name,"attachment":data}]
                if media.get("kind")=="photo":embed.set_image(url=f"attachment://{name}")
            except TelegramApiError as error:embed.add_field(name="Lampiran",value=f"Media gagal dimuat turun: {self.redact(error)}",inline=False)
        return payload,url
    async def deliver_one(self,item:Mapping[str,Any])->None:
        state=await asyncio.to_thread(self.store.read);guild=state["guilds"].get(str(item["guildId"]),{})
        bridge=next((x for x in guild.get("bridges",[]) if x["id"]==item["bridgeId"]),None)
        if bridge is None or not bridge.get("enabled",True):
            await asyncio.to_thread(self.store.update_pending,str(item["id"]),remove=True);return
        channel=await self.channel(item["guildId"],bridge["discordChannelId"])
        if channel is None:
            self.logger.warning("[Telegram] Discord destination missing for bridge %s",bridge["id"])
            await asyncio.to_thread(self.store.update_pending,str(item["id"]),remove=True);return
        payload,url=await self.make_payload(item,bridge)
        result=await self._deliver_payload(channel,payload,"Telegram")
        message=item["message"];chat=message.get("chat",{})
        self.feed.record({"platform":"telegram","title":chat.get("title") or "Telegram","body":message.get("text") or "","source":chat.get("title") or "Telegram","url":url,"imageUrl":None,"publishedAt":int(message.get("date") or 0)*1000,"key":f"{item['updateId']}:{bridge['id']}","guildId":str(item["guildId"]),"channelId":str(bridge["discordChannelId"]),"status":"queued" if isinstance(result,Mapping) and result.get("queued") else "sent"})
        await asyncio.to_thread(self.store.mark_delivered,str(item["id"]))
    async def deliver_pending(self)->int:
        now=int(time.time()*1000);count=0
        for item in (await asyncio.to_thread(self.store.pending))[:MAX_PER_POLL]:
            if item["expiresAt"]<=now:
                await asyncio.to_thread(self.store.update_pending,item["id"],remove=True);continue
            try:await self.deliver_one(item);count+=1
            except asyncio.CancelledError:raise
            except Exception as error:
                tries=int(item.get("attempts") or 0)+1
                await asyncio.to_thread(self.store.update_pending,item["id"],attempts=tries)
                self.logger.warning("[Telegram] Delivery %s failed (%s): %s",item["id"],tries,self.redact(error))
                if tries>=10:await asyncio.to_thread(self.store.update_pending,item["id"],remove=True)
                else:break
            await asyncio.sleep(.5)
        return count
    async def admin(self,ctx:Any)->bool:
        if getattr(ctx,"guild",None) is None:await _respond(ctx,"Command hanya tersedia dalam server.");return False
        if not _is_manage_guild(ctx):await _respond(ctx,"Command ini memerlukan Manage Server.");return False
        if not self.api.configured:await _respond(ctx,"Tetapkan TELEGRAM_BOT_TOKEN dalam .env dahulu.");return False
        return True
    def register_commands(self,bot:Any,bridge:Any)->None:
        self.bot=bot
        @bot.bridge_group(name="telegram",description="Bridge Telegram ke Discord",invoke_without_command=True)
        @bridge.map_to("list")
        async def telegram_list(ctx:Any)->None:
            if not await self.admin(ctx):return
            state=await asyncio.to_thread(self.store.read);rows=state["guilds"].get(str(ctx.guild.id),{}).get("bridges",[])
            lines=[f"{i}. **{_short(x['chatTitle'] or x['telegramChatId'],100)}** → <#{x['discordChannelId']}>" for i,x in enumerate(rows,1)]
            await _respond(ctx,"\\n".join(lines[:25]) or "Tiada Telegram bridge.")
        @telegram_list.command(name="add",description="Sambungkan Telegram channel/group")
        @bridge.bridge_option("source",str,description="@username, link t.me atau Chat ID",min_length=5,max_length=256)
        @bridge.bridge_option("channel",self.discord.TextChannel,description="Channel Discord")
        @bridge.bridge_option("role",self.discord.Role,description="Role ping (pilihan)",required=False)
        async def telegram_add(ctx:Any,source:str,channel:Any,role:Any=None)->None:
            if not await self.admin(ctx):return
            if getattr(ctx,"is_app",False):await ctx.defer(ephemeral=True)
            try:
                chat=await self.api.get_chat(normalize_telegram_source(source))
                if not _valid_chat(chat):raise ValueError("Sumber mesti channel, supergroup atau group Telegram.")
                me=await self.bot_info()
                if me.get("is_bot") is not True:raise ValueError("Token tidak dikenal sebagai bot Telegram.")
                state=await asyncio.to_thread(self.store.read)
                row={"id":str(uuid.uuid4()),"telegramChatId":str(chat["id"]),"chatTitle":chat.get("title") or chat.get("username") or "Telegram","chatUsername":chat.get("username"),"chatType":chat.get("type"),"discordChannelId":str(channel.id),"roleId":str(role.id) if role else None,"enabled":True,"lastDeliveredUpdateId":int(state["lastUpdateId"] if state["lastUpdateId"] is not None else -1),"createdAt":int(time.time()*1000)}
                await asyncio.to_thread(self.store.add_bridge,ctx.guild.id,row);self.store.remember_chat(chat)
                await ctx.edit(f"Telegram **{_short(row['chatTitle'],140)}** disambungkan ke {channel.mention}.") if getattr(ctx,"is_app",False) else await _respond(ctx,"Telegram bridge ditambah.")
            except Exception as error:
                self.logger.warning("[Telegram] Add failed: %s",self.redact(error))
                await ctx.edit(f"Ralat: {self.redact(error)}") if getattr(ctx,"is_app",False) else await _respond(ctx,f"Ralat: {self.redact(error)}")
        @telegram_list.command(name="remove",description="Buang Telegram bridge")
        @bridge.bridge_option("id",int,description="Nombor dalam /telegram list",min_value=1)
        async def telegram_remove(ctx:Any,id:int)->None:
            if not await self.admin(ctx):return
            rows=(await asyncio.to_thread(self.store.read))["guilds"].get(str(ctx.guild.id),{}).get("bridges",[])
            if id<1 or id>len(rows):await _respond(ctx,"ID bridge tidak dijumpai.");return
            removed=await asyncio.to_thread(self.store.remove_bridge,ctx.guild.id,rows[id-1]["id"])
            await _respond(ctx,"Telegram bridge dibuang." if removed else "Bridge tidak dijumpai.")
        @telegram_list.command(name="discover",description="Lihat chat Telegram yang pernah dikesan")
        async def telegram_discover(ctx:Any)->None:
            if not await self.admin(ctx):return
            chats=(await asyncio.to_thread(self.store.read))["seenChats"][-15:]
            lines=[f"{i}. **{_short(x['title'] or x['id'],100)}** · @{x['username']}" if x.get("username") else f"{i}. **{_short(x['title'] or x['id'],100)}** · {x['id']}" for i,x in enumerate(reversed(chats),1)]
            await _respond(ctx,"\\n".join(lines) or "Belum ada chat Telegram dikesan.")
        @telegram_list.command(name="test",description="Uji channel Discord bridge")
        @bridge.bridge_option("id",int,description="Nombor dalam /telegram list",min_value=1)
        async def telegram_test(ctx:Any,id:int)->None:
            if not await self.admin(ctx):return
            rows=(await asyncio.to_thread(self.store.read))["guilds"].get(str(ctx.guild.id),{}).get("bridges",[])
            if id<1 or id>len(rows):await _respond(ctx,"ID bridge tidak dijumpai.");return
            row=rows[id-1];channel=await self.channel(ctx.guild.id,row["discordChannelId"])
            if channel is None:await _respond(ctx,"Channel Discord tidak dijumpai.");return
            embed=self.discord.Embed(title=_short(row.get("chatTitle") or "Telegram",240),description="Mesej ujian Telegram Bridge.",colour=COLOR)
            embed.set_author(name="Telegram Bridge · TEST")
            payload={"embed":embed,"allowed_mentions":{"parse":[],"roles":[row["roleId"]] if row.get("roleId") else []}}
            if row.get("roleId"):payload["content"]=f"<@&{row['roleId']}>"
            if self.notifications:await self.notifications.send_or_queue(channel,payload,"Telegram")
            else:await channel.send(**payload)
            await _respond(ctx,"Kad ujian Telegram dihantar.")
        @telegram_list.command(name="status",description="Semak status Telegram bridge")
        async def telegram_status(ctx:Any)->None:
            if not await self.admin(ctx):return
            state=await asyncio.to_thread(self.store.read);guild=state["guilds"].get(str(ctx.guild.id),{})
            try:me=await self.bot_info();botname="@"+str(me.get("username") or "bot")
            except TelegramApiError as error:botname="tidak dapat disahkan: "+self.redact(error)
            pending=sum(x["guildId"]==str(ctx.guild.id) for x in state["pending"])
            last=f"<t:{int(state['lastPollAt'])//1000}:R>" if state.get("lastPollAt") else "belum"
            await _respond(ctx,f"**Bot:** {botname}\\n**Bridge:** {len(guild.get('bridges',[]))}\\n**Pending:** {pending}\\n**Poll:** {last}\\n**Ralat:** {_short(state.get('lastError') or 'tiada',160)}")
    async def health(self)->dict[str,Any]:
        if not self.api.configured:return {"ok":False,"detail":"TELEGRAM_BOT_TOKEN belum ditetapkan."}
        try:
            me=await self.bot_info(force=True);return {"ok":bool(me.get("is_bot")),"detail":"Telegram @"+str(me.get("username") or "bot")}
        except TelegramApiError as error:return {"ok":False,"detail":self.redact(error)}
    async def stats(self)->dict[str,Any]:
        state=await asyncio.to_thread(self.store.read)
        return {"configured":self.api.configured,"pending":len(state["pending"]),"guilds":len(state["guilds"]),"lastPollAt":state["lastPollAt"],"lastError":state["lastError"]}
def register_telegram_commands(bot:Any,bridge:Any,store:TelegramStore,api:TelegramBotApi,feed:NotificationFeedStore,logger:logging.Logger,*,discord_module:Any,notification_runtime:Any=None)->TelegramBridgeRuntime:
    runtime=TelegramBridgeRuntime(store,api,feed,logger,discord_module=discord_module,notification_runtime=notification_runtime)
    runtime.bot=bot
    runtime.register_commands(bot,bridge)
    return runtime
