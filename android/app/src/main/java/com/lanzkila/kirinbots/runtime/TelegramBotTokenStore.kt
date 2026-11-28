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

/** Stores the Telegram integration token separately from the Discord bot token. */
class TelegramBotTokenStore(context: Context) {
    private val preferences = context.applicationContext
        .getSharedPreferences("kirinbots_telegram_integration", Context.MODE_PRIVATE)
    private val keyAlias = "KirinBots.TelegramBotToken.v1"

    fun hasToken(): Boolean = readToken() != null

    fun saveToken(token: String) {
        val value = token.trim()
        require(TOKEN_PATTERN.matches(value)) { "Telegram bot token format is invalid." }
        preferences.edit().putString(KEY_TOKEN, encrypt(value)).apply()
    }

    fun readToken(): String? {
        val encrypted = preferences.getString(KEY_TOKEN, null) ?: return null
        return runCatching { decrypt(encrypted) }.getOrNull()
    }

    fun clear() {
        preferences.edit().remove(KEY_TOKEN).apply()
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
        return Base64.encodeToString(cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP)
    }

    private fun decrypt(value: String): String {
        val bytes = Base64.decode(value, Base64.NO_WRAP)
        require(bytes.size > IV_BYTES) { "Stored Telegram token is invalid." }
        val iv = bytes.copyOfRange(0, IV_BYTES)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(TAG_BITS, iv))
        return String(cipher.doFinal(bytes.copyOfRange(IV_BYTES, bytes.size)), Charsets.UTF_8)
    }

    private companion object {
        const val KEY_TOKEN = "telegram_token_encrypted"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
        val TOKEN_PATTERN = Regex("^[0-9]{5,15}:[A-Za-z0-9_-]{20,}$")
    }
}
