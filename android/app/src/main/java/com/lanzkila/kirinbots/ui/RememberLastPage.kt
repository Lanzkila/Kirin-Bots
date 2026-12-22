package com.lanzkila.kirinbots.ui

import android.content.Context

/**
 * Stores navigation history that should survive leaving a screen or restarting the app.
 *
 * This is deliberately an internal behavior, not a user-facing Settings preference.
 */
internal class RememberLastPage(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences(
        PREFERENCES_NAME,
        Context.MODE_PRIVATE
    )

    fun restore(key: String, allowedValues: Set<String>, fallback: String): String =
        RememberLastPagePolicy.restore(
            preferences.getString(key, null),
            allowedValues,
            fallback
        )

    fun restoreOptional(key: String, allowedValues: Set<String>): String? =
        RememberLastPagePolicy.restoreOptional(
            preferences.getString(key, null),
            allowedValues
        )

    fun save(key: String, value: String) {
        require(key.isNotBlank()) { "Navigation preference key must not be blank." }
        require(value.isNotBlank()) { "Navigation preference value must not be blank." }
        preferences.edit().putString(key, value).apply()
    }

    fun saveOptional(key: String, value: String?) {
        require(key.isNotBlank()) { "Navigation preference key must not be blank." }
        val editor = preferences.edit()
        if (value.isNullOrBlank()) {
            editor.remove(key)
        } else {
            editor.putString(key, value)
        }
        editor.apply()
    }

    companion object {
        private const val PREFERENCES_NAME = "kirinbots_navigation"

        const val KEY_CURRENT_PAGE = "current_page"
        const val KEY_PAGE_BEFORE_SETTINGS = "page_before_settings"
        const val KEY_PAGE_BEFORE_PRESENCE = "page_before_presence"
        const val KEY_SETTINGS_DESTINATION = "settings_destination"
        const val KEY_SETTINGS_PARENT = "settings_parent"
        const val KEY_ENGINE_UPDATES_SECTION = "engine_updates_section"
        const val COLLAPSED_VALUE = "NONE"
    }
}

internal object RememberLastPagePolicy {
    fun restore(
        savedValue: String?,
        allowedValues: Set<String>,
        fallback: String
    ): String {
        require(fallback in allowedValues) { "Fallback must be an allowed navigation value." }
        return savedValue?.takeIf { it.isNotBlank() && it in allowedValues } ?: fallback
    }

    fun restoreOptional(
        savedValue: String?,
        allowedValues: Set<String>
    ): String? = savedValue?.takeIf { it.isNotBlank() && it in allowedValues }
}
