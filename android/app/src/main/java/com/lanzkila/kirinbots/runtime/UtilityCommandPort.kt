package com.lanzkila.kirinbots.runtime

import dev.kord.common.Color
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.MessageChannelBehavior
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.deferPublicResponse
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.number
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.message.embed
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.isActive
import kotlinx.coroutines.suspendCancellableCoroutine
import okhttp3.Call
import okhttp3.Callback
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONObject
import java.io.IOException
import java.text.NumberFormat
import java.util.Currency
import java.util.LinkedHashMap
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

private data class UtilityField(
    val name: String,
    val value: String,
    val inline: Boolean = true
)

private data class UtilityOutput(
    val title: String,
    val description: String,
    val fields: List<UtilityField> = emptyList()
)

private data class CurrencyRate(
    val base: String,
    val quote: String,
    val rate: Double,
    val date: String
)

private data class CachedCurrencyRate(
    val value: CurrencyRate,
    val expiresAtMillis: Long
)

/**
 * Android-native implementation of the Node.js utility commands.
 * Calculations are delegated to UtilityCalculator; currency requests use
 * bounded caching and cancellable OkHttp calls.
 */
internal class UtilityCommandPort {
    private val http = OkHttpClient.Builder()
        .callTimeout(10, TimeUnit.SECONDS)
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(6, TimeUnit.SECONDS)
        .build()

    private val rateCache = LinkedHashMap<String, CachedCurrencyRate>(16, 0.75f, true)

