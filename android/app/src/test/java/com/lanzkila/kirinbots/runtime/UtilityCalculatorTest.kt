package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.assertThrows
import org.junit.Test

class UtilityCalculatorTest {
    @Test
    fun calculatorMatchesPrecedenceUnaryAndRightAssociativePower() {
        assertEquals(1200.0, UtilityCalculator.evaluateExpression("(250 + 150) * 3"), 0.0)
        assertEquals(14.0, UtilityCalculator.evaluateExpression("2 + 3 * 4"), 0.0)
        assertEquals(-4.0, UtilityCalculator.evaluateExpression("-2^2"), 0.0)
        assertEquals(512.0, UtilityCalculator.evaluateExpression("2^3^2"), 0.0)
        assertEquals(0.25, UtilityCalculator.evaluateExpression("2^-2"), 0.0)
    }

    @Test
    fun calculatorSupportsScientificFunctionsAndConstants() {
        assertEquals(1.0, UtilityCalculator.evaluateExpression("sin(pi / 2)"), 1.0e-12)
        assertEquals(11.0, UtilityCalculator.evaluateExpression("sqrt(81) + abs(-2)"), 0.0)
        assertEquals(2.0, UtilityCalculator.evaluateExpression("log(100)"), 1.0e-12)
        assertEquals(1.0, UtilityCalculator.evaluateExpression("ln(e)"), 1.0e-12)
        assertEquals(120.0, UtilityCalculator.evaluateExpression("factorial(5)"), 0.0)
        assertEquals(2.0, UtilityCalculator.evaluateExpression("min(8, 2, 5)"), 0.0)
        assertEquals(180.0, UtilityCalculator.evaluateExpression("deg(pi)"), 1.0e-12)
        assertEquals(-2.0, UtilityCalculator.evaluateExpression("round(-1.5)"), 0.0)
        assertEquals(-1.0, UtilityCalculator.evaluateExpression("round(-0.5)"), 0.0)
    }

    @Test
    fun calculatorRejectsUnsafeSyntaxDomainsAndDivisionByZero() {
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.evaluateExpression("process.exit()")
        }
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.evaluateExpression("1 / 0")
        }
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.evaluateExpression("sqrt(-1)")
        }
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.evaluateExpression("unknown(2)")
        }
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.evaluateExpression("factorial(2.5)")
        }
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.evaluateExpression("1 +")
        }
    }

    @Test
    fun unitConversionSupportsAllCategoriesAndCaseSensitiveDataUnits() {
        assertEquals(2000.0, UtilityCalculator.convertUnit("length", 2.0, "km", "m"), 0.0)
        assertEquals(1000.0, UtilityCalculator.convertUnit("mass", 1.0, "kg", "g"), 0.0)
        assertEquals(32.0, UtilityCalculator.convertUnit("temperature", 0.0, "c", "f"), 0.0)
        assertEquals(1024.0, UtilityCalculator.convertUnit("data", 1.0, "GiB", "MiB"), 0.0)
        assertEquals(10000.0, UtilityCalculator.convertUnit("area", 1.0, "ha", "m2"), 0.0)
        assertEquals(1000.0, UtilityCalculator.convertUnit("volume", 1.0, "l", "ml"), 0.0)
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.convertUnit("data", 1.0, "gb", "MB")
        }
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.convertUnit("temperature", -274.0, "c", "k")
        }
    }

    @Test
    fun percentageSupportsOfReverseIncreaseAndDecrease() {
        assertEquals(12.0, UtilityCalculator.calculatePercentage("of", 15.0, 80.0), 0.0)
        assertEquals(220.0, UtilityCalculator.calculatePercentage("increase", 10.0, 200.0), 0.0)
        assertEquals(180.0, UtilityCalculator.calculatePercentage("decrease", 10.0, 200.0), 0.0)
        assertEquals(133.75, UtilityCalculator.calculatePercentage("increase", 7.0, 125.0), 0.0)
        assertEquals(116.25, UtilityCalculator.calculatePercentage("decrease", 7.0, 125.0), 0.0)
        assertEquals(250.0, UtilityCalculator.calculatePercentage("reverse", 20.0, 50.0), 0.0)
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.calculatePercentage("reverse", 0.0, 50.0)
        }
    }

    @Test
    fun bmiAndAdultReferenceWeightRangeAreValidated() {
        assertEquals("Julat normal", UtilityCalculator.calculateBmi(70.0, 175.0).category)
        val range = UtilityCalculator.healthyWeightRange(175.0)
        assertTrue(range.minimum < range.maximum)
        assertTrue(range.minimum > 50.0 && range.maximum < 100.0)
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.calculateBmi(0.0, 175.0)
        }
    }

    @Test
    fun timeConversionRequiresAnOffsetAndRecognizedZone() {
        assertTrue(UtilityCalculator.convertTime("Asia/Kuala_Lumpur").formatted.length > 10)
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.convertTime("Not/AZone")
        }
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.convertTime("UTC", "2026-12-25T18:30:00")
        }
    }

    @Test
    fun randomGeneratorRespectsBoundsAndRequestedCounts() {
        val number = UtilityCalculator.randomResult("number", -5, 5).toInt()
        assertTrue(number in -5..5)
        assertEquals(3, UtilityCalculator.randomResult("coin", countInput = 3).split(" · ").size)
        val dice = UtilityCalculator.randomResult("dice", sides = 20, countInput = 3)
        assertEquals(3, dice.substringBefore(" = ").split(" + ").size)
        assertThrows(IllegalArgumentException::class.java) {
            UtilityCalculator.randomResult("dice", sides = 1)
        }
    }
}
