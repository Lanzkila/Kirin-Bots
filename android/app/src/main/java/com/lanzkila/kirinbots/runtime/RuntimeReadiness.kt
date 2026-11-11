package com.lanzkila.kirinbots.runtime

/**
 * Central compatibility contract for the Android runtime integration.
 *
 * These values deliberately report the engine as unavailable until a compatible
 * Node.js Android build and its native dependencies are packaged and tested.
 */
object RuntimeReadiness {
    const val MIN_ANDROID_API = 29
    const val REQUIRED_NODE_VERSION = "22.12.0"
    const val NODE_RUNTIME_BUNDLED = false
}
