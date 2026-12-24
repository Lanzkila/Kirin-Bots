package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.Inet4Address
import java.net.Inet6Address
import java.net.InetAddress
import java.net.URI
import java.util.Locale
import java.util.UUID

internal data class RadioStation(
    val id: String,
    val name: String,
    val url: String
)

/** URL validation mirrors Node radio's public-address-only SSRF policy. */
internal object RadioUrlPolicy {
    private val reservedSuffixes = listOf(
        ".localhost", ".local", ".internal", ".lan", ".home", ".test", ".invalid", ".example"
    )

    suspend fun validate(raw: String): String {
        val parsed = parse(raw)
        val host = normalizeHost(parsed.host)
        val addresses = withContext(Dispatchers.IO) {
            if (isIpLiteral(host)) {
                listOf(InetAddress.getByName(host))
            } else {
                InetAddress.getAllByName(host).toList()
            }
        }
        return validateResolved(raw, addresses)
    }

    internal fun validateResolved(raw: String, addresses: List<InetAddress>): String {
        val uri = parse(raw)
        val host = normalizeHost(uri.host)
        require(addresses.isNotEmpty()) { "Domain radio tidak dapat diselesaikan melalui DNS." }
        require(addresses.all(::isPublicAddress)) {
            "Domain radio mesti menyelesaikan kepada alamat IP awam sahaja."
        }
        require(host.contains('.') || isIpLiteral(host)) {
            "Host radio mesti menggunakan domain awam yang lengkap."
        }
        require(reservedSuffixes.none(host::endsWith)) {
            "Host radio tempatan atau reserved tidak dibenarkan."
        }
        return uri.toASCIIString()
    }

    private fun parse(rawValue: String): URI {
        val raw = rawValue.trim()
        require(raw.isNotEmpty() && raw.length <= MAX_URL_LENGTH) {
            "URL radio kosong atau terlalu panjang."
        }
        val uri = runCatching { URI(raw) }.getOrNull()
            ?: throw IllegalArgumentException("URL radio tidak sah. Gunakan URL HTTP atau HTTPS penuh.")
        val scheme = uri.scheme?.lowercase(Locale.ROOT)
        require(scheme == "http" || scheme == "https") {
            "Radio hanya menerima protokol HTTP atau HTTPS."
        }
        require(uri.rawUserInfo == null && uri.fragment == null) {
            "URL radio tidak boleh mengandungi username, password atau fragment (#...)."
        }
        require(uri.port == -1 || uri.port in 1..65535) { "Port URL radio tidak sah." }
        val host = uri.host?.let(::normalizeHost)
            ?: throw IllegalArgumentException("URL radio tidak mempunyai host yang sah.")
        require(host != "localhost" && !host.endsWith(".localhost") &&
            reservedSuffixes.none(host::endsWith)) {
            "Host radio tempatan atau reserved tidak dibenarkan."
        }
        if (!isIpLiteral(host)) {
            require(host.contains('.') && host.length <= 253) {
                "Host radio mesti menggunakan domain awam yang lengkap."
            }
            require(host.split('.').all { label ->
                label.isNotEmpty() && label.length <= 63 &&
                    label.first().isLetterOrDigit() && label.last().isLetterOrDigit() &&
                    label.all { it.isLetterOrDigit() || it == '-' }
            }) { "Nama domain radio tidak sah." }
        }
        return uri
    }

    private fun normalizeHost(value: String): String =
        value.removePrefix("[").removeSuffix("]").removeSuffix(".").lowercase(Locale.ROOT)

    private fun isIpLiteral(host: String): Boolean =
        host.contains(':') || host.matches(Regex("^[0-9.]+$"))

    internal fun isPublicAddress(address: InetAddress): Boolean {
        val bytes = address.address
        if (address is Inet4Address || bytes.size == 4) {
            val a = bytes[0].toInt() and 0xff
            val b = bytes[1].toInt() and 0xff
            val c = bytes[2].toInt() and 0xff
            if (a == 0 || a == 10 || a == 127 || a >= 224) return false
            if (a == 100 && b in 64..127) return false
            if (a == 169 && b == 254) return false
            if (a == 172 && b in 16..31) return false
            if (a == 192 && (b == 0 || b == 2 || (b == 88 && c == 99) || b == 168)) return false
            if (a == 198 && (b == 18 || b == 19 || b == 51)) return false
            if (a == 203 && b == 0 && c == 113) return false
            return true
        }
        if (address !is Inet6Address || bytes.size != 16) return false
        val first = bytes[0].toInt() and 0xff
        val second = bytes[1].toInt() and 0xff
        // Public global unicast is 2000::/3. This excludes unspecified, loopback,
        // IPv4-mapped, ULA, link-local, multicast and other non-global ranges.
        if ((first and 0xe0) != 0x20) return false
        if (first == 0x20 && second == 0x01 &&
            bytes[2].toInt() == 0x0d && bytes[3].toInt() == 0xb8
        ) return false // 2001:db8::/32 documentation prefix.
        if (first == 0x20 && second == 0x01 && bytes[2].toInt() == 0x00 &&
            bytes[3].toInt() == 0x00
        ) return false // 2001::/32 Teredo.
        return true
    }

    const val MAX_URL_LENGTH = 2048
}

class RadioStationStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "radio-stations.json"))

    internal fun stations(guildId: String): List<RadioStation> = synchronized(LOCK) {
        requireGuildId(guildId)
        readStations()[guildId].orEmpty().toList()
    }

    internal fun find(guildId: String, stationId: String): RadioStation? =
        stations(guildId).firstOrNull { it.id.equals(stationId.trim(), ignoreCase = true) }

    internal suspend fun add(guildId: String, nameValue: String, urlValue: String): RadioStation {
        requireGuildId(guildId)
        val name = normalizeName(nameValue)
        val url = RadioUrlPolicy.validate(urlValue)
        return synchronized(LOCK) {
            val root = readStations().toMutableMap()
            val current = root[guildId].orEmpty()
            require(current.size < MAX_STATIONS_PER_GUILD) {
                "Had $MAX_STATIONS_PER_GUILD stesen bagi setiap server sudah dicapai."
            }
            require(current.none { it.url.equals(url, ignoreCase = true) }) {
                "URL radio itu sudah berada dalam senarai."
            }
            var id: String
            do {
                id = UUID.randomUUID().toString().replace("-", "").take(8)
            } while (current.any { it.id == id })
            val station = RadioStation(id, name, url)
            root[guildId] = current + station
            writeStations(root)
            station
        }
    }

    internal fun remove(guildId: String, stationId: String): RadioStation? = synchronized(LOCK) {
        requireGuildId(guildId)
        val root = readStations().toMutableMap()
        val current = root[guildId].orEmpty()
        val removed = current.firstOrNull { it.id.equals(stationId.trim(), ignoreCase = true) }
            ?: return@synchronized null
        val remaining = current.filterNot { it.id == removed.id }
        if (remaining.isEmpty()) root.remove(guildId) else root[guildId] = remaining
        writeStations(root)
        removed
    }

    private fun readStations(): Map<String, List<RadioStation>> {
        if (!file.baseFile.exists()) return emptyMap()
        return try {
            val raw = file.openRead().use { input ->
                val bytes = input.readBytes()
                require(bytes.size <= MAX_STORE_BYTES) { "Radio station store melebihi had saiz." }
                String(bytes, Charsets.UTF_8)
            }
            val root = JSONObject(raw)
            val guilds = root.optJSONObject("guilds") ?: JSONObject()
            buildMap {
                val keys = guilds.keys()
                while (keys.hasNext()) {
                    val guildId = keys.next()
                    if (!guildId.matches(SNOWFLAKE_PATTERN)) continue
                    val array = guilds.optJSONArray(guildId) ?: continue
                    val result = mutableListOf<RadioStation>()
                    for (index in 0 until array.length()) {
                        val item = array.optJSONObject(index) ?: continue
                        val id = item.optString("id")
                        val name = item.optString("name")
                        val url = item.optString("url")
                        if (!id.matches(STATION_ID_PATTERN) ||
                            name.isBlank() || name.length > MAX_STATION_NAME ||
                            url.isBlank() || url.length > RadioUrlPolicy.MAX_URL_LENGTH
                        ) continue
                        result += RadioStation(id, name, url)
                        if (result.size >= MAX_STATIONS_PER_GUILD) break
                    }
                    if (result.isNotEmpty()) put(guildId, result)
                }
            }
        } catch (error: Exception) {
            RuntimeEventMonitor.warning("Radio", "Stored radio stations could not be read; an empty station list was loaded.", error)
            emptyMap()
        }
    }

    private fun writeStations(stations: Map<String, List<RadioStation>>) {
        val guilds = JSONObject()
        stations.forEach { (guildId, items) ->
            val array = JSONArray()
            items.forEach { station ->
                array.put(
                    JSONObject()
                        .put("id", station.id)
                        .put("name", station.name)
                        .put("url", station.url)
                )
            }
            guilds.put(guildId, array)
        }
        val encoded = JSONObject().put("version", 1).put("guilds", guilds)
            .toString().toByteArray(Charsets.UTF_8)
        require(encoded.size <= MAX_STORE_BYTES) { "Radio station store melebihi had saiz 2 MiB." }
        var output: FileOutputStream? = null
        try {
            output = file.startWrite()
            output.write(encoded)
            output.fd.sync()
            file.finishWrite(output)
        } catch (error: Exception) {
            output?.let(file::failWrite)
            throw IllegalStateException("Tidak dapat menyimpan senarai stesen radio.", error)
        }
    }

    private fun normalizeName(value: String): String {
        val name = value.replace(Regex("[\\r\\n\\t]+"), " ")
            .replace(Regex("\\s{2,}"), " ").trim()
        require(name.isNotEmpty() && name.length <= MAX_STATION_NAME) {
            "Nama stesen mesti antara 1 hingga $MAX_STATION_NAME aksara."
        }
        require(name.none { Character.isISOControl(it) }) {
            "Nama stesen mengandungi aksara kawalan yang tidak dibenarkan."
        }
        return name
    }

    private fun requireGuildId(value: String) {
        require(value.matches(SNOWFLAKE_PATTERN)) { "Server ID tidak sah." }
    }

    private companion object {
        const val MAX_STATIONS_PER_GUILD = 30
        const val MAX_STATION_NAME = 50
        const val MAX_STORE_BYTES = 2 * 1024 * 1024
        val SNOWFLAKE_PATTERN = Regex("^[0-9]{17,20}$")
        val STATION_ID_PATTERN = Regex("^[a-fA-F0-9]{8}$")
        val LOCK = Any()
    }
}
