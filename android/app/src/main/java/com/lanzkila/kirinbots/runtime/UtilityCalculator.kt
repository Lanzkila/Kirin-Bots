package com.lanzkila.kirinbots.runtime

import java.math.BigDecimal
import java.math.MathContext
import java.math.RoundingMode
import java.security.SecureRandom
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.asin
import kotlin.math.atan
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.cosh
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.ln
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sinh
import kotlin.math.sqrt
import kotlin.math.tan
import kotlin.math.tanh

internal data class UtilityBmiResult(
    val bmi: Double,
    val category: String
)

internal data class UtilityWeightRange(
    val minimum: Double,
    val maximum: Double
)

internal data class UtilityTimeResult(
    val formatted: String,
    val timeZone: String,
    val input: String
)

/**
 * Pure, Android-native calculations matching window-nodejs/src/utility.js.
 * The expression parser deliberately evaluates only an allow-listed grammar;
 * it never invokes a scripting engine or reflection.
 */
internal object UtilityCalculator {
    private const val MAX_EXPRESSION_LENGTH = 160
    private const val MAX_TOKENS = 100
    private const val MAX_ABSOLUTE_RESULT = 1.0e100
    private val secureRandom = SecureRandom()

    private enum class TokenKind { NUMBER, NAME, OPERATOR }
    private data class Token(val value: String, val kind: TokenKind)

    private val constants = mapOf(
        "pi" to PI,
        "e" to kotlin.math.E,
        "tau" to (PI * 2.0)
    )

    private val unitTables: Map<String, Map<String, Double>> = mapOf(
        "length" to mapOf(
            "mm" to 0.001, "cm" to 0.01, "m" to 1.0, "km" to 1000.0,
            "um" to 0.000001, "in" to 0.0254, "ft" to 0.3048,
            "yd" to 0.9144, "mi" to 1609.344, "nmi" to 1852.0
        ),
        "mass" to mapOf(
            "mg" to 0.001, "g" to 1.0, "kg" to 1000.0, "t" to 1000000.0,
            "oz" to 28.349523125, "lb" to 453.59237, "st" to 6350.29318
        ),
        "speed" to mapOf(
            "m/s" to 1.0, "km/h" to (1.0 / 3.6), "mph" to 0.44704,
            "knot" to 0.5144444444444445, "ft/s" to 0.3048
        ),
        "volume" to mapOf(
            "ml" to 1.0, "l" to 1000.0, "m3" to 1000000.0,
            "tsp" to 4.92892159375, "tbsp" to 14.78676478125,
            "cup" to 236.5882365, "pt" to 473.176473,
            "qt" to 946.352946, "gal" to 3785.411784
        ),
        "area" to mapOf(
            "mm2" to 0.000001, "cm2" to 0.0001, "m2" to 1.0,
            "km2" to 1000000.0, "ha" to 10000.0,
            "acre" to 4046.8564224, "ft2" to 0.09290304
        ),
        "data" to mapOf(
            "B" to 1.0, "KB" to 1000.0, "MB" to 1.0e6,
            "GB" to 1.0e9, "TB" to 1.0e12,
            "KiB" to 1024.0, "MiB" to 1048576.0,
            "GiB" to 1073741824.0, "TiB" to 1099511627776.0
        )
    )

    fun formatNumber(value: Double): String {
        require(value.isFinite()) { "Hasil pengiraan tidak sah atau terlalu besar." }
        val rounded = BigDecimal.valueOf(value)
            .round(MathContext(12, RoundingMode.HALF_UP))
            .stripTrailingZeros()
        return if (rounded.compareTo(BigDecimal.ZERO) == 0) "0" else rounded.toPlainString()
    }

    fun evaluateExpression(source: String): Double {
        val tokens = tokenize(source)
        val parser = ExpressionParser(tokens)
        return parser.evaluate()
    }

