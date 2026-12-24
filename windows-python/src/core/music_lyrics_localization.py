"""Lyrics localization helpers ported from the Node.js Music runtime.

Translation is bounded by UTF-8 request size, total input size, chunk count,
timeout and an LRU-style cache. Romanization intentionally leaves Han-only
Japanese text untouched rather than guessing its language.
"""
from __future__ import annotations

import asyncio
import html
import inspect
import json
import logging
import os
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TRANSLATION_ENDPOINT = "https://api.mymemory.translated.net/get"
TRANSLATION_TIMEOUT_SECONDS = 10.0
TRANSLATION_CHUNK_BYTES = 450
MAX_TRANSLATION_CHARS = 4500
MAX_TRANSLATION_CHUNKS = 12
TRANSLATION_CACHE_TTL_SECONDS = 6 * 60 * 60
MAX_TRANSLATION_CACHE_ENTRIES = 80
TRANSLATION_REQUEST_GAP_SECONDS = 0.35
TARGET_LANGUAGES: dict[str, str] = {
    "ms": "Bahasa Melayu",
    "en": "English",
}

_JAPANESE_KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
_HANGUL = re.compile(r"[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]")
_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_RUSSIAN = re.compile(r"[\u0400-\u052f]")
_ARABIC = re.compile(r"[\u0600-\u06ff]")

_KANA = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o",
    "か": "ka", "き": "ki", "く": "ku", "け": "ke", "こ": "ko",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so",
    "た": "ta", "ち": "chi", "つ": "tsu", "て": "te", "と": "to",
    "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
    "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho",
    "ま": "ma", "み": "mi", "む": "mu", "め": "me", "も": "mo",
    "や": "ya", "ゆ": "yu", "よ": "yo",
    "ら": "ra", "り": "ri", "る": "ru", "れ": "re", "ろ": "ro",
    "わ": "wa", "ゐ": "wi", "ゑ": "we", "を": "wo", "ん": "n",
    "が": "ga", "ぎ": "gi", "ぐ": "gu", "げ": "ge", "ご": "go",
    "ざ": "za", "じ": "ji", "ず": "zu", "ぜ": "ze", "ぞ": "zo",
    "だ": "da", "ぢ": "ji", "づ": "zu", "で": "de", "ど": "do",
    "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po",
    "ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o",
    "ゃ": "ya", "ゅ": "yu", "ょ": "yo", "ゎ": "wa",
    "ゔ": "vu", "ゕ": "ka", "ゖ": "ke",
    "ー": "",
}
_KANA_COMBINATIONS = {
    "きゃ": "kya", "きゅ": "kyu", "きょ": "kyo",
    "しゃ": "sha", "しゅ": "shu", "しょ": "sho",
    "ちゃ": "cha", "ちゅ": "chu", "ちょ": "cho",
    "にゃ": "nya", "にゅ": "nyu", "にょ": "nyo",
    "ひゃ": "hya", "ひゅ": "hyu", "ひょ": "hyo",
    "みゃ": "mya", "みゅ": "myu", "みょ": "myo",
    "りゃ": "rya", "りゅ": "ryu", "りょ": "ryo",
    "ぎゃ": "gya", "ぎゅ": "gyu", "ぎょ": "gyo",
    "じゃ": "ja", "じゅ": "ju", "じょ": "jo",
    "びゃ": "bya", "びゅ": "byu", "びょ": "byo",
    "ぴゃ": "pya", "ぴゅ": "pyu", "ぴょ": "pyo",
    "てぃ": "ti", "でぃ": "di", "とぅ": "tu", "どぅ": "du",
    "ふぁ": "fa", "ふぃ": "fi", "ふぇ": "fe", "ふぉ": "fo",
    "うぃ": "wi", "うぇ": "we", "うぉ": "wo",
    "ゔぁ": "va", "ゔぃ": "vi", "ゔぇ": "ve", "ゔぉ": "vo",
}
_KOREAN_ONSETS = (
    "g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s",
    "ss", "", "j", "jj", "ch", "k", "t", "p", "h",
)
_KOREAN_VOWELS = (
    "a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa",
    "wae", "oe", "yo", "u", "wo", "we", "wi", "yu", "eu", "ui", "i",
)
_KOREAN_CODAS = (
    "", "k", "k", "k", "n", "n", "n", "t", "l", "k",
    "m", "l", "l", "l", "p", "l", "m", "p", "p", "t",
    "t", "ng", "t", "t", "k", "t", "p", "t",
)
_KOREAN_CODA_SPLITS = {
    3: (1, 9),   # ㄳ -> ㄱ + ㅅ
    5: (4, 12),  # ㄵ -> ㄴ + ㅈ
    6: (4, 18),  # ㄶ -> ㄴ + ㅎ
    9: (8, 0),   # ㄺ -> ㄹ + ㄱ
    10: (8, 6),  # ㄻ -> ㄹ + ㅁ
    11: (8, 7),  # ㄼ -> ㄹ + ㅂ
    12: (8, 9),  # ㄽ -> ㄹ + ㅅ
    13: (8, 16), # ㄾ -> ㄹ + ㅌ
    14: (8, 17), # ㄿ -> ㄹ + ㅍ
    15: (8, 18), # ㅀ -> ㄹ + ㅎ
    18: (17, 9), # ㅄ -> ㅂ + ㅅ
}
_KOREAN_LIAISON_ONSETS = {
    0: "g", 1: "kk", 2: "n", 3: "d", 4: "tt", 5: "r",
    6: "m", 7: "b", 8: "pp", 9: "s", 10: "ss", 11: "",
    12: "j", 13: "jj", 14: "ch", 15: "k", 16: "t", 17: "p", 18: "h",
}
_KOREAN_CODA_TO_ONSET = {
    1: 0, 2: 1, 4: 2, 7: 3, 8: 5, 16: 6, 17: 7,
    19: 9, 20: 10, 21: 11, 22: 12, 23: 14, 24: 15,
    25: 16, 26: 17, 27: 18,
}


