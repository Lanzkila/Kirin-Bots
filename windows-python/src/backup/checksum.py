"""SHA-256 checksum file generation and parsing."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping

from .errors import fail
from .path_policy import validate_archive_path

_SHA256 = re.compile(r"^[a-f0-9]{64}$")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_checksum_file(files: Mapping[str, bytes]) -> bytes:
    names = sorted(name for name in files if name != "checksums.sha256")
    text = "".join(f"{sha256(files[name])}  {name}\n" for name in names)
    return text.encode("utf-8")


def parse_checksum_file(value: bytes | str) -> dict[str, str]:
    if isinstance(value, bytes):
        try:
            text = value.decode("utf-8", errors="strict")
        except UnicodeDecodeError as error:
            fail("INVALID_CHECKSUMS", "Checksum file is not valid UTF-8.", {"cause": str(error)})
    elif isinstance(value, str):
        text = value
    else:
        fail("INVALID_CHECKSUMS", "Checksum input must be UTF-8 bytes or text.")

    if len(text.encode("utf-8")) > 1024 * 1024 or "\r" in text or not text.endswith("\n"):
        fail("INVALID_CHECKSUMS", "Checksum file has invalid line endings, size or final newline.")

    result: dict[str, str] = {}
    previous = ""
    for line in text[:-1].split("\n"):
        match = re.fullmatch(r"([a-f0-9]{64})  (.+)", line)
        if not match:
            fail("INVALID_CHECKSUMS", "Checksum line is malformed.")
        digest, raw_name = match.groups()
        name = validate_archive_path(raw_name)
        if name == "checksums.sha256" or name in result:
            fail("INVALID_CHECKSUMS", "Checksum file contains a duplicate or self-reference.")
        if previous and name <= previous:
            fail("INVALID_CHECKSUMS", "Checksum entries must be sorted by archive path.")
        previous = name
        result[name] = digest
    return result
