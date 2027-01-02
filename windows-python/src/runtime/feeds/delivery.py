"""Rich Discord feed delivery and notification-history recording."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from services.feeds import LABELS
from .common import _safe_https, _short, _timestamp


class FeedDeliveryMixin:
    def _embed(self, feed: Mapping[str, Any], item: Mapping[str, Any], *, test: bool = False) -> Any:
        kind = str(feed.get("type") or "").lower()
        label = LABELS.get(kind, kind.upper())
        title = _short(item.get("title") or "Kemas kini baru", 240)
        author = _short(item.get("author") or feed.get("source") or label, 180)
        description = _short(item.get("description") or "", 2800)
        link = _safe_https(item.get("link")) or _safe_https(feed.get("url"))
        palette = {
            "youtube": 0xFF0000, "twitch": 0x9146FF, "github": 0x24292F,
            "tiktok": 0x111111, "instagram": 0xE1306C, "bluesky": 0x1185FE,
            "mastodon": 0x6364FF, "medium": 0x292929, "tumblr": 0x36465D,
            "substack": 0xFF6719, "rss": 0xF26522,
        }
        if kind == "tiktok" and item.get("kind") == "live":
            status = str(item.get("liveStatus") or "")
            event = str(item.get("liveEvent") or "")
            title = "LIVE BERMULA" if status == "live" and event == "started" else (
                "LIVE TAMAT" if status == "offline" and event == "ended" else title
            )
        embed_factory = getattr(self.discord, "Embed", None)
        if not callable(embed_factory):
            return {"title": title, "url": link, "description": description}
        embed = embed_factory(
            title=title,
            url=link,
            description=description or "Tiada penerangan disediakan.",
            colour=palette.get(kind, 0x5865F2),
        )
        embed.set_author(name=f"{label}{' • TEST' if test else ''} — {author}")
        date = _timestamp(item.get("date"))
        if date:
            embed.timestamp = datetime.fromtimestamp(date / 1000, tz=timezone.utc)
        image = _safe_https(item.get("image"))
        avatar = _safe_https(item.get("avatar"))
        if image:
            embed.set_image(url=image)
        if avatar and avatar != image:
            embed.set_thumbnail(url=avatar)
        embed.set_footer(text=f"{label} • {'UJIAN' if test else 'Kirin Notify'}")
        return embed

    async def _deliver(
        self,
        channel: Any,
        feed: Mapping[str, Any],
        item: Mapping[str, Any],
        *,
        guild_id: object | None = None,
        test: bool = False,
    ) -> Any:
        role_id = str(feed.get("roleId") or "").strip()
        allowed_mentions = {"parse": [], "roles": [role_id] if role_id.isdigit() else []}
        payload = {
            "content": f"<@&{role_id}>" if role_id.isdigit() else None,
            "embed": self._embed(feed, item, test=test),
            "allowed_mentions": allowed_mentions,
        }
        source = f"Notify/{str(feed.get('type') or 'feed').upper()}"
        if self.notifications is not None:
            sent = await self.notifications.send_or_queue(channel, payload, source=source)
        else:
            sent = await channel.send(**payload)
        if not test and self.feed_store is not None and guild_id is not None:
            try:
                self.feed_store.record({
                    "platform": feed.get("type"),
                    "title": item.get("title") or "Kemas kini baru",
                    "body": item.get("description") or item.get("author") or "",
                    "source": item.get("author") or feed.get("source") or feed.get("url"),
                    "url": item.get("link"),
                    "imageUrl": item.get("image") or item.get("avatar"),
                    "publishedAt": item.get("date"),
                    "key": item.get("key"),
                    "guildId": str(guild_id),
                    "channelId": str(feed.get("channelId") or ""),
                    "status": "queued" if isinstance(sent, Mapping) and sent.get("queued") else "sent",
                })
            except Exception:
                self.logger.exception("[Notify] Sejarah feed gagal disimpan.")
        return sent


