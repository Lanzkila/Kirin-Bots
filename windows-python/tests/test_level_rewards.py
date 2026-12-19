import unittest

from core.level_rewards import (
    LEGACY_NAMES,
    PAGE_COUNT,
    PAGE_SIZE,
    TIERS,
    level_from_xp,
    remaining_xp_for_tier,
    tier_for_level,
    tier_for_xp,
    tiers_for_page,
    xp_required_for_level,
)


class LevelRewardTierTests(unittest.TestCase):
    def test_preserves_all_twenty_tier_levels_and_labels(self):
        self.assertEqual(
            [tier.level for tier in TIERS],
            [5, 10, 20, 50, 100, 200, 350, 500, 750, 1000, 1500, 2000,
             3000, 4000, 5000, 6000, 7000, 8000, 9000, 10000],
        )
        self.assertEqual(
            [tier.name for tier in TIERS[:8]],
            ["Rank E", "Rank D", "Rank C", "Rank B", "Rank A", "Rank S", "Rank SS", "Rank SSS"],
        )
        self.assertEqual([tier.name for tier in TIERS[8:]], [
            "Kirin Mythic", "Kirin Immortal", "Kirin Ascendant", "Kirin Celestial",
            "Kirin Cosmic", "Kirin Eternal", "Kirin Divine", "Kirin Transcendent", "Kirin Primordial",
            "Kirin Sovereign", "Kirin Omniversal", "Kirin Absolute",
        ])
        self.assertTrue(all(tier.reuse_existing for tier in TIERS[:8]))
        self.assertTrue(all(not tier.reuse_existing for tier in TIERS[8:]))

    def test_legacy_names_are_retained_for_first_eight_tiers(self):
        self.assertEqual(LEGACY_NAMES, {
            5: "Kirin Rookie", 10: "Kirin Regular", 20: "Kirin Veteran",
            50: "Kirin Elite", 100: "Kirin Champion", 200: "Kirin Master",
            350: "Kirin Grandmaster", 500: "Kirin Legend",
        })

    def test_xp_level_formula_and_tier_boundaries(self):
        self.assertEqual(level_from_xp(0), 0)
        self.assertEqual(level_from_xp(-100), 0)
        self.assertEqual(level_from_xp(2499), 4)
        self.assertEqual(level_from_xp(2500), 5)
        self.assertEqual(tier_for_xp(2499), None)
        self.assertEqual(tier_for_xp(2500), TIERS[0])
        self.assertEqual(tier_for_xp(10_000_000_000), TIERS[-1])

    def test_tier_lookup_uses_highest_reached_tier(self):
        self.assertIsNone(tier_for_level(4))
        self.assertEqual(tier_for_level(5), TIERS[0])
        self.assertEqual(tier_for_level(749), TIERS[7])
        self.assertEqual(tier_for_level(750), TIERS[8])
        self.assertEqual(tier_for_level(100_000), TIERS[-1])
        self.assertIsNone(tier_for_level(float("nan")))

    def test_xp_threshold_and_remaining_xp(self):
        self.assertEqual(xp_required_for_level(5), 2500)
        self.assertEqual(xp_required_for_level(10), 10000)
        self.assertEqual(remaining_xp_for_tier(2000, TIERS[0]), 500)
        self.assertEqual(remaining_xp_for_tier(3000, TIERS[0]), 0)
        with self.assertRaises(ValueError):
            xp_required_for_level(1.5)

    def test_tier_pagination_is_bounded(self):
        self.assertEqual(PAGE_SIZE, 5)
        self.assertEqual(PAGE_COUNT, 4)
        self.assertEqual(len(tiers_for_page(0)), 5)
        self.assertEqual([tier.level for tier in tiers_for_page(3)], [6000, 7000, 8000, 9000, 10000])
        self.assertEqual(tiers_for_page(-4), tiers_for_page(0))
        self.assertEqual(tiers_for_page(999), tiers_for_page(3))
        self.assertEqual(tiers_for_page("invalid"), tiers_for_page(0))


if __name__ == "__main__":
    unittest.main()
