package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.net.Uri
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties

/** Keeps the Cloud Sync URL and bearer key local; the key is encrypted with Android Keystore. */
class MalNewsSyncConfigStore(context: Context) {
    private val preferences = context.applicationContext
        .getSharedPreferences("kirinbots_mal_news_sync", Context.MODE_PRIVATE)
    private val keyAlias = "KirinBots.MalNewsSync.v1"

    fun endpoint(): String? = preferences.getString(KEY_ENDPOINT, null)

    fun token(): String? = preferences.getString(KEY_TOKEN, null)?.let { encrypted ->
        runCatching { decrypt(encrypted) }.getOrNull()
    }

    fun isEnabled(): Boolean = preferences.getBoolean(KEY_ENABLED, true)

    fun setEnabled(enabled: Boolean) {
        preferences.edit().putBoolean(KEY_ENABLED, enabled).apply()
    }

    fun save(endpoint: String, token: String) {
        val normalizedUrl = endpoint.trim().trimEnd('/')
        val uri = Uri.parse(normalizedUrl)
        require(uri.scheme == "https" && !uri.host.isNullOrBlank() &&
            uri.query == null && uri.fragment == null &&
            (uri.path.isNullOrBlank() || uri.path == "/")
        ) { "Masukkan URL HTTPS Cloudflare Worker tanpa /v1." }
        val normalizedToken = token.trim()
        require(normalizedToken.length in 32..256) { "Sync token mesti mengandungi sekurang-kurangnya 32 aksara." }
        preferences.edit()
            .putString(KEY_ENDPOINT, normalizedUrl)
            .putString(KEY_TOKEN, encrypt(normalizedToken))
            .apply()
    }

    fun clear() {
        preferences.edit().remove(KEY_ENDPOINT).remove(KEY_TOKEN).apply()
    }

    fun isConfigured(): Boolean {
        val url = endpoint().orEmpty()
        val key = token().orEmpty()
        if (url.isBlank() && key.isBlank()) return false
        require(url.isNotBlank() && key.isNotBlank()) {
            "Cloud Sync memerlukan Worker URL dan sync token."
        }
        return true
    }

    private fun getOrCreateKey(): SecretKey {
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (keyStore.getKey(keyAlias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                keyAlias,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return generator.generateKey()
    }

    private fun encrypt(value: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val encrypted = cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(cipher.iv + encrypted, Base64.NO_WRAP)
    }

    private fun decrypt(value: String): String {
        val bytes = Base64.decode(value, Base64.NO_WRAP)
        require(bytes.size > 12) { "Encrypted sync token is invalid." }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(128, bytes.copyOfRange(0, 12)))
        return cipher.doFinal(bytes.copyOfRange(12, bytes.size)).toString(Charsets.UTF_8)
    }

    private companion object {
        const val KEY_ENDPOINT = "endpoint"
        const val KEY_TOKEN = "token"
        const val KEY_ENABLED = "auto_sync_enabled"
    }
}
