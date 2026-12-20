"""Runtime health checks for media executables and external anime feeds."""
from __future__ import annotations
import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any
from services.anilist import AniListClient
from services.mal_news import parse_rss
from urllib.request import Request, urlopen
from runtime.commands import _is_manage_guild,_respond

POLL_INTERVAL_SECONDS=600.0
FAILURES_BEFORE_ALERT=2
CHECK_TIMEOUT_SECONDS=10.0
CHECKS=("yt-dlp","ffmpeg","anilist","mal-news")

def _short(value:object,limit:int=240)->str:
    text=" ".join(str(value or "").split())
    return text if len(text)<=limit else text[:limit-1].rstrip()+"…"

def _error_channel_id(guild_data:Mapping[str,Any])->str|None:
    candidates=[guild_data]
    for key in ("settings","config","advanced","guildSettings"):
        value=guild_data.get(key)
        if isinstance(value,Mapping):candidates.append(value)
    for section in candidates:
        value=section.get("errorLogChannelId")
        text=str(value or "")
        if text.isdigit() and int(text)>0:return text
    return None

class HealthWatchRuntime:
    """Report dependency state transitions to each configured Error Log channel."""
    def __init__(self,store:Any,settings:Any,logger:logging.Logger,*,discord_module:Any,
                 anilist_client:AniListClient|None=None,
                 notifications:Any=None,poll_interval:float=POLL_INTERVAL_SECONDS)->None:
        self.store,self.settings,self.logger=store,settings,logger
        self.discord=discord_module
        self.anilist=anilist_client or AniListClient()
        self.notifications=notifications
        self.poll_interval=max(60.0,min(float(poll_interval),3600.0))
        self.client:Any=None
        self.task:asyncio.Task[None]|None=None
        self.lock=asyncio.Lock()
        self.closing=False
        self.state={name:{"failures":0,"ok":None,"detail":"Belum diperiksa"} for name in CHECKS}
        self.last_checked_at:int|None=None

    async def _command_version(self,executable:str,*arguments:str)->str:
        if not executable or any(ord(ch)<32 for ch in executable):
            raise RuntimeError("Laluan executable tidak sah.")
        process=await asyncio.create_subprocess_exec(
            executable,*arguments,
            stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output,_=await asyncio.wait_for(process.communicate(),timeout=CHECK_TIMEOUT_SECONDS)
        except asyncio.TimeoutError as error:
            process.kill()
            await process.wait()
            raise RuntimeError("Proses tamat masa selepas 10 saat.") from error
        if process.returncode!=0:
            message=output.decode("utf-8",errors="replace").strip()[:180]
            raise RuntimeError(message or f"Executable keluar dengan kod {process.returncode}.")
        line=output.decode("utf-8",errors="replace").strip().splitlines()
        if not line:raise RuntimeError("Executable tidak memulangkan versi.")
        return _short(line[0],160)

    async def _check_ytdlp(self)->str:
        return await self._command_version(str(self.settings.yt_dlp_path),"--version")

    async def _check_ffmpeg(self)->str:
        return await self._command_version(str(self.settings.ffmpeg_path),"-version")

    async def _check_anilist(self)->str:
        await asyncio.wait_for(self.anilist.request("query{Page(page:1,perPage:1){media(type:ANIME,isAdult:false){id}}}"),timeout=CHECK_TIMEOUT_SECONDS)
        return "AniList GraphQL boleh dicapai."

    async def _check_mal(self)->str:
        def read_feed()->list[dict[str,Any]]:
            request=Request("https://myanimelist.net/rss/news.xml",headers={"user-agent":"KirinBots-HealthWatch/1.0","accept":"application/rss+xml, application/xml"})
            with urlopen(request,timeout=CHECK_TIMEOUT_SECONDS) as response:
                payload=response.read(4*1024*1024+1)
            if len(payload)>4*1024*1024:raise RuntimeError("Feed RSS MAL melebihi had 4 MiB.")
            return parse_rss(payload)
        items=await asyncio.wait_for(asyncio.to_thread(read_feed),timeout=CHECK_TIMEOUT_SECONDS+1)
        return f"RSS MAL boleh dicapai ({len(items)} item)."

    async def run_checks(self)->dict[str,dict[str,Any]]:
        checks={
            "yt-dlp":self._check_ytdlp,
            "ffmpeg":self._check_ffmpeg,
            "anilist":self._check_anilist,
            "mal-news":self._check_mal,
        }
        results={}
        for name,callback in checks.items():
            try:
                detail=await asyncio.wait_for(callback(),timeout=CHECK_TIMEOUT_SECONDS+2)
                results[name]={"ok":True,"detail":_short(detail)}
            except asyncio.CancelledError:
                raise
            except Exception as error:
                results[name]={"ok":False,"detail":_short(error)}
        return results

    async def _guilds(self)->list[tuple[str,str]]:
        root=await asyncio.to_thread(self.store.read)
        guilds=root.get("guilds") if isinstance(root,Mapping) else None
        if not isinstance(guilds,Mapping):return []
        targets=[]
        for guild_id,data in guilds.items():
            if isinstance(data,Mapping):
                channel_id=_error_channel_id(data)
                if channel_id:targets.append((str(guild_id),channel_id))
        return targets

    async def _send_transition(self,guild_id:str,channel_id:str,name:str,ok:bool,detail:str)->None:
        try:
            guild_get=getattr(self.client,"get_guild",None)
            guild=guild_get(int(guild_id)) if callable(guild_get) else None
            if guild is None:return
            getter=getattr(guild,"get_channel",None)
            channel=getter(int(channel_id)) if callable(getter) else None
            if channel is None:
                client_get=getattr(self.client,"get_channel",None)
                channel=client_get(int(channel_id)) if callable(client_get) else None
            if channel is None or not callable(getattr(channel,"send",None)):return
            colour=0x57A477 if ok else 0xD94F4F
            label="Pulih" if ok else "Gangguan"
            embed=self.discord.Embed(
                title=f"Health Watch · {name}",
                description=f"**Status: {label}**\n{_short(detail,900)}",
                colour=colour,
            )
            embed.set_footer(text="Kirin Bots · Health Watch")
            payload={"embed":embed,"allowed_mentions":self.discord.AllowedMentions.none()}
            if self.notifications is not None:
                await self.notifications.send_or_queue(channel,payload,"Health Watch")
            else:
                await channel.send(**payload)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.logger.exception("[Health Watch] Gagal hantar status %s untuk guild %s.",name,guild_id)

    async def poll_once(self)->dict[str,dict[str,Any]]:
        if self.lock.locked():return {}
        async with self.lock:
            results=await self.run_checks()
            self.last_checked_at=int(time.time()*1000)
            targets=await self._guilds()
            for name,result in results.items():
                current=self.state[name]
                if result["ok"]:
                    was_failed=current["ok"] is False
                    current["failures"]=0
                    current["ok"]=True
                    current["detail"]=result["detail"]
                    if was_failed:
                        for gid,cid in targets:
                            await self._send_transition(gid,cid,name,True,result["detail"])
                else:
                    current["failures"]=int(current["failures"])+1
                    current["detail"]=result["detail"]
                    if current["failures"]>=FAILURES_BEFORE_ALERT and current["ok"] is not False:
                        current["ok"]=False
                        for gid,cid in targets:
                            await self._send_transition(gid,cid,name,False,result["detail"])
            return {key:dict(value) for key,value in self.state.items()}

    async def on_ready(self,client:Any)->None:
        self.client=client
        self.closing=False
        if self.task is None or self.task.done():
            self.task=asyncio.create_task(self._poll_loop(),name="kirin-health-watch")

    async def on_resumed(self)->None:
        if self.client is not None and (self.task is None or self.task.done()):
            await self.on_ready(self.client)

    async def _poll_loop(self)->None:
        try:
            while not self.closing:
                try:await self.poll_once()
                except asyncio.CancelledError:raise
                except Exception:self.logger.exception("[Health Watch] Poll gagal.")
                await asyncio.sleep(self.poll_interval)
        except asyncio.CancelledError:raise

    async def shutdown(self)->None:
        self.closing=True
        task,self.task=self.task,None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)

    async def _admin(self,ctx:Any)->bool:
        if getattr(ctx,"guild",None) is None or not _is_manage_guild(ctx):
            await _respond(ctx,"Command ini memerlukan Manage Server dalam server Discord.")
            return False
        return True

    def register_commands(self,bot:Any,bridge:Any)->None:
        @bot.bridge_group(name="healthwatch",description="Status pemeriksaan dependency Kirin",invoke_without_command=True)
        @bridge.map_to("status")
        async def healthwatch_status(ctx:Any)->None:
            if not await self._admin(ctx):return
            lines=[]
            for name,state in self.state.items():
                if state["ok"] is True:status="OK"
                elif state["ok"] is False:status=f"ERROR ({state['failures']}/{FAILURES_BEFORE_ALERT})"
                else:status="BELUM DIPERIKSA"
                lines.append(f"**{name}:** {status}\n{_short(state['detail'],140)}")
            await _respond(ctx,"\n".join(lines))

        @healthwatch_status.command(name="test",description="Jalankan pemeriksaan sekarang")
        async def healthwatch_test(ctx:Any)->None:
            if not await self._admin(ctx):return
            if getattr(ctx,"is_app",False) and callable(getattr(ctx,"defer",None)):
                await ctx.defer(ephemeral=True)
            results=await self.poll_once()
            lines=[f"**{key}:** {'OK' if value['ok'] else 'ERROR'} — {_short(value['detail'],140)}" for key,value in results.items()]
            message="\n".join(lines) or "Pemeriksaan sedang berjalan."
            if getattr(ctx,"is_app",False) and callable(getattr(ctx,"edit",None)):
                await ctx.edit(message)
            else:
                await _respond(ctx,message)
    
def register_healthwatch_commands(bot:Any,bridge:Any,store:Any,settings:Any,logger:logging.Logger,*,
                                  discord_module:Any,notification_runtime:Any=None)->HealthWatchRuntime:
    runtime=HealthWatchRuntime(store,settings,logger,discord_module=discord_module,notifications=notification_runtime)
    runtime.register_commands(bot,bridge)
    return runtime