def clean_lyrics_text(value: object) -> str:
    return str(value or "").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()


def _utf8_size(value: str) -> int:
    return len(value.encode("utf-8"))


def _split_long_line(line: str, max_bytes: int) -> list[str]:
    tokens = re.findall(r"\s+|[^\s]+", line)
    parts: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current:
            parts.append(current)
        current = ""

    for token in tokens:
        if _utf8_size(token) > max_bytes:
            flush()
            for character in token:
                if _utf8_size(current + character) > max_bytes:
                    flush()
                current += character
            continue
        if _utf8_size(current + token) > max_bytes:
            flush()
        current += token
    flush()
    return parts


def split_translation_chunks(value: object, max_bytes: int = TRANSLATION_CHUNK_BYTES) -> list[str]:
    source = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    if not source:
        return []
    safe_limit = max(64, min(480, int(max_bytes or TRANSLATION_CHUNK_BYTES)))
    chunks: list[str] = []

    for paragraph in re.split(r"\n\s*\n+", source):
        current = ""

        def flush() -> None:
            nonlocal current
            if current.strip():
                chunks.append(current.strip())
            current = ""

        for line in paragraph.split("\n"):
            if _utf8_size(line) > safe_limit:
                flush()
                chunks.extend(part.strip() for part in _split_long_line(line, safe_limit) if part.strip())
                continue
            candidate = current + "\n" + line if current else line
            if _utf8_size(candidate) > safe_limit:
                flush()
                current = line
            else:
                current = candidate
        flush()
    return chunks


def detect_lyrics_source_language(value: object) -> str:
    source = str(value or "")
    if _JAPANESE_KANA.search(source):
        return "ja"
    if _HANGUL.search(source):
        return "ko"
    if _HAN.search(source):
        return "zh-CN"
    if _RUSSIAN.search(source):
        return "ru"
    if _ARABIC.search(source):
        return "ar"
    words = set(re.findall(r"[^\W\d_]+", source.casefold(), flags=re.UNICODE))
    malay_markers = {
        "kau", "awak", "tak", "dah", "nak", "kat", "korang",
        "macam", "boleh", "sebab", "sangat", "untuk", "dengan",
    }
    indonesian_markers = {
        "kamu", "enggak", "nggak", "banget", "sudah", "belum",
        "bisa", "karena", "gak", "tidak", "aku",
    }
    malay_score = len(words & malay_markers)
    indonesian_score = len(words & indonesian_markers)
    if malay_score >= 2 and malay_score >= indonesian_score:
        return "ms"
    if indonesian_score >= 2 and indonesian_score > malay_score:
        return "id"
    return "en"


