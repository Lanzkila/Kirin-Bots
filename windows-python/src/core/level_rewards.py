"""Pure level-reward tier rules; Discord role synchronization is a separate adapter."""
from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final


@dataclass(frozen=True, slots=True)
class LevelTier:
    level: int
    name: str
    reuse_existing: bool


_TIER_SOURCE: Final[tuple[tuple[int, str], ...]] = (
    (5, "Rank E"),
    (10, "Rank D"),
    (20, "Rank C"),
    (50, "Rank B"),
    (100, "Rank A"),
    (200, "Rank S"),
    (350, "Rank SS"),
    (500, "Rank SSS"),
    (750, "Mythic"),
    (1000, "Immortal"),
    (1500, "Ascendant"),
    (2000, "Celestial"),
    (3000, "Cosmic"),
    (4000, "Eternal"),
    (5000, "Divine"),
    (6000, "Transcendent"),
    (7000, "Primordial"),
    (8000, "Sovereign"),
    (9000, "Omniversal"),
    (10000, "Absolute"),
)

TIERS: Final[tuple[LevelTier, ...]] = tuple(
    LevelTier(
        level=level,
        name=name if index < 8 else f"Kirin {name}",
        reuse_existing=index < 8,
    )
    for index, (level, name) in enumerate(_TIER_SOURCE)
)

LEGACY_NAMES: Final = MappingProxyType({
    5: "Kirin Rookie",
    10: "Kirin Regular",
    20: "Kirin Veteran",
    50: "Kirin Elite",
    100: "Kirin Champion",
    200: "Kirin Master",
    350: "Kirin Grandmaster",
    500: "Kirin Legend",
})

PAGE_SIZE: Final[int] = 5
PAGE_COUNT: Final[int] = math.ceil(len(TIERS) / PAGE_SIZE)


def _safe_non_negative_number(value: object) -> float:
    if isinstance(value, bool) or value is None:
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return max(0.0, number)


def level_from_xp(xp: object) -> int:
    """Match advanced-store.js: floor(sqrt(max(0, XP) / 100))."""
    return math.floor(math.sqrt(_safe_non_negative_number(xp) / 100.0))


def tier_for_level(level: object) -> LevelTier | None:
    """Return the highest reward tier reached at an integer player level."""
    current_level = level_from_xp(level * level * 100) if isinstance(level, (int, float)) else 0
    # The formula above normalizes numeric input through the original XP curve.
    # Correct the value to the requested level after sanitizing non-finite values.
    if isinstance(level, bool):
        current_level = 0
    else:
        try:
            number = float(level)
        except (TypeError, ValueError, OverflowError):
            number = 0.0
        current_level = math.floor(number) if math.isfinite(number) else 0
        current_level = max(0, current_level)

    return next((tier for tier in reversed(TIERS) if tier.level <= current_level), None)


def tier_for_xp(xp: object) -> LevelTier | None:
    return tier_for_level(level_from_xp(xp))


def xp_required_for_level(level: object) -> int:
    """XP threshold for a level under the established sqrt-based progression."""
    if isinstance(level, bool):
        raise ValueError("Level mesti integer positif.")
    try:
        number = float(level)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Level mesti integer positif.") from error
    if not math.isfinite(number) or not number.is_integer() or number < 0:
        raise ValueError("Level mesti integer bukan negatif.")
    integer = int(number)
    return integer * integer * 100


def remaining_xp_for_tier(xp: object, tier: LevelTier | int) -> int:
    """Return XP remaining until a tier threshold, never a negative number."""
    level = tier.level if isinstance(tier, LevelTier) else tier
    target_xp = xp_required_for_level(level)
    return max(0, target_xp - math.floor(_safe_non_negative_number(xp)))


def tiers_for_page(page: object) -> tuple[LevelTier, ...]:
    """Return a bounded five-tier page, clamping page indexes to the valid range."""
    if isinstance(page, bool):
        index = 0
    else:
        try:
            number = float(page)
        except (TypeError, ValueError, OverflowError):
            number = 0.0
        index = math.floor(number) if math.isfinite(number) else 0
    index = min(max(index, 0), PAGE_COUNT - 1)
    start = index * PAGE_SIZE
    return TIERS[start : start + PAGE_SIZE]
