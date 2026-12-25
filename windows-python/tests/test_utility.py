from __future__ import annotations
import asyncio
import unittest
from datetime import datetime
from runtime.utility import CurrencyRateClient, calculate_bmi, calculate_percentage, convert_time, convert_unit, evaluate_expression, healthy_weight_range, random_result, run_utility


class UtilityCalculationTests(unittest.TestCase):
    def test_calculator_supports_precedence_functions_and_power(self):
        self.assertEqual(evaluate_expression("(250 + 150) * 3"), 1200)
        self.assertEqual(evaluate_expression("2 + 3 * 4"), 14)
        self.assertEqual(evaluate_expression("sqrt(81) + abs(-2)"), 11)
        self.assertEqual(evaluate_expression("-2**2"), -4)
        self.assertEqual(evaluate_expression("2^3"), 8)

    def test_calculator_rejects_code_and_division_by_zero(self):
        with self.assertRaisesRegex(ValueError, "tidak dibenarkan|tidak disokong"):
            evaluate_expression("__import__('os').system('echo unsafe')")
        with self.assertRaisesRegex(ValueError, "sifar"): evaluate_expression("1 / 0")
        with self.assertRaises(ValueError): evaluate_expression("1 +")

    def test_unit_conversion_and_temperature(self):
        self.assertEqual(convert_unit("length", 2, "km", "m"), 2000)
        self.assertEqual(convert_unit("mass", 1, "kg", "g"), 1000)
        self.assertEqual(convert_unit("temperature", 0, "c", "f"), 32)
        with self.assertRaisesRegex(ValueError, "Unit tidak sepadan"): convert_unit("length", 1, "kg", "m")

    def test_percentage_and_bmi_validation(self):
        self.assertEqual(calculate_percentage("of", 15, 80), 12)
        self.assertEqual(calculate_percentage("increase", 10, 200), 220)
        self.assertEqual(calculate_percentage("decrease", 10, 200), 180)
        self.assertEqual(calculate_bmi(70, 175)[1], "Julat normal")
        with self.assertRaises(ValueError): calculate_bmi(0, 175)

    def test_timezone_validation_and_conversion(self):
        instant = datetime.fromisoformat("2026-12-25T18:30:00+08:00")
        output = convert_time("Asia/Kuala_Lumpur", "2026-12-25T18:30:00+08:00")
        self.assertIn("2026-12-25", output)
        self.assertIn("UTC+08:00", output)
        with self.assertRaisesRegex(ValueError, "UTC offset"): convert_time("UTC", "2026-12-25T18:30:00")
        with self.assertRaisesRegex(ValueError, "tidak dikenali"): convert_time("Invalid/Timezone", now=instant)

    def test_random_generator_ranges(self):
        self.assertIn(random_result("coin"), {"Heads", "Tails"})
        self.assertIn(int(random_result("dice")), range(1, 7))
        self.assertEqual(random_result("number", 4, 4), "4")
        with self.assertRaises(ValueError): random_result("number", 10, 1)


class CurrencyRateTests(unittest.TestCase):
    def test_currency_rate_client_caches_and_validates_responses(self):
        async def scenario():
            calls = []
            def fetcher(base, quote):
                calls.append((base, quote))
                return {"base": base, "quote": quote, "rate": 4.25, "date": "2026-12-24"}
            client = CurrencyRateClient(fetcher=fetcher, clock=lambda: 1000)
            first = await client.get_rate("usd", "myr")
            second = await client.get_rate("USD", "MYR")
            self.assertEqual(first["rate"], 4.25)
            self.assertEqual(second["date"], "2026-12-24")
            self.assertEqual(calls, [("USD", "MYR")])
            self.assertEqual((await client.get_rate("MYR", "MYR"))["rate"], 1.0)
            with self.assertRaisesRegex(ValueError, "ISO 4217"): await client.get_rate("US$", "MYR")
        asyncio.run(scenario())

    def test_currency_command_uses_rate_and_embeds_date(self):
        async def scenario():
            client = CurrencyRateClient(fetcher=lambda base, quote: {"base": base, "quote": quote, "rate": 4.25, "date": "2026-12-24"})
            payload = await run_utility("currency", {"amount": 100, "base": "USD", "quote": "MYR"}, client)
            self.assertEqual(payload["title"], "Currency Converter")
            self.assertIn("425.00 MYR", payload["description"])
            self.assertIn("2026-12-24", payload["fields"][1][1])
        asyncio.run(scenario())



    def test_scientific_calculator_constants_trigonometry_and_functions(self):
        self.assertAlmostEqual(evaluate_expression("sin(pi / 2)"), 1.0)
        self.assertEqual(evaluate_expression("cos(0)"), 1.0)
        self.assertEqual(evaluate_expression("log(100)"), 2.0)
        self.assertAlmostEqual(evaluate_expression("ln(e)"), 1.0)
        self.assertEqual(evaluate_expression("factorial(5)"), 120.0)
        self.assertEqual(evaluate_expression("min(8, 2, 5)"), 2.0)
        self.assertEqual(evaluate_expression("max(8, 2, 5)"), 8.0)
        self.assertEqual(evaluate_expression("deg(pi)"), 180.0)
        self.assertEqual(evaluate_expression("2^3^2"), 512.0)
        self.assertEqual(evaluate_expression("2^-2"), 0.25)
        self.assertEqual(evaluate_expression("-2^2"), -4.0)

    def test_scientific_calculator_rejects_invalid_domains_and_names(self):
        with self.assertRaisesRegex(ValueError, "negatif"): evaluate_expression("sqrt(-1)")
        with self.assertRaisesRegex(ValueError, "domain"): evaluate_expression("log(-2)")
        with self.assertRaisesRegex(ValueError, "integer"): evaluate_expression("factorial(2.5)")
        with self.assertRaisesRegex(ValueError, "tidak dikenali"): evaluate_expression("unknown(2)")
        with self.assertRaisesRegex(ValueError, "argumen"): evaluate_expression("abs(1, 2)")

    def test_expanded_unit_categories(self):
        self.assertEqual(convert_unit("volume", 1, "l", "ml"), 1000)
        self.assertEqual(convert_unit("area", 1, "ha", "m2"), 10000)
        self.assertEqual(convert_unit("data", 1, "GiB", "MiB"), 1024)
        self.assertEqual(convert_unit("length", 1, "nmi", "m"), 1852)
        with self.assertRaisesRegex(ValueError, "Unit tidak sepadan"): convert_unit("data", 1, "gb", "MB")

    def test_reverse_percentage_and_extended_random_options(self):
        self.assertEqual(calculate_percentage("reverse", 20, 50), 250)
        with self.assertRaisesRegex(ValueError, "Peratus sifar"): calculate_percentage("reverse", 0, 50)
        self.assertRegex(random_result("dice", sides=20, count=3), r" = ")
        self.assertEqual(len(random_result("coin", count=3).split(" · ")), 3)
        with self.assertRaisesRegex(ValueError, "2–1000"): random_result("dice", sides=1)

    def test_bmi_healthy_weight_range(self):
        minimum, maximum = healthy_weight_range(175)
        self.assertLess(minimum, maximum)
        self.assertGreater(minimum, 50)
        self.assertLess(maximum, 100)



if __name__ == "__main__":
    unittest.main()
