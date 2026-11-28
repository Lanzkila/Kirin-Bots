pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
    resolutionStrategy {
        eachPlugin {
            if (requested.id.id == "org.jetbrains.kotlin.plugin.compose") {
                useModule("org.jetbrains.kotlin:compose-compiler-gradle-plugin:${requested.version}")
            }
        }
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
        // Kord snapshot containing the nullable Discord channel application_id fix.
        maven("https://repo.kordex.dev/mirror")
        maven("https://snapshots.kord.dev")
        // Koe is published by the Lavalink Maven repository.
        maven("https://maven.lavalink.dev/releases")
    }
}

rootProject.name = "KirinBotsAndroid"
include(":app")
