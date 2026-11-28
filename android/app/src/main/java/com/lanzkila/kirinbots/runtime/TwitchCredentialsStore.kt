package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class TwitchApiCredentials(val clientId: String, val clientSecret: String)

/** Keeps Twitch app credentials encrypted and separate from Discord and Telegram tokens. */
class TwitchCredentialsStore(context: Context) {
    private val preferences = context.applicationContext
        .getSharedPreferences("kirinbots_twitch_api", Context.MODE_PRIVATE)
    private val keyAlias = "KirinBots.TwitchCredentials.v1"

    fun hasCredentials(): Boolean = readCredentials() != null

    fun saveCredentials(clientId: String, clientSecret: String) {
        val id = clientId.trim()
        val secret = clientSecret.trim()
        require(CLIENT_ID_PATTERN.matches(id)) { "Twitch Client ID format is invalid." }
        require(CLIENT_SECRET_PATTERN.matches(secret)) { "Twitch Client Secret format is invalid." }
        preferences.edit().putString(KEY_CREDENTIALS, encrypt(id + "\n" + secret)).apply()
    }

    fun readCredentials(): TwitchApiCredentials? {
        val encrypted = preferences.getString(KEY_CREDENTIALS, null) ?: return null
        return runCatching {
            val parts = decrypt(encrypted).split("\n", limit = 2)
            require(parts.size == 2 && CLIENT_ID_PATTERN.matches(parts[0]) &&
                CLIENT_SECRET_PATTERN.matches(parts[1]))
            TwitchApiCredentials(parts[0], parts[1])
        }.getOrNull()
    }

    fun clear() {
        preferences.edit().remove(KEY_CREDENTIALS).apply()
    }

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(keyAlias, null) as? SecretKey)?.let { return it }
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
        cipher.init(Cipher.ENCRYPT_MODE, key())
        return Base64.encodeToString(
            cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8)),
            Base64.NO_WRAP
        )
    }

    private fun decrypt(value: String): String {
        val bytes = Base64.decode(value, Base64.NO_WRAP)
        require(bytes.size > IV_BYTES) { "Stored Twitch credentials are invalid." }
        val iv = bytes.copyOfRange(0, IV_BYTES)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(TAG_BITS, iv))
        return String(cipher.doFinal(bytes.copyOfRange(IV_BYTES, bytes.size)), Charsets.UTF_8)
    }

    private companion object {
        const val KEY_CREDENTIALS = "twitch_credentials_encrypted"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
        val CLIENT_ID_PATTERN = Regex("^[A-Za-z0-9]{10,100}$")
        val CLIENT_SECRET_PATTERN = Regex("^[A-Za-z0-9_-]{20,200}$")
    }
}
