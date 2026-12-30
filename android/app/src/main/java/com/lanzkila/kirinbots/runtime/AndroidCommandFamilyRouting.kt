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
                "watchlist" -> LegacyCommandRoute("watchlist", leafName)
                else -> LegacyCommandRoute(rootName, leafName)
            }

            "notify" -> when (groupName) {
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
                "presence" -> LegacyCommandRoute("presence", leafName)
                else -> LegacyCommandRoute(rootName, leafName)
            }

            else -> LegacyCommandRoute(rootName, leafName)
        }
    }

    if (leafName == null) return LegacyCommandRoute(rootName)

    return when (rootName) {
        "music", "moderation", "server", "community" ->
            LegacyCommandRoute(leafName)
        "anilist" -> LegacyCommandRoute(
            when (leafName) {
                "airing" -> "animeairing"
                "character" -> "character"
                "seiyuu" -> "seiyuu"
                "random" -> "animerandom"
                "countdown" -> "countdown"
                "compare" -> "animecompare"
                else -> "anilist"
            },
            if (leafName in setOf(
                "setchannel", "removechannel", "add", "remove", "list", "clear", "test",
                "setrole", "removerole", "follow", "unfollow", "mylist", "seasonal",
                "schedule", "studio", "manga", "staff", "trending"
            )) leafName else null
        )
        "notify" -> if (leafName in setOf("add", "list", "remove")) {
            LegacyCommandRoute("notify", leafName)
        } else {
            LegacyCommandRoute(leafName)
        }
        "bot" -> if (leafName in setOf("diagnostics", "cleanup", "cache", "reload")) {
            LegacyCommandRoute("bot", leafName)
        } else {
            LegacyCommandRoute(leafName)
        }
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