    private fun tokenize(source: String): List<Token> {
        require(source.isNotBlank() && source.length <= MAX_EXPRESSION_LENGTH) {
            "Masukkan formula matematik yang sah (maksimum 160 aksara)."
        }

        val input = source.trim()
        val tokens = ArrayList<Token>()
        var offset = 0

        while (offset < input.length) {
            val current = input[offset]
            if (current.isWhitespace()) {
                offset += 1
                continue
            }

            when {
                current.isDigit() || current == '.' -> {
                    val start = offset
                    var hasDigits = false
                    while (offset < input.length && input[offset].isDigit()) {
                        hasDigits = true
                        offset += 1
                    }
                    if (offset < input.length && input[offset] == '.') {
                        offset += 1
                        while (offset < input.length && input[offset].isDigit()) {
                            hasDigits = true
                            offset += 1
                        }
                    }
                    require(hasDigits) { "Formula mengandungi nombor yang tidak sah." }
                    if (offset < input.length && (input[offset] == 'e' || input[offset] == 'E')) {
                        offset += 1
                        if (offset < input.length && (input[offset] == '+' || input[offset] == '-')) {
                            offset += 1
                        }
                        val exponentStart = offset
                        while (offset < input.length && input[offset].isDigit()) offset += 1
                        require(offset > exponentStart) {
                            "Notasi saintifik tidak lengkap."
                        }
                    }
                    val value = input.substring(start, offset)
                    require(value.toDoubleOrNull() != null) { "Nombor formula tidak sah." }
                    tokens += Token(value, TokenKind.NUMBER)
                }

                current in 'a'..'z' || current in 'A'..'Z' -> {
                    val start = offset
                    while (offset < input.length &&
                        (input[offset] in 'a'..'z' || input[offset] in 'A'..'Z')
                    ) {
                        offset += 1
                    }
                    tokens += Token(input.substring(start, offset), TokenKind.NAME)
                }

                input.startsWith("**", offset) -> {
                    tokens += Token("**", TokenKind.OPERATOR)
                    offset += 2
                }

                current in charArrayOf('+', '-', '*', '/', '%', '^', '(', ')', ',') -> {
                    tokens += Token(current.toString(), TokenKind.OPERATOR)
                    offset += 1
                }

                else -> throw IllegalArgumentException(
                    "Formula mengandungi aksara atau operator yang tidak disokong."
                )
            }

            require(tokens.size <= MAX_TOKENS) { "Formula terlalu panjang." }
        }

        return tokens
    }

    private class ExpressionParser(private val tokens: List<Token>) {
        private var index = 0

        fun evaluate(): Double {
            val result = parseExpression(0)
            require(index == tokens.size) {
                "Formula mengandungi operator atau argumen berlebihan."
            }
            return validate(result)
        }

        private fun peek(): Token? = tokens.getOrNull(index)

        private fun take(): Token? = tokens.getOrNull(index++)

        private fun expect(value: String) {
            val token = take()
            require(token?.value == value) {
                "Kurungan atau argumen formula tidak lengkap."
            }
        }

        private fun parseExpression(minimumPrecedence: Int): Double {
            val token = take() ?: throw IllegalArgumentException("Formula tidak lengkap.")
            var left = when {
                token.kind == TokenKind.NUMBER -> token.value.toDouble()

                token.kind == TokenKind.NAME -> parseName(token.value)

                token.value == "+" -> parseExpression(3)

                token.value == "-" -> -parseExpression(3)

                token.value == "(" -> parseExpression(0).also { expect(")") }

                else -> throw IllegalArgumentException(
                    "Formula tidak bermula dengan nombor atau kurungan yang sah."
                )
            }

            while (true) {
                val operator = peek()
                if (operator?.kind != TokenKind.OPERATOR) break
                val precedence = when (operator.value) {
                    "+", "-" -> 1
                    "*", "/", "%" -> 2
                    "^", "**" -> 4
                    else -> break
                }
                if (precedence < minimumPrecedence) break

                take()
                val rightAssociative = operator.value == "^" || operator.value == "**"
                val right = parseExpression(if (rightAssociative) precedence else precedence + 1)

                if ((operator.value == "/" || operator.value == "%") && right == 0.0) {
                    throw IllegalArgumentException("Tidak boleh bahagi dengan sifar.")
                }
                if (rightAssociative && abs(right) > 100.0) {
                    throw IllegalArgumentException("Kuasa terlalu besar.")
                }

                left = when (operator.value) {
                    "+" -> left + right
                    "-" -> left - right
                    "*" -> left * right
                    "/" -> left / right
                    "%" -> left % right
                    "^", "**" -> left.pow(right)
                    else -> throw IllegalArgumentException("Operator tidak disokong.")
                }
                left = validate(left)
            }

            return validate(left)
        }

