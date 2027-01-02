package com.lanzkila.kirinbots.runtime.feeds.shared

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.ByteArrayOutputStream
import java.net.Inet4Address
import java.net.Inet6Address
import java.net.InetAddress
import java.net.URI
import java.util.Locale
import java.util.concurrent.TimeUnit

data class PublicHttpPage(val body: String, val finalUrl: String)

class PublicHttpsClient {
    private val http = OkHttpClient.Builder()
        .callTimeout(20, TimeUnit.SECONDS)
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    suspend fun getText(
        value: String,
        accept: String = "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
        userAgent: String = "KirinBots-Android/0.9 (public feed reader)"
    ): PublicHttpPage = withContext(Dispatchers.IO) {
        var current = validatePublicHttps(value)
        repeat(MAX_REDIRECTS + 1) { redirect ->
            validateResolvedHost(URI(current).host)
            val request = Request.Builder()
                .url(current)
                .header("Accept", accept)
                .header("User-Agent", userAgent)
                .get()
                .build()
            http.newCall(request).execute().use { response ->
                if (response.code in REDIRECT_CODES) {
                    val location = response.header("Location")
                        ?: throw IllegalArgumentException("Redirect feed tidak mempunyai destinasi.")
                    if (redirect >= MAX_REDIRECTS) {
                        throw IllegalArgumentException("Feed mempunyai terlalu banyak redirect.")
                    }
                    val next = runCatching { URI(current).resolve(location).toString() }.getOrNull()
                        ?: throw IllegalArgumentException("Destinasi redirect feed tidak sah.")
                    current = validatePublicHttps(next)
                    validateResolvedHost(URI(current).host)
                    return@use
                }
                if (!response.isSuccessful) {
                    throw IllegalStateException("Feed HTTP ${response.code}.")
                }
                val body = response.body ?: throw IllegalStateException("Feed tidak mempunyai kandungan.")
                if (body.contentLength() > MAX_BODY_BYTES) {
                    throw IllegalStateException("Feed terlalu besar untuk diproses.")
                }
                val output = ByteArrayOutputStream()
                body.byteStream().use { input ->
                    val buffer = ByteArray(8192)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        if (output.size() + count > MAX_BODY_BYTES) {
                            throw IllegalStateException("Feed melebihi had saiz 2 MB.")
                        }
                        output.write(buffer, 0, count)
                    }
                }
                return@withContext PublicHttpPage(output.toString(Charsets.UTF_8.name()), response.request.url.toString())
            }
        }
        throw IllegalStateException("Feed tidak dapat dibaca selepas redirect.")
    }

    private fun validateResolvedHost(hostValue: String?) {
        val host = hostValue?.lowercase(Locale.ROOT)?.trimEnd('.')
            ?: throw IllegalArgumentException("Host URL tidak sah.")
        require(!host.endsWith(".localhost") && !host.endsWith(".local") &&
            !host.endsWith(".internal") && !host.endsWith(".lan") &&
            !host.endsWith(".home") && !host.endsWith(".test") &&
            host != "localhost") {
            "URL feed tidak boleh menuju host tempatan."
        }
        require(!host.startsWith("[") && !host.matches(Regex("^[0-9.]+$"))) {
            "URL feed mesti menggunakan nama domain awam."
        }
        val addresses = try {
            InetAddress.getAllByName(host).toList()
        } catch (_: Exception) {
            throw IllegalArgumentException("Domain feed tidak dapat diselesaikan.")
        }
        require(addresses.isNotEmpty() && addresses.all(::isPublicAddress)) {
            "URL feed menuju alamat rangkaian peribadi atau terpelihara."
        }
    }

    private fun isPublicAddress(address: InetAddress): Boolean {
        if (address.isAnyLocalAddress || address.isLoopbackAddress || address.isLinkLocalAddress ||
            address.isSiteLocalAddress || address.isMulticastAddress
        ) return false

        val bytes = address.address.map { it.toInt() and 0xff }
        if (address is Inet4Address && bytes.size == 4) {
            val (a, b, c) = bytes
            if (a == 0 || a == 10 || a == 127 || a >= 224 ||
                (a == 100 && b in 64..127) ||
                (a == 169 && b == 254) ||
                (a == 172 && b in 16..31) ||
                (a == 192 && b == 168) ||
                (a == 192 && b == 0 && c in setOf(0, 2)) ||
                (a == 192 && b == 88 && c == 99) ||
                (a == 198 && b in 18..19) ||
                (a == 198 && b == 51 && c == 100) ||
                (a == 203 && b == 0 && c == 113)
            ) return false
        }
        if (address is Inet6Address && bytes.size == 16) {
            val first = bytes[0]
            if ((first and 0xfe) == 0xfc || (first == 0xfe && (bytes[1] and 0xc0) == 0x80) ||
                first == 0xff || address.isIPv4CompatibleAddress
            ) return false
            if (bytes.take(10).all { it == 0 } && bytes[10] == 0xff && bytes[11] == 0xff) {
                val ipv4 = InetAddress.getByAddress(bytes.takeLast(4).map { it.toByte() }.toByteArray())
                return isPublicAddress(ipv4)
            }
        }
        return true
    }

    companion object {
        private const val MAX_REDIRECTS = 5
        private const val MAX_BODY_BYTES = 2 * 1024 * 1024
        private val REDIRECT_CODES = setOf(301, 302, 303, 307, 308)

        fun validatePublicHttps(value: String): String {
            require(value.length in 1..2048) { "URL mesti mengandungi 1 hingga 2048 aksara." }
            val uri = runCatching { URI(value.trim()) }.getOrNull()
                ?: throw IllegalArgumentException("URL feed tidak sah.")
            val host = uri.host?.lowercase(Locale.ROOT)?.trimEnd('.')
            require(uri.scheme.equals("https", true) && !host.isNullOrBlank() &&
                uri.rawUserInfo == null && uri.port == -1 && uri.fragment == null
            ) {
                "URL feed mesti HTTPS, tanpa credentials, port khusus atau fragment."
            }
            require(!host.startsWith("[") && !host.matches(Regex("^[0-9.]+$"))) {
                "URL feed mesti menggunakan nama domain awam."
            }
            return uri.toASCIIString()
        }

        fun safeLink(value: String?): String? {
            if (value.isNullOrBlank() || value.length > 2048) return null
            val uri = runCatching { URI(value.trim()) }.getOrNull() ?: return null
            if (!uri.scheme.equals("https", true) || uri.host.isNullOrBlank() ||
                uri.rawUserInfo != null || uri.port != -1 || uri.fragment != null
            ) return null
            val host = uri.host.lowercase(Locale.ROOT).trimEnd('.')
            if (host == "localhost" ||
                listOf(".localhost", ".local", ".localdomain", ".internal", ".lan", ".home", ".test").any(host::endsWith) ||
                host.matches(Regex("^[0-9.]+$")) || host.contains(":") || host.startsWith("[")
            ) return null
            return runCatching { uri.toASCIIString() }.getOrNull()
        }
    }
}
