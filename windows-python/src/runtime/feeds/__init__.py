"""Unified feed manager split by runtime responsibility."""
from .manager import LegacyNotifyRuntime, register_legacy_notify_commands
from .common import (
    CATCHUP_MS, FEED_TYPES, LEGACY_CHECKPOINT_MS, MAX_FEEDS, POLL_SECONDS,
    migrate_feed_state, migrate_legacy_social, normalize_notify_source,
    resolve_notify_source, unseen_feed_items,
)

__all__ = [
    "LegacyNotifyRuntime", "register_legacy_notify_commands",
    "CATCHUP_MS", "FEED_TYPES", "LEGACY_CHECKPOINT_MS", "MAX_FEEDS",
    "POLL_SECONDS", "migrate_feed_state", "migrate_legacy_social",
    "normalize_notify_source", "resolve_notify_source", "unseen_feed_items",
]