        private fun parseName(rawName: String): Double {
            val name = rawName.lowercase(Locale.ROOT)
            if (peek()?.value != "(") {
                return constants[name]
                    ?: throw IllegalArgumentException("Pemalar kalkulator tidak dikenali: " + name + ".")
            }

            require(name in FUNCTION_NAMES) {
                "Fungsi kalkulator tidak dikenali: " + name + "()."
            }
            take()

            val arguments = ArrayList<Double>()
            if (peek()?.value != ")") {
                while (true) {
                    arguments += parseExpression(0)
                    if (peek()?.value != ",") break
                    take()
                    require(arguments.size < 8) { "Terlalu banyak argumen fungsi." }
                }
            }
            expect(")")

            val arity = FUNCTION_ARITY.getValue(name)
            require(arguments.size in arity.first..arity.second) {
                name + "() memerlukan " + arity.first + " hingga " + arity.second + " argumen."
            }
            return validate(applyFunction(name, arguments))
        }
    }

    private val FUNCTION_NAMES = setOf(
        "sqrt", "abs", "sin", "cos", "tan", "asin", "acos", "atan",
        "sinh", "cosh", "tanh", "ln", "log", "log10", "exp",
        "floor", "ceil", "round", "factorial", "min", "max",
        "pow", "hypot", "deg", "rad"
    )

    private val FUNCTION_ARITY = mapOf(
        "sqrt" to (1 to 1), "abs" to (1 to 1), "sin" to (1 to 1),
        "cos" to (1 to 1), "tan" to (1 to 1), "asin" to (1 to 1),
        "acos" to (1 to 1), "atan" to (1 to 1), "sinh" to (1 to 1),
        "cosh" to (1 to 1), "tanh" to (1 to 1), "ln" to (1 to 1),
        "log" to (1 to 2), "log10" to (1 to 1), "exp" to (1 to 1),
        "floor" to (1 to 1), "ceil" to (1 to 1), "round" to (1 to 1),
        "factorial" to (1 to 1), "min" to (2 to 8), "max" to (2 to 8),
        "pow" to (2 to 2), "hypot" to (2 to 8), "deg" to (1 to 1),
        "rad" to (1 to 1)
    )

    private fun applyFunction(name: String, arguments: List<Double>): Double {
        val first = arguments.firstOrNull() ?: 0.0
        return when (name) {
            "sqrt" -> {
                require(first >= 0.0) { "sqrt() tidak menerima nombor negatif." }
                sqrt(first)
            }
            "abs" -> abs(first)
            "sin" -> sin(first)
            "cos" -> cos(first)
            "tan" -> tan(first)
            "asin" -> asin(first)
            "acos" -> acos(first)
            "atan" -> atan(first)
            "sinh" -> sinh(first)
            "cosh" -> cosh(first)
            "tanh" -> tanh(first)
            "ln" -> ln(first)
            "log" -> if (arguments.size == 1) log10(first) else ln(first) / ln(arguments[1])
            "log10" -> log10(first)
            "exp" -> exp(first)
            "floor" -> floor(first)
            "ceil" -> ceil(first)
            "round" -> if (first < 0.0) -floor(-first + 0.5) else floor(first + 0.5)
            "factorial" -> factorial(first)
            "min" -> arguments.minOrNull() ?: 0.0
            "max" -> arguments.maxOrNull() ?: 0.0
            "pow" -> arguments[0].pow(arguments[1])
            "hypot" -> hypot(arguments[0], arguments[1]).let { initial ->
                arguments.drop(2).fold(initial) { total, value -> hypot(total, value) }
            }
            "deg" -> first * 180.0 / PI
            "rad" -> first * PI / 180.0
            else -> throw IllegalArgumentException("Fungsi kalkulator tidak dikenali: " + name + "().")
        }
    }

