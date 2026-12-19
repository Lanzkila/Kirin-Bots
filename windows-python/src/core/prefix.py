"""Discord-independent custom prefix validation and command parsing."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

DEFAULT_PREFIX: Final[str] = "~"


@dataclass(frozen=True, slots=True)
class ParsedPrefixCommand:
    command: str
    arguments: str | None


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def is_valid_prefix(value: object) -> bool:
    """Match the Node.js prefix rule: one to three non-space, non-alphanumeric symbols."""
    if not isinstance(value, str):
        return False
    if not 1 <= _utf16_length(value) <= 3:
        return False
    reserved = "/@#<>" + chr(96)
    for character in value:
        if character.isspace():
            return False
        if character in reserved:
            return False
        if character.isascii() and character.isalnum():
            return False
    return True


def parse_prefix_command(content: object, prefix: object = DEFAULT_PREFIX) -> ParsedPrefixCommand | None:
    """Parse a prefix command while escaping the configured prefix literally."""
    if not isinstance(content, str) or not isinstance(prefix, str) or not prefix:
        return None
    stripped = content.strip()
    pattern = re.compile(
        rf"^{re.escape(prefix)}\s*([a-z]+)(?:\s+(.+))?$",
        re.IGNORECASE | re.ASCII,
    )
    matched = pattern.match(stripped)
    if not matched:
        return None
    return ParsedPrefixCommand(
        command=matched.group(1),
        arguments=matched.group(2),
    )