    suspend fun register(
        kord: Kord,
        guildId: Snowflake,
        existingNames: MutableSet<String>
    ) {
        if ("utility" in existingNames) return

        kord.createGuildChatInputCommand(
            guildId,
            "utility",
            "Alat saintifik, tukaran dan kalkulator umum"
        ) {
            subCommand("calc", "Kira formula matematik dengan selamat") {
                string("expression", "Contoh: sin(pi/2), log(100), factorial(5) atau sqrt(81)") {
                    required = true
                    maxLength = 160
                }
            }
            subCommand("currency", "Tukar mata wang menggunakan kadar rujukan") {
                number("amount", "Jumlah mata wang") {
                    required = true
                    minValue = 0.000001
                    maxValue = 1_000_000_000_000.0
                }
                string("base", "Kod asal, contoh USD") {
                    required = true
                    minLength = 3
                    maxLength = 3
                }
                string("quote", "Kod sasaran, contoh MYR") {
                    required = true
                    minLength = 3
                    maxLength = 3
                }
            }
            subCommand("unit", "Tukar unit panjang, berat, suhu, kelajuan, isipadu, luas atau data") {
                string("category", "Kategori unit") {
                    required = true
                    choice("Length", "length")
                    choice("Mass", "mass")
                    choice("Temperature", "temperature")
                    choice("Speed", "speed")
                    choice("Volume", "volume")
                    choice("Area", "area")
                    choice("Data", "data")
                }
                number("amount", "Nilai asal") { required = true }
                string("from_unit", "Unit asal, contoh km, kg atau GiB") {
                    required = true
                    maxLength = 8
                }
                string("to_unit", "Unit sasaran, contoh mi, lb atau MiB") {
                    required = true
                    maxLength = 8
                }
            }
            subCommand("percent", "Kira nilai peratus, kenaikan atau pengurangan") {
                string("operation", "Jenis pengiraan") {
                    required = true
                    choice("Percent of", "of")
                    choice("Increase by", "increase")
                    choice("Decrease by", "decrease")
                    choice("Reverse percent", "reverse")
                }
                number("percentage", "Nilai peratus") {
                    required = true
                    minValue = 0.0
                    maxValue = 1_000_000.0
                }
                number("amount", "Jumlah asas") { required = true }
            }
            subCommand("time", "Tukar masa ISO 8601 ke zon masa pilihan") {
                string("timezone", "Zon IANA, contoh Asia/Kuala_Lumpur") {
                    required = true
                    maxLength = 64
                }
                string("datetime", "ISO 8601 + UTC offset; kosong = waktu sekarang") {
                    required = false
                    maxLength = 64
                }
            }
            subCommand("bmi", "Kira BMI dewasa sebagai rujukan umum") {
                number("weight_kg", "Berat dalam kg") {
                    required = true
                    minValue = 0.1
                    maxValue = 500.0
                }
                number("height_cm", "Tinggi dalam cm") {
                    required = true
                    minValue = 30.0
                    maxValue = 300.0
                }
            }
            subCommand("random", "Jana nombor rawak, dadu atau coin toss") {
                string("mode", "Jenis rawak") {
                    required = true
                    choice("Number", "number")
                    choice("Dice", "dice")
                    choice("Coin", "coin")
                }
                integer("minimum", "Minimum untuk mode number (default 1)") {
                    required = false
                    minValue = -1_000_000L
                    maxValue = 1_000_000L
                }
                integer("maximum", "Maximum untuk mode number (default 100)") {
                    required = false
                    minValue = -1_000_000L
                    maxValue = 1_000_000L
                }
                integer("sides", "Bilangan sisi dadu (default 6)") {
                    required = false
                    minValue = 2L
                    maxValue = 1000L
                }
                integer("count", "Bilangan dadu atau coin toss (1–20)") {
                    required = false
                    minValue = 1L
                    maxValue = 20L
                }
            }
        }
        existingNames += "utility"
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        if (interaction.command.rootName != "utility") return false

        val response = interaction.deferPublicResponse()
        try {
            val command = interaction.command as? SubCommand
                ?: throw IllegalArgumentException("Pilih salah satu fungsi /utility.")
            val output = execute(command.name, command.strings, command.numbers, command.integers)
            response.respond {
                embed {
                    color = Color(0x5865F2)
                    title = output.title
                    description = output.description
                    output.fields.forEach { item ->
                        field {
                            name = item.name
                            value = item.value
                            inline = item.inline
                        }
                    }
                    footer { text = "Kirin-Bots • Utility Tools" }
                }
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            response.respond {
                content = "❌ " + safe(error.message ?: "Utility gagal diproses.")
            }
        }
        return true
    }

    suspend fun handleMessage(event: MessageCreateEvent, prefix: String): Boolean {
        val message = event.message
        if (message.author?.isBot != false || event.guildId == null) return false

        val parsed = MusicPrefixCommands.parse(message.content, prefix) ?: return false
        val kind = PREFIX_KINDS[parsed.name] ?: return false
        val channel = message.channel as? MessageChannelBehavior ?: return false

        try {
            val options = prefixOptions(kind, parsed.argument.orEmpty())
            val output = execute(
                kind,
                options.strings,
                options.numbers,
                options.integers
            )
            channel.createMessage {
                embed {
                    color = Color(0x5865F2)
                    title = output.title
                    description = output.description
                    output.fields.forEach { item ->
                        field {
                            name = item.name
                            value = item.value
                            inline = item.inline
                        }
                    }
                    footer { text = "Kirin-Bots • Utility Tools" }
                }
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            channel.createMessage("❌ " + safe(error.message ?: "Utility gagal diproses."))
        }
        return true
    }

    private data class PrefixOptions(
        val strings: Map<String, String> = emptyMap(),
        val numbers: Map<String, Double> = emptyMap(),
        val integers: Map<String, Long> = emptyMap()
    )

    private fun prefixOptions(kind: String, rawArguments: String): PrefixOptions {
        val raw = rawArguments.trim()
        val parts = raw.split(Regex("\\s+")).filter(String::isNotBlank)

        fun requiredPart(index: Int, label: String): String =
            parts.getOrNull(index) ?: throw IllegalArgumentException("Masukkan $label.")

        fun decimal(index: Int, label: String): Double =
            requiredPart(index, label).toDoubleOrNull()
                ?: throw IllegalArgumentException("$label mesti nombor yang sah.")

        fun integer(index: Int, label: String): Long =
            requiredPart(index, label).toLongOrNull()
                ?: throw IllegalArgumentException("$label mesti integer yang sah.")

        return when (kind) {
            "calc" -> PrefixOptions(strings = mapOf("expression" to raw))
            "currency" -> PrefixOptions(
                strings = mapOf(
                    "base" to requiredPart(1, "kod mata wang asal"),
                    "quote" to requiredPart(2, "kod mata wang sasaran")
                ),
                numbers = mapOf("amount" to decimal(0, "jumlah"))
            )
            "unit" -> PrefixOptions(
                strings = mapOf(
                    "category" to requiredPart(0, "kategori unit"),
                    "from_unit" to requiredPart(2, "unit asal"),
                    "to_unit" to requiredPart(3, "unit sasaran")
                ),
                numbers = mapOf("amount" to decimal(1, "jumlah"))
            )
            "percent" -> PrefixOptions(
                strings = mapOf("operation" to requiredPart(0, "operasi peratus")),
                numbers = mapOf(
                    "percentage" to decimal(1, "nilai peratus"),
                    "amount" to decimal(2, "jumlah asas")
                )
            )
            "time" -> PrefixOptions(
                strings = buildMap {
                    put("timezone", requiredPart(0, "zon masa"))
                    parts.getOrNull(1)?.let { put("datetime", it) }
                }
            )
            "bmi" -> PrefixOptions(
                numbers = mapOf(
                    "weight_kg" to decimal(0, "berat kg"),
                    "height_cm" to decimal(1, "tinggi cm")
                )
            )
            "random" -> {
                val mode = requiredPart(0, "mode random").lowercase(Locale.ROOT)
                when (mode) {
                    "number" -> PrefixOptions(
                        strings = mapOf("mode" to mode),
                        integers = buildMap {
                            parts.getOrNull(1)?.let { put("minimum", integer(1, "minimum")) }
                            parts.getOrNull(2)?.let { put("maximum", integer(2, "maximum")) }
                        }
                    )
                    "dice" -> PrefixOptions(
                        strings = mapOf("mode" to mode),
                        integers = buildMap {
                            parts.getOrNull(1)?.let { put("sides", integer(1, "sisi dadu")) }
                            parts.getOrNull(2)?.let { put("count", integer(2, "bilangan dadu")) }
                        }
                    )
                    "coin" -> PrefixOptions(
                        strings = mapOf("mode" to mode),
                        integers = buildMap {
                            parts.getOrNull(1)?.let { put("count", integer(1, "bilangan coin toss")) }
                        }
                    )
                    else -> throw IllegalArgumentException("Mode random mesti number, dice atau coin.")
                }
            }
            else -> throw IllegalArgumentException("Utility prefix tidak dikenali.")
        }
    }

    private suspend fun execute(
        subcommand: String,
        strings: Map<String, String>,
        numbers: Map<String, Double>,
        integers: Map<String, Long>
    ): UtilityOutput {
        fun string(name: String): String =
            strings[name]?.trim()?.takeIf(String::isNotEmpty)
                ?: throw IllegalArgumentException("Pilihan $name tidak diberikan.")

        fun number(name: String): Double =
            numbers[name] ?: throw IllegalArgumentException("Nilai $name tidak diberikan.")

        fun optionalInteger(name: String): Int? = integers[name]?.let {
            if (it !in Int.MIN_VALUE.toLong()..Int.MAX_VALUE.toLong()) {
                throw IllegalArgumentException("Nilai $name di luar julat.")
            }
            it.toInt()
        }

        return when (subcommand) {
            "calc" -> {
                val expression = string("expression")
                val result = UtilityCalculator.evaluateExpression(expression)
                val tick = 96.toChar().toString()
                UtilityOutput(
                    title = "Calculator",
                    description = tick + expression.replace(tick, "'") + tick,
                    fields = listOf(UtilityField("Result", "**${UtilityCalculator.formatNumber(result)}**"))
                )
            }

            "currency" -> {
                val amount = number("amount")
                require(amount.isFinite() && amount > 0.0 && amount <= 1.0e12) {
                    "Jumlah mesti lebih daripada 0 dan tidak melebihi 1 trilion."
                }
                val rate = getCurrencyRate(string("base"), string("quote"))
                val converted = amount * rate.rate
                require(converted.isFinite()) { "Hasil tukaran di luar julat yang disokong." }
                UtilityOutput(
                    title = "Currency Converter",
                    description = currencyLabel(amount, rate.base) + " → **" +
                        currencyLabel(converted, rate.quote) + "**",
                    fields = listOf(
                        UtilityField("Rate", "1 ${rate.base} = ${UtilityCalculator.formatNumber(rate.rate)} ${rate.quote}"),
                        UtilityField("Rate date", rate.date),
                        UtilityField("Source", "Frankfurter reference rates")
                    )
                )
            }

            "unit" -> {
                val category = string("category").lowercase(Locale.ROOT)
                val amount = number("amount")
                val from = string("from_unit")
                val to = string("to_unit")
                val converted = UtilityCalculator.convertUnit(category, amount, from, to)
                UtilityOutput(
                    title = "Unit Converter",
                    description = "${UtilityCalculator.formatNumber(amount)} $from = **" +
                        "${UtilityCalculator.formatNumber(converted)} $to**",
                    fields = listOf(UtilityField("Category", category.uppercase(Locale.ROOT)))
                )
            }

            "percent" -> {
                val operation = string("operation").lowercase(Locale.ROOT)
                val percentage = number("percentage")
                val amount = number("amount")
                val result = UtilityCalculator.calculatePercentage(operation, percentage, amount)
                val wording = when (operation) {
                    "of" -> "peratus daripada"
                    "reverse" -> "ialah peratus daripada jumlah asas"
                    "increase" -> "selepas kenaikan"
                    "decrease" -> "selepas pengurangan"
                    else -> throw IllegalArgumentException("Operasi peratus tidak dikenali.")
                }
                UtilityOutput(
                    title = "Percentage Calculator",
                    description = "${UtilityCalculator.formatNumber(percentage)}% $wording " +
                        UtilityCalculator.formatNumber(amount),
                    fields = listOf(UtilityField("Result", "**${UtilityCalculator.formatNumber(result)}**"))
                )
            }

            "time" -> {
                val time = UtilityCalculator.convertTime(string("timezone"), strings["datetime"])
                UtilityOutput(
                    title = "Time Zone Converter",
                    description = time.formatted,
                    fields = listOf(
                        UtilityField("Time zone", time.timeZone),
                        UtilityField("Input", time.input)
                    )
                )
            }

            "bmi" -> {
                val weight = number("weight_kg")
                val height = number("height_cm")
                val bmi = UtilityCalculator.calculateBmi(weight, height)
                val healthyRange = UtilityCalculator.healthyWeightRange(height)
                UtilityOutput(
                    title = "BMI Calculator",
                    description = "BMI: **${UtilityCalculator.formatNumber(bmi.bmi)}**",
                    fields = listOf(
                        UtilityField("Adult reference category", bmi.category),
                        UtilityField(
                            "Weight / Height",
                            "${UtilityCalculator.formatNumber(weight)} kg / ${UtilityCalculator.formatNumber(height)} cm"
                        ),
                        UtilityField(
                            "Adult healthy-weight reference",
                            "${UtilityCalculator.formatNumber(healthyRange.minimum)}–" +
                                "${UtilityCalculator.formatNumber(healthyRange.maximum)} kg",
                            inline = false
                        )
                    )
                )
            }

            "random" -> {
                val mode = string("mode")
                val result = UtilityCalculator.randomResult(
                    modeInput = mode,
                    minimum = optionalInteger("minimum"),
                    maximum = optionalInteger("maximum"),
                    sides = optionalInteger("sides"),
                    countInput = optionalInteger("count")
                )
                UtilityOutput(
                    title = "Random Generator",
                    description = "**$result**",
                    fields = listOf(UtilityField("Mode", mode.uppercase(Locale.ROOT)))
                )
            }

            else -> throw IllegalArgumentException(
                "Utility tidak dikenali. Gunakan /utility untuk melihat fungsi tersedia."
            )
        }
    }

    private suspend fun getCurrencyRate(baseInput: String, quoteInput: String): CurrencyRate {
        val base = baseInput.trim().uppercase(Locale.ROOT)
        val quote = quoteInput.trim().uppercase(Locale.ROOT)
        require(ISO_CURRENCY.matches(base) && ISO_CURRENCY.matches(quote)) {
            "Gunakan kod mata wang ISO 4217 tiga huruf, contoh USD dan MYR."
        }
        if (base == quote) {
            return CurrencyRate(base, quote, 1.0, "Kadar sama mata wang")
        }

        val key = "$base:$quote"
        val now = System.currentTimeMillis()
        synchronized(rateCache) {
            rateCache[key]?.let { cached ->
                if (cached.expiresAtMillis > now) return cached.value
                rateCache.remove(key)
            }
        }

        val value = fetchCurrencyRate(base, quote)
        synchronized(rateCache) {
            rateCache[key] = CachedCurrencyRate(value, System.currentTimeMillis() + RATE_CACHE_TTL_MS)
            while (rateCache.size > MAX_RATE_CACHE_ENTRIES) {
                val eldest = rateCache.entries.iterator()
                if (!eldest.hasNext()) break
                eldest.next()
                eldest.remove()
            }
        }
        return value
    }

    private suspend fun fetchCurrencyRate(base: String, quote: String): CurrencyRate =
        suspendCancellableCoroutine { continuation ->
            val request = Request.Builder()
                .url("https://api.frankfurter.dev/v2/rate/$base/$quote")
                .header("Accept", "application/json")
                .get()
                .build()
            val call = http.newCall(request)
            continuation.invokeOnCancellation { call.cancel() }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, error: IOException) {
                    if (continuation.isActive) continuation.resumeWithException(
                        IllegalStateException("Kadar mata wang tidak dapat dicapai.", error)
                    )
                }

                override fun onResponse(call: Call, response: Response) {
                    response.use { result ->
                        try {
                            val body = result.body?.string().orEmpty()
                            val json = runCatching { JSONObject(body) }.getOrElse { JSONObject() }
                            if (!result.isSuccessful) {
                                throw IllegalArgumentException(
                                    json.optString("message").ifBlank {
                                        "Kadar mata wang tidak tersedia untuk pasangan itu."
                                    }
                                )
                            }

                            val rate = json.optDouble("rate", Double.NaN)
                            val responseBase = json.optString("base")
                            val responseQuote = json.optString("quote")
                            val date = json.optString("date")
                            require(
                                rate.isFinite() && rate > 0.0 &&
                                    responseBase == base && responseQuote == quote &&
                                    date.matches(RATE_DATE)
                            ) {
                                "Respons kadar mata wang tidak sah."
                            }
                            if (continuation.isActive) {
                                continuation.resume(CurrencyRate(base, quote, rate, date))
                            }
                        } catch (error: Exception) {
                            if (continuation.isActive) continuation.resumeWithException(error)
                        }
                    }
                }
            })
        }

    private fun currencyLabel(amount: Double, code: String): String =
        try {
            NumberFormat.getCurrencyInstance(Locale.US).apply {
                currency = Currency.getInstance(code)
                maximumFractionDigits = 2
                minimumFractionDigits = 2
            }.format(amount)
        } catch (_: Exception) {
            UtilityCalculator.formatNumber(amount) + " " + code
        }

    private fun safe(value: String): String =
        value.replace("@", "@\u200B").replace("\n", " ").take(180)

    private companion object {
        const val RATE_CACHE_TTL_MS = 15L * 60L * 1000L
        const val MAX_RATE_CACHE_ENTRIES = 100
        val ISO_CURRENCY = Regex("^[A-Z]{3}$")
        val RATE_DATE = Regex("^\\d{4}-\\d{2}-\\d{2}$")
        val PREFIX_KINDS = mapOf(
            "utility_calc" to "calc",
            "utility_currency" to "currency",
            "utility_unit" to "unit",
            "utility_percent" to "percent",
            "utility_time" to "time",
            "utility_bmi" to "bmi",
            "utility_random" to "random"
        )
    }
}
