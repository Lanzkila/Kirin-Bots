package com.lanzkila.kirinbots.runtime

import android.content.Context
import dev.kord.common.entity.Snowflake
import dev.kord.common.Color
import dev.kord.core.entity.application.ChatInputCommandCommand
import dev.kord.core.Kord
import dev.kord.core.behavior.ChatInputCommandBehavior
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.respondPublic
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.rest.builder.message.embed
import dev.kord.core.event.gateway.ConnectEvent
import dev.kord.core.event.gateway.DisconnectEvent
import dev.kord.core.event.gateway.ReadyEvent
import dev.kord.core.event.gateway.ResumedEvent
import dev.kord.core.event.guild.MemberJoinEvent
import dev.kord.core.event.guild.MemberLeaveEvent
import dev.kord.core.event.channel.TypingStartEvent
import dev.kord.core.event.user.VoiceStateUpdateEvent
import dev.kord.core.event.interaction.ChatInputCommandInteractionCreateEvent
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.interaction.GuildSelectMenuInteractionCreateEvent
import dev.kord.core.event.interaction.GuildModalSubmitInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.gateway.GatewayCloseCode
import dev.kord.gateway.PrivilegedIntent
import dev.kord.gateway.Intent
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.filterIsInstance
import kotlinx.coroutines.flow.launchIn
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.flow.toList
import java.util.Locale

/**
 * Kotlin Discord runtime for the on-device Kirin-Bots port.
 * The Android foreground service owns this single Kord client.
 */