    private fun factorial(value: Double): Double {
        require(value.isFinite() && value % 1.0 == 0.0 && value in 0.0..69.0) {
            "factorial() menerima integer 0 hingga 69 sahaja."
        }
        var result = 1.0
        var current = 2
        while (current <= value.toInt()) {
            result *= current.toDouble()
            current += 1
        }
        return result
    }

    private fun validate(value: Double): Double {
        require(value.isFinite() && abs(value) <= MAX_ABSOLUTE_RESULT) {
            "Hasil pengiraan terlalu besar atau tidak sah."
        }
        return value
    }

    fun convertUnit(categoryInput: String, amount: Double, fromInput: String, toInput: String): Double {
        require(amount.isFinite()) { "Jumlah unit mesti nombor yang sah." }
        val category = categoryInput.trim().lowercase(Locale.ROOT)
        val from = fromInput.trim()
        val to = toInput.trim()

        if (category == "temperature") {
            val source = from.lowercase(Locale.ROOT)
            val target = to.lowercase(Locale.ROOT)
            require(source in setOf("c", "f", "k") && target in setOf("c", "f", "k")) {
                "Suhu menggunakan unit C, F atau K."
            }
            val celsius = when (source) {
                "c" -> amount
                "f" -> (amount - 32.0) * 5.0 / 9.0
                else -> amount - 273.15
            }
            val kelvin = when (source) {
                "k" -> amount
                "f" -> (amount - 32.0) * 5.0 / 9.0 + 273.15
                else -> amount + 273.15
            }
            require(kelvin >= 0.0) { "Suhu tidak boleh berada di bawah sifar mutlak." }
            return when (target) {
                "c" -> celsius
                "f" -> celsius * 9.0 / 5.0 + 32.0
                else -> celsius + 273.15
            }.let(::validate)
        }

        val table = unitTables[category]
            ?: throw IllegalArgumentException("Unit tidak sepadan dengan kategori yang dipilih.")
        val fromKey = if (category == "data") from else from.lowercase(Locale.ROOT)
        val toKey = if (category == "data") to else to.lowercase(Locale.ROOT)
        val fromFactor = table[fromKey]
            ?: throw IllegalArgumentException("Unit tidak sepadan dengan kategori yang dipilih.")
        val toFactor = table[toKey]
            ?: throw IllegalArgumentException("Unit tidak sepadan dengan kategori yang dipilih.")
        return validate(amount * fromFactor / toFactor)
    }

    fun calculatePercentage(operationInput: String, percentage: Double, amount: Double): Double {
        val operation = operationInput.trim().lowercase(Locale.ROOT)
        require(percentage.isFinite() && percentage in 0.0..1_000_000.0 && amount.isFinite()) {
            "Nilai peratus atau jumlah tidak sah."
        }
        val result = when (operation) {
            "of" -> amount * percentage / 100.0
            "reverse" -> {
                require(percentage != 0.0) {
                    "Peratus sifar tidak boleh digunakan untuk mencari jumlah asas."
                }
                amount / (percentage / 100.0)
            }
            "increase" -> amount * (1.0 + percentage / 100.0)
            "decrease" -> amount * (1.0 - percentage / 100.0)
            else -> throw IllegalArgumentException("Operasi peratus tidak dikenali.")
        }
        return validate(result)
    }

    fun calculateBmi(weightKg: Double, heightCm: Double): UtilityBmiResult {
        val height = heightCm / 100.0
        require(
            weightKg.isFinite() && height.isFinite() &&
                weightKg > 0.0 && weightKg <= 500.0 &&
                height >= 0.3 && height <= 3.0
        ) {
            "Berat mesti 0–500 kg dan tinggi 30–300 cm."
        }
        val bmi = weightKg / (height * height)
        val category = when {
            bmi < 18.5 -> "Kurang berat"
            bmi < 25.0 -> "Julat normal"
            bmi < 30.0 -> "Berlebihan berat"
            else -> "Obesiti"
        }
        return UtilityBmiResult(validate(bmi), category)
    }