def decode_translation_html(value: object) -> str:
    source = str(value or "")
    source = re.sub(r"<br\s*/?>", "\n", source, flags=re.IGNORECASE)
    source = re.sub(r"</(?:p|div|li)\s*>", "\n", source, flags=re.IGNORECASE)
    source = re.sub(r"<[^>]+>", "", source)
    return html.unescape(source).replace("\r\n", "\n").replace("\r", "\n").strip()


class MusicLyricsLocalization:
    """Bounded asynchronous MyMemory translation service and lyric romanizer."""

    def __init__(
        self,
        *,
        timeout: float = TRANSLATION_TIMEOUT_SECONDS,
        email: str | None = None,
        request_gap: float = TRANSLATION_REQUEST_GAP_SECONDS,
        fetch_impl: Callable[[str], Any] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        if isinstance(timeout, bool) or not 1.0 <= float(timeout) <= 30.0:
            raise ValueError("Lyrics translation timeout mesti antara 1 hingga 30 saat.")
        if isinstance(request_gap, bool) or not 0.0 <= float(request_gap) <= 5.0:
            raise ValueError("Lyrics translation request gap mesti antara 0 hingga 5 saat.")
        self._timeout = float(timeout)
        self._email = str(email if email is not None else os.getenv("LYRICS_TRANSLATE_EMAIL", "")).strip()
        self._request_gap = float(request_gap)
        self._fetch_impl = fetch_impl
        self._logger = logger or logging.getLogger(__name__)
        self._cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._lock = asyncio.Lock()
        self._request_lock = asyncio.Lock()

    @staticmethod
    def split_chunks(value: object, max_bytes: int = TRANSLATION_CHUNK_BYTES) -> list[str]:
        return split_translation_chunks(value, max_bytes)

    @staticmethod
    def detect_source_language(value: object) -> str:
        return detect_lyrics_source_language(value)

    def _fetch_json(self, url: str) -> Any:
        request = Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "Kirin-Bots-Music-Lyrics/2.2.0",
            },
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                payload = response.read(512 * 1024 + 1)
                if len(payload) > 512 * 1024:
                    raise RuntimeError("Respons terjemahan terlalu besar.")
                return json.loads(payload.decode("utf-8"))
        except HTTPError as error:
            if error.code in {429, 503}:
                raise RuntimeError("Servis terjemahan sedang mengehadkan permintaan. Cuba lagi kemudian.") from error
            raise RuntimeError(f"Servis terjemahan memberi respons HTTP {error.code}.") from error
        except (URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Sambungan atau respons terjemahan gagal: {error}") from error

    async def _request_json(self, url: str) -> Any:
        if self._fetch_impl is None:
            return await asyncio.to_thread(self._fetch_json, url)
        result = self._fetch_impl(url)
        if inspect.isawaitable(result):
            return await result
        return result

    async def _translate_chunk(self, chunk: str, source: str, target: str) -> str:
        params = {
            "q": chunk,
            "langpair": f"{source}|{target}",
            "mt": "1",
        }
        if self._email:
            params["de"] = self._email
        async with self._request_lock:
            try:
                data = await asyncio.wait_for(
                    self._request_json(TRANSLATION_ENDPOINT + "?" + urlencode(params)),
                    timeout=self._timeout + 1.0,
                )
            except asyncio.TimeoutError as error:
                raise RuntimeError("Permintaan terjemahan melebihi had masa.") from error
            except Exception as error:
                if isinstance(error, RuntimeError):
                    raise
                raise RuntimeError(f"Sambungan terjemahan gagal: {error}") from error

        if not isinstance(data, Mapping):
            raise RuntimeError("Respons servis terjemahan tidak dapat dibaca.")
        if data.get("quotaFinished"):
            raise RuntimeError(
                "Kuota terjemahan harian sudah habis. Cuba lagi esok atau tetapkan LYRICS_TRANSLATE_EMAIL."
            )
        try:
            response_status = int(data.get("responseStatus", 0))
        except (TypeError, ValueError, OverflowError):
            response_status = 0
        if response_status != 200:
            detail = str(data.get("responseDetails") or "Terjemahan tidak tersedia.").strip()
            raise RuntimeError(detail[:220])
        response_data = data.get("responseData")
        translated = decode_translation_html(
            response_data.get("translatedText") if isinstance(response_data, Mapping) else ""
        )
        if not translated:
            raise RuntimeError("Provider tidak memulangkan teks terjemahan.")
        return translated

    async def translate(
        self,
        value: object,
        target_language: object,
        *,
        source_language: str | None = None,
    ) -> dict[str, Any]:
        source_text = clean_lyrics_text(value)
        target = str(target_language or "").strip().lower()
        if not source_text:
            raise ValueError("Tiada teks lirik untuk diterjemahkan.")
        if target not in TARGET_LANGUAGES:
            raise ValueError("Bahasa sasaran tidak disokong.")
        if len(source_text) > MAX_TRANSLATION_CHARS:
            raise ValueError(
                "Lirik terlalu panjang untuk satu permintaan terjemahan. "
                "Muat turun lirik asal atau gunakan bahagian yang lebih pendek."
            )

        source = str(source_language or detect_lyrics_source_language(source_text))
        if source.casefold() == target.casefold():
            raise ValueError(f"Lirik ini sudah dikesan sebagai {TARGET_LANGUAGES[target]}.")

        cache_key = f"{source}|{target}|{source_text}"
        now = time.monotonic()
        async with self._lock:
            cached = self._cache.get(cache_key)
            if cached and cached[0] > now:
                self._cache.move_to_end(cache_key)
                return {**cached[1], "cached": True}
            if cached:
                self._cache.pop(cache_key, None)

        chunks = split_translation_chunks(source_text)
        if not chunks:
            raise ValueError("Tiada teks lirik yang boleh diterjemahkan.")
        if len(chunks) > MAX_TRANSLATION_CHUNKS:
            raise ValueError(
                "Lirik ini memerlukan terlalu banyak permintaan terjemahan. Cuba muat turun lirik asal."
            )

        translated_chunks: list[str] = []
        for index, chunk in enumerate(chunks):
            translated_chunks.append(await self._translate_chunk(chunk, source, target))
            if index < len(chunks) - 1 and self._request_gap:
                await asyncio.sleep(self._request_gap)

        result = {
            "text": "\n".join(translated_chunks).strip(),
            "sourceLanguage": source,
            "targetLanguage": target,
            "targetName": TARGET_LANGUAGES[target],
        }
        if not result["text"]:
            raise RuntimeError("Provider tidak menghasilkan teks terjemahan.")
        async with self._lock:
            self._cache[cache_key] = (time.monotonic() + TRANSLATION_CACHE_TTL_SECONDS, dict(result))
            self._cache.move_to_end(cache_key)
            while len(self._cache) > MAX_TRANSLATION_CACHE_ENTRIES:
                self._cache.popitem(last=False)
        return {**result, "cached": False}

    async def clear_cache(self) -> None:
        async with self._lock:
            self._cache.clear()

    @staticmethod
    def romanize(value: object) -> dict[str, Any]:
        source = clean_lyrics_text(value)
        if not source:
            raise ValueError("Tiada teks lirik untuk diromanisasikan.")
        has_kana = bool(_JAPANESE_KANA.search(source))
        has_kanji = bool(_HAN.search(source))
        has_hangul = bool(_HANGUL.search(source))
        text = source
        languages: list[str] = []
        notes: list[str] = []

        if has_hangul:
            text = _romanize_hangul(text)
            languages.append("Korean Revised Romanization")
        if has_kana:
            text = _romanize_kana(text)
            languages.append("Japanese kana / Hepburn")
            if has_kanji:
                notes.append("Kanji dikekalkan; hanya hiragana dan katakana diromanisasikan.")
        elif not has_hangul and has_kanji:
            try:
                from pypinyin import Style, lazy_pinyin
            except ImportError as error:
                raise RuntimeError(
                    "Romanisasi Mandarin memerlukan pypinyin. Pasang semula Python runtime menggunakan .[voice]."
                ) from error
            tokens = lazy_pinyin(
                text,
                style=Style.NORMAL,
                strict=False,
                errors=lambda fragment: list(fragment),
                v_to_u=True,
            )
            text = " ".join(token for token in tokens if token)
            languages.append("Mandarin Pinyin")
            notes.append(
                "Han-only text dianggap Mandarin; Kanji Jepun tanpa Kana tidak dapat dikenal pasti dengan tepat."
            )

        if not languages or text == source:
            raise ValueError(
                "Tiada tulisan Jepun (kana), Korea (Hangul) atau Cina yang dapat diromanisasikan."
            )
        return {
            "text": text,
            "languages": languages,
            "note": " ".join(notes),
            "changed": text != source,
        }


def _to_hiragana(character: str) -> str:
    codepoint = ord(character)
    if 0x30A1 <= codepoint <= 0x30F6:
        return chr(codepoint - 0x60)
    return character


def _romanize_kana(value: str) -> str:
    characters = list(value)
    output: list[str] = []
    index = 0
    previous_vowel = ""

    while index < len(characters):
        original = characters[index]
        character = _to_hiragana(original)
        if character == "っ":
            next_text = ""
            if index + 1 < len(characters):
                pair = _to_hiragana(characters[index + 1]) + (
                    _to_hiragana(characters[index + 2]) if index + 2 < len(characters) else ""
                )
                next_text = _KANA_COMBINATIONS.get(pair, "")
                if not next_text:
                    next_text = _KANA.get(_to_hiragana(characters[index + 1]), "")
            if next_text:
                consonant = next_text[0]
                output.append("t" if consonant == "c" else consonant)
            else:
                output.append("っ")
            previous_vowel = ""
            index += 1
            continue
        if character == "ー":
            output.append(previous_vowel or "ー")
            index += 1
            continue
        if character == "ん":
            following = _to_hiragana(characters[index + 1]) if index + 1 < len(characters) else ""
            output.append("n'" if following in {"あ", "い", "う", "え", "お", "や", "ゆ", "よ"} else "n")
            previous_vowel = ""
            index += 1
            continue

        next_character = _to_hiragana(characters[index + 1]) if index + 1 < len(characters) else ""
        pair = character + next_character
        if pair in _KANA_COMBINATIONS:
            romanized = _KANA_COMBINATIONS[pair]
            output.append(romanized)
            previous_vowel = next((letter for letter in reversed(romanized) if letter in "aeiou"), previous_vowel)
            index += 2
            continue

        romanized = _KANA.get(character)
        if romanized is None:
            output.append(original)
        else:
            output.append(romanized)
            previous_vowel = next((letter for letter in reversed(romanized) if letter in "aeiou"), previous_vowel)
        index += 1
    return "".join(output)


def _romanize_hangul(value: str) -> str:
    characters = list(value)
    output: list[str] = []
    index = 0
    syllable_base = 0xAC00

    while index < len(characters):
        character = characters[index]
        codepoint = ord(character)
        if not (syllable_base <= codepoint <= 0xD7A3):
            output.append(character)
            index += 1
            continue

        offset = codepoint - syllable_base
        onset_index = offset // 588
        vowel_index = (offset % 588) // 28
        coda_index = offset % 28
        next_is_open_syllable = (
            index + 1 < len(characters)
            and syllable_base <= ord(characters[index + 1]) <= 0xD7A3
            and ((ord(characters[index + 1]) - syllable_base) // 588) == 11
        )
        coda_output = _KOREAN_CODAS[coda_index]
        next_onset_override: str | None = None
        if coda_index and next_is_open_syllable:
            split = _KOREAN_CODA_SPLITS.get(coda_index)
            if split:
                first_coda, second_onset = split
                coda_output = _KOREAN_CODAS[first_coda]
                next_onset_override = _KOREAN_LIAISON_ONSETS[second_onset]
            else:
                next_onset_index = _KOREAN_CODA_TO_ONSET.get(coda_index)
                next_onset_override = _KOREAN_LIAISON_ONSETS.get(next_onset_index) if next_onset_index is not None else None
                coda_output = ""
        onset_output = _KOREAN_ONSETS[onset_index]
        vowel_output = _KOREAN_VOWELS[vowel_index]
        output.append(onset_output + vowel_output + coda_output)

        if next_onset_override is not None and index + 1 < len(characters):
            next_char = characters[index + 1]
            next_offset = ord(next_char) - syllable_base
            next_vowel = (next_offset % 588) // 28
            next_coda = next_offset % 28
            next_output = (
                next_onset_override + _KOREAN_VOWELS[next_vowel] + _KOREAN_CODAS[next_coda]
            )
            output.append(next_output)
            index += 2
        else:
            index += 1
    return "".join(output)
