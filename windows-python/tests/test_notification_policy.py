from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.notification_policy import (
    human_duration,
    is_quiet_hours,
    minute_of_day_in_zone,
    time_to_minutes,
    validate_time,
    validate_timezone,
)


class NotificationPolicyTests(unittest.TestCase):
    def test_normalizes_time_and_rejects_invalid_values(self):
        self.assertEqual(validate_time("7:05"), "07:05")
        self.assertEqual(validate_time("23:59"), "23:59")
        self.assertEqual(time_to_minutes("07:30"), 450)
        for value in ("", "24:00", "12:60", "-1:00", "1:2", "12.30"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_time(value)

    def test_validates_iana_timezones(self):
        self.assertEqual(validate_timezone("Asia/Kuala_Lumpur"), "Asia/Kuala_Lumpur")
        self.assertEqual(validate_timezone("", "UTC"), "UTC")
        with self.assertRaises(ValueError):
            validate_timezone("Mars/NotAZone")

    def test_minute_conversion_uses_requested_timezone(self):
        value = datetime(2026, 12, 20, 15, 30, tzinfo=timezone.utc)
        self.assertEqual(minute_of_day_in_zone("Asia/Kuala_Lumpur", value), 23 * 60 + 30)

    def test_overnight_window_spans_midnight_and_excludes_end(self):
        before_midnight = datetime(2026, 12, 20, 15, 30, tzinfo=timezone.utc)  # 23:30 MYT
        after_midnight = datetime(2026, 12, 20, 17, 30, tzinfo=timezone.utc)   # 01:30 MYT
        after_end = datetime(2026, 12, 20, 23, 0, tzinfo=timezone.utc)        # 07:00 MYT
        self.assertTrue(is_quiet_hours(True, "23:00", "07:00", "Asia/Kuala_Lumpur", before_midnight))
        self.assertTrue(is_quiet_hours(True, "23:00", "07:00", "Asia/Kuala_Lumpur", after_midnight))
        self.assertFalse(is_quiet_hours(True, "23:00", "07:00", "Asia/Kuala_Lumpur", after_end))

    def test_daytime_window_and_disabled_mode(self):
        inside = datetime(2026, 12, 20, 3, 0, tzinfo=timezone.utc)  # 11:00 MYT
        outside = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)  # 18:00 MYT
        self.assertTrue(is_quiet_hours(True, "10:00", "12:00", "Asia/Kuala_Lumpur", inside))
        self.assertFalse(is_quiet_hours(True, "10:00", "12:00", "Asia/Kuala_Lumpur", outside))
        self.assertFalse(is_quiet_hours(False, "10:00", "12:00", "Asia/Kuala_Lumpur", inside))

    def test_equal_boundaries_represent_full_day(self):
        current = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)
        self.assertTrue(is_quiet_hours(True, "08:00", "08:00", "UTC", current))

    def test_human_duration_formats_days_hours_and_minutes(self):
        self.assertEqual(human_duration(10_000), "<1 minit")
        self.assertEqual(human_duration(90 * 60_000), "1j 30m")
        self.assertEqual(human_duration(2 * 86_400_000 + 3 * 3_600_000 + 4 * 60_000), "2h 3j 4m")
        self.assertEqual(human_duration(-1), "tidak diketahui")


if __name__ == "__main__":
    unittest.main()
