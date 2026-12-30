package com.lanzkila.kirinbots.runtime

import dev.kord.common.entity.ApplicationCommandOption
import dev.kord.common.entity.ApplicationCommandOptionType
import dev.kord.common.entity.ApplicationCommandType
import dev.kord.common.entity.Snowflake
import dev.kord.common.entity.optional.Optional
import dev.kord.common.entity.optional.orEmpty
import dev.kord.core.Kord
import dev.kord.core.entity.application.ChatInputCommandCommand
import dev.kord.common.entity.DiscordApplicationCommand
import dev.kord.rest.json.request.ApplicationCommandCreateRequest
import dev.kord.rest.json.request.ApplicationCommandModifyRequest

/**
 * Reparents the already-registered Android slash commands into the shared feature-family
 * layout. Existing option definitions are copied from Discord's command payload, retaining argument
 * constraints, choices and channel types. Existing handler permission checks remain in place.
 */
internal object AndroidCommandFamilies {
    private data class FamilySpec(
        val name: String,
        val description: String,
        val directChildren: Set<String>,
        val groupChildren: Map<String, Set<String>>,
        val sourceNames: Set<String>,
        val build: (Map<String, DiscordApplicationCommand>) -> List<ApplicationCommandOption>
    ) {
        val childNames: Set<String> = directChildren + groupChildren.keys
    }

    private fun leaf(
        source: DiscordApplicationCommand,
        name: String = source.name
    ): ApplicationCommandOption = ApplicationCommandOption(
        type = ApplicationCommandOptionType.SubCommand,
        name = name,
        description = source.description?.takeIf(String::isNotBlank) ?: "Jalankan arahan ${source.name}.",
        options = source.options
    )

    private fun group(
        name: String,
        description: String,
        children: List<ApplicationCommandOption>
    ): ApplicationCommandOption = ApplicationCommandOption(
        type = ApplicationCommandOptionType.SubCommandGroup,
        name = name,
        description = description,
        options = Optional.Value(children)
    )

    private fun sourceGroup(
        sources: Map<String, DiscordApplicationCommand>,
        sourceName: String,
        groupName: String = sourceName,
        description: String
    ): ApplicationCommandOption {
        val command = sources[sourceName]
            ?: error("Missing legacy slash command '/$sourceName' while building Android command families.")
        val children = command.options.orEmpty()
        require(children.isNotEmpty()) { "Legacy slash command '/$sourceName' has no subcommands to move." }
        return group(groupName, description, children)
    }

    private fun sourceChildren(
        sources: Map<String, DiscordApplicationCommand>,
        sourceName: String
    ): List<ApplicationCommandOption> {
        val command = sources[sourceName]
            ?: error("Missing legacy slash command '/$sourceName' while building Android command families.")
        val children = command.options.orEmpty()
        require(children.isNotEmpty()) { "Legacy slash command '/$sourceName' has no subcommands to move." }
        require(children.all { it.type == ApplicationCommandOptionType.SubCommand }) {
            "Legacy slash command '/$sourceName' contains an unsupported nested group."
        }
        return children
    }

    private fun mergedGroup(
        sources: Map<String, DiscordApplicationCommand>,
        groupName: String,
        description: String,
        sourceNames: List<String>
    ): ApplicationCommandOption {
        val children = sourceNames.flatMap { sourceName ->
            val source = sources[sourceName]
                ?: error("Missing legacy slash command '/$sourceName' while merging Android settings.")
            source.options.orEmpty()
        }
        require(children.isNotEmpty()) { "Merged command group '$groupName' has no children." }
        return group(groupName, description, children)
    }

    private fun simple(
        sources: Map<String, DiscordApplicationCommand>,
        sourceName: String,
        childName: String = sourceName
    ): ApplicationCommandOption {
        val source = sources[sourceName]
            ?: error("Missing legacy slash command '/$sourceName' while building Android command families.")
        return leaf(source, childName)
    }