class DiscordBotRuntime(
    context: Context,
    private val token: String,
    private val onStatus: (BotRuntimeSnapshot) -> Unit
) {
    private val serverCommands = ServerCommandPort(context.applicationContext)
    private val advancedCommands = AdvancedCommandPort(context.applicationContext, token)
    private val communityCommands = CommunityCommandPort(context.applicationContext)
    private val levelingCommands = LevelingCommandPort(context.applicationContext, token)
    private val notificationCommands = NotificationCommandPort(context.applicationContext)
    private val animeCommands = AnimeCommandPort(context.applicationContext)
    private val aniListFeedCommands = AniListFeedPort(context.applicationContext)
    private val malNewsCommands = MalNewsPort(context.applicationContext)
    private val socialFeedCommands = SocialFeedPort(context.applicationContext)
    private val genericRssCommands = GenericRssFeedPort(context.applicationContext)
    private val telegramBridgeCommands = TelegramBridgePort(context.applicationContext)
    private val videoCommands = VideoCommandPort(context.applicationContext)
    private val youtubeCommands = YouTubeCommandPort(context.applicationContext)
    private val utilityCommands = UtilityCommandPort()
    private val autoLinkPublisher = AutoLinkPublisherPort()
    private val contentPublisherCommands = ContentPublisherCommandPort()
    private val musicCommands = MusicCommandPort(context.applicationContext)
    private val radioCommands = RadioCommandPort(context.applicationContext, musicCommands)
    private val presenceManager = DiscordPresenceManager(context.applicationContext)
    private val presenceCommands = PresenceCommandPort(context.applicationContext, token, presenceManager)
    private val backupManager = DataBackupManager(context.applicationContext)
    private val ownerCommands = OwnerCommandPort(context.applicationContext, token)

    init {
        musicCommands.setPresenceRequestListener { query ->
            presenceManager.notifyChatActivity(PresenceChatKind.MUSIC_REQUEST, query)
        }
    }

    @Volatile
    private var client: Kord? = null

    suspend fun run() {
        val kord = Kord(token)
        client = kord
        try {
            kord.events
                .filterIsInstance<ConnectEvent>()
                .onEach {
                    RuntimeEventMonitor.info("Discord Gateway", "Gateway transport connected; waiting for READY.")
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<DisconnectEvent>()
                .onEach { event ->
                    when (event) {
                        is DisconnectEvent.ReconnectingEvent -> markReconnecting("Discord requested a Gateway reconnect.")
                        is DisconnectEvent.TimeoutEvent -> markReconnecting("Discord Gateway timed out; retrying the connection.")
                        is DisconnectEvent.SessionReset -> markReconnecting("Discord Gateway session reset; creating a new session.")
                        is DisconnectEvent.ZombieConnectionEvent -> markReconnecting("Discord Gateway stopped responding; attempting to resume.")
                        is DisconnectEvent.DiscordCloseEvent -> {
                            if (event.recoverable) {
                                markReconnecting("Discord closed the Gateway connection; retrying.")
                            } else {
                                val authenticationRejected =
                                    event.closeCode == GatewayCloseCode.AuthenticationFailed ||
                                        event.closeCode == GatewayCloseCode.NotAuthenticated
                                val intentRejected =
                                    event.closeCode == GatewayCloseCode.InvalidIntents ||
                                        event.closeCode == GatewayCloseCode.DisallowedIntents
                                val message = when {
                                    authenticationRejected ->
                                        "Discord authentication failed. The saved bot token was rejected."
                                    intentRejected ->
                                        "Discord rejected a configured Gateway intent. Check privileged intents in the Developer Portal."
                                    else ->
                                        "Discord closed the Gateway with code ${event.closeCode.code} (${event.closeCode})."
                                }
                                if (authenticationRejected || intentRejected) {
                                    RuntimeEventMonitor.fatal("Discord Gateway", message)
                                } else {
                                    RuntimeEventMonitor.error("Discord Gateway", message)
                                }
                                val current = BotRuntimeState.snapshot.value
                                onStatus(current.copy(state = BotConnectionState.ERROR, message = message))
                            }
                        }
                        is DisconnectEvent.RetryLimitReachedEvent -> {
                            val message = "Discord Gateway exhausted its reconnect attempts. Start the bot again after checking the network."
                            RuntimeEventMonitor.fatal("Discord Gateway", message)
                            val current = BotRuntimeState.snapshot.value
                            onStatus(current.copy(state = BotConnectionState.ERROR, message = message))
                        }
                        is DisconnectEvent.UserCloseEvent -> RuntimeEventMonitor.info("Discord Gateway", "Gateway closed by the local runtime.")
                        is DisconnectEvent.DetachEvent -> RuntimeEventMonitor.info("Discord Gateway", "Gateway resources released.")
                        else -> RuntimeEventMonitor.warning("Discord Gateway", "Gateway disconnected; checking whether a reconnect is possible.")
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<ResumedEvent>()
                .onEach {
                    val current = BotRuntimeState.snapshot.value
                    onStatus(
                        current.copy(
                            state = BotConnectionState.CONNECTED,
                            runtimeStartedAtMillis = current.runtimeStartedAtMillis ?: System.currentTimeMillis(),
                            message = "Discord Gateway session resumed."
                        )
                    )
                    presenceManager.start(kord) { musicCommands.presenceSnapshot() }
                    RuntimeEventMonitor.info("Discord Gateway", "Gateway session resumed successfully; Presence restored.")
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<ReadyEvent>()
                .onEach { event ->
                    val primaryServerName = event.guildIds.firstOrNull()?.let { guildId ->
                        runCatching { kord.getGuild(guildId).name }.getOrNull()
                    }
                    RuntimeEventMonitor.info("Discord Gateway", "Bot connected and READY event received.")
                    onStatus(
                        BotRuntimeSnapshot(
                            state = BotConnectionState.CONNECTED,
                            botName = event.self.username,
                            serverCount = event.guildIds.size,
                            serverName = primaryServerName,
                            runtimeStartedAtMillis = System.currentTimeMillis()
                        )
                    )
                    presenceManager.start(kord) { musicCommands.presenceSnapshot() }
                    val globalCommands = runCatching {
                        kord.getGlobalApplicationCommands().toList()
                    }.getOrElse { error ->
                        RuntimeEventMonitor.error("Slash command setup", "Could not read global slash commands; skipped guild registration to avoid duplicates.", error)
                        return@onEach
                    }
                    val globalCommandNames = globalCommands
                        .map { normalizeCommandName(it.name) }
                        .toSet()
                    val globalSlashCommandNames = globalCommands
                        .filter { it is ChatInputCommandBehavior }
                        .map { normalizeCommandName(it.name) }
                        .toSet()
                    val globalFamilyCommands = globalCommands.filterIsInstance<ChatInputCommandCommand>()
                    event.guildIds.forEach { guildId ->
                        runCatching {
                            registerGuildCommands(
                                kord,
                                guildId,
                                globalCommandNames,
                                globalSlashCommandNames,
                                globalFamilyCommands
                            )
                        }.onFailure { error ->
                            RuntimeEventMonitor.error("Slash command setup", "Slash command registration failed for a Discord server.", error)
                        }
                    }
                    runCatching { communityCommands.restore(kord) }
                        .onFailure { error -> RuntimeEventMonitor.error("Community", "Community state restore failed.", error) }
                    runCatching { advancedCommands.restoreTemporaryChannels(kord, event.guildIds) }
                        .onFailure { error -> RuntimeEventMonitor.error("Temporary voice", "Temporary channel cleanup failed.", error) }
                    runCatching { levelingCommands.restoreVoiceSessions(kord, event.guildIds) }
                        .onFailure { error -> RuntimeEventMonitor.error("Leveling", "Voice leveling restore failed.", error) }
                    runCatching { notificationCommands.poll(kord) }
                        .onFailure { error -> RuntimeEventMonitor.error("Notifications", "Notification queue restore failed.", error) }
                    runCatching { aniListFeedCommands.poll(kord, notificationCommands) }
                        .onFailure { error -> RuntimeEventMonitor.error("AniList", "Startup feed poll failed.", error) }
                    runCatching { malNewsCommands.poll(kord, notificationCommands) }
                        .onFailure { error -> RuntimeEventMonitor.error("MyAnimeList", "Startup RSS poll failed.", error) }
                    runCatching { socialFeedCommands.poll(kord, notificationCommands) }
                        .onFailure { error -> RuntimeEventMonitor.error("Social feeds", "Startup social feed poll failed.", error) }
                    runCatching { genericRssCommands.poll(kord, notificationCommands) }
                        .onFailure { error -> RuntimeEventMonitor.error("RSS feeds", "Startup RSS feed poll failed.", error) }
                    runCatching { telegramBridgeCommands.poll(kord, notificationCommands) }
                        .onFailure { error -> RuntimeEventMonitor.error("Telegram bridge", "Startup bridge poll failed.", error) }
                    runCatching { musicCommands.restoreAutoSessions(kord) }
                        .onFailure { error -> RuntimeEventMonitor.error("Music", "Voice session restore failed.", error) }
                    runCatching {
                        withContext(Dispatchers.IO) { backupManager.createIfDue() }
                    }.onSuccess { result ->
                        if (result.created) RuntimeEventMonitor.info("Backups", "App-private data snapshot created.")
                    }.onFailure { error -> RuntimeEventMonitor.error("Backups", "App-private data snapshot failed.", error) }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<GuildButtonInteractionCreateEvent>()
                .onEach { event ->
                    try {
                        val radioHandled = radioCommands.handleButton(event)
                        val musicHandled = if (radioHandled) true else musicCommands.handleButton(event)
                        if (!musicHandled) {
                            val levelingHandled = levelingCommands.handleButton(event)
                            if (!levelingHandled) {
                                val handled = communityCommands.handleButton(event)
                                if (!handled) serverCommands.handleButton(event)
                            }
                        }
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Community buttons", "Button interaction handler failed.", error)
                        serverCommands.reportError(kord, event.interaction.guildId.toString(), "Button interaction", error)
                        runCatching {
                            event.interaction.respondEphemeral {
                                content = "Butang gagal diproses. Semak permission bot dan cuba lagi."
                            }
                        }
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<GuildSelectMenuInteractionCreateEvent>()
                .onEach { event ->
                    try {
                        musicCommands.handleSelect(event)
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Music components", "Music select-menu interaction failed.", error)
                        runCatching {
                            event.interaction.respondEphemeral {
                                content = "Pilihan muzik gagal diproses. Cuba semula."
                            }
                        }
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<GuildModalSubmitInteractionCreateEvent>()
                .onEach { event ->
                    try {
                        musicCommands.handleModalSubmit(event)
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Music modal", "Music search modal failed.", error)
                        runCatching {
                            event.interaction.respondEphemeral {
                                content = "Carian muzik gagal diproses. Cuba semula."
                            }
                        }
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<MemberJoinEvent>()
                .onEach { event ->
                    try {
                        serverCommands.onMemberJoin(event)
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Member events", "Member-join handler failed.", error)
                        serverCommands.reportError(kord, event.guildId.toString(), "Member join handler", error)
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<MemberLeaveEvent>()
                .onEach { event ->
                    try {
                        serverCommands.onMemberLeave(event)
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Member events", "Member-leave handler failed.", error)
                        serverCommands.reportError(kord, event.guildId.toString(), "Member leave handler", error)
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<TypingStartEvent>()
                .onEach { event ->
                    if (event.guildId != null) {
                        val user = runCatching { event.getUserOrNull() }.getOrNull()
                        if (user?.isBot != true) {
                            presenceManager.notifyChatActivity(PresenceChatKind.TYPING)
                        }
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<MessageCreateEvent>()
                .onEach { event ->
                    if (event.guildId != null && event.message.author?.isBot == false) {
                        presenceManager.notifyChatActivity(PresenceChatKind.MESSAGE)
                    }
                    try {
                        val moderated = communityCommands.onMessage(event)
                        if (!moderated) {
                            val autoLinkHandled = autoLinkPublisher.onMessage(event, kord)
                            if (!autoLinkHandled) {
                                advancedCommands.onMessage(event, kord)
                                val radioHandled = radioCommands.handleMessage(
                                    event,
                                    kord,
                                    musicCommands.textPrefix(event.guildId.toString())
                                )
                                if (!radioHandled) {
                                    val youtubeHandled = youtubeCommands.handleMessage(
                                        event,
                                        musicCommands.textPrefix(event.guildId.toString())
                                    )
                                    if (!youtubeHandled) {
                                        val utilityHandled = utilityCommands.handleMessage(
                                            event,
                                            musicCommands.textPrefix(event.guildId.toString())
                                        )
                                        if (!utilityHandled) {
                                            val musicHandled = musicCommands.handleMessage(event, kord)
                                            if (!musicHandled) levelingCommands.onMessage(event, kord)
                                        }
                                    }
                                }
                            }
                        }
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Message automation", "Message handler failed.", error)
                        serverCommands.reportError(kord, event.guildId?.toString(), "Message handler", error)
                    }
                }
                .launchIn(kord)

            kord.events
                .filterIsInstance<VoiceStateUpdateEvent>()
                .onEach { event ->
                    try {
                        advancedCommands.onVoiceState(event, kord)
                        musicCommands.onVoiceState(event, kord)
                        levelingCommands.onVoiceState(event, kord)
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Voice state", "Voice state handler failed.", error)
                        serverCommands.reportError(kord, event.state.guildId.toString(), "Voice leveling handler", error)
                    }
                }
                .launchIn(kord)

            kord.launch {
                var backupCheckAt = System.currentTimeMillis()
                var aniListCheckAt = 0L
                var malNewsCheckAt = 0L
                var socialFeedCheckAt = 0L
                var genericRssCheckAt = 0L
                while (isActive) {
                    delay(60_000)
                    runCatching { communityCommands.poll(kord) }
                        .onFailure { error -> RuntimeEventMonitor.error("Temporary roles", "Role expiry check failed.", error) }
                    runCatching { levelingCommands.poll(kord) }
                        .onFailure { error -> RuntimeEventMonitor.error("Reminders", "Reminder polling failed.", error) }
                    runCatching { notificationCommands.poll(kord) }
                        .onFailure { error -> RuntimeEventMonitor.error("Notifications", "Notification queue polling failed.", error) }
                    runCatching { telegramBridgeCommands.poll(kord, notificationCommands) }
                        .onFailure { error -> RuntimeEventMonitor.error("Telegram bridge", "Bridge polling failed.", error) }
                    val now = System.currentTimeMillis()
                    if (now - aniListCheckAt >= 5L * 60L * 1000L) {
                        aniListCheckAt = now
                        runCatching { aniListFeedCommands.poll(kord, notificationCommands) }
                            .onFailure { error -> RuntimeEventMonitor.error("AniList", "Airing feed polling failed.", error) }
                    }
                    if (now - malNewsCheckAt >= 60L * 1000L) {
                        malNewsCheckAt = now
                        runCatching { malNewsCommands.poll(kord, notificationCommands) }
                            .onFailure { error -> RuntimeEventMonitor.error("MyAnimeList", "RSS polling failed.", error) }
                    }
                    if (now - genericRssCheckAt >= 5L * 60L * 1000L) {
                        genericRssCheckAt = now
                        runCatching { genericRssCommands.poll(kord, notificationCommands) }
                            .onFailure { error -> RuntimeEventMonitor.error("RSS feeds", "RSS feed polling failed.", error) }
                    }
                    if (now - socialFeedCheckAt >= 5L * 60L * 1000L) {
                        socialFeedCheckAt = now
                        runCatching { socialFeedCommands.poll(kord, notificationCommands) }
                            .onFailure { error -> RuntimeEventMonitor.error("Social feeds", "Social feed polling failed.", error) }
                    }
                    if (now - backupCheckAt >= 60L * 60L * 1000L) {
                        backupCheckAt = now
                        runCatching { withContext(Dispatchers.IO) { backupManager.createIfDue() } }
                            .onSuccess { result ->
                                if (result.created) RuntimeEventMonitor.info("Backups", "App-private data snapshot created.")
                            }
                            .onFailure { error -> RuntimeEventMonitor.error("Backups", "App-private data snapshot failed.", error) }
                    }
                }
            }

            kord.events
                .filterIsInstance<ChatInputCommandInteractionCreateEvent>()
                .onEach { event ->
                    if (event is GuildChatInputCommandInteractionCreateEvent && !event.interaction.user.isBot) {
                        presenceManager.notifyChatActivity(PresenceChatKind.MESSAGE)
                    }
                    try {
                        val handled = if (event is GuildChatInputCommandInteractionCreateEvent) {
                            communityCommands.handle(event) || serverCommands.handle(event) || advancedCommands.handle(event) || contentPublisherCommands.handle(event, kord) || levelingCommands.handle(event) || notificationCommands.handle(event, kord) || aniListFeedCommands.handle(event, kord, notificationCommands) || malNewsCommands.handle(event, kord, notificationCommands) || socialFeedCommands.handle(event, kord, notificationCommands) || genericRssCommands.handle(event) || telegramBridgeCommands.handle(event, kord, notificationCommands) || presenceCommands.handle(event) || radioCommands.handle(event) || youtubeCommands.handle(event) || utilityCommands.handle(event) || videoCommands.handle(event) || animeCommands.handle(event) || musicCommands.handle(event)
                        } else {
                            false
                        }
                        if (!handled) handleCoreCommand(event)
                    } catch (error: Exception) {
                        RuntimeEventMonitor.error("Slash commands", "A slash command handler failed.", error)
                        val guildId = (event as? GuildChatInputCommandInteractionCreateEvent)?.interaction?.guildId?.toString()
                        serverCommands.reportError(kord, guildId, "Slash command handler", error)
                        runCatching {
                            event.interaction.respondEphemeral {
                                content = "Perintah gagal diproses. Semak permission bot dan cuba lagi."
                            }
                        }.onFailure { responseError ->
                            RuntimeEventMonitor.warning("Slash commands", "Could not send the safe error response to Discord.", responseError)
                        }
                    }
                }
                .launchIn(kord)

            onStatus(
                BotRuntimeSnapshot(
                    state = BotConnectionState.STARTING,
                    message = "Connecting to Discord…"
                )
            )
            kord.login {
                intents += Intent.Guilds
                intents += Intent.GuildMessages
                intents += Intent.GuildMessageTyping
                intents += Intent.GuildVoiceStates
                @OptIn(PrivilegedIntent::class)
                intents += Intent.MessageContent
                @OptIn(PrivilegedIntent::class)
                intents += Intent.GuildMembers
            }
        } finally {
            radioCommands.shutdown()
            presenceManager.stop()
            client = null
            runCatching { musicCommands.shutdown() }
                .onFailure { RuntimeEventMonitor.warning("Music", "Voice playback shutdown did not finish cleanly.", it) }
            runCatching { kord.shutdown() }
        }
    }

    suspend fun stop() {
        runCatching { client?.logout() }
            .onFailure { RuntimeEventMonitor.warning("Discord Gateway", "Logout did not finish cleanly.", it) }
    }

    private suspend fun registerGuildCommands(
        kord: Kord,
        guildId: Snowflake,
        globalCommandNames: Set<String>,
        globalSlashCommandNames: Set<String>,
        globalFamilyCommands: List<ChatInputCommandCommand>
    ) {
        val existingGuildCommands = kord.getGuildApplicationCommands(guildId).toList()
        val existingGuildCommandNames = mutableSetOf<String>()
        val seenGuildSlashCommandNames = mutableSetOf<String>()
        var removedDuplicateCount = 0

        existingGuildCommands.forEach { command ->
            val commandName = normalizeCommandName(command.name)
            val isSlashCommand = command is ChatInputCommandBehavior
            val duplicatesGlobal = isSlashCommand && commandName in globalSlashCommandNames
            val duplicatesGuild = isSlashCommand &&
                !duplicatesGlobal &&
                !seenGuildSlashCommandNames.add(commandName)

            if (!duplicatesGlobal && !duplicatesGuild) {
                existingGuildCommandNames += commandName
                return@forEach
            }

            val duplicateSource = if (duplicatesGlobal) {
                "the active global slash command"
            } else {
                "another guild-scoped slash command"
            }

            runCatching { command.delete() }
                .onSuccess {
                    removedDuplicateCount += 1
                    RuntimeEventMonitor.info(
                        "Slash command cleanup",
                        "Removed duplicate guild-scoped '/$commandName' because $duplicateSource already exists."
                    )
                }
                .onFailure { error ->
                    // Keep the name reserved so registration cannot add yet another copy.
                    existingGuildCommandNames += commandName
                    RuntimeEventMonitor.warning(
                        "Slash command cleanup",
                        "Could not remove duplicate guild-scoped '/$commandName'; skipped creating another copy.",
                        error
                    )
                }
        }

        val globalFamiliesAlreadyCurrent = AndroidCommandFamilies.isGlobalCurrent(globalFamilyCommands)
        val familiesAlreadyCurrent = runCatching {
            AndroidCommandFamilies.isCurrent(kord, guildId)
        }.onFailure { error ->
            RuntimeEventMonitor.warning(
                "Slash command setup",
                "Could not verify the current Android slash command layout; checking and registering legacy definitions.",
                error
            )
        }.getOrDefault(false)

        val existingNames = globalCommandNames.toMutableSet().apply {
            addAll(existingGuildCommandNames)
        }

        if (globalFamiliesAlreadyCurrent) {
            // The Windows runtimes already published the shared family roots globally.
            // Remove only their superseded guild-scoped leaf roots, then keep Android-only
            // publisher and utility commands available in the guild.
            val obsoleteRoots = AndroidCommandFamilies.obsoleteGuildSourceNames()
            existingGuildCommands
                .filter { normalizeCommandName(it.name) in obsoleteRoots }
                .forEach { command -> runCatching { command.delete() } }
            contentPublisherCommands.register(kord, guildId, existingNames)
            utilityCommands.register(kord, guildId, existingNames)
            RuntimeEventMonitor.info(
                "Slash command setup",
                "Global feature families are active; Android-only /adult, /l4d2 and /utility commands remain guild-scoped."
            )
            return
        }

        if (familiesAlreadyCurrent) {
            contentPublisherCommands.register(kord, guildId, existingNames)
            utilityCommands.register(kord, guildId, existingNames)
            RuntimeEventMonitor.info(
                "Slash command setup",
                "All Android slash commands already use the feature-family layout; Android-only commands were checked."
            )
            return
        }

        // Register the original definitions first. The family migrator then reparents their
        // raw Kord option payloads, retaining all existing arguments and choice constraints.
        serverCommands.register(kord, guildId, existingNames)
        advancedCommands.register(kord, guildId, existingNames)
        communityCommands.register(kord, guildId, existingNames)
        levelingCommands.register(kord, guildId, existingNames)
        notificationCommands.register(kord, guildId, existingNames)
        animeCommands.register(kord, guildId, existingNames)
        aniListFeedCommands.register(kord, guildId, existingNames)
        malNewsCommands.register(kord, guildId, existingNames)
        socialFeedCommands.register(kord, guildId, existingNames)
        genericRssCommands.register(kord, guildId, existingNames)
        telegramBridgeCommands.register(kord, guildId, existingNames)
        contentPublisherCommands.register(kord, guildId, existingNames)
        videoCommands.register(kord, guildId, existingNames)
        youtubeCommands.register(kord, guildId, existingNames)
        utilityCommands.register(kord, guildId, existingNames)
        radioCommands.register(kord, guildId, existingNames)
        musicCommands.register(kord, guildId, existingNames)
        presenceCommands.register(kord, guildId, existingNames)
        ownerCommands.register(kord, guildId, existingNames)
        registerStarterCommands(kord, guildId, existingNames)

        val migrated = runCatching {
            AndroidCommandFamilies.migrate(kord, guildId, globalSlashCommandNames)
        }.onFailure { error ->
            RuntimeEventMonitor.error(
                "Slash command setup",
                "Android slash command family migration failed; legacy commands were kept wherever possible.",
                error
            )
        }.getOrDefault(false)

        RuntimeEventMonitor.info(
            "Slash command setup",
            if (migrated) {
                "Android slash commands were grouped into feature families; removed $removedDuplicateCount duplicate guild command(s)."
            } else {
                "Legacy Android slash commands remain registered because family migration could not be verified."
            }
        )
    }

    private fun normalizeCommandName(name: String): String =
        name.trim().lowercase(Locale.ROOT)

    private suspend fun registerStarterCommands(
        kord: Kord,
        guildId: Snowflake,
        existing: MutableSet<String>
    ) {
        val definitions = listOf(
            "ping" to "Semak respons bot",
            "help" to "Lihat command Kirin yang tersedia",
            "userinfo" to "Maklumat pengguna",
            "serverinfo" to "Maklumat server Discord"
        )
        definitions.forEach { (name, description) ->
            if (name !in existing) {
                kord.createGuildChatInputCommand(guildId, name, description)
                existing += name
            }
        }
    }

    private suspend fun handleCoreCommand(event: ChatInputCommandInteractionCreateEvent) {
        val interaction = event.interaction
        when (interaction.command.legacyFamilyRootName()) {
            "status", "owner", "changelog", "backup", "bot", "config" -> {
                if (event is GuildChatInputCommandInteractionCreateEvent) {
                    ownerCommands.handle(
                        event,
                        client ?: return,
                        notificationCommands,
                        event.interaction.getGuild().let { listOf(it.id) },
                        advancedCommands
                    )
                } else {
                    interaction.respondEphemeral { content = "Arahan ini hanya boleh digunakan dalam server Discord." }
                }
            }

            "ping" -> {
                val startedAt = System.nanoTime()
                val response = interaction.deferEphemeralResponse()
                val responseMs = ((System.nanoTime() - startedAt) / 1_000_000L).coerceAtLeast(0L)
                val gatewayPing = client?.gateway?.averagePing?.inWholeMilliseconds

                response.respond {
                    embed {
                        color = Color(0x57F287)
                        title = "🏓 Ping Test"
                        description = "Pong! Kirin Bot aktif dan berjaya membalas permintaan."
                        field {
                            name = "Respons Bot"
                            value = "$responseMs ms"
                            inline = true
                        }
                        field {
                            name = "Discord WebSocket"
                            value = gatewayPing?.let { "$it ms" } ?: "Tidak tersedia"
                            inline = true
                        }
                        footer {
                            text = "Kirin-Bots • Connection Diagnostics"
                        }
                    }
                }
            }

            "help" -> interaction.respondEphemeral {
                content = listOf(
                    "Kirin Bot — Android",
                    "/bot ping — Semak respons bot",
                    "/bot help — Senarai arahan",
                    "/server userinfo/serverinfo — Maklumat pengguna dan server",
                    "/server setup — Tetapan channel dan role server",
                    "/moderation warn/warnings/clearwarnings — Sistem amaran",
                    "/moderation timeout/kick/ban/unban — Tindakan moderation",
                    "/moderation case/cases/caseadmin delete — Rekod moderation",
                    "/moderation purge/lock/unlock/slowmode — Kawalan channel",
                    "/moderation automod/temprole — AutoMod dan temporary role",
                    "/community suggest/suggeststatus — Cadangan komuniti",
                    "/community suggestconfig setchannel/removechannel — Tetapan suggestion",
                    "/community ticket panel/close — Sistem support ticket",
                    "/server rank/leaderboard/reminder/levelrewards — Leveling",
                    "/notify quiet status/set/off/flush — Waktu senyap notifikasi",
                    "/notify notiftest/sources — Ujian dan queue notifikasi",
                    "/notify rss add/list/remove — Sumber RSS/RSSHub",
                    "/anilist anime search/compare/countdown/character/seiyuu/random/airing — Carian anime dan jadual",
                    "/anilist watchlist add/remove/status/list — Watchlist peribadi",
                    "/anilist feed setchannel/removechannel/follow/unfollow/seasonal/schedule/studio/manga/staff/trending",
                    "/notify malnews — Feed berita MyAnimeList",
                    "/notify social — Feed YouTube, GitHub dan Twitch",
                    "/notify telegram — Bridge Telegram ke Discord",
                    "/video watch/youtube — Metadata video dan YouTube preview",
                    "/utility calc/currency/unit/percent/time/bmi/random — Alat dan kalkulator",
                    "/music play/join/pause/resume/skip/stop — Player muzik",
                    "/music queue/nowplaying/lyrics/loop/back/shuffle/autoplay/volume/voteskip",
                    "/music settings show/set/reset/requestchannel/removechannel/247/voteskip/filter/skin/status/resume",
                    "/music dj mode/role/removerole/idle/status — Tetapan DJ",
                    "/music playlist save/load/delete/list — Playlist",
                    "/music favorites toggle/list · /music equalizer set/preset/reset/status",
                    "/music radio list/play/nowplaying/reconnect/stop/add/remove",
                    "/music stats mine/server · /music shortcuts j/p/u/r/k/s/q/l/n",
                    "/server ai/setaichannel/settempvoice/serverstats/avatar — Fungsi server",
                    "/bot owner/status/changelog/backup — Dashboard dan maklumat runtime",
                    "/bot tools diagnostics/cleanup/cache/reload — Owner tools",
                    "/bot presence set/auto/status/reset — Discord Activity",
                    "/server config export/import — Pindah konfigurasi server",
                    "/adult cosplay/manga/video · /l4d2 map/addon — Kad post manual"
                ).joinToString("\n")
            }

            "userinfo" -> {
                val user = interaction.command.users["user"] ?: interaction.user
                interaction.respondPublic {
                    content = "Pengguna: " + user.username +
                        "\nUser ID: " + user.id.toString()
                }
            }

            "serverinfo" -> {
                if (event is GuildChatInputCommandInteractionCreateEvent) {
                    val guild = event.interaction.getGuild()
                    interaction.respondPublic {
                        content = "Server: " + guild.name +
                            "\nServer ID: " + guild.id.toString() +
                            "\nAhli: " + (guild.memberCount?.toString() ?: "—")
                    }
                } else {
                    interaction.respondEphemeral {
                        content = "Arahan ini hanya boleh digunakan dalam server Discord."
                    }
                }
            }

            else -> interaction.respondEphemeral {
                content = "Arahan /" + interaction.command.legacyFamilyRootName() +
                    " belum tersedia dalam KirinBots Android. Ciri ini belum dipindahkan daripada versi laptop Kirin-Bots."
            }
        }
    }

    private fun markReconnecting(message: String) {
        val current = BotRuntimeState.snapshot.value
        if (current.state == BotConnectionState.STOPPING ||
            current.state == BotConnectionState.STOPPED ||
            current.state == BotConnectionState.ERROR
        ) return

        presenceManager.stop()
        RuntimeEventMonitor.warning("Discord Gateway", message)
        onStatus(current.copy(state = BotConnectionState.STARTING, message = message))
    }
}