    fun healthyWeightRange(heightCm: Double): UtilityWeightRange {
        val height = heightCm / 100.0
        require(height.isFinite() && height in 0.3..3.0) {
            "Tinggi mesti antara 30 hingga 300 cm."
        }
        return UtilityWeightRange(
            minimum = 18.5 * height * height,
            maximum = 24.9 * height * height
        )
    }

    fun convertTime(timeZoneInput: String, dateTimeInput: String? = null): UtilityTimeResult {
        val zoneName = timeZoneInput.trim()
        require(zoneName.isNotBlank() && zoneName.length <= 64) {
            "Masukkan zon masa IANA, contoh Asia/Kuala_Lumpur."
        }
        val input = dateTimeInput?.trim().orEmpty()
        val instant = if (input.isBlank()) {
            Instant.now()
        } else {
            require(OFFSET_SUFFIX.containsMatchIn(input)) {
                "Datetime mesti mempunyai UTC offset, contoh 2026-12-25T18:30:00+08:00."
            }
            try {
                OffsetDateTime.parse(input, DateTimeFormatter.ISO_OFFSET_DATE_TIME).toInstant()
            } catch (_: Exception) {
                throw IllegalArgumentException("Format datetime tidak sah.")
            }
        }

        val zone = try {
            ZoneId.of(zoneName)
        } catch (_: Exception) {
            throw IllegalArgumentException("Zon masa IANA tidak dikenali.")
        }
        val formatter = DateTimeFormatter
            .ofLocalizedDateTime(FormatStyle.FULL, FormatStyle.LONG)
            .withLocale(Locale.UK)
            .withZone(zone)
        return UtilityTimeResult(
            formatted = formatter.format(instant),
            timeZone = zoneName,
            input = if (input.isBlank()) "Current time" else input
        )
    }

    fun randomResult(
        modeInput: String,
        minimum: Int? = null,
        maximum: Int? = null,
        sides: Int? = null,
        countInput: Int? = null
    ): String {
        val mode = modeInput.trim().lowercase(Locale.ROOT)
        val count = countInput ?: 1

        if (mode == "coin") {
            require(count in 1..20) { "Bilangan coin toss mesti antara 1 hingga 20." }
            return List(count) {
                if (secureRandom.nextInt(2) == 0) "Heads" else "Tails"
            }.joinToString(" · ")
        }

        if (mode == "dice") {
            val diceSides = sides ?: 6
            require(diceSides in 2..1000 && count in 1..20) {
                "Dadu memerlukan 2–1000 sisi dan bilangan 1–20."
            }
            val rolls = List(count) { secureRandom.nextInt(diceSides) + 1 }
            return if (count == 1) {
                rolls.single().toString()
            } else {
                rolls.joinToString(" + ") + " = " + rolls.sum()
            }
        }

        require(mode == "number") { "Jenis rawak mesti number, dice atau coin." }
        val minimumValue = minimum ?: 1
        val maximumValue = maximum ?: 100
        require(
            minimumValue <= maximumValue &&
                minimumValue >= -1_000_000 &&
                maximumValue <= 1_000_000
        ) {
            "Julat nombor mesti integer antara -1,000,000 hingga 1,000,000 dan minimum tidak melebihi maksimum."
        }
        return (secureRandom.nextInt(maximumValue - minimumValue + 1) + minimumValue).toString()
    }

    private val OFFSET_SUFFIX = Regex("(?:Z|[+-][0-9]{2}:[0-9]{2})$", RegexOption.IGNORE_CASE)

    private fun Double.pow(exponent: Double): Double = this.powInternal(exponent)

    private fun Double.powInternal(exponent: Double): Double =
        kotlin.math.pow(this, exponent)
}