    private val families = listOf(
        FamilySpec(
            name = "music",
            description = "Player muzik, queue, playlist, radio dan tetapan audio",
            directChildren = setOf(
                "play", "join", "pause", "resume", "skip", "stop", "queue", "nowplaying",
                "lyrics", "loop", "back", "shuffle", "autoplay", "volume", "voteskip",
                "karaoke", "history"
            ),
            groupChildren = mapOf(
                "settings" to setOf(
                    "show", "set", "reset", "requestchannel", "removechannel", "247",
                    "voteskip", "filter", "skin", "status", "resume"
                ),
                "dj" to setOf("mode", "role", "removerole", "idle", "status"),
                "playlist" to setOf("save", "load", "delete", "list"),
                "favorites" to setOf("toggle", "list"),
                "equalizer" to setOf("set", "preset", "reset", "status"),
                "radio" to setOf("list", "play", "nowplaying", "reconnect", "stop", "add", "remove"),
                "stats" to setOf("mine", "server"),
                "shortcuts" to setOf("j", "p", "u", "r", "k", "s", "q", "l", "n")
            ),
            sourceNames = setOf(
                "play", "join", "pause", "resume", "skip", "stop", "queue", "nowplaying",
                "lyrics", "loop", "back", "shuffle", "autoplay", "volume", "voteskip",
                "prefix", "musicconfig", "dj", "playlist", "favorites", "equalizer",
                "karaoke", "history", "mystats", "musicstats", "j", "p", "u", "r", "k",
                "s", "q", "l", "n", "radio"
            )
        ) { src ->
            listOf(
                "play", "join", "pause", "resume", "skip", "stop", "queue", "nowplaying",
                "lyrics", "loop", "back", "shuffle", "autoplay", "volume", "voteskip",
                "karaoke", "history"
            ).map { simple(src, it) } + listOf(
                mergedGroup(src, "settings", "Tetapan prefix dan player muzik", listOf("prefix", "musicconfig")),
                sourceGroup(src, "dj", description = "Tetapan DJ"),
                sourceGroup(src, "playlist", description = "Urus playlist muzik"),
                sourceGroup(src, "favorites", description = "Urus lagu kegemaran"),
                sourceGroup(src, "equalizer", description = "Tetapan equalizer audio"),
                sourceGroup(src, "radio", description = "Urus stesen radio internet"),
                group("stats", "Statistik muzik", listOf(
                    simple(src, "mystats", "mine"),
                    simple(src, "musicstats", "server")
                )),
                group("shortcuts", "Alias ringkas player muzik", listOf(
                    "j", "p", "u", "r", "k", "s", "q", "l", "n"
                ).map { simple(src, it) })
            )
        },
        FamilySpec(
            name = "video",
            description = "Maklumat video dan preview YouTube",
            directChildren = setOf("watch", "youtube"),
            groupChildren = emptyMap(),
            sourceNames = setOf("video", "yt")
        ) { src -> listOf(simple(src, "video", "watch"), simple(src, "yt", "youtube")) },
        FamilySpec(
            name = "anilist",
            description = "Carian anime, manga, watak, staff dan AniList",
            directChildren = emptySet(),
            groupChildren = mapOf(
                "feed" to setOf(
                    "setchannel", "removechannel", "add", "remove", "list", "clear", "test",
                    "setrole", "removerole", "follow", "unfollow", "mylist", "seasonal",
                    "schedule", "studio", "manga", "staff", "trending"
                ),
                "anime" to setOf("search", "compare", "countdown", "character", "seiyuu", "random", "airing"),
                "watchlist" to setOf("add", "remove", "status", "list")
            ),
            sourceNames = setOf(
                "anilist", "anime", "animecompare", "countdown", "character", "seiyuu",
                "animerandom", "animeairing", "watchlist"
            )
        ) { src ->
            listOf(
                sourceGroup(src, "anilist", "feed", "Pengurusan feed dan subscription AniList"),
                group("anime", "Carian dan maklumat anime", listOf(
                    simple(src, "anime", "search"),
                    simple(src, "animecompare", "compare"),
                    simple(src, "countdown"),
                    simple(src, "character"),
                    simple(src, "seiyuu"),
                    simple(src, "animerandom", "random"),
                    simple(src, "animeairing", "airing")
                )),
                sourceGroup(src, "watchlist", description = "Watchlist AniList peribadi")
            )
        },
        FamilySpec(
            name = "notify",
            description = "Feed, MAL News, Social, Telegram dan notifikasi",
            directChildren = setOf("notiftest", "sources"),
            groupChildren = mapOf(
                "rss" to setOf("add", "list", "remove"),
                "quiet" to setOf("status", "set", "off", "flush"),
                "malnews" to setOf("setchannel", "removechannel", "setrole", "removerole", "status", "test"),
                "social" to setOf("add", "list", "remove", "test"),
                "telegram" to setOf("add", "list", "remove", "test", "discover", "status")
            ),
            sourceNames = setOf("notify", "quiet", "notiftest", "sources", "malnews", "social", "telegram")
        ) { src ->
            listOf(
                sourceGroup(src, "notify", "rss", "Urus sumber RSS dan RSSHub"),
                sourceGroup(src, "quiet", description = "Tetapan waktu senyap"),
                sourceGroup(src, "malnews", description = "Feed berita MyAnimeList"),
                sourceGroup(src, "social", description = "Feed YouTube, Twitch dan GitHub"),
                sourceGroup(src, "telegram", description = "Bridge Telegram ke Discord"),
                simple(src, "notiftest"),
                simple(src, "sources")
            )
        },
        FamilySpec(
            name = "moderation",
            description = "Moderation, AutoMod dan temporary roles",
            directChildren = setOf(
                "warn", "warnings", "clearwarnings", "timeout", "kick", "ban", "unban",
                "case", "cases", "purge", "lock", "unlock", "slowmode", "automod", "temprole"
            ),
            groupChildren = mapOf("caseadmin" to setOf("delete")),
            sourceNames = setOf(
                "warn", "warnings", "clearwarnings", "timeout", "kick", "ban", "unban",
                "case", "cases", "purge", "lock", "unlock", "slowmode", "automod",
                "temprole", "caseadmin"
            )
        ) { src ->
            listOf(
                "warn", "warnings", "clearwarnings", "timeout", "kick", "ban", "unban",
                "case", "cases", "purge", "lock", "unlock", "slowmode", "automod", "temprole"
            ).map { simple(src, it) } + listOf(
                sourceGroup(src, "caseadmin", description = "Pentadbiran moderation case")
            )
        },
        FamilySpec(
            name = "server",
            description = "Konfigurasi server, AI, leveling dan statistik",
            directChildren = setOf(
                "setup", "ai", "setaichannel", "settempvoice", "serverstats", "avatar",
                "rank", "leaderboard", "reminder", "levelrewards", "userinfo", "serverinfo"
            ),
            groupChildren = mapOf("config" to setOf("export", "import")),
            sourceNames = setOf(
                "setup", "ai", "setaichannel", "settempvoice", "serverstats", "avatar",
                "rank", "leaderboard", "reminder", "levelrewards", "userinfo", "serverinfo", "config"
            )
        ) { src ->
            listOf(
                "setup", "ai", "setaichannel", "settempvoice", "serverstats", "avatar",
                "rank", "leaderboard", "reminder", "levelrewards", "userinfo", "serverinfo"
            ).map { simple(src, it) } + listOf(
                sourceGroup(src, "config", description = "Import dan export konfigurasi server")
            )
        },
        FamilySpec(
            name = "community",
            description = "Suggestion dan sistem ticket komuniti",
            directChildren = setOf("suggest", "suggeststatus"),
            groupChildren = mapOf(
                "suggestconfig" to setOf("setchannel", "removechannel"),
                "ticket" to setOf("panel", "close")
            ),
            sourceNames = setOf("suggest", "suggeststatus", "suggestconfig", "ticket")
        ) { src ->
            listOf(
                simple(src, "suggest"),
                simple(src, "suggeststatus"),
                sourceGroup(src, "suggestconfig", description = "Tetapan sistem suggestion"),
                sourceGroup(src, "ticket", description = "Sistem ticket dan support")
            )
        },
        FamilySpec(
            name = "bot",
            description = "Bantuan, status dan pengurusan Kirin Bot",
            directChildren = setOf("ping", "help", "owner", "status", "changelog", "backup"),
            groupChildren = mapOf(
                "tools" to setOf("diagnostics", "cleanup", "cache", "reload"),
                "presence" to setOf("set", "auto", "status", "reset")
            ),
            sourceNames = setOf("bot", "ping", "help", "owner", "status", "changelog", "backup", "presence")
        ) { src ->
            listOf(
                simple(src, "ping"),
                simple(src, "help"),
                simple(src, "owner"),
                simple(src, "status"),
                simple(src, "changelog"),
                simple(src, "backup"),
                sourceGroup(src, "bot", "tools", "Tools diagnostik dan maintenance bot"),
                sourceGroup(src, "presence", description = "Kawalan Discord Activity global")
            )
        }
    )

