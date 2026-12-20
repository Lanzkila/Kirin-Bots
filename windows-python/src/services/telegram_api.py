"""Bounded Telegram Bot API client with secret-safe errors."""
from __future__ import annotations
import asyncio
import json
from collections.abc import Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from typing import Any
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
class TelegramApiError(RuntimeError):
    """Telegram error without bot-token URL details."""
def normalize_telegram_source(value: object) -> str:
    raw=str(value or "").strip()
    if not raw or len(raw)>256: raise ValueError("Masukkan @username, pautan t.me atau Chat ID Telegram.")
    if raw.lstrip("-").isdigit():
        if len(raw)>22: raise ValueError("Chat ID terlalu panjang.")
        return raw
    if raw.startswith("@"): username=raw[1:]
    else:
        parsed=urlsplit(raw if "://" in raw else "https://"+raw)
        if parsed.scheme.lower()!="https" or parsed.hostname not in {"t.me","www.t.me","telegram.me","www.telegram.me"}:
            raise ValueError("Sumber mesti pautan awam HTTPS t.me.")
        parts=[p for p in parsed.path.split("/") if p]
        if not parts or parts[0].startswith("+") or parts[0].lower()=="joinchat":
            raise ValueError("Invite link peribadi tidak disokong.")
        username=parts[0]
    if not username.isascii() or len(username)<5 or not username.replace("_","").isalnum():
        raise ValueError("Username Telegram tidak sah.")
    return "@"+username
class TelegramBotApi:
    def __init__(self, token: str, *, timeout: float=25.0):
        self.token=str(token or "").strip()
        self.timeout=max(3.0,min(float(timeout),60.0))
    @property
    def configured(self)->bool: return bool(self.token)
    def _json_request(self,method:str,params:Mapping[str,Any]|None=None)->Any:
        if not self.token: raise TelegramApiError("TELEGRAM_BOT_TOKEN belum ditetapkan.")
        if not method.isascii() or not method.replace("_","").isalnum(): raise ValueError("Nama API method tidak sah.")
        req=Request(f"https://api.telegram.org/bot{self.token}/{method}",
                    data=json.dumps(dict(params or {}),ensure_ascii=False,allow_nan=False).encode(),
                    headers={"content-type":"application/json"},method="POST")
        try:
            with urlopen(req,timeout=self.timeout) as response: body=response.read(2*1024*1024+1)
        except HTTPError as error: raise TelegramApiError(f"Telegram API HTTP {error.code}.") from error
        except (URLError,TimeoutError) as error: raise TelegramApiError("Telegram API tidak dapat dicapai atau tamat masa.") from error
        if len(body)>2*1024*1024: raise TelegramApiError("Respons Telegram terlalu besar.")
        try: data=json.loads(body.decode("utf-8"))
        except (UnicodeError,json.JSONDecodeError) as error: raise TelegramApiError("Respons Telegram bukan JSON sah.") from error
        if not isinstance(data,Mapping) or data.get("ok") is not True:
            raise TelegramApiError(" ".join(str(data.get("description","Telegram API gagal") if isinstance(data,Mapping) else "Telegram API gagal").split())[:240])
        return data.get("result")
    async def request(self,method:str,params:Mapping[str,Any]|None=None)->Any:
        return await asyncio.to_thread(self._json_request,method,params)
    async def get_me(self)->dict[str,Any]:
        value=await self.request("getMe")
        if not isinstance(value,Mapping): raise TelegramApiError("getMe memulangkan data tidak sah.")
        return dict(value)
    async def get_chat(self,chat_id:object)->dict[str,Any]:
        value=await self.request("getChat",{"chat_id":str(chat_id)})
        if not isinstance(value,Mapping): raise TelegramApiError("getChat memulangkan data tidak sah.")
        return dict(value)
    async def get_updates(self,offset:int|None=None)->list[dict[str,Any]]:
        args={"limit":100,"timeout":0,"allowed_updates":["message","channel_post"]}
        if offset is not None: args["offset"]=max(0,int(offset))
        value=await self.request("getUpdates",args)
        if not isinstance(value,list): raise TelegramApiError("getUpdates memulangkan data tidak sah.")
        return [dict(row) for row in value if isinstance(row,Mapping)]
    async def download_media(self,file_id:str,*,maximum:int=MAX_DOWNLOAD_BYTES)->tuple[bytes,str]:
        if maximum<1 or maximum>MAX_DOWNLOAD_BYTES: raise ValueError("Had muat turun tidak sah.")
        info=await self.request("getFile",{"file_id":file_id})
        if not isinstance(info,Mapping) or not isinstance(info.get("file_path"),str): raise TelegramApiError("Laluan media Telegram tiada.")
        size=info.get("file_size")
        if isinstance(size,bool): raise TelegramApiError("Saiz media tidak sah.")
        try: size=int(size) if size is not None else None
        except (TypeError,ValueError,OverflowError): size=None
        if size is not None and (size<0 or size>maximum): raise TelegramApiError("Media Telegram melebihi had 20 MiB.")
        path=str(info["file_path"]).replace("\\\\","/")
        parts=path.split("/")
        if not path or path.startswith("/") or any(x in {"",".",".."} for x in parts): raise TelegramApiError("Laluan media tidak sah.")
        url=f"https://api.telegram.org/file/bot{self.token}/"+"/".join(quote(x,safe="-_.") for x in parts)
        def download()->bytes:
            try:
                with urlopen(Request(url),timeout=self.timeout) as response: data=response.read(maximum+1)
            except HTTPError as error: raise TelegramApiError(f"Muat turun media HTTP {error.code}.") from error
            except (URLError,TimeoutError) as error: raise TelegramApiError("Muat turun media gagal atau tamat masa.") from error
            if len(data)>maximum: raise TelegramApiError("Media Telegram melebihi had 20 MiB.")
            return data
        return await asyncio.to_thread(download),path.rsplit("/",1)[-1][:120] or "telegram-media.bin"
