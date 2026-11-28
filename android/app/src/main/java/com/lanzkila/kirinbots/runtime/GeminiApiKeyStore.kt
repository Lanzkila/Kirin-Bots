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

/** Stores the optional Gemini API key encrypted with Android Keystore AES/GCM. */
class GeminiApiKeyStore(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences("kirinbots_gemini_api", Context.MODE_PRIVATE)
    private val keyAlias = "KirinBots.GeminiApiKey.v1"

    fun hasKey(): Boolean = readKey() != null

    fun saveKey(value: String) {
        val key = value.trim()
        require(key.length in 20..512) { "Gemini API key format is invalid." }
        preferences.edit().putString(KEY_VALUE, encrypt(key)).apply()
    }

    fun readKey(): String? = preferences.getString(KEY_VALUE, null)?.let { encrypted ->
        runCatching { decrypt(encrypted) }.getOrNull()
    }

    fun clear() {
        preferences.edit().remove(KEY_VALUE).apply()
    }

    private fun encryptionKey(): SecretKey {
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
        cipher.init(Cipher.ENCRYPT_MODE, encryptionKey())
        return Base64.encodeToString(cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP)
    }

    private fun decrypt(value: String): String {
        val bytes = Base64.decode(value, Base64.NO_WRAP)
        require(bytes.size > IV_BYTES) { "Stored Gemini API key is invalid." }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(
            Cipher.DECRYPT_MODE,
            encryptionKey(),
            GCMParameterSpec(TAG_BITS, bytes.copyOfRange(0, IV_BYTES))
        )
        return String(cipher.doFinal(bytes.copyOfRange(IV_BYTES, bytes.size)), Charsets.UTF_8)
    }

    private companion object {
        const val KEY_VALUE = "gemini_api_key_encrypted"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
    }
}