    private val familyNames = families.map(FamilySpec::name).toSet()
    private val legacySourceNames = families.flatMap(FamilySpec::sourceNames).toSet()

    fun expectedTopLevelCounts(): Map<String, Int> = families.associate { it.name to it.childNames.size }

    fun obsoleteGuildSourceNames(): Set<String> = legacySourceNames - familyNames

    fun layoutIsWithinDiscordLimits(): Boolean = families.all { family ->
        family.childNames.size <= MAX_OPTIONS &&
            family.groupChildren.values.all { it.size <= MAX_OPTIONS } &&
            family.sourceNames.size > 0
    }

    fun isGlobalCurrent(globalCommands: Collection<ChatInputCommandCommand>): Boolean {
        val byName = globalCommands.associateBy { it.name }
        return families.all { family ->
            byName[family.name]?.let { matchesGlobal(it, family) } == true
        }
    }

    private fun matchesGlobal(command: ChatInputCommandCommand, family: FamilySpec): Boolean {
        if (command.subCommands.keys != family.directChildren) return false
        val groups = command.groups
        if (groups.keys != family.groupChildren.keys) return false
        return family.groupChildren.all { (groupName, expectedChildren) ->
            groups[groupName]?.subcommands?.keys == expectedChildren
        }
    }

    suspend fun isCurrent(kord: Kord, guildId: Snowflake): Boolean {
        val commands = kord.rest.interaction.getGuildApplicationCommands(kord.selfId, guildId)
        val byName = commands.associateBy { it.name }
        if (!families.all { family -> byName[family.name]?.let { matches(it, family) } == true }) {
            return false
        }
        val obsoleteRoots = legacySourceNames - familyNames
        return obsoleteRoots.none(byName::containsKey)
    }

