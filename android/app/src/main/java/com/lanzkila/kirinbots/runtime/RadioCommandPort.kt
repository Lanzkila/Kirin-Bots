package com.lanzkila.kirinbots.runtime

import android.content.Context
import dev.kord.common.Color
import dev.kord.common.entity.ButtonStyle
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.MessageChannelBehavior
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.behavior.interaction.updatePublicMessage
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.message.MessageBuilder
import dev.kord.rest.builder.message.actionRow
import dev.kord.rest.builder.message.embed
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.net.URI
import java.util.LinkedHashMap
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong
import dev.kord.core.behavior.edit

/** Per-server Internet Radio commands and an isolated Radio control panel. */
class RadioCommandPort(context: Context, private val music: MusicCommandPort) {
    private val store = RadioStationStore(context.applicationContext)
    private val activePanels = ConcurrentHashMap<String, RadioPanelRef>()
    private val panelJobs = ConcurrentHashMap<String, Job>()
    private val panelTokens = ConcurrentHashMap<String, Long>()
    private val panelSequence = AtomicLong(0L)
    private val metadataReader = RadioIcyMetadataReader()
    private val artworkLookup = RadioArtworkLookup()
    private val metadataStates = ConcurrentHashMap<String, RadioPanelMetadata>()
    private val metadataJobs = ConcurrentHashMap<String, Job>()
    private val metadataTokens = ConcurrentHashMap<String, Long>()
    private val artworkTokens = ConcurrentHashMap<String, Long>()
    private val artworkJobs = ConcurrentHashMap<String, Job>()
    private val metadataSequence = AtomicLong(0L)
    private val metadataLock = Any()
    private val artworkCache = java.util.Collections.synchronizedMap(
        object : LinkedHashMap<String, RadioArtwork?>(24, 0.75f, true) {
            override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, RadioArtwork?>?): Boolean =
                size > MAX_ARTWORK_CACHE_ENTRIES
        }
    )
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private data class RadioPanelRef(val messageId: String, val channelId: String)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("radio" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "radio", "Urus stesen radio internet") {
            subCommand("list", "Lihat stesen radio server")
            subCommand("play", "Mainkan Station ID atau URL radio sementara") {
                string("source", "Station ID atau URL HTTP(S) stream") {
                    required = true
                    maxLength = RadioUrlPolicy.MAX_URL_LENGTH
                }
            }
            subCommand("nowplaying", "Lihat sesi radio semasa")
            subCommand("reconnect", "Sambung semula stream radio aktif")
            subCommand("stop", "Hentikan sesi radio")
            subCommand("add", "Simpan stesen radio untuk server") {
                string("name", "Nama stesen radio") {
                    required = true
                    minLength = 1
                    maxLength = 50
                }
                string("url", "URL HTTP(S) stream") {
                    required = true
                    maxLength = RadioUrlPolicy.MAX_URL_LENGTH
                }
            }
            subCommand("remove", "Buang stesen melalui Station ID") {
                string("station_id", "Station ID 8 aksara") {
                    required = true
                    minLength = 8
                    maxLength = 8
                }
            }
        }
        existingNames += "radio"
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        if (interaction.command.legacyFamilyRootName() != "radio") return false
        val guildId = interaction.guildId.toString()

        when (interaction.command.legacyFamilySubCommandName()) {
            "list" -> interaction.respondEphemeral { content = listText(guildId) }
            "nowplaying" -> interaction.respondEphemeral {
                content = music.radioSnapshot(guildId)?.let(::stateText)
                    ?: "Tiada stesen radio sedang dimainkan."
            }
            "add" -> {
                if (!requireManageGuild(event)) return true
                val response = interaction.deferEphemeralResponse()
                try {
                    val station = store.add(
                        guildId,
                        interaction.command.strings["name"].orEmpty(),
                        interaction.command.strings["url"].orEmpty()
                    )
                    response.respond {
                        content = "Stesen " + safe(station.name) + " disimpan. Station ID: " +
                            station.id + ". Host: " + safeHost(station.url)
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    response.respond { content = "Stesen gagal disimpan: " + safe(error.message ?: "URL tidak sah.") }
                }
            }
            "remove" -> {
                if (!requireManageGuild(event)) return true
                val removed = runCatching {
                    store.remove(guildId, interaction.command.strings["station_id"].orEmpty())
                }.getOrNull()
                interaction.respondEphemeral {
                    content = removed?.let { "Stesen " + safe(it.name) + " dibuang." }
                        ?: "Station ID tidak dijumpai."
                }
            }
            "play" -> {
                val response = interaction.deferEphemeralResponse()
                try {
                    val station = resolveStation(guildId, interaction.command.strings["source"].orEmpty())
                    val state = music.startRadio(
                        event.kord, interaction.guildId, interaction.user.id, interaction.channelId, station
                    )
                    startMetadataReader(state)
                    val panelSent = sendPanel(event.kord, interaction.channelId, state)
                    response.respond {
                        content = if (panelSent) {
                            "Radio " + safe(state.stationName) + " dimulakan. Panel kawalan dipaparkan."
                        } else {
                            "Radio " + safe(state.stationName) +
                                " dimulakan tetapi panel gagal dihantar. Semak permission bot."
                        }
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    response.respond { content = "Radio gagal dimulakan: " + safe(error.message ?: "ralat tidak diketahui.") }
                }
            }
            "reconnect" -> {
                val state = music.radioSnapshot(guildId)
                if (state == null) {
                    interaction.respondEphemeral { content = "Tiada sesi radio aktif untuk reconnect." }
                    return true
                }
                if (!canControl(event.kord, interaction.guildId, interaction.user.id, state)) {
                    interaction.respondEphemeral {
                        content = "Masuk voice channel radio yang sama atau gunakan permission Manage Server."
                    }
                    return true
                }
                try {
                    val updated = music.reconnectRadio(guildId)
                    if (updated == null) {
                        interaction.respondEphemeral { content = "Sesi Radio sudah tamat." }
                    } else {
                        startMetadataReader(updated)
                        activePanels[guildId]?.let { refreshPanel(event.kord, it, updated) }
                        interaction.respondEphemeral { content = "Sambungan Radio sedang dimulakan semula." }
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    interaction.respondEphemeral {
                        content = "Reconnect Radio gagal: " + safe(error.message ?: "ralat tidak diketahui.")
                    }
                }
            }
            "stop" -> {
                val state = music.radioSnapshot(guildId)
                if (state == null) {
                    interaction.respondEphemeral { content = "Tiada sesi radio aktif." }
                    return true
                }
                if (!canControl(event.kord, interaction.guildId, interaction.user.id, state)) {
                    interaction.respondEphemeral {
                        content = "Masuk voice channel radio yang sama atau gunakan permission Manage Server."
                    }
                    return true
                }
                music.stopRadio(guildId)
                finishPanel(event.kord, guildId, state)
                interaction.respondEphemeral { content = "Radio dihentikan dan bot meninggalkan voice channel." }
            }
            else -> interaction.respondEphemeral {
                content = "Gunakan /music radio list, play, nowplaying, reconnect, stop, add atau remove."
            }
        }
        return true
    }

    suspend fun handleMessage(event: MessageCreateEvent, kord: Kord, prefix: String): Boolean {
        val guildId = event.guildId?.toString() ?: return false
        val message = event.message
        val author = message.author ?: return false
        if (author.isBot || prefix.isEmpty()) return false
        val input = message.content.trim()
        if (!input.startsWith(prefix)) return false
        val body = input.substring(prefix.length).trimStart()
        val command = body.takeWhile { !it.isWhitespace() }.lowercase(Locale.ROOT)
        if (command != "radio") return false
        val args = body.drop(command.length).trim()
        val action = args.takeWhile { !it.isWhitespace() }.lowercase(Locale.ROOT)
        val value = args.drop(action.length).trim()

        when (action) {
            "", "help" -> message.channel.createMessage {
                content = "Radio: " + prefix + "radio list | play StationID/URL | now | reconnect | stop | " +
                    "add nama | URL | remove StationID"
            }
            "list" -> message.channel.createMessage { content = listText(guildId) }
            "now", "nowplaying" -> message.channel.createMessage {
                content = music.radioSnapshot(guildId)?.let(::stateText)
                    ?: "Tiada stesen radio sedang dimainkan."
            }
            "add" -> {
                if (!requireManageGuild(kord, Snowflake(guildId), author.id)) {
                    message.channel.createMessage { content = "Tambah stesen memerlukan permission Manage Server." }
                    return true
                }
                val separator = value.indexOf('|')
                if (separator <= 0 || separator == value.lastIndex) {
                    message.channel.createMessage { content = "Format: " + prefix + "radio add nama | URL" }
                    return true
                }
                try {
                    val station = store.add(guildId, value.substring(0, separator), value.substring(separator + 1))
                    message.channel.createMessage {
                        content = "Stesen " + safe(station.name) + " disimpan. Station ID: " + station.id
                    }
                } catch (error: Exception) {
                    message.channel.createMessage {
                        content = "Stesen gagal disimpan: " + safe(error.message ?: "URL tidak sah.")
                    }
                }
            }
            "remove" -> {
                if (!requireManageGuild(kord, Snowflake(guildId), author.id)) {
                    message.channel.createMessage { content = "Buang stesen memerlukan permission Manage Server." }
                    return true
                }
                val removed = runCatching { store.remove(guildId, value) }.getOrNull()
                message.channel.createMessage {
                    content = removed?.let { "Stesen " + safe(it.name) + " dibuang." }
                        ?: "Station ID tidak dijumpai."
                }
            }
            "play" -> {
                try {
                    val station = resolveStation(guildId, value)
                    val state = music.startRadio(
                        kord, Snowflake(guildId), author.id, message.channelId, station
                    )
                    startMetadataReader(state)
                    if (!sendPanel(kord, message.channelId, state)) {
                        message.channel.createMessage {
                            content = "Radio dimulakan tetapi panel gagal dihantar. Semak permission bot."
                        }
                    }
                } catch (error: Exception) {
                    message.channel.createMessage {
                        content = "Radio gagal dimulakan: " + safe(error.message ?: "ralat tidak diketahui.")
                    }
                }
            }
            "reconnect" -> {
                val state = music.radioSnapshot(guildId)
                if (state == null) {
                    message.channel.createMessage { content = "Tiada sesi radio aktif untuk reconnect." }
                } else if (!canControl(kord, Snowflake(guildId), author.id, state)) {
                    message.channel.createMessage {
                        content = "Masuk voice channel radio yang sama atau gunakan permission Manage Server."
                    }
                } else {
                    try {
                        val updated = music.reconnectRadio(guildId)
                        if (updated == null) {
                            message.channel.createMessage { content = "Sesi Radio sudah tamat." }
                        } else {
                            startMetadataReader(updated)
                            activePanels[guildId]?.let { refreshPanel(kord, it, updated) }
                            message.channel.createMessage { content = "Sambungan Radio sedang dimulakan semula." }
                        }
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (error: Exception) {
                        message.channel.createMessage {
                            content = "Reconnect Radio gagal: " + safe(error.message ?: "ralat tidak diketahui.")
                        }
                    }
                }
            }
            "stop" -> {
                val state = music.radioSnapshot(guildId)
                if (state == null) {
                    message.channel.createMessage { content = "Tiada sesi radio aktif." }
                } else if (!canControl(kord, Snowflake(guildId), author.id, state)) {
                    message.channel.createMessage {
                        content = "Masuk voice channel radio yang sama atau gunakan permission Manage Server."
                    }
                } else {
                    music.stopRadio(guildId)
                    finishPanel(kord, guildId, state)
                    message.channel.createMessage { content = "Radio dihentikan." }
                }
            }
            else -> message.channel.createMessage { content = "Subcommand Radio tidak dikenali." }
        }
        return true
    }

    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val parts = interaction.componentId.split(':')
        if (parts.size != 3 || parts[0] != "kirin_radio") return false
        val action = parts[1]
        val guildId = parts[2]
        if (!guildId.matches(SNOWFLAKE_PATTERN) || guildId != interaction.guildId.toString()) {
            interaction.respondEphemeral { content = "Panel Radio ini bukan untuk server ini." }
            return true
        }
        val panel = activePanels[guildId]
        val state = music.radioSnapshot(guildId)
        if (panel == null || state == null || panel.messageId != interaction.message.id.toString()) {
            interaction.respondEphemeral { content = "Panel Radio ini sudah tamat atau bukan panel aktif." }
            return true
        }
        if (!canControl(event.kord, interaction.guildId, interaction.user.id, state)) {
            interaction.respondEphemeral {
                content = "Masuk voice channel radio yang sama atau gunakan permission Manage Server."
            }
            return true
        }

        try {
            var endedMetadata: RadioPanelMetadata? = null
            val updated = when (action) {
                "pause" -> music.setRadioPaused(guildId, !state.paused)
                "volume_down" -> music.adjustRadioVolume(guildId, -10)
                "volume_up" -> music.adjustRadioVolume(guildId, 10)
                "mute" -> music.toggleRadioMute(guildId)
                "stop" -> {
                    music.stopRadio(guildId)
                    endedMetadata = stopPanelTracking(guildId).second
                    null
                }
                else -> {
                    interaction.respondEphemeral { content = "Kawalan Radio tidak dikenali." }
                    return true
                }
            }
            if (action == "stop") {
                interaction.updatePublicMessage {
                    buildRadioPanel(state, endedMetadata, stopped = true)
                }
            } else if (updated != null) {
                interaction.updatePublicMessage { buildRadioPanel(updated) }
            } else {
                interaction.respondEphemeral { content = "Sesi Radio sudah tamat." }
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            interaction.respondEphemeral {
                content = "Kawalan Radio gagal: " + safe(error.message ?: "ralat tidak diketahui.")
            }
        }
        return true
    }

    private fun startMetadataReader(state: RadioPlaybackState) {
        val guildId = state.guildId
        stopMetadataReader(guildId)
        val token = metadataSequence.incrementAndGet()
        metadataTokens[guildId] = token
        synchronized(metadataLock) {
            metadataStates[guildId] = RadioPanelMetadata()
        }

        val job = scope.launch(start = CoroutineStart.LAZY) {
            try {
                metadataReader.observe(
                    sourceUrl = state.streamUrl,
                    onStatus = { status ->
                        updateMetadataState(guildId, token) { current -> current.copy(status = status) }
                    },
                    onStationInfo = { stationInfo ->
                        updateMetadataState(guildId, token) { current ->
                            current.copy(stationInfo = stationInfo)
                        }
                    },
                    onTrack = { track ->
                        if (track != null) {
                            var changed = false
                            updateMetadataState(guildId, token) { current ->
                                if (current.currentTrack?.streamTitle == track.streamTitle) {
                                    current
                                } else {
                                    changed = true
                                    val history = (listOf(track) + current.history.filterNot {
                                        it.streamTitle == track.streamTitle
                                    }).take(MAX_TRACK_HISTORY)
                                    current.copy(
                                        currentTrack = track,
                                        history = history,
                                        artwork = null,
                                        status = "available"
                                    )
                                }
                            }
                            if (changed) queueArtworkLookup(guildId, token, track)
                        }
                    }
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                RuntimeEventMonitor.warning(
                    "Kirin Radio",
                    "ICY metadata reader stopped unexpectedly; audio playback remains active.",
                    error
                )
            } finally {
                if (metadataTokens[guildId] == token) {
                    metadataJobs.remove(guildId)
                }
            }
        }
        metadataJobs[guildId] = job
        job.start()
    }

    private fun updateMetadataState(
        guildId: String,
        token: Long,
        transform: (RadioPanelMetadata) -> RadioPanelMetadata
    ) {
        if (metadataTokens[guildId] != token || music.radioSnapshot(guildId) == null) return
        synchronized(metadataLock) {
            if (metadataTokens[guildId] != token) return
            val current = metadataStates[guildId] ?: RadioPanelMetadata()
            metadataStates[guildId] = transform(current)
        }
    }

    private fun queueArtworkLookup(
        guildId: String,
        metadataToken: Long,
        track: RadioTrackMetadata
    ) {
        val artist = track.artist.trim()
        val title = track.title.trim()
        val cacheKey = if (artist.isNotEmpty() && title.isNotEmpty()) {
            RadioArtworkPolicy.normalizeCatalogText(artist) + "\u0000" +
                RadioArtworkPolicy.normalizeCatalogText(title)
        } else {
            ""
        }
        artworkJobs.remove(guildId)?.cancel()
        if (cacheKey.isEmpty()) {
            updateMetadataState(guildId, metadataToken) { it.copy(artwork = null) }
            return
        }

        val cachedResult: RadioArtwork?
        val cached = synchronized(artworkCache) {
            val found = artworkCache.containsKey(cacheKey)
            Pair(found, artworkCache[cacheKey])
        }
        cachedResult = cached.second
        if (cached.first) {
            updateMetadataState(guildId, metadataToken) { current ->
                if (current.currentTrack == track) current.copy(artwork = cachedResult) else current
            }
            return
        }

        val artworkToken = metadataSequence.incrementAndGet()
        artworkTokens[guildId] = artworkToken
        val job = scope.launch(start = CoroutineStart.LAZY) {
            try {
                val artwork = artworkLookup.lookup(artist, title)
                synchronized(artworkCache) {
                    artworkCache[cacheKey] = artwork
                }
                if (artworkTokens[guildId] == artworkToken) {
                    updateMetadataState(guildId, metadataToken) { current ->
                        if (current.currentTrack == track) current.copy(artwork = artwork) else current
                    }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                RuntimeEventMonitor.warning(
                    "Kirin Radio",
                    "Track artwork lookup failed; the live stream will continue without artwork.",
                    error
                )
            } finally {
                if (artworkTokens.remove(guildId, artworkToken)) {
                    artworkJobs.remove(guildId)
                }
            }
        }
        artworkJobs[guildId] = job
        job.start()
    }

    private fun stopMetadataReader(guildId: String) {
        metadataTokens.remove(guildId)
        metadataJobs.remove(guildId)?.cancel()
        artworkTokens.remove(guildId)
        artworkJobs.remove(guildId)?.cancel()
        synchronized(metadataLock) {
            metadataStates.remove(guildId)
        }
    }

    fun shutdown() {
        panelTokens.clear()
        metadataTokens.clear()
        artworkTokens.clear()
        panelJobs.values.forEach(Job::cancel)
        metadataJobs.values.forEach(Job::cancel)
        artworkJobs.values.forEach(Job::cancel)
        panelJobs.clear()
        metadataJobs.clear()
        artworkJobs.clear()
        activePanels.clear()
        synchronized(metadataLock) { metadataStates.clear() }
        synchronized(artworkCache) { artworkCache.clear() }
        scope.cancel()
    }

    private suspend fun resolveStation(guildId: String, sourceValue: String): RadioStation {
        val source = sourceValue.trim()
        require(source.isNotEmpty()) { "Masukkan Station ID atau URL stream." }
        store.find(guildId, source)?.let { return it }
        val url = RadioUrlPolicy.validate(source)
        val host = URI(url).host?.take(80) ?: "Temporary Radio"
        return RadioStation("TEMP0001", host, url)
    }

    private suspend fun sendPanel(kord: Kord, channelId: Snowflake, state: RadioPlaybackState): Boolean {
        val channel = kord.getChannel(channelId) as? MessageChannelBehavior ?: return false
        return runCatching {
            val message = channel.createMessage { buildRadioPanel(state) }
            activePanels[state.guildId] = RadioPanelRef(message.id.toString(), channelId.toString())
            startPanelTicker(kord, state.guildId)
        }.onFailure {
            RuntimeEventMonitor.warning("Kirin Radio", "Radio started but the control panel could not be sent.", it)
        }.isSuccess
    }

    private fun startPanelTicker(kord: Kord, guildId: String) {
        val token = panelSequence.incrementAndGet()
        panelTokens[guildId] = token
        panelJobs.remove(guildId)?.cancel()
        val job = scope.launch {
            try {
                while (isActive && panelTokens[guildId] == token) {
                    delay(RADIO_PANEL_REFRESH_MS)
                    val reference = activePanels[guildId] ?: break
                    val state = music.radioSnapshot(guildId) ?: break
                    refreshPanel(kord, reference, state)
                }
            } finally {
                if (panelTokens.remove(guildId, token)) {
                    panelJobs.remove(guildId)
                }
            }
        }
        panelJobs[guildId] = job
    }

    private suspend fun refreshPanel(kord: Kord, reference: RadioPanelRef, state: RadioPlaybackState) {
        try {
            val channel = kord.getChannel(Snowflake(reference.channelId)) as? MessageChannelBehavior
                ?: return
            val message = channel.getMessage(Snowflake(reference.messageId))
            message.edit { buildRadioPanel(state) }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            RuntimeEventMonitor.warning("Kirin Radio", "Radio status panel could not be refreshed.", error)
        }
    }

    private fun stopPanelTracking(guildId: String): Pair<RadioPanelRef?, RadioPanelMetadata?> {
        val metadata = synchronized(metadataLock) { metadataStates[guildId] }
        val reference = activePanels.remove(guildId)
        panelTokens.remove(guildId)
        panelJobs.remove(guildId)?.cancel()
        stopMetadataReader(guildId)
        return reference to metadata
    }

    private suspend fun finishPanel(kord: Kord, guildId: String, state: RadioPlaybackState) {
        val (reference, metadata) = stopPanelTracking(guildId)
        if (reference == null) return
        try {
            val channel = kord.getChannel(Snowflake(reference.channelId)) as? MessageChannelBehavior
                ?: return
            val message = channel.getMessage(Snowflake(reference.messageId))
            message.edit {
                buildRadioPanel(state, metadata, stopped = true)
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            RuntimeEventMonitor.warning("Kirin Radio", "Stopped radio panel could not be finalized.", error)
        }
    }

    private fun MessageBuilder.buildRadioPanel(
        state: RadioPlaybackState,
        metadata: RadioPanelMetadata? = metadataStates[state.guildId],
        stopped: Boolean = false
    ) {
        content = null
        embeds = mutableListOf()
        components = mutableListOf()
        val statusText = RadioPanelPresentation.statusText(state.status, stopped)
        val nowPlaying = safe(RadioPanelPresentation.currentTrackText(metadata, stopped)).take(1000)
        val stationInfoText = metadata?.stationInfo?.let { info ->
            buildList {
                if (info.name.isNotBlank() && !info.name.equals(state.stationName, ignoreCase = true)) {
                    add("Name: " + safe(info.name).take(200))
                }
                if (info.genre.isNotBlank()) add("Genre: " + safe(info.genre).take(200))
                if (info.bitrateKbps > 0) add("Bitrate: " + info.bitrateKbps + " kbps")
                if (info.description.isNotBlank()) add("Info: " + safe(info.description).take(300))
            }.joinToString("\n").take(1000)
        }.orEmpty()
        val historyText = metadata?.history.orEmpty().take(5).mapIndexed { index, track ->
            val label = if (track.artist.isNotBlank() && track.title.isNotBlank()) {
                track.artist + " — " + track.title
            } else {
                track.streamTitle
            }
            (index + 1).toString() + ". " + safe(label).take(180)
        }.joinToString("\n").take(1000)
        val started = if (state.startedAtMillis > 0L) {
            "<t:" + (state.startedAtMillis / 1000L) + ":R>"
        } else "Belum LIVE"

        embed {
            color = if (stopped) {
                Color(0x747F8D)
            } else {
                when (state.status) {
                    "live" -> Color(0x57F287)
                    "reconnecting" -> Color(0xFAA61A)
                    "paused" -> Color(0x5865F2)
                    else -> Color(0xFAA61A)
                }
            }
            title = if (stopped) "KIRIN RADIO • SESSION ENDED" else "KIRIN RADIO • LIVE PLAYER"
            description = if (stopped) {
                RadioPanelPresentation.endedDescription(safe(state.stationName), state.voiceChannelId)
            } else {
                "**" + safe(state.stationName) + "**\nRadio internet • Dedicated playback"
            }
            field {
                name = "STATUS"
                value = statusText
                inline = true
            }
            field {
                name = "VOLUME"
                value = if (state.muted) "MUTED" else state.volume.toString() + "%"
                inline = true
            }
            field {
                name = "LIVE SINCE"
                value = started
                inline = true
            }
            field {
                name = "VOICE CHANNEL"
                value = if (state.voiceChannelId.isNotBlank()) "<#" + state.voiceChannelId + ">" else "—"
                inline = true
            }
            field {
                name = "STREAM SOURCE"
                value = safeHost(state.streamUrl)
                inline = true
            }
            field {
                name = "STATION"
                value = safe(state.stationName).take(200)
                inline = true
            }
            field {
                name = if (stopped) "LAST TRACK" else "NOW PLAYING"
                value = nowPlaying.ifBlank { "Metadata belum tersedia." }
                inline = false
            }
            if (stationInfoText.isNotBlank()) {
                field {
                    name = "STATION INFO"
                    value = stationInfoText
                    inline = false
                }
            }
            field {
                name = "RECENT TRACKS · LAST 5"
                value = historyText.ifBlank { "Belum ada rekod lagu." }
                inline = false
            }
            if (!state.lastError.isNullOrBlank() && !stopped) {
                field {
                    name = "CONNECTION"
                    value = safe(state.lastError).take(900)
                    inline = false
                }
            }
            RadioPanelPresentation.artworkUrl(metadata)?.let { artworkUrl ->
                thumbnail { url = artworkUrl }
            }
            footer {
                text = if (stopped) {
                    "Kirin Radio • Sesi tamat • Gunakan /music radio play untuk mula semula"
                } else {
                    "Kirin Radio • Panel kawalan khas radio • Tidak berkongsi kawalan Music Player"
                }
            }
        }
        actionRow {
            RadioPanelPresentation.controlActions.forEach { action ->
                val label = when (action) {
                    "pause" -> if (state.paused) "Resume" else "Pause"
                    "volume_down" -> "Vol −"
                    "volume_up" -> "Vol +"
                    "mute" -> if (state.muted) "Unmute" else "Mute"
                    "stop" -> "Stop"
                    else -> action
                }
                val style = when (action) {
                    "pause" -> if (state.paused) ButtonStyle.Success else ButtonStyle.Primary
                    "mute" -> if (state.muted) ButtonStyle.Success else ButtonStyle.Secondary
                    "stop" -> ButtonStyle.Danger
                    else -> ButtonStyle.Secondary
                }
                interactionButton(style, "kirin_radio:" + action + ":" + state.guildId) {
                    this.label = label
                    disabled = stopped ||
                        (action == "volume_down" && state.volume <= 0) ||
                        (action == "volume_up" && state.volume >= 150)
                }
            }
        }
    }

    private fun listText(guildId: String): String {
        val stations = store.stations(guildId)
        if (stations.isEmpty()) return "Belum ada stesen radio. Admin boleh tambah melalui /music radio add."
        return buildString {
            append("KIRIN RADIO • STATION LIST (")
            append(stations.size)
            append("/30)\n\n")
            stations.forEachIndexed { index, station ->
                if (index > 0) append("\n\n")
                append(index + 1)
                append(". ")
                append(safe(station.name))
                append("\nStation ID: ")
                append(station.id)
            }
        }.take(1900)
    }

    private fun stateText(state: RadioPlaybackState): String =
        "KIRIN RADIO • NOW PLAYING\n" +
            "Station: " + safe(state.stationName) + "\n" +
            "Status: " + state.status.uppercase(Locale.ROOT) + "\n" +
            "Volume: " + (if (state.muted) "MUTED" else state.volume.toString() + "%") + "\n" +
            "Voice: <#" + state.voiceChannelId + ">\n" +
            "Source: " + safeHost(state.streamUrl)

    private suspend fun requireManageGuild(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        if (Permission.ManageGuild in event.interaction.permissions) return true
        event.interaction.respondEphemeral {
            content = "Arahan ini memerlukan permission Manage Server."
        }
        return false
    }

    private suspend fun requireManageGuild(kord: Kord, guildId: Snowflake, userId: Snowflake): Boolean {
        val member = kord.getGuild(guildId).getMember(userId)
        return Permission.ManageGuild in member.getPermissions()
    }

    private suspend fun canControl(
        kord: Kord,
        guildId: Snowflake,
        userId: Snowflake,
        state: RadioPlaybackState
    ): Boolean {
        val member = kord.getGuild(guildId).getMember(userId)
        if (Permission.ManageGuild in member.getPermissions()) return true
        return member.getVoiceStateOrNull()?.channelId?.toString() == state.voiceChannelId
    }

    private fun safeHost(url: String): String =
        runCatching { URI(url).host?.take(160) ?: "Unknown" }.getOrDefault("Unknown")

    private fun safe(value: String): String =
        RuntimeEventMonitor.sanitize(value).replace("@", "@\u200B").take(900)

    private companion object {
        const val RADIO_PANEL_REFRESH_MS = 5_000L
        const val MAX_ARTWORK_CACHE_ENTRIES = 20
        const val MAX_TRACK_HISTORY = 5
        val SNOWFLAKE_PATTERN = Regex("^[0-9]{17,20}$")
    }
}
