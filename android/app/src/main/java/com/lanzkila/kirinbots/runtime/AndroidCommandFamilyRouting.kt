package com.lanzkila.kirinbots.runtime

import dev.kord.core.entity.interaction.GroupCommand
import dev.kord.core.entity.interaction.InteractionCommand
import dev.kord.core.entity.interaction.SubCommand

internal data class LegacyCommandRoute(
    val rootName: String,
    val subCommandName: String? = null
)

/** Translate the unified Android family path to the legacy handler route. */
internal fun resolveLegacyFamilyRoute(
    rootName: String,
    groupName: String? = null,
    leafName: String? = null
): LegacyCommandRoute {
    if (groupName != null) {
        return when (rootName) {
            "music" -> when (groupName) {
                "settings" -> LegacyCommandRoute(
                    if (leafName in PREFIX_SETTINGS) "prefix" else "musicconfig",
                    leafName
                )
                "dj", "playlist", "favorites", "equalizer", "radio" ->
                    LegacyCommandRoute(groupName, leafName)
                "stats" -> LegacyCommandRoute(
                    when (leafName) {
                        "mine" -> "mystats"
                        "server" -> "musicstats"
                        else -> leafName ?: "musicstats"
                    }
                )
                "shortcuts" -> LegacyCommandRoute(leafName ?: "play")
                else -> LegacyCommandRoute(rootName, leafName)
            }

            "anilist" -> when (groupName) {
                "feed" -> LegacyCommandRoute("anilist", leafName)
                "anime" -> LegacyCommandRoute(
                    when (leafName) {
                        "search" -> "anime"
                        "compare" -> "animecompare"
                        "random" -> "animerandom"
                        "airing" -> "animeairing"
                        else -> leafName ?: "anime"
                    }
                )
                "watchlist" -> LegacyCommandRoute("watchlist", leafName)
                else -> LegacyCommandRoute(rootName, leafName)
            }

            "notify" -> when (groupName) {
                "rss" -> LegacyCommandRoute("notify", leafName)
                "quiet", "malnews", "social", "telegram" -> LegacyCommandRoute(groupName, leafName)
                else -> LegacyCommandRoute(rootName, leafName)
            }

            "moderation" -> if (groupName == "caseadmin") {
                LegacyCommandRoute("caseadmin", leafName)
            } else {
                LegacyCommandRoute(rootName, leafName)
            }

            "server" -> if (groupName == "config") {
                LegacyCommandRoute("config", leafName)
            } else {
                LegacyCommandRoute(rootName, leafName)
            }

            "community" -> if (groupName == "suggestconfig" || groupName == "ticket") {
                LegacyCommandRoute(groupName, leafName)
            } else {
                LegacyCommandRoute(rootName, leafName)
            }

            "bot" -> when (groupName) {
                "tools" -> LegacyCommandRoute("bot", leafName)
                "presence" -> LegacyCommandRoute("presence", leafName)
                else -> LegacyCommandRoute(rootName, leafName)
            }

            else -> LegacyCommandRoute(rootName, leafName)
        }
    }

    if (leafName == null) return LegacyCommandRoute(rootName)

    return when (rootName) {
        "music", "moderation", "server", "community", "bot" ->
            LegacyCommandRoute(leafName)
        "video" -> LegacyCommandRoute(
            when (leafName) {
                "watch" -> "video"
                "youtube" -> "yt"
                else -> leafName
            }
        )
        "notify" -> LegacyCommandRoute(leafName)
        else -> LegacyCommandRoute(rootName, leafName)
    }
}

internal fun InteractionCommand.legacyFamilyRoute(): LegacyCommandRoute = when (this) {
    is GroupCommand -> resolveLegacyFamilyRoute(rootName, groupName, name)
    is SubCommand -> resolveLegacyFamilyRoute(rootName, leafName = name)
    else -> resolveLegacyFamilyRoute(rootName)
}

internal fun InteractionCommand.legacyFamilyRootName(): String = legacyFamilyRoute().rootName

internal fun InteractionCommand.legacyFamilySubCommandName(): String? =
    legacyFamilyRoute().subCommandName

private val PREFIX_SETTINGS = setOf("show", "set", "reset")