    suspend fun migrate(
        kord: Kord,
        guildId: Snowflake,
        globalSlashCommandNames: Set<String>
    ): Boolean {
        require(layoutIsWithinDiscordLimits()) { "Android slash command family exceeds Discord's 25-option limit." }

        var commands = kord.rest.interaction.getGuildApplicationCommands(kord.selfId, guildId)
        var byName = commands.associateBy { it.name }

        for (family in families) {
            val current = byName[family.name]
            if (current != null && matches(current, family)) continue

            if (family.name in globalSlashCommandNames && current == null) {
                RuntimeEventMonitor.warning(
                    "Slash command setup",
                    "Cannot create guild family '/${family.name}' because a global slash command already uses that name."
                )
                return false
            }

            val missing = family.sourceNames.filter { sourceName -> sourceName !in byName }
            if (missing.isNotEmpty()) {
                RuntimeEventMonitor.warning(
                    "Slash command setup",
                    "Cannot migrate '/${family.name}'; missing source command(s): " + missing.joinToString(", ")
                )
                return false
            }

            val children = family.build(byName)
            require(children.size == family.childNames.size) {
                "Family '/${family.name}' produced ${children.size} options; expected ${family.childNames.size}."
            }
            require(children.map { it.name }.toSet() == family.childNames) {
                "Family '/${family.name}' does not match its declared child layout."
            }
            require(children.all { it.options.orEmpty().size <= MAX_OPTIONS }) {
                "A subcommand group under '/${family.name}' exceeds Discord's 25-option limit."
            }

            if (current == null) {
                kord.rest.interaction.createGuildApplicationCommand(
                    kord.selfId,
                    guildId,
                    ApplicationCommandCreateRequest(
                        name = family.name,
                        type = ApplicationCommandType.ChatInput,
                        description = Optional.Value(family.description),
                        options = Optional.Value(children)
                    )
                )
            } else {
                kord.rest.interaction.modifyGuildApplicationCommand(
                    kord.selfId,
                    guildId,
                    current.id,
                    ApplicationCommandModifyRequest(
                        description = Optional.Value(family.description),
                        options = Optional.Value(children)
                    )
                )
            }

            commands = kord.rest.interaction.getGuildApplicationCommands(kord.selfId, guildId)
            byName = commands.associateBy { it.name }
        }

        commands = kord.rest.interaction.getGuildApplicationCommands(kord.selfId, guildId)
        byName = commands.associateBy { it.name }
        if (!families.all { family -> byName[family.name]?.let { matches(it, family) } == true }) {
            RuntimeEventMonitor.warning(
                "Slash command setup",
                "Android command families were not fully verified; old command roots were kept to avoid losing access."
            )
            return false
        }

        val obsoleteRoots = legacySourceNames - familyNames
        commands.filter { it.name in obsoleteRoots }.forEach { command ->
            runCatching {
                kord.rest.interaction.deleteGuildApplicationCommand(kord.selfId, guildId, command.id)
            }.onFailure { error ->
                RuntimeEventMonitor.warning(
                    "Slash command cleanup",
                    "Could not remove legacy slash command '/${command.name}'.",
                    error
                )
            }
        }

        return isCurrent(kord, guildId)
    }

    private fun matches(command: DiscordApplicationCommand, family: FamilySpec): Boolean {
        val options = command.options.orEmpty()
        if (options.size != family.childNames.size || options.map { it.name }.toSet() != family.childNames) {
            return false
        }
        val byName = options.associateBy { it.name }
        if (family.directChildren.any { byName[it]?.type != ApplicationCommandOptionType.SubCommand }) {
            return false
        }
        return family.groupChildren.all { (groupName, expectedChildren) ->
            val option = byName[groupName] ?: return@all false
            option.type == ApplicationCommandOptionType.SubCommandGroup &&
                option.options.orEmpty().map { it.name }.toSet() == expectedChildren &&
                option.options.orEmpty().size == expectedChildren.size &&
                option.options.orEmpty().all { it.type == ApplicationCommandOptionType.SubCommand }
        }
    }

    private const val MAX_OPTIONS = 25
}
