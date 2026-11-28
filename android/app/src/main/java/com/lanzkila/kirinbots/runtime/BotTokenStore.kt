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

/**
 * Stores the one Discord bot token encrypted with an Android Keystore key.
 * The token is never placed in a Service Intent or log.
 */
class BotTokenStore(context: Context) {
    private val preferences = context.applicationContext
        .getSharedPreferences("kirinbots_local_bot", Context.MODE_PRIVATE)
    private val keyAlias = "KirinBots.DiscordToken.v1"

    fun hasToken(): Boolean = readToken() != null

    fun saveToken(token: String) {
        val normalized = token.trim()
        require(normalized.isNotEmpty()) { "Discord bot token cannot be empty." }
        require(normalized.length <= 512) { "Discord bot token is too long." }
        preferences.edit()
            .putString(KEY_TOKEN, encrypt(normalized))
            .apply()
    }

    fun readToken(): String? {
        val encrypted = preferences.getString(KEY_TOKEN, null) ?: return null
        return runCatching { decrypt(encrypted) }.getOrNull()
    }

    fun clear() {
        preferences.edit().remove(KEY_TOKEN).apply()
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
        require(bytes.size > GCM_IV_BYTES) { "Stored bot token is invalid." }
        val iv = bytes.copyOfRange(0, GCM_IV_BYTES)
        val ciphertext = bytes.copyOfRange(GCM_IV_BYTES, bytes.size)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(
            Cipher.DECRYPT_MODE,
            getOrCreateKey(),
            GCMParameterSpec(GCM_TAG_BITS, iv)
        )
        return String(cipher.doFinal(ciphertext), Charsets.UTF_8)
    }

    private companion object {
        const val KEY_TOKEN = "discord_token_encrypted"
        const val GCM_IV_BYTES = 12
        const val GCM_TAG_BITS = 128
    }
}
