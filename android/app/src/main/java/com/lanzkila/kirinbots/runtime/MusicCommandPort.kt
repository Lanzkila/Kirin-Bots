package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.Log
import com.lanzkila.kirinbots.media.MusicAudioFilters
import com.lanzkila.kirinbots.media.FfmpegLiveConsoleMonitor
import com.lanzkila.kirinbots.media.MusicPlaybackStage
import com.lanzkila.kirinbots.media.MusicPlaybackTrace
import dev.kord.common.Color
import dev.kord.common.entity.ButtonStyle
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.MessageFlag
import dev.kord.common.entity.MessageFlags
import dev.kord.common.entity.SeparatorSpacingSize
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.common.entity.TextInputStyle
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.BaseVoiceChannelBehavior
import dev.kord.core.behavior.channel.MessageChannelBehavior
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.edit
import dev.kord.core.behavior.interaction.modal
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.respondPublic
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.behavior.interaction.updateEphemeralMessage
import dev.kord.core.behavior.interaction.updatePublicMessage
import dev.kord.core.entity.Message
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.interaction.GuildModalSubmitInteractionCreateEvent
import dev.kord.core.event.interaction.GuildSelectMenuInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.rest.builder.component.option
import dev.kord.rest.builder.component.actionRow
import dev.kord.rest.builder.component.section
import dev.kord.rest.builder.component.separator
import dev.kord.rest.builder.component.textDisplay
import dev.kord.rest.builder.message.MessageBuilder
import dev.kord.rest.builder.message.container
import dev.kord.rest.builder.message.actionRow
import dev.kord.rest.builder.message.embed
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.channel
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import io.netty.buffer.ByteBuf
import moe.kyokobot.koe.KoeEventListener
import moe.kyokobot.koe.MediaConnection
import moe.kyokobot.koe.codec.CodecInstance
import moe.kyokobot.koe.codec.OpusCodecInfo
import moe.kyokobot.koe.media.AudioFrameProvider
import java.net.InetSocketAddress
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.flow.toList
import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.File
import java.io.FileInputStream
import java.util.concurrent.ConcurrentLinkedDeque
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.ceil

internal object MusicStreamingFallbackPolicy {
    fun canUseDownloadFallback(isLive: Boolean, emittedFrames: Long): Boolean =
        !isLive && emittedFrames == 0L
}

internal data class RadioPlaybackState(
    val guildId: String,
    val stationName: String,
    val streamUrl: String,
    val voiceChannelId: String,
    val status: String,
    val volume: Int,
    val muted: Boolean,
    val paused: Boolean,
    val startedAtMillis: Long,
    val lastError: String?
)

class MusicCommandPort(context: Context) {
    private val app = context.applicationContext
    private val store = MusicDataStore(app)
    private val lyricsClient = MusicLyricsClient()
    private val yt = com.lanzkila.kirinbots.media.YtDlpEngine(app)
    private val ff = com.lanzkila.kirinbots.media.FfmpegEngine()
    private val voiceTransport = KoeVoiceTransport(app)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val players = ConcurrentHashMap<String, Player>()
    private val pendingSelections = ConcurrentHashMap<String, PendingMusicSelection>()
    private val pendingLyrics = ConcurrentHashMap<String, PendingLyricsPanel>()
    private val pendingPlaylistPanels = ConcurrentHashMap<String, PendingPlaylistPanel>()

    @Volatile
    private var presenceRequestListener: ((String) -> Unit)? = null

    fun setPresenceRequestListener(listener: (String) -> Unit) {
        presenceRequestListener = listener
    }

    fun textPrefix(guildId: String): String = store.settings(guildId).prefix

    internal suspend fun startRadio(
        kord: Kord,
        guildId: Snowflake,
        userId: Snowflake,
        textChannelId: Snowflake,
        station: RadioStation
    ): RadioPlaybackState {
        val player = connectForUser(kord, guildId, userId, textChannelId, enforceRequestChannel = false)
        player.queueMutationMutex.withLock {
            require(player.current == null && player.queue.isEmpty()) {
                "Music player sedang digunakan. Hentikan sesi Music dahulu sebelum memulakan Radio."
            }
            player.stopped = false
            player.paused = false
            player.playbackFailed = false
            player.lastPlaybackError = null
            player.positionOffsetSeconds = 0L
            player.loop = false
            player.autoplay = false
            player.radioMuted = false
            player.radioVolume = store.settings(player.guildId).volume
            player.radioStartedAtMillis = System.currentTimeMillis()
            player.panelMessage?.let { runCatching { it.delete() } }
            player.panelMessage = null
            player.renderedPanelKey = null
            val host = runCatching { java.net.URI(station.url).host }.getOrNull() ?: "Internet Stream"
            player.queue.addLast(
                MusicTrack(
                    id = "radio-" + station.id,
                    url = station.url,
                    title = station.name,
                    durationSeconds = 0.0,
                    author = host,
                    source = RADIO_SOURCE
                )
            )
            playNext(player)
        }
        return radioSnapshot(guildId.toString())
            ?: throw IllegalStateException("Sesi Radio tidak berjaya dimulakan.")
    }

    internal fun radioSnapshot(guildId: String): RadioPlaybackState? {
        val player = players[guildId] ?: return null
        val track = player.current?.takeIf { it.source == RADIO_SOURCE } ?: return null
        val status = when {
            player.paused -> "paused"
            player.lastPlaybackError != null -> "reconnecting"
            player.delivered.get() > 0L && player.voiceTransportReady -> "live"
            else -> "connecting"
        }
        return RadioPlaybackState(
            guildId = guildId,
            stationName = track.title,
            streamUrl = track.url,
            voiceChannelId = player.voiceId ?: player.lastVoiceId ?: "",
            status = status,
            volume = player.radioVolume.coerceIn(0, 150),
            muted = player.radioMuted,
            paused = player.paused,
            startedAtMillis = player.radioStartedAtMillis,
            lastError = player.lastPlaybackError
        )
    }

    internal suspend fun setRadioPaused(guildId: String, paused: Boolean): RadioPlaybackState? {
        val player = players[guildId] ?: return null
        if (player.current?.source != RADIO_SOURCE) return null
        if (player.paused == paused) return radioSnapshot(guildId)
        player.paused = paused
        if (paused) {
            player.generation += 1L
            player.producer?.cancel()
            player.producer = null
            while (player.frames.tryReceive().getOrNull() != null) Unit
            player.provider.dispose()
            player.delivered.set(0L)
            player.finished = -1L
            player.notified = -1L
            player.playbackFailed = false
            player.lastPlaybackError = null
            save(player)
        } else {
            player.positionOffsetSeconds = 0L
            restartCurrentStream(player)
        }
        return radioSnapshot(guildId)
    }

    internal suspend fun adjustRadioVolume(guildId: String, delta: Int): RadioPlaybackState? {
        val player = players[guildId] ?: return null
        if (player.current?.source != RADIO_SOURCE) return null
        require(delta in -50..50) { "Perubahan volume Radio tidak sah." }
        player.radioVolume = (player.radioVolume + delta).coerceIn(0, 150)
        if (!player.paused) restartCurrentStream(player)
        return radioSnapshot(guildId)
    }

    internal suspend fun toggleRadioMute(guildId: String): RadioPlaybackState? {
        val player = players[guildId] ?: return null
        if (player.current?.source != RADIO_SOURCE) return null
        player.radioMuted = !player.radioMuted
        if (!player.paused) restartCurrentStream(player)
        return radioSnapshot(guildId)
    }

    internal suspend fun reconnectRadio(guildId: String): RadioPlaybackState? {
        val player = players[guildId] ?: return null
        if (player.current?.source != RADIO_SOURCE) return null
        player.paused = false
        player.positionOffsetSeconds = 0L
        restartCurrentStream(player)
        return radioSnapshot(guildId)
    }

    internal suspend fun stopRadio(guildId: String): Boolean {
        val player = players[guildId] ?: return false
        if (player.current?.source != RADIO_SOURCE) return false
        stopPlayer(player, keepVoice = false)
        player.radioStartedAtMillis = 0L
        player.radioMuted = false
        player.radioVolume = 70
        player.panelMessage?.let { runCatching { it.delete() } }
        player.panelMessage = null
        player.renderedPanelKey = null
        return true
    }

    private fun notifyMusicRequest(query: String) {
        runCatching { presenceRequestListener?.invoke(query) }
            .onFailure { RuntimeEventMonitor.warning("Discord Presence", "Music request activity could not be queued.", it) }
    }

    private val RADIO_SOURCE = "Internet Radio"

private data class FramePacket(val generation: Long, val bytes: ByteArray)
    private data class MusicRequestResolution(
        val tracks: List<MusicTrack>,
        val playlist: YouTubeMusicPlaylist? = null
    )
    private data class PendingMusicSelection(
        val guildId: String,
        val requesterId: String,
        val textChannelId: String,
        val tracks: List<MusicTrack>,
        val expiresAt: Long,
        val ephemeral: Boolean
    )

    private data class PendingLyricsPanel(
        val token: String,
        val guildId: String,
        val requesterId: String,
        val track: MusicTrack,
        val record: MusicLyricsRecord,
        val pages: List<String>,
        val page: Int,
        val accent: Color,
        val ephemeral: Boolean,
        val expiresAt: Long
    )

    private data class PendingPlaylistPanel(
        val token: String,
        val guildId: String,
        val requesterId: String,
        val screen: String = "library",
        val page: Int = 0,
        val libraryPage: Int = 0,
        val playlistName: String? = null,
        val playlistNames: List<String> = emptyList(),
        val notice: String? = null,
        val expiresAt: Long
    )

    private data class QueueTitleReveal(
        val index: Int,
        val track: MusicTrack,
        val label: String
    )

    private inner class Player(val guildId: String) {
        val queue = ConcurrentLinkedDeque<MusicTrack>()
        val frames = Channel<FramePacket>(100)
        val ended = Channel<Long>(Channel.CONFLATED)
        val delivered = AtomicLong(0L)
        @Volatile var playbackTrace: MusicPlaybackTrace? = null
        @Volatile var voiceOutputTaskId: Long? = null
        @Volatile var voiceTransportReady = false
        @Volatile var generation = 0L
        @Volatile var finished = -1L
        @Volatile var notified = -1L
        @Volatile var connection: MediaConnection? = null
        @Volatile var client: Kord? = null
        @Volatile var panelMessage: Message? = null
        @Volatile var renderedPanelKey: String? = null
        val panelMutex = Mutex()
        val queueMutationMutex = Mutex()
        @Volatile var panelTicker: Job? = null
        @Volatile var voiceId: String? = null
        @Volatile var lastVoiceId: String? = null
        @Volatile var textId: String? = null
        @Volatile var current: MusicTrack? = null
        @Volatile var replayTrack: MusicTrack? = null
        @Volatile var stopped: Boolean = false
        @Volatile var accentIndex: Int = 0
        @Volatile var accentKey: String? = null
        @Volatile var paused = false
        @Volatile var radioMuted = false
        @Volatile var radioVolume = 70
        @Volatile var radioStartedAtMillis = 0L
        @Volatile var playbackFailed = false
        @Volatile var lastPlaybackError: String? = null
        @Volatile var positionOffsetSeconds = 0L
        @Volatile var resumeOffsetSeconds = 0L
        @Volatile var resumePaused = false
        @Volatile var voiceEmpty = false
        @Volatile var loop = false
        @Volatile var autoplay = false
        @Volatile var producer: Job? = null
        @Volatile var idle: Job? = null
        @Volatile var checkpoint: Job? = null
        @Volatile var reconnect: Job? = null
        @Volatile var expectedVoiceDisconnectUntilMillis = 0L
        val voiceConnectionEpoch = AtomicLong(0L)
        val voiceConnectionMutex = Mutex()
        val voiceRecoveryMutex = Mutex()
        val votes = ConcurrentHashMap.newKeySet<String>()
        val advanceMutex = Mutex()

        val provider = object : AudioFrameProvider {
            @Volatile private var opusSupported = false
            private val pendingFrame = AtomicReference<FramePacket?>(null)

            override fun onCodecChanged(codec: CodecInstance) {
                opusSupported = OpusCodecInfo.isInstanceOf(codec)
            }

            override fun canProvide(): Boolean {
                if (!opusSupported || paused || !voiceTransportReady) return false

                val buffered = pendingFrame.get()
                if (buffered != null) {
                    if (buffered.generation == generation) return true
                    pendingFrame.compareAndSet(buffered, null)
                }

                while (true) {
                    val next = frames.tryReceive().getOrNull() ?: break
                    if (next.generation == generation && pendingFrame.compareAndSet(null, next)) {
                        return true
                    }
                }

                val gen = generation
                if (current != null && finished == gen && notified != gen) {
                    notified = gen
                    ended.trySend(gen)
                }
                return false
            }

            override fun provideFrame(buffer: ByteBuf): Boolean {
                if (paused || !voiceTransportReady) return false
                val selected = pendingFrame.getAndSet(null) ?: return false
                if (selected.generation != generation) return false

                buffer.writeBytes(selected.bytes)
                val deliveredFrames = delivered.incrementAndGet()
                this@Player.playbackTrace
                    ?.takeIf { it.generation == this@Player.generation && !it.isComplete }
                    ?.recordKoeFrameAccepted()
                    ?.let { RuntimeEventMonitor.info("Music latency", it) }
                if (deliveredFrames == 1L) {
                    lastPlaybackError = null
                    val firstFrameMessage =
                        "Koe accepted the first raw Opus frame (" + selected.bytes.size + " bytes)."
                    logVoiceTrace(this@Player, firstFrameMessage)
                    RuntimeEventMonitor.info("Music voice", firstFrameMessage)
                    scope.launch { refreshPanel(this@Player) }
                }
                return true
            }

            override fun dispose() {
                pendingFrame.set(null)
            }
        }

        init {
            scope.launch {
                for (gen in ended) if (gen == generation) finishTrack(this@Player, gen)
            }
        }
    }

    /**
     * Returns a stable, cross-guild snapshot for Discord Presence.
     * Runtime priority mirrors the Windows implementation: Voice recovery first,
     * then audible playback, pause and finally buffering.
     */
    fun presenceSnapshot(): MusicPresenceSnapshot {
        data class Candidate(
            val priority: Int,
            val guildId: String,
            val snapshot: MusicPresenceSnapshot
        )

        val candidate = players.values.mapNotNull { player ->
            val track = player.current ?: return@mapNotNull null
            if (player.stopped || player.playbackFailed) return@mapNotNull null

            val state = when {
                player.reconnect?.isActive == true -> MusicPresenceState.RECONNECTING
                player.paused -> MusicPresenceState.PAUSED
                !player.voiceTransportReady ||
                    player.connection == null ||
                    player.producer?.isActive != true ||
                    player.delivered.get() <= 0L -> MusicPresenceState.BUFFERING
                else -> MusicPresenceState.PLAYING
            }
            val priority = when (state) {
                MusicPresenceState.RECONNECTING -> 0
                MusicPresenceState.PLAYING -> 1
                MusicPresenceState.PAUSED -> 2
                MusicPresenceState.BUFFERING -> 3
                MusicPresenceState.IDLE -> 4
            }
            Candidate(
                priority = priority,
                guildId = player.guildId,
                snapshot = MusicPresenceSnapshot(state, track.title)
            )
        }.minWithOrNull(compareBy<Candidate>({ it.priority }, { it.guildId }))

        return candidate?.snapshot ?: MusicPresenceSnapshot()
    }

    private fun logVoiceTrace(player: Player, message: String, level: String = "INFO") {
        player.voiceOutputTaskId?.let { taskId ->
            FfmpegLiveConsoleMonitor.log(taskId, message, level)
        }
    }

    private fun finishVoiceTrace(player: Player, success: Boolean, message: String) {
        val taskId = player.voiceOutputTaskId ?: return
        FfmpegLiveConsoleMonitor.finish(taskId, success, message)
        player.voiceOutputTaskId = null
    }

    suspend fun register(
        kord: dev.kord.core.Kord,
        guildId: Snowflake,
        names: MutableSet<String>
    ) {
        suspend fun add(
            name: String,
            description: String,
            builder: ChatInputCreateBuilder.() -> Unit = {}
        ) {
            if (name !in names) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                names += name
            }
        }

        add("play", "Cari dan mainkan audio muzik daripada YouTube") {
            string("query", "Nama lagu atau pautan audio") {
                required = true
                minLength = 2
                maxLength = 500
            }
        }
        add("join", "Sambungkan bot ke voice channel")
        add("pause", "Jeda lagu semasa")
        add("resume", "Sambung lagu yang dijeda")
        add("skip", "Langkau lagu semasa")
        add("stop", "Hentikan player dan kosongkan queue")
        add("queue", "Lihat queue muzik")
        add("nowplaying", "Lihat lagu semasa")
        add("lyrics", "Buka panel lirik lagu yang sedang dimainkan")
        add("loop", "Hidup/matikan loop lagu")
        add("back", "Main semula lagu sebelumnya")
        add("shuffle", "Acak queue")
        add("autoplay", "Hidup/matikan autoplay")
        add("volume", "Tetapkan volume 10 hingga 150 peratus") {
            integer("amount", "Volume 10–150") {
                required = true
                minValue = 10L
                maxValue = 150L
            }
        }
        add("voteskip", "Vote untuk skip lagu")
        add("prefix", "Lihat atau tukar simbol command muzik") {
            subCommand("show", "Lihat prefix server")
            subCommand("set", "Tukar simbol prefix") {
                string("symbol", "Satu hingga tiga simbol seperti = atau !!") {
                    required = true
                    minLength = 1
                    maxLength = 3
                }
            }
            subCommand("reset", "Kembalikan prefix kepada ~")
        }
        add("musicconfig", "Tetapan sistem muzik") {
            subCommand("requestchannel", "Tetapkan channel khas request muzik") {
                channel("channel", "Channel teks untuk menerima request") {
                    required = true
                    channelTypes = listOf(ChannelType.GuildText)
                }
            }
            subCommand("removechannel", "Buang had request channel")
            subCommand("247", "Kekalkan bot dalam voice channel") {
                string("state", "ON atau OFF") {
                    required = true
                    choice("ON", "on")
                    choice("OFF", "off")
                }
            }
            subCommand("voteskip", "Benarkan vote skip") {
                string("state", "ON atau OFF") {
                    required = true
                    choice("ON", "on")
                    choice("OFF", "off")
                }
            }
            subCommand("filter", "Tetapkan filter audio") {
                string("preset", "Preset") {
                    required = true
                    choice("Off", "off")
                    choice("Bass Boost", "bass")
                    choice("Nightcore", "nightcore")
                    choice("Vaporwave", "vaporwave")
                    choice("Karaoke", "karaoke")
                }
            }
            subCommand("skin", "Tetapkan warna player kepada RGB atau HEX") {
                string("color", "RGB/default atau HEX 6 digit seperti #7C5CFF") {
                    required = true
                    minLength = 3
                    maxLength = 7
                }
            }
            subCommand("status", "Lihat tetapan muzik")
            subCommand("resume", "Pulihkan sesi terakhir")
        }
        add("dj", "Tetapan DJ") {
            subCommand("mode", "Hidup/matikan DJ Mode") {
                string("state", "ON atau OFF") {
                    required = true
                    choice("ON", "on")
                    choice("OFF", "off")
                }
            }
            subCommand("role", "Tetapkan role DJ menggunakan Discord Role ID") {
                string("role_id", "Discord Role ID") {
                    required = true
                    minLength = 17
                    maxLength = 20
                }
            }
            subCommand("removerole", "Buang role DJ")
            subCommand("idle", "Auto disconnect idle") {
                integer("minutes", "0 hingga 30 minit") {
                    required = true
                    minValue = 0L
                    maxValue = 30L
                }
            }
            subCommand("status", "Lihat tetapan DJ")
        }
        add("playlist", "Urus playlist muzik per-user") {
            subCommand("save", "Simpan lagu semasa dan queue") {
                string("name", "Nama playlist") { required = true; minLength = 1; maxLength = 50 }
            }
            subCommand("load", "Tambah playlist tersimpan ke queue") {
                string("name", "Nama playlist") { required = true; minLength = 1; maxLength = 50 }
            }
            subCommand("delete", "Padam playlist tersimpan") {
                string("name", "Nama playlist") { required = true; minLength = 1; maxLength = 50 }
            }
            subCommand("list", "Lihat playlist sendiri")
        }
        add("favorites", "Urus favourite muzik") {
            subCommand("toggle", "Tambah/buang lagu semasa daripada favourite")
            subCommand("list", "Lihat favourite sendiri")
        }
        add("equalizer", "Tetapkan equalizer audio") {
            subCommand("set", "Tetapkan Bass/Mid/Treble antara -12 dan +12 dB") {
                integer("bass", "Bass dB") { required = true; minValue = -12L; maxValue = 12L }
                integer("mid", "Mid dB") { required = true; minValue = -12L; maxValue = 12L }
                integer("treble", "Treble dB") { required = true; minValue = -12L; maxValue = 12L }
            }
            subCommand("preset", "Gunakan preset EQ asal Kirin-Bots") {
                string("name", "Preset EQ") {
                    required = true
                    choice("Flat", "flat")
                    choice("Bass", "bass")
                    choice("Vocal", "vocal")
                    choice("Bright", "bright")
                    choice("V-Shape", "vshape")
                }
            }
            subCommand("reset", "Reset equalizer ke 0 dB")
            subCommand("status", "Lihat tetapan equalizer")
        }
        add("karaoke", "Hidup/matikan vocal reduction") {
            string("state", "ON atau OFF") {
                required = true
                choice("ON", "on")
                choice("OFF", "off")
            }
        }
        add("history", "Lihat history lagu server")
        add("mystats", "Lihat statistik muzik per-user")
        add("musicstats", "Lihat statistik muzik server")

        // Preserve the short slash aliases exposed by the Windows Kirin-Bots bot.
        add("j", "Alias pendek /join")
        add("p", "Alias pendek /play") {
            string("query", "Nama lagu atau pautan audio") {
                required = true
                minLength = 2
                maxLength = 500
            }
        }
        add("u", "Alias pendek /pause")
        add("r", "Alias pendek /resume")
        add("k", "Alias pendek /skip")
        add("s", "Alias pendek /stop")
        add("q", "Alias pendek /queue")
        add("l", "Alias pendek /loop")
        add("n", "Alias pendek /nowplaying")
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val i = event.interaction
        val cmd = i.command
        val guildId = i.guildId.toString()
        val rootName = MusicCommandAliases.canonical(cmd.legacyFamilyRootName())
        val sub = cmd.legacyFamilySubCommandName()

        when (rootName) {
            "lyrics" -> {
                val player = players[guildId]
                if (player?.current == null) {
                    i.respondEphemeral { content = "Tiada lagu sedang dimainkan untuk dicari liriknya." }
                    return true
                }
                val response = i.deferEphemeralResponse()
                try {
                    val panel = createLyricsPanel(guildId, i.user.id.toString(), player, ephemeral = true)
                    response.respond { buildLyricsPanel(panel) }
                } catch (error: Exception) {
                    response.respond { content = "❌ " + safe(error.message ?: "Lirik gagal dimuatkan.") }
                }
                return true
            }
            "play" -> {
                val query = cmd.strings["query"].orEmpty().trim()
                if (query.length !in 2..500) {
                    i.respondEphemeral { content = "Nama lagu atau link mesti 2–500 aksara." }
                    return true
                }
                val response = i.deferEphemeralResponse()
                try {
                    val player = connectForUser(event)
                    notifyMusicRequest(query)
                    val resolved = resolveMusicRequest(query, i.user.id.toString())
                    val playlist = resolved.playlist
                    val tracks = resolved.tracks
                    if (playlist != null) {
                        val accepted = enqueueMany(player, tracks)
                        response.respond {
                            content = playlistReceipt(playlist, accepted, player)
                            requestActionRow(accepted.first(), player)
                        }
                    } else if (tracks.size > 1) {
                        val token = selectionToken()
                        pendingSelections[token] = PendingMusicSelection(
                            guildId = guildId,
                            requesterId = i.user.id.toString(),
                            textChannelId = i.channelId.toString(),
                            tracks = tracks,
                            expiresAt = System.currentTimeMillis() + SELECTION_TTL_MS,
                            ephemeral = true
                        )
                        response.respond {
                            content = "🔎 **Music Search** — pilih lagu yang betul. Pilihan tamat dalam 5 minit."
                            actionRow {
                                stringSelect("music:search:$token") {
                                    placeholder = "Pilih lagu untuk dimainkan"
                                    allowedValues = 1..1
                                    tracks.take(25).forEachIndexed { index, track ->
                                        option(safe(track.title).take(95), index.toString()) {
                                            description = safe(track.author + " • " + time(track.durationSeconds.toLong())).take(95)
                                        }
                                    }
                                }
                            }
                        }
                    } else {
                        val track = tracks.single()
                        val accepted = enqueue(player, track)
                        val status = playbackStatus(player, accepted)
                        response.respond {
                            content = status + ": **" + safe(accepted.title) + "** — " + safe(accepted.author)
                            requestActionRow(accepted, player)
                        }
                    }
                } catch (error: Exception) {
                    response.respond {
                        content = "❌ " + safe(error.message ?: "Request muzik gagal.")
                    }
                }
                return true
            }

            "join" -> {
                try {
                    val player = connectForUser(event)
                    i.respondPublic {
                        musicJoinNoticeCard(player, i.user.id.toString())
                    }
                } catch (error: Exception) {
                    i.respondEphemeral { content = "❌ " + safe(error.message ?: "Gagal masuk voice.") }
                }
                return true
            }

            "pause", "resume", "skip", "stop", "queue", "nowplaying",
            "loop", "back", "shuffle", "autoplay", "volume", "voteskip" -> {
                val player = players[guildId]
                if (player == null) {
                    i.respondEphemeral { content = "Gunakan /play atau /join dahulu." }
                    return true
                }
                if (!sameVoice(event, player)) {
                    i.respondEphemeral { content = "Masuk voice channel yang sama dengan bot." }
                    return true
                }
                if (!canControl(event, player)) {
                    i.respondEphemeral { content = "DJ Mode aktif. Hanya DJ atau moderator boleh kawal." }
                    return true
                }
                when (rootName) {
                    "pause" -> {
                        if (player.current == null || player.paused) i.respondEphemeral { content = "Tiada lagu untuk dijeda." }
                        else {
                            player.paused = true
                            save(player)
                            i.respondEphemeral { content = "⏸️ Muzik dijeda." }
                        }
                    }
                    "resume" -> {
                        if (player.current == null || !player.paused) i.respondEphemeral { content = "Tiada lagu dijeda." }
                        else {
                            player.paused = false
                            i.respondEphemeral { content = "▶️ Muzik disambung." }
                        }
                    }
                    "skip" -> skipCommand(event, player)
                    "stop" -> {
                        stopPlayer(player, store.settings(guildId).twentyFourSeven)
                        i.respondEphemeral { content = "⏹️ Player dihentikan." }
                    }
                    "queue" -> i.respondPublic { queueCard(player) }
                    "nowplaying" -> i.respondPublic { content = nowPlaying(player) }
                    "loop" -> {
                        player.loop = !player.loop
                        save(player)
                        i.respondEphemeral { content = "Loop " + (if (player.loop) "ON" else "OFF") }
                    }
                    "back" -> {
                        val previous = store.history(guildId, 2).firstOrNull()
                        if (previous == null) i.respondEphemeral { content = "Belum ada history lagu." }
                        else {
                            player.current?.let { player.queue.addFirst(it) }
                            skipCurrent(player, previous)
                            i.respondEphemeral { content = "⏮️ Main semula: " + safe(previous.title) }
                        }
                    }
                    "shuffle" -> {
                        val shuffled = player.queue.toMutableList().shuffled()
                        player.queue.clear()
                        shuffled.forEach(player.queue::addLast)
                        save(player)
                        i.respondEphemeral { content = "🔀 Queue diacak." }
                    }
                    "autoplay" -> {
                        player.autoplay = !player.autoplay
                        save(player)
                        i.respondEphemeral { content = "Autoplay " + (if (player.autoplay) "ON" else "OFF") }
                    }
                    "volume" -> {
                        val amount = (cmd.integers["amount"]?.toInt() ?: 70).coerceIn(10, 150)
                        updateSettings(guildId) { it.copy(volume = amount) }
                        restartCurrentStream(player)
                        i.respondEphemeral { content = "🔊 Volume " + amount + "% digunakan." }
                    }
                    "voteskip" -> voteSkip(event, player)
                }
                refreshPanel(player)
                return true
            }

            "prefix" -> {
                when (sub) {
                    "show" -> i.respondEphemeral {
                        content = "Prefix server ini ialah `" + store.settings(guildId).prefix + "`. Contoh: `" + store.settings(guildId).prefix + "p nama lagu`."
                    }
                    "set" -> {
                        if (!requireManageGuild(event)) return true
                        val prefix = cmd.strings["symbol"].orEmpty()
                        if (!MusicPrefixCommands.isValidPrefix(prefix)) {
                            i.respondEphemeral { content = "❌ Prefix mesti 1–3 simbol tanpa huruf, nombor atau ruang." }
                        } else {
                            updateSettings(guildId) { it.copy(prefix = prefix) }
                            i.respondEphemeral { content = "✅ Prefix ditukar kepada `" + prefix + "`. Contoh: `" + prefix + "p nama lagu`." }
                        }
                    }
                    "reset" -> {
                        if (!requireManageGuild(event)) return true
                        updateSettings(guildId) { it.copy(prefix = MusicPrefixCommands.DEFAULT_PREFIX) }
                        i.respondEphemeral { content = "✅ Prefix dikembalikan kepada `~`." }
                    }
                    else -> i.respondEphemeral { content = "Gunakan /music settings show, set atau reset." }
                }
                return true
            }

            "musicconfig" -> {
                if (!requireManageGuild(event)) return true
                when (sub) {
                    "requestchannel" -> {
                        val selected = cmd.channels["channel"]?.id
                            ?: throw IllegalArgumentException("Pilih channel teks untuk request muzik.")
                        val target = runCatching { i.getGuild().getChannel(selected) }.getOrNull()
                            ?: throw IllegalArgumentException("Channel request tidak dijumpai dalam server ini.")
                        require(target.type == ChannelType.GuildText) {
                            "Request channel mesti channel teks."
                        }
                        updateSettings(guildId) { it.copy(requestChannelId = selected.toString()) }
                        i.respondEphemeral { content = "✅ Request channel ditetapkan kepada <#" + selected + ">." }
                    }
                    "removechannel" -> {
                        updateSettings(guildId) { it.copy(requestChannelId = null) }
                        i.respondEphemeral { content = "✅ Had request channel dibuang." }
                    }
                    "247" -> {
                        val enabled = cmd.strings["state"] == "on"
                        updateSettings(guildId) { it.copy(twentyFourSeven = enabled) }
                        i.respondEphemeral { content = "24/7 Voice " + (if (enabled) "ON" else "OFF") }
                    }
                    "voteskip" -> {
                        val enabled = cmd.strings["state"] == "on"
                        updateSettings(guildId) { it.copy(voteSkip = enabled) }
                        i.respondEphemeral { content = "Vote Skip " + (if (enabled) "ON" else "OFF") }
                    }
                    "filter" -> {
                        val preset = cmd.strings["preset"] ?: "off"
                        updateSettings(guildId) { it.copy(filter = preset, karaokeMode = preset == "karaoke") }
                        players[guildId]?.let(::restartCurrentStream)
                        i.respondEphemeral { content = "Filter " + preset.uppercase() + " digunakan." }
                    }
                    "skin" -> {
                        val selection = MusicPlayerSkin.parse(cmd.strings["color"])
                        updateSettings(guildId) {
                            it.copy(playerColor = selection.color, playerColorMode = selection.mode)
                        }
                        players[guildId]?.let { refreshPanel(it) }
                        i.respondEphemeral {
                            content = "🎨 Player skin ditetapkan kepada **" + MusicPlayerSkin.label(selection) + "**."
                        }
                    }
                    "status" -> i.respondEphemeral { content = configText(store.settings(guildId)) }
                    "resume" -> {
                        try {
                            restoreForUser(event)
                            i.respondEphemeral { content = "♻️ Sesi dipulihkan; lagu semasa dimainkan semula dari awal." }
                        } catch (error: Exception) {
                            i.respondEphemeral { content = "❌ " + safe(error.message ?: "Tiada sesi lama.") }
                        }
                    }
                    else -> i.respondEphemeral { content = "Subcommand musicconfig tidak dikenali." }
                }
                return true
            }

            "playlist" -> {
                val userId = i.user.id.toString()
                when (sub) {
                    "save" -> {
                        val name = cmd.strings["name"].orEmpty()
                        val player = players[guildId]
                        val tracks = if (player == null) emptyList() else listOfNotNull(player.current) + player.queue
                        if (tracks.isEmpty()) {
                            i.respondEphemeral { content = "Tiada lagu dalam player untuk disimpan." }
                        } else {
                            store.savePlaylist(guildId, userId, name, tracks)
                            i.respondEphemeral { content = "💾 Playlist **" + safe(name) + "** disimpan (" + tracks.size + " lagu)." }
                        }
                    }
                    "load" -> {
                        try {
                            val name = cmd.strings["name"].orEmpty()
                            val tracks = store.playlist(guildId, userId, name)
                                ?: throw IllegalArgumentException("Playlist itu tidak dijumpai.")
                            val player = connectForUser(event)
                            val available = (MAX_QUEUE - player.queue.size).coerceAtLeast(0)
                            val selected = tracks.take(available)
                            if (selected.isEmpty()) throw IllegalStateException("Queue sudah penuh.")
                            selected.forEach { enqueue(player, it.copy(requesterId = userId)) }
                            i.respondEphemeral { content = "✅ Playlist **" + safe(name) + "** ditambah (" + selected.size + " lagu)." }
                        } catch (error: Exception) {
                            i.respondEphemeral { content = "❌ " + safe(error.message ?: "Playlist gagal dimuatkan.") }
                        }
                    }
                    "delete" -> {
                        val removed = store.deletePlaylist(guildId, userId, cmd.strings["name"].orEmpty())
                        i.respondEphemeral { content = if (removed) "✅ Playlist dipadam." else "Playlist tidak dijumpai." }
                    }
                    "list" -> {
                        val panel = createPlaylistPanelSession(guildId, userId)
                        i.respondEphemeral { buildPlaylistPanel(panel) }
                    }
                    else -> i.respondEphemeral { content = "Subcommand playlist tidak dikenali." }
                }
                return true
            }

            "favorites" -> {
                val userId = i.user.id.toString()
                when (sub) {
                    "toggle" -> {
                        val track = players[guildId]?.current
                        if (track == null) i.respondEphemeral { content = "Tiada lagu semasa untuk disimpan." }
                        else {
                            val added = store.toggleFavorite(userId, track)
                            i.respondEphemeral {
                                content = if (added) "⭐ **" + safe(track.title) + "** ditambah ke favourite."
                                else "☆ **" + safe(track.title) + "** dibuang daripada favourite."
                            }
                        }
                    }
                    "list" -> {
                        val tracks = store.favorites(userId)
                        i.respondEphemeral {
                            content = if (tracks.isEmpty()) "Belum ada lagu favourite."
                            else "## ⭐ Favourite Saya\n" + tracks.take(12).mapIndexed { index, track ->
                                (index + 1).toString() + ". **" + safe(track.title) + "** — " + safe(track.author)
                            }.joinToString("\n")
                        }
                    }
                    else -> i.respondEphemeral { content = "Subcommand favorites tidak dikenali." }
                }
                return true
            }

            "equalizer" -> {
                if (!requireManageGuild(event)) return true
                val settings = store.settings(guildId)
                when (sub) {
                    "set" -> {
                        val bass = (cmd.integers["bass"]?.toInt() ?: 0).coerceIn(-12, 12)
                        val mid = (cmd.integers["mid"]?.toInt() ?: 0).coerceIn(-12, 12)
                        val treble = (cmd.integers["treble"]?.toInt() ?: 0).coerceIn(-12, 12)
                        updateSettings(guildId) { it.copy(bass = bass, mid = mid, treble = treble) }
                        players[guildId]?.let(::restartCurrentStream)
                        i.respondEphemeral { content = "🎚️ EQ digunakan: Bass " + bass + " dB · Mid " + mid + " dB · Treble " + treble + " dB." }
                    }
                    "preset" -> {
                        val preset = MusicEqualizerPresets.find(cmd.strings["name"])
                        if (preset == null) {
                            i.respondEphemeral { content = "Preset EQ tidak dikenali." }
                        } else {
                            updateSettings(guildId) {
                                it.copy(bass = preset.bass, mid = preset.mid, treble = preset.treble)
                            }
                            players[guildId]?.let(::restartCurrentStream)
                            i.respondEphemeral {
                                content = "🎚️ Preset " + preset.name.uppercase() + " digunakan: Bass " +
                                    preset.bass + " dB · Mid " + preset.mid + " dB · Treble " + preset.treble + " dB."
                            }
                        }
                    }
                    "reset" -> {
                        updateSettings(guildId) { it.copy(bass = 0, mid = 0, treble = 0) }
                        players[guildId]?.let(::restartCurrentStream)
                        i.respondEphemeral { content = "✅ Equalizer direset ke 0 dB." }
                    }
                    "status" -> i.respondEphemeral {
                        content = "🎚️ Equalizer: Bass " + settings.bass + " dB · Mid " + settings.mid + " dB · Treble " + settings.treble + " dB."
                    }
                    else -> i.respondEphemeral { content = "Gunakan /music equalizer set, reset atau status." }
                }
                return true
            }

            "karaoke" -> {
                if (!requireManageGuild(event)) return true
                val enabled = cmd.strings["state"] == "on"
                updateSettings(guildId) { it.copy(karaokeMode = enabled) }
                players[guildId]?.let(::restartCurrentStream)
                i.respondEphemeral { content = "🎤 Karaoke / vocal reduction " + (if (enabled) "ON" else "OFF") + "." }
                return true
            }

            "history" -> {
                val tracks = store.history(guildId, 15)
                i.respondPublic {
                    content = if (tracks.isEmpty()) "Belum ada history lagu."
                    else "## 🕘 Music History\n" + tracks.mapIndexed { index, track ->
                        (index + 1).toString() + ". **" + safe(track.title) + "** — " + safe(track.author)
                    }.joinToString("\n")
                }
                return true
            }

            "mystats" -> {
                val stats = store.userStats(guildId, i.user.id.toString())
                i.respondEphemeral {
                    content = "## 🎧 Music Stats\nRequests: **" + stats.requests + "** · Played: **" + stats.played +
                        "**\nMasa didengar: **" + time(stats.seconds) + "**\nTop Track: " +
                        (stats.topTrack?.let(::safe) ?: "—") + "\nTop Artist: " +
                        (stats.topArtist?.let(::safe) ?: "—")
                }
                return true
            }

            "musicstats" -> {
                val stats = store.serverStats(guildId)
                i.respondPublic {
                    content = "## 🎧 Server Music Stats\nTop Requester: " +
                        (stats.topRequesterId?.let { "<@" + it + "> · " + stats.topRequesterRequests + " requests" } ?: "—") +
                        "\nTop Track: " + (stats.topTrack?.let(::safe) ?: "—") + " ×" + stats.topTrackPlays +
                        "\nTop Artist: " + (stats.topArtist?.let(::safe) ?: "—") + " ×" + stats.topArtistPlays
                }
                return true
            }

            "dj" -> {
                if (!requireManageGuild(event)) return true
                when (sub) {
                    "mode" -> {
                        val enabled = cmd.strings["state"] == "on"
                        updateSettings(guildId) { it.copy(djMode = enabled) }
                        i.respondEphemeral { content = "DJ Mode " + (if (enabled) "ON" else "OFF") }
                    }
                    "role" -> {
                        val roleId = cmd.strings["role_id"]?.trim().orEmpty()
                        val role = runCatching { i.getGuild().getRole(Snowflake(roleId)) }.getOrNull()
                        if (role == null || role.managed || role.id == i.guildId) {
                            i.respondEphemeral { content = "❌ Role ID tidak sah atau role itu tidak boleh digunakan." }
                        } else {
                            updateSettings(guildId) { it.copy(djRoleId = roleId) }
                            i.respondEphemeral { content = "✅ DJ role ditetapkan kepada **" + safe(role.name) + "**." }
                        }
                    }
                    "removerole" -> {
                        updateSettings(guildId) { it.copy(djRoleId = null) }
                        i.respondEphemeral { content = "✅ DJ role dibuang." }
                    }
                    "idle" -> {
                        val minutes = (cmd.integers["minutes"]?.toInt() ?: 5).coerceIn(0, 30)
                        updateSettings(guildId) { it.copy(idleMinutes = minutes) }
                        i.respondEphemeral {
                            content = "Idle disconnect: " + (if (minutes == 0) "OFF" else minutes.toString() + " minit")
                        }
                    }
                    "status" -> i.respondEphemeral { content = djText(store.settings(guildId)) }
                    else -> i.respondEphemeral { content = "Subcommand DJ tidak dikenali." }
                }
                return true
            }
        }
        return false
    }


    private suspend fun showEphemeralTrackSelection(
        event: GuildSelectMenuInteractionCreateEvent,
        title: String,
        tracks: List<MusicTrack>
    ) {
        val interaction = event.interaction
        if (tracks.isEmpty()) {
            interaction.respondEphemeral { content = "$title belum mempunyai lagu." }
            return
        }
        val token = selectionToken()
        val requesterId = interaction.user.id.toString()
        pendingSelections[token] = PendingMusicSelection(
            guildId = interaction.guildId.toString(),
            requesterId = requesterId,
            textChannelId = interaction.channelId.toString(),
            tracks = tracks.take(25).map { it.copy(requesterId = requesterId, requestId = null) },
            expiresAt = System.currentTimeMillis() + SELECTION_TTL_MS,
            ephemeral = true
        )
        interaction.respondEphemeral {
            content = "$title — pilih lagu untuk dimainkan. Pilihan tamat dalam 5 minit."
            actionRow {
                stringSelect("music:search:$token") {
                    placeholder = "Pilih lagu"
                    allowedValues = 1..1
                    tracks.take(25).forEachIndexed { index, track ->
                        option(safe(track.title).take(95), index.toString()) {
                            description = safe(track.author + " • " + time(track.durationSeconds.toLong())).take(95)
                        }
                    }
                }
            }
        }
    }

    private suspend fun showPublicTrackSelection(
        kord: Kord,
        guildId: String,
        requesterId: String,
        textChannelId: String,
        title: String,
        tracks: List<MusicTrack>
    ) {
        val channel = kord.getChannel(Snowflake(textChannelId)) as? MessageChannelBehavior
            ?: throw IllegalStateException("Text channel tidak dijumpai.")
        if (tracks.isEmpty()) {
            channel.createMessage { content = "$title belum mempunyai lagu." }
            return
        }
        val token = selectionToken()
        pendingSelections[token] = PendingMusicSelection(
            guildId = guildId,
            requesterId = requesterId,
            textChannelId = textChannelId,
            tracks = tracks.take(25).map { it.copy(requesterId = requesterId, requestId = null) },
            expiresAt = System.currentTimeMillis() + SELECTION_TTL_MS,
            ephemeral = false
        )
        channel.createMessage {
            content = "$title — pilih lagu untuk dimainkan. Pilihan tamat dalam 5 minit."
            actionRow {
                stringSelect("music:search:$token") {
                    placeholder = "Pilih lagu"
                    allowedValues = 1..1
                    tracks.take(25).forEachIndexed { index, track ->
                        option(safe(track.title).take(95), index.toString()) {
                            description = safe(track.author + " • " + time(track.durationSeconds.toLong())).take(95)
                        }
                    }
                }
            }
        }
    }

    private suspend fun showPublicSearchMenu(
        kord: Kord,
        guildId: String,
        requesterId: String,
        textChannelId: String,
        tracks: List<MusicTrack>
    ) {
        val token = selectionToken()
        pendingSelections[token] = PendingMusicSelection(
            guildId = guildId,
            requesterId = requesterId,
            textChannelId = textChannelId,
            tracks = tracks,
            expiresAt = System.currentTimeMillis() + SELECTION_TTL_MS,
            ephemeral = false
        )
        val channel = kord.getChannel(Snowflake(textChannelId)) as? MessageChannelBehavior
            ?: throw IllegalStateException("Text channel tidak dijumpai.")
        channel.createMessage {
            content = "🔎 **Music Search** — pilih lagu yang betul. Pilihan tamat dalam 5 minit."
            actionRow {
                stringSelect("music:search:" + token) {
                    placeholder = "Pilih lagu untuk dimainkan"
                    allowedValues = 1..1
                    tracks.take(25).forEachIndexed { index, track ->
                        option(safe(track.title).take(95), index.toString()) {
                            description = safe(track.author + " • " + time(track.durationSeconds.toLong())).take(95)
                        }
                    }
                }
            }
        }
    }

    private suspend fun skipForUser(kord: Kord, guildId: Snowflake, userId: Snowflake, player: Player): String {
        if (player.current == null) return "Tiada lagu sedang dimainkan."
        val settings = store.settings(player.guildId)
        val guild = kord.getGuild(guildId)
        val member = guild.getMember(userId)
        val permissions = member.getPermissions()
        val privileged = Permission.ManageGuild in permissions || Permission.ManageMessages in permissions
        if (settings.voteSkip && !privileged) {
            val voice = player.voiceId?.let { guild.getChannel(Snowflake(it)) as? BaseVoiceChannelBehavior }
            val humans = voice?.voiceStates?.toList()?.count { state ->
                state.getMemberOrNull()?.isBot == false
            } ?: 1
            player.votes.add(userId.toString())
            val needed = ceil(humans * 0.5).toInt().coerceAtLeast(1)
            if (player.votes.size < needed) {
                return "🗳️ Vote skip: " + player.votes.size + "/" + needed
            }
        }
        player.votes.clear()
        skipCurrent(player)
        return "⏭️ Lagu dilangkau."
    }

    suspend fun handleMessage(event: MessageCreateEvent, kord: Kord): Boolean {
        val guildId = event.guildId?.toString() ?: return false
        val message = event.message
        val author = message.author ?: return false
        if (author.isBot || message.content.isBlank()) return false
        val settings = store.settings(guildId)

        val newPrefix = MusicPrefixCommands.prefixChange(message.content, settings.prefix)
        if (newPrefix != null) {
            val member = event.member ?: kord.getGuild(Snowflake(guildId)).getMember(author.id)
            if (Permission.ManageGuild !in member.getPermissions()) {
                message.channel.createMessage("❌ Hanya ahli dengan permission Manage Server boleh menukar prefix.")
                return true
            }
            updateSettings(guildId) { it.copy(prefix = newPrefix) }
            message.channel.createMessage(
                "✅ Prefix bot ditukar daripada " + settings.prefix + " kepada " + newPrefix +
                    ". Contoh command muzik: " + newPrefix + "p nama lagu."
            )
            return true
        }

        val parsed = MusicPrefixCommands.parse(message.content, settings.prefix) ?: return false
        val guildSnowflake = Snowflake(guildId)
        val userId = author.id
        val channelId = message.channelId
        val argument = parsed.argument.orEmpty()
        val words = argument.split(Regex("\\s+")).filter { it.isNotBlank() }
        val command = parsed.name

        try {
            when (command) {
                "lyrics" -> {
                    val player = players[guildId]
                    if (player?.current == null) {
                        message.channel.createMessage("Tiada lagu sedang dimainkan untuk dicari liriknya.")
                    } else {
                        try {
                            val panel = createLyricsPanel(guildId, userId.toString(), player, ephemeral = false)
                            message.channel.createMessage { buildLyricsPanel(panel) }
                        } catch (error: Exception) {
                            message.channel.createMessage("❌ " + safe(error.message ?: "Lirik gagal dimuatkan."))
                        }
                    }
                }
                "playdirect", "playselect" -> {
                    if (argument.isBlank()) {
                        message.channel.createMessage("❌ Masukkan nama lagu atau link selepas " + settings.prefix + command + ".")
                        return true
                    }
                    val player = connectForUser(kord, guildSnowflake, userId, channelId)
                    notifyMusicRequest(argument)
                    val resolved = resolveMusicRequest(argument, userId.toString())
                    val tracks = resolved.tracks
                    val playlist = resolved.playlist
                    if (playlist != null) {
                        val accepted = enqueueMany(player, tracks)
                        message.channel.createMessage {
                            content = playlistReceipt(playlist, accepted, player)
                            requestActionRow(accepted.first(), player)
                        }
                    } else if (command == "playselect" && tracks.size > 1) {
                        showPublicSearchMenu(kord, guildId, userId.toString(), channelId.toString(), tracks)
                    } else {
                        val track = tracks.first()
                        val accepted = enqueue(player, track)
                        message.channel.createMessage {
                            content = playbackStatus(player, accepted) + ": **" + safe(accepted.title) + "** — " + safe(accepted.author)
                            requestActionRow(accepted, player)
                        }
                    }
                }
                "join" -> {
                    val player = connectForUser(kord, guildSnowflake, userId, channelId)
                    message.channel.createMessage {
                        musicJoinNoticeCard(player, userId.toString())
                    }
                }
                "pause", "resume", "skip", "stop", "queue", "nowplaying",
                "loop", "back", "shuffle", "autoplay", "volume", "voteskip" -> {
                    val player = players[guildId]
                    if (player == null) {
                        message.channel.createMessage("Gunakan " + settings.prefix + "j atau " + settings.prefix + "p dahulu.")
                        return true
                    }
                    if (!sameVoice(kord, guildSnowflake, userId, player)) {
                        message.channel.createMessage("Masuk voice channel yang sama dengan bot.")
                        return true
                    }
                    if (!canControl(kord, guildSnowflake, userId, player)) {
                        message.channel.createMessage("❌ DJ Mode aktif. Hanya DJ atau moderator boleh kawal playback.")
                        return true
                    }
                    when (command) {
                        "pause" -> {
                            if (player.current == null || player.paused) message.channel.createMessage("Tiada lagu untuk dijeda.")
                            else {
                                player.paused = true
                                save(player)
                                message.channel.createMessage("⏸️ Muzik dijeda.")
                            }
                        }
                        "resume" -> {
                            if (player.current == null || !player.paused) message.channel.createMessage("Tiada lagu dijeda.")
                            else {
                                player.paused = false
                                message.channel.createMessage("▶️ Muzik disambung.")
                            }
                        }
                        "skip" -> message.channel.createMessage(skipForUser(kord, guildSnowflake, userId, player))
                        "voteskip" -> {
                            if (!store.settings(guildId).voteSkip) message.channel.createMessage("Vote Skip belum diaktifkan oleh admin.")
                            else message.channel.createMessage(skipForUser(kord, guildSnowflake, userId, player))
                        }
                        "stop" -> {
                            stopPlayer(player, store.settings(guildId).twentyFourSeven)
                            message.channel.createMessage("⏹️ Player dihentikan.")
                        }
                        "queue" -> message.channel.createMessage { queueCard(player) }
                        "nowplaying" -> {
                            message.channel.createMessage(nowPlaying(player))
                            refreshPanel(player)
                        }
                        "loop" -> {
                            player.loop = !player.loop
                            save(player)
                            message.channel.createMessage("Loop " + if (player.loop) "ON" else "OFF")
                        }
                        "back" -> {
                            val previous = store.history(guildId, 2).firstOrNull()
                            if (previous == null) message.channel.createMessage("Belum ada history lagu.")
                            else {
                                player.current?.let { player.queue.addFirst(it) }
                                skipCurrent(player, previous)
                                message.channel.createMessage("⏮️ Main semula: " + safe(previous.title))
                            }
                        }
                        "shuffle" -> {
                            val shuffled = player.queue.toMutableList().shuffled()
                            player.queue.clear()
                            shuffled.forEach(player.queue::addLast)
                            save(player)
                            message.channel.createMessage("🔀 Queue diacak.")
                        }
                        "autoplay" -> {
                            player.autoplay = !player.autoplay
                            save(player)
                            message.channel.createMessage("Autoplay " + if (player.autoplay) "ON" else "OFF")
                        }
                        "volume" -> {
                            val amount = argument.toIntOrNull()
                            if (amount == null || amount !in 10..150) {
                                message.channel.createMessage("❌ Gunakan " + settings.prefix + "v 10-150.")
                            } else {
                                updateSettings(guildId) { it.copy(volume = amount) }
                                restartCurrentStream(player)
                                message.channel.createMessage("🔊 Volume ditetapkan kepada " + amount + "%.")
                            }
                        }
                    }
                    refreshPanel(player)
                }
                "history" -> showPublicTrackSelection(
                    kord, guildId, userId.toString(), channelId.toString(),
                    "🕘 Music History", store.history(guildId, 10).asReversed()
                )
                "favorites" -> showPublicTrackSelection(
                    kord, guildId, userId.toString(), channelId.toString(),
                    "❤️ Favourite Music", store.favorites(userId.toString(), 25)
                )
                "playlist" -> {
                    val sub = words.firstOrNull()?.lowercase().orEmpty()
                    val name = words.drop(1).joinToString(" ")
                    when (sub) {
                        "list" -> message.channel.createMessage(playlistText(guildId, userId.toString()))
                        "save" -> {
                            val player = players[guildId]
                            val tracks = if (player == null) emptyList() else listOfNotNull(player.current) + player.queue
                            if (tracks.isEmpty()) message.channel.createMessage("Tiada lagu dalam player untuk disimpan.")
                            else {
                                if (name.isBlank()) throw IllegalArgumentException("Masukkan nama playlist.")
                                store.savePlaylist(guildId, userId.toString(), name, tracks)
                                message.channel.createMessage("💾 Playlist **" + safe(name) + "** disimpan (" + tracks.size + " lagu).")
                            }
                        }
                        "load" -> {
                            if (name.isBlank()) throw IllegalArgumentException("Masukkan nama playlist.")
                            val tracks = store.playlist(guildId, userId.toString(), name)
                                ?: throw IllegalArgumentException("Playlist itu tidak dijumpai.")
                            val player = connectForUser(kord, guildSnowflake, userId, channelId)
                            val available = (MAX_QUEUE - player.queue.size).coerceAtLeast(0)
                            val selected = tracks.take(available)
                            if (selected.isEmpty()) throw IllegalStateException("Queue sudah penuh.")
                            selected.forEach { enqueue(player, it.copy(requesterId = userId.toString())) }
                            refreshPanel(player)
                            message.channel.createMessage("✅ Playlist **" + safe(name) + "** ditambah (" + selected.size + " lagu).")
                        }
                        "delete", "remove" -> {
                            if (name.isBlank()) throw IllegalArgumentException("Masukkan nama playlist.")
                            val removed = store.deletePlaylist(guildId, userId.toString(), name)
                            message.channel.createMessage(if (removed) "✅ Playlist dipadam." else "Playlist tidak dijumpai.")
                        }
                        else -> message.channel.createMessage("Gunakan " + settings.prefix + "playlist save|load|delete <nama> atau " + settings.prefix + "playlist list.")
                    }
                }
                "filter" -> {
                    val member = event.member ?: kord.getGuild(guildSnowflake).getMember(userId)
                    if (Permission.ManageGuild !in member.getPermissions()) {
                        message.channel.createMessage("❌ Filter audio memerlukan permission Manage Server.")
                    } else {
                        val preset = words.firstOrNull()?.lowercase()
                            ?: throw IllegalArgumentException("Gunakan " + settings.prefix + "filter off|bass|nightcore|vaporwave|karaoke.")
                        if (preset !in setOf("off", "bass", "nightcore", "vaporwave", "karaoke")) {
                            throw IllegalArgumentException("Preset filter: off, bass, nightcore, vaporwave atau karaoke.")
                        }
                        updateSettings(guildId) { it.copy(filter = preset, karaokeMode = preset == "karaoke") }
                        players[guildId]?.let(::restartCurrentStream)
                        message.channel.createMessage("🎛️ Filter audio ditetapkan kepada **" + preset.uppercase() + "**.")
                    }
                }
                "247" -> {
                    val member = event.member ?: kord.getGuild(guildSnowflake).getMember(userId)
                    if (Permission.ManageGuild !in member.getPermissions()) {
                        message.channel.createMessage("❌ Tetapan 24/7 memerlukan permission Manage Server.")
                    } else {
                        val value = words.firstOrNull()?.lowercase()
                        if (value !in setOf("on", "off")) {
                            throw IllegalArgumentException("Gunakan " + settings.prefix + "247 on atau off.")
                        }
                        updateSettings(guildId) { it.copy(twentyFourSeven = value == "on") }
                        message.channel.createMessage("🔁 24/7 Voice " + value!!.uppercase() + ".")
                    }
                }
                "skin" -> {
                    val member = event.member ?: kord.getGuild(guildSnowflake).getMember(userId)
                    if (Permission.ManageGuild !in member.getPermissions()) {
                        message.channel.createMessage("❌ Player skin memerlukan permission Manage Server.")
                    } else if (argument.isBlank()) {
                        val current = MusicPlayerSkin.fromStored(settings.playerColor, settings.playerColorMode)
                        message.channel.createMessage(
                            "🎨 Player skin semasa: **" + MusicPlayerSkin.label(current) + "**."
                        )
                    } else {
                        val selection = MusicPlayerSkin.parse(argument)
                        updateSettings(guildId) {
                            it.copy(playerColor = selection.color, playerColorMode = selection.mode)
                        }
                        message.channel.createMessage("🎨 Player skin ditetapkan kepada **" + MusicPlayerSkin.label(selection) + "**.")
                        players[guildId]?.let { refreshPanel(it) }
                    }
                }
                "dj" -> {
                    val member = event.member ?: kord.getGuild(guildSnowflake).getMember(userId)
                    if (Permission.ManageGuild !in member.getPermissions()) {
                        message.channel.createMessage("❌ DJ settings memerlukan permission Manage Server.")
                        return true
                    }
                    when (words.firstOrNull()?.lowercase().orEmpty()) {
                        "on", "off", "mode" -> {
                            val value = words.lastOrNull()?.lowercase()
                            if (value !in setOf("on", "off")) throw IllegalArgumentException("Gunakan " + settings.prefix + "dj on atau off.")
                            updateSettings(guildId) { it.copy(djMode = value == "on") }
                            message.channel.createMessage("✅ DJ Mode " + value?.uppercase().orEmpty() + ".")
                        }
                        "role" -> {
                            val roleId = message.mentionedRoleIds.firstOrNull()?.toString() ?: words.getOrNull(1)
                            if (roleId == null || roleId.length !in 17..20) throw IllegalArgumentException("Gunakan " + settings.prefix + "dj role @Role.")
                            updateSettings(guildId) { it.copy(djRoleId = roleId) }
                            message.channel.createMessage("✅ DJ Role disimpan.")
                        }
                        "removerole" -> {
                            updateSettings(guildId) { it.copy(djRoleId = null) }
                            message.channel.createMessage("✅ DJ Role dibuang.")
                        }
                        "idle" -> {
                            val minutes = words.getOrNull(1)?.toIntOrNull()
                                ?: throw IllegalArgumentException("Idle disconnect mesti 0–30 minit.")
                            if (minutes !in 0..30) throw IllegalArgumentException("Idle disconnect mesti 0–30 minit.")
                            updateSettings(guildId) { it.copy(idleMinutes = minutes) }
                            message.channel.createMessage("✅ Idle disconnect " + if (minutes == 0) "OFF." else minutes.toString() + " minit.")
                        }
                        "status" -> message.channel.createMessage(djText(store.settings(guildId)))
                        else -> message.channel.createMessage("Gunakan dj status|on|off|role|removerole|idle.")
                    }
                }
                "equalizer" -> {
                    if (!canControlMusic(kord, guildSnowflake, userId, settings)) {
                        message.channel.createMessage("❌ DJ Mode aktif. Hanya DJ role atau moderator boleh ubah equalizer.")
                        return true
                    }
                    val parts = words
                    if (parts.isEmpty() || parts[0] == "status") {
                        val cfg = store.settings(guildId)
                        message.channel.createMessage("🎚️ Equalizer: Bass " + cfg.bass + " dB · Mid " + cfg.mid + " dB · Treble " + cfg.treble + " dB.")
                    } else {
                        val preset = MusicEqualizerPresets.find(parts[0])
                        val values = when {
                            preset != null -> Triple(preset.bass, preset.mid, preset.treble)
                            parts[0].equals("custom", ignoreCase = true) -> {
                                if (parts.size < 4) throw IllegalArgumentException("Gunakan eq custom <bass> <mid> <treble>.")
                                Triple(parts[1].toIntOrNull() ?: 0, parts[2].toIntOrNull() ?: 0, parts[3].toIntOrNull() ?: 0)
                            }
                            else -> throw IllegalArgumentException("Preset EQ: flat, bass, vocal, bright, vshape atau custom.")
                        }
                        if (listOf(values.first, values.second, values.third).any { it !in -12..12 }) {
                            throw IllegalArgumentException("Nilai EQ mesti antara -12 hingga +12 dB.")
                        }
                        updateSettings(guildId) { it.copy(bass = values.first, mid = values.second, treble = values.third) }
                        players[guildId]?.let(::restartCurrentStream)
                        message.channel.createMessage("🎚️ EQ digunakan: Bass " + values.first + " dB · Mid " + values.second + " dB · Treble " + values.third + " dB.")
                    }
                }
                "karaoke" -> {
                    if (!canControlMusic(kord, guildSnowflake, userId, settings)) {
                        message.channel.createMessage("❌ DJ Mode aktif. Hanya DJ role atau moderator boleh ubah Karaoke Mode.")
                        return true
                    }
                    val value = words.firstOrNull()?.lowercase()
                    if (value !in setOf("on", "off")) throw IllegalArgumentException("Gunakan " + settings.prefix + "karaoke on atau off.")
                    updateSettings(guildId) { it.copy(karaokeMode = value == "on") }
                    players[guildId]?.let(::restartCurrentStream)
                    message.channel.createMessage("🎤 Karaoke Mode " + value?.uppercase().orEmpty() + ".")
                }
                "mystats" -> {
                    val stats = store.userStats(guildId, userId.toString())
                    message.channel.createMessage(
                        "## 🎧 Music Stats\nRequests: " + stats.requests + " · Played: " + stats.played +
                            "\nMasa didengar: " + time(stats.seconds) + "\nTop Track: " + (stats.topTrack ?: "—") +
                            "\nTop Artist: " + (stats.topArtist ?: "—")
                    )
                }
                "musicstats" -> {
                    val stats = store.serverStats(guildId)
                    message.channel.createMessage(
                        "## 🎧 Server Music Stats\nTop Requester: " +
                            (stats.topRequesterId?.let { "<@" + it + "> · " + stats.topRequesterRequests + " requests" } ?: "—") +
                            "\nTop Track: " + (stats.topTrack ?: "—") + " ×" + stats.topTrackPlays +
                            "\nTop Artist: " + (stats.topArtist ?: "—") + " ×" + stats.topArtistPlays
                    )
                }
                else -> return false
            }
        } catch (error: Exception) {
            message.channel.createMessage("❌ " + safe(error.message ?: "Command muzik gagal."))
        }
        return true
    }

    suspend fun onVoiceState(event: dev.kord.core.event.user.VoiceStateUpdateEvent, kord: Kord) {
        val state = event.state
        val guildId = state.guildId.toString()
        val player = players[guildId] ?: return
        val currentVoiceId = player.voiceId ?: player.lastVoiceId ?: return

        if (state.userId == kord.selfId) {
            val newChannel = state.channelId?.toString()
            if (newChannel == null &&
                System.currentTimeMillis() < player.expectedVoiceDisconnectUntilMillis
            ) {
                RuntimeEventMonitor.info(
                    "Music voice",
                    "Ignored the temporary voice leave requested for session recovery."
                )
                return
            }
            if (newChannel != null) player.expectedVoiceDisconnectUntilMillis = 0L
            if (newChannel == null || newChannel != currentVoiceId) {
                player.lastVoiceId = currentVoiceId
                val targetChannel = newChannel ?: currentVoiceId
                val shouldRecover = player.current != null || player.queue.isNotEmpty()
                disconnectVoice(player, leaveChannel = false)
                player.voiceEmpty = false
                if (!shouldRecover || targetChannel.isBlank()) {
                    player.voiceId = newChannel
                    RuntimeEventMonitor.warning("Music voice", "The bot left its music voice channel.")
                    return
                }
                player.voiceId = targetChannel
                player.lastVoiceId = targetChannel
                player.reconnect?.cancel()
                player.reconnect = scope.launch {
                    player.voiceRecoveryMutex.withLock {
                        var lastError: Throwable? = null
                        for (attempt in 1..5) {
                            delay((attempt * 1_500L).coerceAtMost(7_500L))
                            if (!isActive || player.voiceId != targetChannel ||
                                player.connection != null ||
                                (player.current == null && player.queue.isEmpty())
                            ) return@withLock
                            try {
                                val guild = kord.getGuild(state.guildId)
                                val channel = guild.getChannel(Snowflake(targetChannel)) as? BaseVoiceChannelBehavior
                                    ?: throw IllegalStateException("Music voice channel is no longer available.")
                                player.client = kord
                                connectState(player, kord, channel.id)
                                RuntimeEventMonitor.info("Music voice", "Voice connection restored for the active music session.")
                                refreshPanel(player)
                                return@withLock
                            } catch (error: Exception) {
                                if (error is CancellationException) throw error
                                lastError = error
                                RuntimeEventMonitor.warning("Music voice", "Voice reconnect attempt $attempt failed.", error)
                            }
                        }
                        lastError?.let {
                            RuntimeEventMonitor.error("Music voice", "Voice reconnect attempts were exhausted.", it)
                        }
                    }
                }
                RuntimeEventMonitor.warning("Music voice", "The bot voice connection changed; attempting to restore playback.")
                return
            }
            player.voiceId = newChannel
            player.voiceEmpty = false
            cancelIdle(player)
            return
        }

        val oldChannel = event.old?.channelId?.toString()
        val newChannel = state.channelId?.toString()
        if (oldChannel != currentVoiceId && newChannel != currentVoiceId) return

        val guild = kord.getGuild(state.guildId)
        val channel = guild.getChannel(Snowflake(currentVoiceId)) as? BaseVoiceChannelBehavior ?: return
        val humans = channel.voiceStates.toList().count { voice ->
            voice.userId != kord.selfId && voice.getMemberOrNull()?.isBot == false
        }
        if (humans == 0) {
            player.voiceEmpty = true
            scheduleIdle(player, disconnectForEmptyVoice = true)
        } else {
            player.voiceEmpty = false
            cancelIdle(player)
            if (player.current == null && player.queue.isEmpty()) scheduleIdle(player)
        }
    }

    suspend fun restoreAutoSessions(kord: dev.kord.core.Kord) {
        for ((guildId, saved) in store.activeSessions()) {
            if (!store.settings(guildId).twentyFourSeven) continue
            runCatching {
                val guild = kord.getGuild(Snowflake(guildId))
                val channel = guild.getChannel(Snowflake(saved.voiceChannelId)) as? BaseVoiceChannelBehavior
                    ?: throw IllegalStateException("Voice channel lama tidak dijumpai.")
                val player = player(guildId)
                player.client = kord
                player.voiceId = saved.voiceChannelId
                player.textId = saved.textChannelId
                player.loop = saved.loop
                player.autoplay = saved.autoplay
                player.resumeOffsetSeconds = saved.positionSeconds
                player.resumePaused = saved.paused
                saved.current?.let { player.queue.addLast(ensureRequestId(it)) }
                saved.queue.forEach { player.queue.addLast(ensureRequestId(it)) }
                connectState(player, kord, channel.id)
                playNext(player)
            }.onFailure { RuntimeEventMonitor.warning("Music", "24/7 music session restore failed.", it) }
        }
    }

    suspend fun shutdown() {
        for (player in players.values) {
            player.producer?.cancel()
            player.idle?.cancel()
            player.checkpoint?.cancel()
            player.reconnect?.cancel()
            disconnectVoice(player, leaveChannel = false)
            player.frames.close()
            player.ended.close()
        }
        voiceTransport.close()
        scope.cancel()
    }


    private fun selectionToken(): String =
        java.util.UUID.randomUUID().toString().replace("-", "").take(24)

    private fun playbackStatus(player: Player, track: MusicTrack): String {
        val queuePosition = player.queue.toList().indexOfFirst { it === track } + 1
        return when {
            player.current === track && player.playbackFailed ->
                "❌ Audio gagal diproses. Semak Console untuk diagnostik."
            player.current === track && player.delivered.get() > 0L -> "▶️ Sedang dimainkan"
            player.current === track -> "⏳ Audio sedang disediakan"
            queuePosition > 0 -> "📜 Ditambah ke queue #$queuePosition"
            else -> "✅ Request muzik diterima"
        }
    }

    private fun dev.kord.rest.builder.message.MessageBuilder.requestActionRow(
        track: MusicTrack,
        player: Player,
        cancelled: Boolean = false
    ) {
        val requestId = track.requestId?.takeIf { it.isNotBlank() } ?: return
        val requesterId = track.requesterId?.takeIf { it.matches(Regex("^[0-9]{17,20}$")) } ?: return
        val nowPlaying = player.current?.requestId == requestId
        val queuePosition = player.queue.indexOfFirst { it.requestId == requestId } + 1
        val thumbnailUrl = validPanelUrl(track.thumbnail)
        content = null
        embeds = mutableListOf()
        embed {
            color = if (cancelled) Color(0xED4245) else currentPlayerAccent(player)
            author {
                name = when {
                    cancelled -> "❌ Request Dibatalkan"
                    nowPlaying -> "▶️ Now Playing"
                    else -> "✅ Added to Queue"
                }
            }
            title = safe(track.title).take(256)
            url = validPanelUrl(track.url)
            description = safe(track.author).take(150) + " • " +
                (if (track.durationSeconds > 0) time(track.durationSeconds.toLong()) else "LIVE / Unknown") +
                if (!cancelled && !nowPlaying && queuePosition > 0) {
                    "\nPosisi queue: **#$queuePosition**"
                } else ""
            if (thumbnailUrl != null) thumbnail { url = thumbnailUrl }
        }
        actionRow {
            interactionButton(
                ButtonStyle.Secondary,
                "music:request:cancel:" + requestId + ":" + requesterId
            ) {
                label = if (cancelled) "Dibatalkan" else "Batal"
                disabled = cancelled
            }
            interactionButton(
                ButtonStyle.Danger,
                "music:request:delete:" + requestId + ":" + requesterId
            ) {
                label = "Padam"
            }
        }
    }

    private suspend fun handleRequestButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val parts = interaction.componentId.split(':')
        if (parts.size != 5 || parts[0] != "music" || parts[1] != "request") return false
        val action = parts[2]
        val requestId = parts[3]
        val requesterId = parts[4]
        if (action !in setOf("cancel", "delete") || !requesterId.matches(Regex("^[0-9]{17,20}$"))) {
            interaction.respondEphemeral { content = "Butang request ini tidak sah." }
            return true
        }

        val player = players[interaction.guildId.toString()]
        val settings = store.settings(interaction.guildId.toString())
        val member = interaction.getGuild().getMember(interaction.user.id)
        val permissions = member.getPermissions()
        val moderator = Permission.ManageGuild in permissions || Permission.ManageMessages in permissions
        val dj = player != null && settings.djMode &&
            canControl(event.kord, interaction.guildId, interaction.user.id, player)
        val owner = interaction.user.id.toString() == requesterId
        if (!owner && !moderator && !dj) {
            interaction.respondEphemeral {
                content = "❌ Hanya pemilik request, DJ atau moderator boleh mengurus kad lagu ini."
            }
            return true
        }

        suspend fun updateCard(message: String) {
            if (interaction.message.flags?.let { MessageFlag.Ephemeral in it } == true) {
                interaction.updateEphemeralMessage {
                    content = message
                    embeds = mutableListOf()
                    components = mutableListOf()
                }
            } else {
                interaction.updatePublicMessage {
                    content = message
                    embeds = mutableListOf()
                    components = mutableListOf()
                }
            }
        }

        suspend fun updateCancelledCard(track: MusicTrack) {
            val activePlayer = player ?: return
            if (interaction.message.flags?.let { MessageFlag.Ephemeral in it } == true) {
                interaction.updateEphemeralMessage {
                    content = null
                    embeds = mutableListOf()
                    components = mutableListOf()
                    requestActionRow(track, activePlayer, cancelled = true)
                }
            } else {
                interaction.updatePublicMessage {
                    content = null
                    embeds = mutableListOf()
                    components = mutableListOf()
                    requestActionRow(track, activePlayer, cancelled = true)
                }
            }
        }

        if (action == "delete") {
            if (interaction.message.flags?.let { MessageFlag.Ephemeral in it } == true) {
                updateCard("🗑️ Kad request lagu ditutup.")
            } else {
                interaction.respondEphemeral { content = "🗑️ Kad request lagu dipadam." }
                interaction.message.delete()
            }
            return true
        }

        if (player == null) {
            updateCard("ℹ️ Player sudah tamat; request ini tidak lagi aktif.")
            return true
        }
        val current = player.current?.takeIf { it.requestId == requestId }
        val queued = player.queue.firstOrNull { it.requestId == requestId }
        val found = current ?: queued
        if (found == null || found.requesterId != requesterId) {
            updateCard("ℹ️ Lagu ini sudah tiada dalam player atau request ID tidak sepadan.")
            return true
        }

        if (current != null) {
            skipCurrent(player)
        } else {
            val remaining = player.queue.filterNot { it.requestId == requestId }
            player.queue.clear()
            remaining.forEach(player.queue::addLast)
            if (player.current == null && player.queue.isEmpty()) {
                store.clearSession(player.guildId)
                scheduleIdle(player)
            } else {
                save(player)
            }
        }
        updateCancelledCard(found)
        refreshPanel(player)
        return true
    }

    private fun panelPhase(player: Player): String {
        if (player.current == null) return if (player.stopped) "stopped" else "empty"
        return when {
            player.playbackFailed -> "failed"
            player.reconnect?.isActive == true -> "reconnecting"
            player.connection == null -> "disconnected"
            player.paused -> "paused"
            player.delivered.get() > 0L -> "playing"
            else -> "loading"
        }
    }

    private fun playerPanelKey(player: Player, settings: MusicSettings, phase: String): String = buildString {
        append(phase).append('|')
        append(player.current?.requestId.orEmpty()).append('|')
        append(player.current?.url.orEmpty()).append('|')
        append(player.current?.title.orEmpty()).append('|')
        append(player.current?.author.orEmpty()).append('|')
        append(player.current?.requesterId.orEmpty()).append('|')
        append(player.current?.thumbnail.orEmpty()).append('|')
        append(player.current?.source.orEmpty()).append('|')
        append(player.current?.durationSeconds ?: 0.0).append('|')
        append(player.positionOffsetSeconds + player.delivered.get() * FRAME_MS / 1000L).append('|')
        append(player.playbackFailed).append('|')
        append(player.lastPlaybackError.orEmpty()).append('|')
        append(player.paused).append('|')
        append(player.voiceId.orEmpty()).append('|').append(player.lastVoiceId.orEmpty()).append('|')
        append(settings.volume).append('|')
        append(settings.filter).append('|')
        append(settings.bass).append('|').append(settings.mid).append('|').append(settings.treble).append('|')
        append(settings.karaokeMode).append('|')
        append(player.loop).append('|').append(player.autoplay).append('|')
        append(settings.playerColor).append('|').append(settings.playerColorMode).append('|')
        player.queue.forEach { track ->
            append(track.requestId.orEmpty()).append(':').append(track.title).append(';')
        }
    }

    /** Current accent shared by the main player, queue view and request cards. */
    private fun currentPlayerAccent(
        player: Player,
        settings: MusicSettings = store.settings(player.guildId)
    ): Color {
        val phase = panelPhase(player)
        if (phase == "reconnecting" || phase == "disconnected") return Color(0xE9BE70)
        return Color(MusicPlayerSkin.colorInt(settings.playerColor, settings.playerColorMode, player.accentIndex))
    }

    private fun playerPanelAccent(
        player: Player,
        settings: MusicSettings,
        panelKey: String
    ): Color {
        if (settings.playerColorMode == "rgb" && player.accentKey != panelKey) {
            if (player.accentKey != null) {
                player.accentIndex = MusicPlayerSkin.nextAccentIndex(player.accentIndex)
            }
            player.accentKey = panelKey
        }
        return currentPlayerAccent(player, settings)
    }

    private fun validPanelUrl(value: String?): String? {
        val url = value?.trim().orEmpty()
        if (url.length !in 1..2048) return null
        val parsed = android.net.Uri.parse(url)
        return url.takeIf {
            parsed.scheme.equals("https", true) || parsed.scheme.equals("http", true)
        }?.takeIf { !parsed.host.isNullOrBlank() }
    }

    private fun MessageBuilder.buildPlayerPanel(
        player: Player,
        settings: MusicSettings,
        phase: String,
        accent: Color
    ) {
        content = null
        embeds = mutableListOf()
        flags = MessageFlags(MessageFlag.IsComponentsV2)
        components = mutableListOf()

        val labels = mapOf(
            "playing" to "Sedang dimainkan",
            "paused" to "Dijeda",
            "loading" to "Loading",
            "reconnecting" to "Reconnecting",
            "disconnected" to "Sambungan terputus",
            "failed" to "Playback gagal",
            "empty" to "Menunggu lagu",
            "stopped" to "Sesi tamat"
        )
        val track = player.current
        val thumbnail = validPanelUrl(track?.thumbnail)
        val trackUrl = validPanelUrl(track?.url)
        val busy = phase in setOf("loading", "reconnecting", "disconnected", "failed")

        container {
            accentColor = accent
            textDisplay("-# 🎵 Kirin Music • " + (labels[phase] ?: "Menunggu lagu"))

            if (phase == "stopped") {
                textDisplay("### Sesi muzik tamat\nPlayer dihentikan dan queue dikosongkan.")
            }

            if (track != null) {
                val title = safe(track.title).take(200)
                val titleLine = if (trackUrl != null) "### [$title]($trackUrl)" else "### $title"
                val requester = track.requesterId
                    ?.takeIf { it.matches(Regex("^[0-9]{17,20}$")) }
                    ?.let { "Requester ID: `$it`" }
                    ?: "Requester tidak diketahui"
                val details = titleLine + "\n" + safe(track.author).take(100) +
                    "\n-# " + requester

                if (thumbnail != null) {
                    section {
                        textDisplay(details)
                        thumbnailAccessory {
                            url = thumbnail
                            description = "Cover " + safe(track.title).take(90)
                        }
                    }
                } else {
                    textDisplay(details)
                }

                textDisplay(
                    MusicPanelFormatter.trackMetadata(
                        duration = if (track.durationSeconds > 0) time(track.durationSeconds.toLong()) else "LIVE",
                        volumePercent = settings.volume,
                        queueCount = player.queue.size,
                        source = safe(track.source).take(40)
                    )
                )

                val modes = buildList {
                    if (player.loop) add("🔁 Loop lagu")
                    if (player.autoplay) add("♾️ Autoplay")
                }
                if (modes.isNotEmpty()) textDisplay("-# " + modes.joinToString(" • "))
            }

            val voiceState = when {
                player.reconnect?.isActive == true -> "Menyambung semula"
                player.connection != null -> "Bersambung"
                else -> "Terputus"
            }
            val voiceText = (player.voiceId ?: player.lastVoiceId)?.let { "<#$it>" } ?: "Voice channel"
            textDisplay(MusicPanelFormatter.voiceStatus(voiceText, voiceState))

            if (track == null && !player.stopped) {
                val saved = store.lastSession(player.guildId)
                if (saved != null && (saved.current != null || saved.queue.isNotEmpty())) {
                    textDisplay("-# ♻️ Sesi terakhir tersedia dalam **Menu → Resume sesi terakhir**.")
                }
            }

            when {
                phase == "empty" -> textDisplay(
                    "### Queue kosong\nLagu sudah selesai atau belum diminta. Buka **Menu** untuk tambah lagu atau pilih lagu tersimpan."
                )
                phase == "stopped" -> {
                    if (player.connection != null) {
                        textDisplay("-# Voice kekal bersambung mengikut tetapan 24/7.")
                    } else {
                        textDisplay("-# Sambungan voice sudah ditutup.")
                    }
                }
                phase == "loading" -> textDisplay("⌛ **Memuatkan audio…**\n-# Lagu akan dimainkan apabila audio tersedia.")
                phase == "reconnecting" -> textDisplay("📡 **Menyambung semula…**\n-# Lagu dan queue dikekalkan.")
                phase == "disconnected" -> textDisplay("⚠️ **Sambungan terputus**\n-# Lagu dan queue dikekalkan. Masuk voice channel dan gunakan `/join` untuk sambung semula.")
                phase == "failed" -> textDisplay("⚠️ **Audio gagal diproses**\n-# Semak Console untuk diagnostik, kemudian cuba lagu semula.")
            }

            separator {
                divider = true
                spacing = SeparatorSpacingSize.Small
            }

            if (track != null) {
                actionRow {
                    interactionButton(ButtonStyle.Secondary, "music:back") {
                        label = "Back"
                        disabled = busy || store.history(player.guildId, 1).isEmpty()
                    }
                    interactionButton(ButtonStyle.Primary, "music:toggle") {
                        label = if (player.paused) "Resume" else "Pause"
                        disabled = busy
                    }
                    interactionButton(ButtonStyle.Secondary, "music:skip") {
                        label = if (settings.voteSkip) "Vote Skip" else "Skip"
                        disabled = busy
                    }
                    interactionButton(ButtonStyle.Secondary, "music:queue") { label = "Queue" }
                    interactionButton(ButtonStyle.Secondary, "music:favorite") { label = "Favorite" }
                }
                actionRow {
                    stringSelect("music:controls") {
                        placeholder = "Kawalan lain…"
                        allowedValues = 1..1
                        option("Semak masa semasa", "position") {
                            description = "Semak masa lagu secara peribadi"
                        }
                        option("Volume −10%", "down")
                        option("Volume +10%", "up")
                        if (player.queue.size > 1) option("Shuffle queue", "shuffle")
                        option(if (player.loop) "Loop: On" else "Loop: Off", "loop")
                        option(if (player.autoplay) "Autoplay: On" else "Autoplay: Off", "autoplay")
                        option("Lyrics / Lirik lagu", "lyrics") {
                            description = "Buka panel lirik lagu semasa"
                        }
                        option("History", "history")
                        option("Playlist saya", "playlists") {
                            description = "Buka Playlist Library interaktif"
                        }
                        option("Maklumat lagu & audio", "details")
                        option("Stop muzik", "stop")
                    }
                }
                if (player.queue.firstOrNull() != null) {
                    val nextTrack = player.queue.first()
                    textDisplay(
                        "-# Seterusnya: **" + safe(nextTrack.title).take(90) + "** • " +
                            (if (nextTrack.durationSeconds > 0) time(nextTrack.durationSeconds.toLong()) else "LIVE")
                    )
                } else {
                    textDisplay("-# Seterusnya: Queue kosong")
                }
            } else {
                actionRow {
                    if (phase == "stopped" && (player.replayTrack != null || store.history(player.guildId, 1).isNotEmpty())) {
                        interactionButton(ButtonStyle.Primary, "music:replay") {
                            label = "Main semula"
                        }
                    }
                    interactionButton(ButtonStyle.Secondary, "music:menu") {
                        label = "Menu"
                    }
                    interactionButton(ButtonStyle.Secondary, "music:info") {
                        label = "More Info"
                    }
                }
            }
        }
    }

    private suspend fun refreshPanel(player: Player) = player.panelMutex.withLock {
        if (player.current?.source == RADIO_SOURCE) return@withLock
        val kord = player.client ?: return@withLock
        val channelId = player.textId?.let(::Snowflake) ?: return@withLock
        val channel = runCatching { kord.getChannel(channelId) as? MessageChannelBehavior }.getOrNull()
            ?: return@withLock
        val settings = store.settings(player.guildId)
        val phase = panelPhase(player)
        val currentPanelKey = playerPanelKey(player, settings, phase)
        val accent = playerPanelAccent(player, settings, currentPanelKey)
        val existing = player.panelMessage

        if (existing != null && existing.channelId == channelId) {
            // Match the Windows refresh loop: do not issue Discord edits when
            // the visible player payload has not changed.
            if (player.renderedPanelKey == currentPanelKey) return@withLock
            val updated = runCatching {
                existing.edit {
                    buildPlayerPanel(player, settings, phase, accent)
                }
            }.getOrNull()
            if (updated != null) {
                player.panelMessage = updated
                player.renderedPanelKey = currentPanelKey
                return@withLock
            }
            player.panelMessage = null
            player.renderedPanelKey = null
            RuntimeEventMonitor.warning("Music panel", "Could not update the existing player panel.")
        } else if (existing != null) {
            // A join command in another text channel moves the single player card there.
            runCatching { existing.delete() }
            player.panelMessage = null
            player.renderedPanelKey = null
        }

        runCatching {
            channel.createMessage {
                buildPlayerPanel(player, settings, phase, accent)
            }
        }.onSuccess {
            player.panelMessage = it
            player.renderedPanelKey = currentPanelKey
        }.onFailure {
            player.renderedPanelKey = null
            RuntimeEventMonitor.warning("Music panel", "Could not create the player panel.", it)
        }
    }

    private suspend fun showIdleMenu(event: GuildButtonInteractionCreateEvent, player: Player) {
        val interaction = event.interaction
        val guildId = interaction.guildId.toString()
        val saved = store.lastSession(guildId)?.takeIf { it.current != null || it.queue.isNotEmpty() }
        val savedTrack = saved?.current ?: saved?.queue?.firstOrNull()
        val savedSummary = if (saved != null && savedTrack != null) {
            "\n\n♻️ **" + safe(savedTrack.title).take(100) + "**\n" +
                time(saved.positionSeconds) + " / " +
                (if (savedTrack.durationSeconds > 0) time(savedTrack.durationSeconds.toLong()) else "LIVE") +
                " • " + saved.queue.size + " lagu dalam queue"
        } else ""
        val hasReplay = player.replayTrack != null || store.history(guildId, 1).isNotEmpty() || saved != null
        interaction.respondEphemeral {
            content = "Menu muzik • " + (if (player.stopped) "Sesi tamat." else "Queue kosong.") +
                " Sesi terakhir dan library disimpan pada telefon ini." + savedSummary
            actionRow {
                stringSelect("music:idle:" + interaction.message.id.toString() + ":" + interaction.user.id.toString()) {
                    placeholder = "Pilih tindakan muzik"
                    allowedValues = 1..1
                    option("Tambah / cari lagu", "add") {
                        this.description = "Gunakan /play atau prefix play"
                    }
                    if (saved != null) option("Resume sesi terakhir", "resume")
                    if (hasReplay) option("Main semula lagu terakhir", "replay")
                    option("History", "history")
                    option("Favourite saya", "favorites")
                    option("Playlist saya", "playlists")
                    option("Tamatkan sesi", "stop")
                }
            }
        }
    }

    suspend fun handleModalSubmit(event: GuildModalSubmitInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val modalId = interaction.modalId.split(':')
        if (modalId.size == 4 && modalId[0] == "music" && modalId[1] == "playlist") {
            return handlePlaylistModalSubmit(event, modalId[2], modalId[3])
        }
        if (modalId.size != 5 || modalId[0] != "music" || modalId[1] != "add") return false
        if (modalId[2] != interaction.guildId.toString() || modalId[3] != interaction.user.id.toString()) {
            interaction.respondEphemeral { content = "❌ Borang lagu ini bukan untuk pengguna yang membukanya." }
            return true
        }
        val originPlayer = players[interaction.guildId.toString()]
        if (originPlayer == null || originPlayer.panelMessage?.id?.toString() != modalId[4]) {
            interaction.respondEphemeral { content = "Player asal sudah berubah. Buka Menu pada player terkini." }
            return true
        }
        if (!sameVoice(event.kord, interaction.guildId, interaction.user.id, originPlayer)) {
            interaction.respondEphemeral { content = "Masuk voice channel yang sama dengan bot untuk tambah lagu." }
            return true
        }
        val requestChannelId = store.settings(originPlayer.guildId).requestChannelId
        if (requestChannelId != null && requestChannelId != interaction.channelId.toString()) {
            interaction.respondEphemeral { content = "Gunakan channel request muzik yang ditetapkan." }
            return true
        }
        val query = interaction.textInputs["music:query"]?.value?.trim().orEmpty()
        if (query.length !in 2..500) {
            interaction.respondEphemeral { content = "Masukkan nama lagu atau pautan yang sah (2–500 aksara)." }
            return true
        }
        try {
            val requesterId = interaction.user.id.toString()
            notifyMusicRequest(query)
            val resolved = resolveMusicRequest(query, requesterId)
            val playlist = resolved.playlist
            val tracks = resolved.tracks
            if (playlist != null) {
                val accepted = enqueueMany(originPlayer, tracks)
                interaction.respondEphemeral {
                    content = playlistReceipt(playlist, accepted, originPlayer)
                    requestActionRow(accepted.first(), originPlayer)
                }
                return true
            }
            val token = selectionToken()
            pendingSelections[token] = PendingMusicSelection(
                guildId = interaction.guildId.toString(),
                requesterId = requesterId,
                textChannelId = interaction.channelId.toString(),
                tracks = tracks.take(25).map { it.copy(requesterId = requesterId, requestId = null) },
                expiresAt = System.currentTimeMillis() + SELECTION_TTL_MS,
                ephemeral = true
            )
            interaction.respondEphemeral {
                content = "Hasil carian muzik — pilih lagu untuk dimainkan. Pilihan tamat dalam 5 minit."
                actionRow {
                    stringSelect("music:search:$token") {
                        placeholder = "Pilih lagu"
                        allowedValues = 1..1
                        tracks.take(25).forEachIndexed { index, track ->
                            option(safe(track.title).take(95), index.toString()) {
                                description = safe(track.author + " • " + time(track.durationSeconds.toLong())).take(95)
                            }
                        }
                    }
                }
            }
        } catch (error: Exception) {
            interaction.respondEphemeral {
                content = "❌ " + safe(error.message ?: "Carian muzik gagal.")
            }
        }
        return true
    }

    private suspend fun createLyricsPanel(
        guildId: String,
        requesterId: String,
        player: Player,
        ephemeral: Boolean
    ): PendingLyricsPanel {
        val track = player.current ?: throw IllegalStateException("Tiada lagu sedang dimainkan untuk dicari liriknya.")
        val record = lyricsClient.lookup(track) ?: throw IllegalStateException("Lirik untuk lagu ini belum dijumpai di LRCLIB.")
        if (record.instrumental) throw IllegalStateException("Lagu ini ditandakan sebagai instrumental; tiada lirik tersedia.")
        val pages = MusicLyricsFormatter.pages(record)
        if (pages.isEmpty()) throw IllegalStateException("Rekod lagu dijumpai, tetapi teks lirik belum tersedia.")

        pendingLyrics.entries.removeIf { it.value.expiresAt <= System.currentTimeMillis() }
        val token = selectionToken()
        val panel = PendingLyricsPanel(
            token = token,
            guildId = guildId,
            requesterId = requesterId,
            track = track,
            record = record,
            pages = pages,
            page = 0,
            accent = currentPlayerAccent(player),
            ephemeral = ephemeral,
            expiresAt = System.currentTimeMillis() + LYRICS_TTL_MS
        )
        pendingLyrics[token] = panel
        return panel
    }

    private fun MessageBuilder.buildLyricsPanel(panel: PendingLyricsPanel) {
        content = null
        embeds = mutableListOf()
        components = mutableListOf()
        val lyricText = panel.pages[panel.page].replace("@", "@" + '\u200B')
        embed {
            color = panel.accent
            title = "🎤 Lyrics • " + safe(panel.record.trackName).take(170)
            description = lyricText + "\n\n-# Page " + (panel.page + 1) + "/" + panel.pages.size +
                " • " + (if (!panel.record.syncedLyrics.isNullOrBlank()) "Synced lyrics" else "Plain lyrics") +
                " • " + safe(panel.record.providerName)
        }
        actionRow {
            interactionButton(ButtonStyle.Secondary, "music:lyrics:prev:" + panel.token) {
                label = "Previous"
                disabled = panel.page <= 0
            }
            interactionButton(ButtonStyle.Secondary, "music:lyrics:next:" + panel.token) {
                label = "Next"
                disabled = panel.page >= panel.pages.lastIndex
            }
        }
    }

    private suspend fun handleLyricsButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val parts = interaction.componentId.split(':')
        if (parts.size != 4 || parts[0] != "music" || parts[1] != "lyrics" ||
            parts[2] !in setOf("prev", "next")
        ) {
            interaction.respondEphemeral { content = "Butang panel lirik tidak sah." }
            return true
        }
        val panel = pendingLyrics[parts[3]]
        if (panel == null || panel.expiresAt <= System.currentTimeMillis()) {
            pendingLyrics.remove(parts[3])
            interaction.respondEphemeral { content = "Panel lirik ini sudah tamat. Jalankan /lyrics semula." }
            return true
        }
        if (panel.guildId != interaction.guildId.toString() ||
            panel.requesterId != interaction.user.id.toString()
        ) {
            interaction.respondEphemeral { content = "Panel lirik ini dibuka oleh pengguna lain." }
            return true
        }
        val nextPage = (panel.page + if (parts[2] == "next") 1 else -1).coerceIn(0, panel.pages.lastIndex)
        val updated = panel.copy(page = nextPage)
        pendingLyrics[parts[3]] = updated
        val ephemeral = interaction.message.flags?.let { MessageFlag.Ephemeral in it } == true
        if (ephemeral) interaction.updateEphemeralMessage { buildLyricsPanel(updated) }
        else interaction.updatePublicMessage { buildLyricsPanel(updated) }
        return true
    }

    private suspend fun handleQueueTitleButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val parts = interaction.componentId.split(':')
        val queueIndex = parts.getOrNull(2)?.toIntOrNull()
        val expectedFingerprint = parts.getOrNull(3)

        if (parts.size != 4 || parts[0] != "music" || parts[1] != "queuetitle" ||
            queueIndex == null || queueIndex < -1 || queueIndex >= MAX_QUEUE ||
            expectedFingerprint == null || expectedFingerprint.length != 20 ||
            expectedFingerprint.any { it !in '0'..'9' && it !in 'a'..'f' }
        ) {
            interaction.respondEphemeral { content = "Butang tajuk queue tidak sah." }
            return true
        }

        val player = players[interaction.guildId.toString()]
        if (player == null) {
            interaction.respondEphemeral { content = "Sesi muzik sudah tamat. Buka /queue semula." }
            return true
        }

        val track = if (queueIndex == -1) {
            player.current
        } else {
            player.queue.toList().getOrNull(queueIndex)
        }
        if (track == null || MusicQueueTitlePolicy.fingerprint(track) != expectedFingerprint) {
            interaction.respondEphemeral {
                content = "Item queue ini sudah berubah. Jalankan /queue semula untuk melihat tajuk terkini."
            }
            return true
        }

        interaction.respondEphemeral {
            embed {
                color = currentPlayerAccent(player, store.settings(player.guildId))
                title = "🎵 Tajuk penuh"
                description = MusicQueueTitlePolicy.escapeMarkdown(track.title)
                    .ifBlank { "Tajuk tidak tersedia." }
                    .take(4000)
                footer {
                    text = "Kirin-Bots Android • Music Queue"
                }
            }
        }
        return true
    }

    private suspend fun handleQueuePageButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val requestedPage = interaction.componentId.substringAfterLast(':').toIntOrNull()
        if (requestedPage == null) {
            interaction.respondEphemeral { content = "Halaman queue tidak sah." }
            return true
        }
        val player = players[interaction.guildId.toString()]
        if (player == null) {
            interaction.respondEphemeral { content = "Sesi muzik sudah tamat. Buka /queue semula." }
            return true
        }

        val totalPages = maxOf(1, (player.queue.size + QUEUE_PAGE_SIZE - 1) / QUEUE_PAGE_SIZE)
        val page = requestedPage.coerceIn(0, totalPages - 1)
        val ephemeral = interaction.message.flags?.let { MessageFlag.Ephemeral in it } == true
        if (ephemeral) interaction.updateEphemeralMessage { queueCard(player, page) }
        else interaction.updatePublicMessage { queueCard(player, page) }
        return true
    }

    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val componentId = interaction.componentId
        if (componentId.startsWith("music:queuetitle:")) return handleQueueTitleButton(event)
        if (componentId.startsWith("music:queuepage:")) return handleQueuePageButton(event)
        if (componentId.startsWith("music:playlist:")) return handlePlaylistButton(event)
        if (componentId.startsWith("music:lyrics:")) return handleLyricsButton(event)
        if (componentId.startsWith("music:request:")) return handleRequestButton(event)
        if (!componentId.startsWith("music:")) return false
        val action = componentId.removePrefix("music:")
        val player = players[interaction.guildId.toString()]
        if (player == null || player.panelMessage?.id != interaction.message.id) {
            interaction.respondEphemeral { content = "Player ini sudah lama. Gunakan /nowplaying untuk membuka player terkini." }
            return true
        }

        if (action == "menu") {
            showIdleMenu(event, player)
            return true
        }
        if (action == "info") {
            interaction.respondEphemeral { content = playerInfoText(player) }
            return true
        }

        if (action == "replay") {
            if (!sameVoice(event.kord, interaction.guildId, interaction.user.id, player)) {
                interaction.respondEphemeral { content = "Masuk voice channel yang sama dengan bot untuk main semula." }
                return true
            }
            if (!canControl(event.kord, interaction.guildId, interaction.user.id, player)) {
                interaction.respondEphemeral { content = "DJ Mode aktif. Hanya DJ atau moderator boleh main semula." }
                return true
            }
            val previous = player.replayTrack ?: store.history(player.guildId, 1).firstOrNull()
            if (previous == null) {
                interaction.respondEphemeral { content = "Belum ada lagu untuk dimainkan semula." }
                return true
            }
            if (player.current != null || player.queue.isNotEmpty()) {
                interaction.respondEphemeral { content = "Player sudah mempunyai lagu. Gunakan /queue dahulu." }
                return true
            }
            try {
                val connected = connectForUser(
                    event.kord, interaction.guildId, interaction.user.id, interaction.channelId
                )
                enqueue(
                    connected,
                    previous.copy(requesterId = interaction.user.id.toString(), requestId = null)
                )
                refreshPanel(connected)
                interaction.respondEphemeral {
                    content = "▶️ Main semula: **" + safe(previous.title) + "**."
                }
            } catch (error: Exception) {
                interaction.respondEphemeral {
                    content = "❌ " + safe(error.message ?: "Lagu gagal dimainkan semula.")
                }
            }
            return true
        }

        // Queue inspection and personal favourites are not DJ playback controls.
        if (action == "queue") {
            interaction.respondEphemeral { queueCard(player) }
            return true
        }
        if (action == "favorite") {
            val current = player.current
            if (current == null) {
                interaction.respondEphemeral { content = "Tiada lagu sedang dimainkan." }
            } else {
                val added = store.toggleFavorite(interaction.user.id.toString(), current)
                interaction.respondEphemeral {
                    content = if (added) "❤️ **" + safe(current.title) + "** ditambah ke favourite."
                    else "💔 **" + safe(current.title) + "** dibuang daripada favourite."
                }
            }
            return true
        }

        if (!sameVoice(event.kord, interaction.guildId, interaction.user.id, player)) {
            interaction.respondEphemeral { content = "Masuk voice channel yang sama dengan bot untuk kawal player." }
            return true
        }
        val voteSkipAvailable = action == "skip" && store.settings(player.guildId).voteSkip
        if (!voteSkipAvailable && !canControl(event.kord, interaction.guildId, interaction.user.id, player)) {
            interaction.respondEphemeral { content = "DJ Mode aktif. Hanya DJ atau moderator boleh kawal playback." }
            return true
        }
        when (action) {
            "toggle" -> {
                if (player.current == null) {
                    interaction.respondEphemeral { content = "Tiada lagu untuk dijeda." }
                    return true
                }
                player.paused = !player.paused
                save(player)
            }
            "skip" -> interaction.respondEphemeral {
                content = skipForUser(event.kord, interaction.guildId, interaction.user.id, player)
            }
            "back" -> {
                val previous = store.history(player.guildId, 2).firstOrNull()
                if (previous == null) interaction.respondEphemeral { content = "Belum ada history lagu." }
                else {
                    player.current?.let { player.queue.addFirst(it) }
                    skipCurrent(player, previous)
                    interaction.respondEphemeral { content = "⏮️ Main semula: " + safe(previous.title) }
                }
            }
            "stop" -> {
                stopPlayer(player, store.settings(player.guildId).twentyFourSeven)
                interaction.respondEphemeral { content = "⏹️ Player dihentikan." }
            }
            else -> {
                interaction.respondEphemeral { content = "Kawalan player tidak dikenali." }
                return true
            }
        }
        refreshPanel(player)
        return true
    }

    suspend fun handleSelect(event: GuildSelectMenuInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val customId = interaction.componentId
        if (customId.startsWith("music:idle:")) {
            val parts = customId.split(':')
            if (parts.size != 4 || parts[3] != interaction.user.id.toString()) {
                interaction.respondEphemeral { content = "❌ Menu ini bukan untuk pengguna yang membukanya." }
                return true
            }
            val player = players[interaction.guildId.toString()]
            if (player == null || player.panelMessage?.id?.toString() != parts[2]) {
                interaction.respondEphemeral { content = "Menu ini sudah lama. Buka Menu pada player terkini." }
                return true
            }
            val action = interaction.values.firstOrNull().orEmpty()
            try {
                when (action) {
                    "add" -> interaction.modal(
                        "Tambah Lagu",
                        "music:add:" + interaction.guildId.toString() + ":" +
                            interaction.user.id.toString() + ":" + parts[2]
                    ) {
                        label("Nama lagu atau pautan") {
                            description = "Cari lagu daripada sumber audio yang disokong."
                            textInput(TextInputStyle.Short, "music:query") {
                                placeholder = "Contoh: lagu dan nama artis"
                                allowedLength = 2..500
                                required = true
                            }
                        }
                    }
                    "resume" -> {
                        restoreForUser(event.kord, interaction.guildId, interaction.user.id, interaction.channelId)
                        refreshPanel(player)
                        interaction.respondEphemeral { content = "♻️ Sesi muzik terakhir dipulihkan." }
                    }
                    "replay" -> {
                        if (!sameVoice(event.kord, interaction.guildId, interaction.user.id, player)) {
                            throw IllegalStateException("Masuk voice channel yang sama dengan bot untuk main semula.")
                        }
                        if (!canControl(event.kord, interaction.guildId, interaction.user.id, player)) {
                            throw IllegalStateException("DJ Mode aktif. Hanya DJ atau moderator boleh main semula.")
                        }
                        val saved = store.lastSession(player.guildId)
                        val track = player.replayTrack
                            ?: store.history(player.guildId, 1).firstOrNull()
                            ?: saved?.current
                            ?: saved?.queue?.firstOrNull()
                            ?: throw IllegalStateException("Belum ada lagu terakhir untuk dimainkan semula.")
                        if (player.current != null || player.queue.isNotEmpty()) {
                            throw IllegalStateException("Player sudah mempunyai lagu. Gunakan /queue dahulu.")
                        }
                        val connected = connectForUser(
                            event.kord, interaction.guildId, interaction.user.id, interaction.channelId
                        )
                        enqueue(connected, track.copy(requesterId = interaction.user.id.toString(), requestId = null))
                        refreshPanel(connected)
                        interaction.respondEphemeral { content = "▶️ Main semula: **" + safe(track.title) + "**." }
                    }
                    "history" -> {
                        showEphemeralTrackSelection(
                            event, "🕘 Music History", store.history(player.guildId, 25).asReversed()
                        )
                    }
                    "favorites" -> {
                        showEphemeralTrackSelection(
                            event, "❤️ Favourite Music", store.favorites(interaction.user.id.toString(), 25)
                        )
                    }
                    "playlists" -> {
                        val panel = createPlaylistPanelSession(player.guildId, interaction.user.id.toString())
                        interaction.respondEphemeral { buildPlaylistPanel(panel) }
                    }
                    "stop" -> {
                        stopPlayer(player, store.settings(player.guildId).twentyFourSeven)
                        refreshPanel(player)
                        interaction.respondEphemeral { content = "⏹️ Sesi muzik dihentikan." }
                    }
                    else -> interaction.respondEphemeral { content = "Pilihan menu muzik tidak dikenali." }
                }
            } catch (error: Exception) {
                interaction.respondEphemeral { content = "❌ " + safe(error.message ?: "Tindakan muzik gagal.") }
            }
            return true
        }
        if (customId.startsWith("music:search:")) {
            val token = customId.removePrefix("music:search:")
            val pending = pendingSelections[token]
            if (pending == null || pending.expiresAt < System.currentTimeMillis()) {
                pendingSelections.remove(token)
                interaction.respondEphemeral { content = "Pilihan ini sudah tamat. Jalankan command muzik semula." }
                return true
            }
            if (pending.guildId != interaction.guildId.toString() || pending.requesterId != interaction.user.id.toString()) {
                interaction.respondEphemeral { content = "Menu ini bukan milik pengguna ini." }
                return true
            }
            val index = interaction.values.firstOrNull()?.toIntOrNull()
            val track = index?.let(pending.tracks::getOrNull)
            if (track == null) {
                interaction.respondEphemeral { content = "Lagu pilihan tidak dijumpai." }
                return true
            }
            pendingSelections.remove(token)
            try {
                val player = connectForUser(event.kord, interaction.guildId, interaction.user.id, Snowflake(pending.textChannelId))
                val accepted = enqueue(player, track)
                val receipt = "✅ " + playbackStatus(player, accepted) + ": **" + safe(accepted.title) + "** — " + safe(accepted.author)
                if (pending.ephemeral) {
                    interaction.updateEphemeralMessage {
                        content = receipt
                        components = mutableListOf()
                        requestActionRow(accepted, player)
                    }
                } else {
                    interaction.updatePublicMessage {
                        content = receipt
                        components = mutableListOf()
                        requestActionRow(accepted, player)
                    }
                }
            } catch (error: Exception) {
                interaction.respondEphemeral { content = "❌ " + safe(error.message ?: "Request muzik gagal.") }
            }
            return true
        }
        if (customId == "music:remove") {
            val player = players[interaction.guildId.toString()]
            if (player == null || player.panelMessage?.id != interaction.message.id) {
                interaction.respondEphemeral { content = "Queue ini sudah lama. Gunakan /queue semula." }
                return true
            }
            val requestId = interaction.values.firstOrNull().orEmpty()
            val queuedTracks = player.queue.toList()
            val index = queuedTracks.indexOfFirst { it.requestId == requestId }
            val queued = queuedTracks.getOrNull(index)
            if (queued == null || requestId.isBlank()) {
                interaction.respondEphemeral { content = "Request itu sudah tiada dalam queue." }
                return true
            }
            val requester = interaction.user.id.toString()
            val permissions = interaction.user.getPermissions()
            val isModerator = Permission.ManageGuild in permissions || Permission.ManageMessages in permissions
            val isDj = store.settings(player.guildId).djMode &&
                canControl(event.kord, interaction.guildId, interaction.user.id, player)
            if (queued.requesterId != requester && !isModerator && !isDj) {
                interaction.respondEphemeral { content = "Hanya pemilik request, DJ atau moderator boleh membuang lagu ini." }
                return true
            }
            val remaining = player.queue.toMutableList().apply { removeAt(index) }
            player.queue.clear()
            remaining.forEach(player.queue::addLast)
            save(player)
            interaction.respondEphemeral { content = "🗑️ Request **" + safe(queued.title) + "** dibuang daripada queue." }
            refreshPanel(player)
            return true
        }
        if (customId != "music:controls") return false
        val player = players[interaction.guildId.toString()]
        if (player == null || player.panelMessage?.id != interaction.message.id) {
            interaction.respondEphemeral { content = "Player ini sudah lama. Gunakan /nowplaying untuk membuka player terkini." }
            return true
        }
        val action = interaction.values.firstOrNull().orEmpty()
        when (action) {
            "lyrics" -> {
                val response = interaction.deferEphemeralResponse()
                try {
                    val panel = createLyricsPanel(player.guildId, interaction.user.id.toString(), player, ephemeral = true)
                    response.respond { buildLyricsPanel(panel) }
                } catch (error: Exception) {
                    response.respond { content = "❌ " + safe(error.message ?: "Lirik gagal dimuatkan.") }
                }
                return true
            }
            "position" -> {
                interaction.respondEphemeral { content = nowPlaying(player) }
                return true
            }
            "details" -> {
                val settings = store.settings(player.guildId)
                interaction.respondEphemeral { content = configText(settings) + "\n\n" + djText(settings) }
                return true
            }
            "history" -> {
                showEphemeralTrackSelection(event, "🕘 Music History", store.history(player.guildId, 10).asReversed())
                return true
            }
            "favorites" -> {
                showEphemeralTrackSelection(event, "❤️ Favourite Music", store.favorites(interaction.user.id.toString(), 25))
                return true
            }
            "playlists" -> {
                val panel = createPlaylistPanelSession(player.guildId, interaction.user.id.toString())
                interaction.respondEphemeral { buildPlaylistPanel(panel) }
                return true
            }
        }
        if (!sameVoice(event.kord, interaction.guildId, interaction.user.id, player)) {
            interaction.respondEphemeral { content = "Masuk voice channel yang sama dengan bot untuk kawal player." }
            return true
        }
        if (action in setOf("down", "up", "shuffle", "loop", "autoplay", "stop") &&
            !canControl(event.kord, interaction.guildId, interaction.user.id, player)
        ) {
            interaction.respondEphemeral { content = "DJ Mode aktif. Hanya DJ atau moderator boleh kawal playback." }
            return true
        }
        when (action) {
            "down", "up" -> {
                val amount = (store.settings(player.guildId).volume + if (action == "up") 10 else -10).coerceIn(10, 150)
                updateSettings(player.guildId) { it.copy(volume = amount) }
                restartCurrentStream(player)
                interaction.respondEphemeral { content = "🔊 Volume " + amount + "% digunakan." }
            }
            "shuffle" -> {
                val shuffled = player.queue.toMutableList().shuffled()
                player.queue.clear()
                shuffled.forEach(player.queue::addLast)
                save(player)
                interaction.respondEphemeral { content = "🔀 Queue diacak." }
            }
            "loop" -> {
                player.loop = !player.loop
                save(player)
                interaction.respondEphemeral { content = "Loop " + if (player.loop) "ON" else "OFF" }
            }
            "autoplay" -> {
                player.autoplay = !player.autoplay
                save(player)
                interaction.respondEphemeral { content = "Autoplay " + if (player.autoplay) "ON" else "OFF" }
            }
            "stop" -> {
                stopPlayer(player, store.settings(player.guildId).twentyFourSeven)
                interaction.respondEphemeral { content = "⏹️ Player dihentikan." }
            }
            else -> interaction.respondEphemeral { content = "Pilihan muzik tidak dikenali." }
        }
        refreshPanel(player)
        return true
    }


    private suspend fun connectForUser(event: GuildChatInputCommandInteractionCreateEvent): Player =
        connectForUser(event.kord, event.interaction.guildId, event.interaction.user.id, event.interaction.channelId)

    private suspend fun connectForUser(
        kord: Kord,
        guildId: Snowflake,
        userId: Snowflake,
        textChannelId: Snowflake,
        enforceRequestChannel: Boolean = true
    ): Player {
        val guild = kord.getGuild(guildId)
        val member = guild.getMember(userId)
        val voiceState = member.getVoiceStateOrNull() ?: throw IllegalStateException("Masuk voice channel dahulu.")
        val channel = voiceState.getChannelOrNull() ?: throw IllegalStateException("Masuk voice channel dahulu.")
        val guildIdText = guildId.toString()
        val settings = store.settings(guildIdText)
        if (enforceRequestChannel && settings.requestChannelId != null && settings.requestChannelId != textChannelId.toString()) {
            throw IllegalStateException("Gunakan channel request muzik yang ditetapkan.")
        }
        val player = player(guildIdText)
        val channelId = voiceState.channelId?.toString() ?: throw IllegalStateException("Voice channel tidak dijumpai.")
        if (player.current == null && player.queue.isEmpty()) player.stopped = false
        if (player.connection != null && player.voiceId != channelId) {
            if (player.current != null || player.queue.isNotEmpty()) {
                throw IllegalStateException("Bot sedang bermain di voice channel lain.")
            }
            disconnectVoice(player, leaveChannel = false)
        }
        player.client = kord
        player.voiceId = channelId
        player.lastVoiceId = channelId
        player.textId = textChannelId.toString()
        if (player.connection == null || !player.voiceTransportReady) {
            connectState(player, kord, channel.id)
            if (player.current != null && player.playbackFailed) {
                restartCurrentStream(player)
            }
        }
        cancelIdle(player)
        startCheckpoint(player)
        return player
    }



    private fun player(guildId: String): Player = players.computeIfAbsent(guildId) { Player(it) }

    private suspend fun connectState(player: Player, kord: Kord, channelId: Snowflake) =
        player.voiceConnectionMutex.withLock {
            if (player.connection != null && player.voiceTransportReady) return@withLock

            player.voiceId = channelId.toString()
            player.lastVoiceId = channelId.toString()
            player.client = kord
            player.voiceTransportReady = false

            // Invalidate callbacks from any stale MediaConnection before creating
            // a replacement. Koe may report gatewayClosed after destroyConnection.
            val connectionEpoch = player.voiceConnectionEpoch.incrementAndGet()
            player.connection = null
            voiceTransport.destroyConnection(Snowflake(player.guildId))

            try {
                val mediaConnection = voiceTransport.connect(
                    kord = kord,
                    guildId = Snowflake(player.guildId),
                    channelId = channelId,
                    audioSender = player.provider,
                    listener = object : KoeEventListener {
                        override fun gatewayReady(target: InetSocketAddress, ssrc: Int) {
                            if (player.voiceConnectionEpoch.get() != connectionEpoch) return
                            logVoiceTrace(player, "Koe voice Gateway is ready; UDP target discovered.")
                            RuntimeEventMonitor.info("Music voice", "Koe voice Gateway is ready.")
                        }

                        override fun gatewayError(cause: Throwable) {
                            handleVoiceTransportLoss(
                                player = player,
                                kord = kord,
                                connectionEpoch = connectionEpoch,
                                message = "Koe voice Gateway error: " +
                                    (cause.message ?: cause.javaClass.simpleName),
                                error = cause
                            )
                        }

                        override fun gatewayClosed(code: Int, reason: String?, byRemote: Boolean) {
                            handleVoiceTransportLoss(
                                player = player,
                                kord = kord,
                                connectionEpoch = connectionEpoch,
                                message = "Koe voice Gateway closed (code=$code, remote=$byRemote): " +
                                    (reason ?: "no reason")
                            )
                        }

                        override fun sessionLost(code: Int, reason: String?) {
                            handleVoiceTransportLoss(
                                player = player,
                                kord = kord,
                                connectionEpoch = connectionEpoch,
                                message = "Discord voice session lost (code=$code): " +
                                    (reason ?: "no reason")
                            )
                        }

                        override fun externalIPDiscovered(address: InetSocketAddress) {
                            if (player.voiceConnectionEpoch.get() != connectionEpoch) return
                            logVoiceTrace(player, "Koe discovered the Discord voice UDP endpoint.")
                        }
                    }
                )

                if (player.voiceConnectionEpoch.get() != connectionEpoch) {
                    mediaConnection.close()
                    voiceTransport.destroyConnection(Snowflake(player.guildId))
                    throw IllegalStateException("Discord voice connection closed during setup.")
                }

                player.connection = mediaConnection
                player.voiceTransportReady = true
                player.lastPlaybackError = null
                logVoiceTrace(player, "Koe connected to Discord voice Gateway and UDP is ready.")
                RuntimeEventMonitor.info("Music voice", "Koe voice transport connected and UDP-ready.")
                startCheckpoint(player)
            } catch (error: Exception) {
                if (player.voiceConnectionEpoch.compareAndSet(connectionEpoch, connectionEpoch + 1L)) {
                    player.connection = null
                    player.voiceTransportReady = false
                    voiceTransport.destroyConnection(Snowflake(player.guildId))
                }
                throw error
            }
        }

    /**
     * Koe reports voice Gateway failures independently from Kord's main Gateway.
     * Retire the failed connection, preserve the current track position, and
     * reconnect without restarting the Android bot runtime.
     */
    private fun handleVoiceTransportLoss(
        player: Player,
        kord: Kord,
        connectionEpoch: Long,
        message: String,
        error: Throwable? = null
    ) {
        // gatewayError, gatewayClosed and sessionLost can all fire for one socket.
        // Only the first callback for this connection is allowed to start recovery.
        if (!player.voiceConnectionEpoch.compareAndSet(connectionEpoch, connectionEpoch + 1L)) return

        player.voiceTransportReady = false
        player.connection = null
        logVoiceTrace(player, message, if (error == null) "WARNING" else "ERROR")
        if (error == null) {
            RuntimeEventMonitor.warning("Music voice", message)
        } else {
            RuntimeEventMonitor.error("Music voice", message, error)
        }
        voiceTransport.destroyConnection(Snowflake(player.guildId))

        val targetChannel = (player.voiceId ?: player.lastVoiceId)
            ?.takeIf { it.isNotBlank() } ?: return
        if (player.stopped || player.voiceEmpty) {
            scope.launch { refreshPanel(player) }
            return
        }

        player.voiceId = targetChannel
        player.lastVoiceId = targetChannel

        val interruptedTrack = player.current
        val resumeGeneration = if (interruptedTrack != null) {
            player.positionOffsetSeconds = MusicVoiceReconnectPolicy.resumePositionSeconds(
                positionOffsetSeconds = player.positionOffsetSeconds,
                deliveredFrames = player.delivered.get(),
                frameDurationMillis = FRAME_MS
            )
            player.generation += 1L
            player.producer?.cancel()
            player.producer = null
            player.provider.dispose()
            while (player.frames.tryReceive().getOrNull() != null) Unit
            player.delivered.set(0L)
            player.finished = -1L
            player.notified = -1L
            player.playbackFailed = false
            player.lastPlaybackError = "Discord Voice disconnected; restoring playback."
            save(player)
            player.generation
        } else {
            null
        }

        player.reconnect?.cancel()
        player.reconnect = scope.launch {
            player.voiceRecoveryMutex.withLock {
                var lastError: Throwable? = null
                val guildId = Snowflake(player.guildId)

                for (attempt in 1..MusicVoiceReconnectPolicy.maxAttempts) {
                    if (!isActive || player.stopped) return@withLock
                    if (player.voiceId != targetChannel && player.lastVoiceId != targetChannel) {
                        return@withLock
                    }
                    if (player.current == null && player.queue.isEmpty() &&
                        !store.settings(player.guildId).twentyFourSeven
                    ) {
                        return@withLock
                    }

                    val retryDelay = MusicVoiceReconnectPolicy.delayBeforeAttempt(attempt)
                        ?: break
                    delay(retryDelay)
                    if (!isActive || player.stopped) return@withLock

                    try {
                        // A fresh join is required to receive a new voice token/session.
                        resetVoiceSessionForRecovery(player, kord, targetChannel)
                        delay(400L)
                        connectState(player, kord, Snowflake(targetChannel))
                        player.expectedVoiceDisconnectUntilMillis = 0L

                        if (interruptedTrack != null &&
                            player.current === interruptedTrack &&
                            resumeGeneration != null &&
                            player.generation == resumeGeneration
                        ) {
                            player.playbackFailed = false
                            player.lastPlaybackError = null
                            player.playbackTrace = MusicPlaybackTrace(resumeGeneration)
                            launchTrackProducer(player, interruptedTrack, resumeGeneration)
                        } else if (player.current == null && player.queue.isNotEmpty()) {
                            playNext(player)
                        }

                        player.lastPlaybackError = null
                        val restoredMessage =
                            "Discord Voice connection restored; playback resumed from " +
                                time(player.positionOffsetSeconds) + "."
                        logVoiceTrace(player, restoredMessage)
                        RuntimeEventMonitor.info("Music voice", restoredMessage)
                        refreshPanel(player)
                        return@withLock
                    } catch (reconnectError: Exception) {
                        if (reconnectError is CancellationException) throw reconnectError
                        lastError = reconnectError
                        player.voiceTransportReady = false
                        player.connection = null
                        voiceTransport.destroyConnection(guildId)
                        RuntimeEventMonitor.warning(
                            "Music voice",
                            "Voice reconnect attempt $attempt/" +
                                MusicVoiceReconnectPolicy.maxAttempts + " failed.",
                            reconnectError
                        )
                    }
                }

                player.expectedVoiceDisconnectUntilMillis = 0L
                val failureMessage =
                    "Discord Voice could not be restored after " +
                        MusicVoiceReconnectPolicy.maxAttempts + " attempts."
                if (player.current === interruptedTrack && resumeGeneration != null &&
                    player.generation == resumeGeneration
                ) {
                    player.playbackFailed = true
                    player.lastPlaybackError = failureMessage
                    player.producer?.cancel()
                    player.producer = null
                    player.provider.dispose()
                    while (player.frames.tryReceive().getOrNull() != null) Unit
                    finishVoiceTrace(player, false, failureMessage)
                    save(player)
                }
                RuntimeEventMonitor.error(
                    "Music voice",
                    failureMessage,
                    lastError ?: IllegalStateException(failureMessage)
                )
                refreshPanel(player)
            }
        }
    }

    private suspend fun resetVoiceSessionForRecovery(
        player: Player,
        kord: Kord,
        targetChannel: String
    ) = player.voiceConnectionMutex.withLock {
        if (player.stopped || player.voiceId != targetChannel) {
            throw CancellationException("Voice recovery is no longer required.")
        }
        player.expectedVoiceDisconnectUntilMillis =
            System.currentTimeMillis() + VOICE_STATE_RESET_SUPPRESSION_MS
        player.voiceConnectionEpoch.incrementAndGet()
        player.connection = null
        player.voiceTransportReady = false
        voiceTransport.leave(kord, Snowflake(player.guildId))
    }

    private suspend fun disconnectVoice(player: Player, leaveChannel: Boolean) {
        // Invalidate callbacks before intentionally closing Koe. This must not
        // wait for voiceConnectionMutex because a pending connect may be waiting
        // for a Gateway event that this disconnect invalidates.
        player.voiceConnectionEpoch.incrementAndGet()
        player.expectedVoiceDisconnectUntilMillis = 0L
        player.connection = null
        player.voiceTransportReady = false
        val guildId = Snowflake(player.guildId)
        if (leaveChannel) {
            voiceTransport.leave(player.client, guildId)
        } else {
            voiceTransport.destroyConnection(guildId)
        }
    }

    private suspend fun restoreForUser(event: GuildChatInputCommandInteractionCreateEvent) =
        restoreForUser(event.kord, event.interaction.guildId, event.interaction.user.id, event.interaction.channelId)

    private suspend fun restoreForUser(kord: Kord, guildId: Snowflake, userId: Snowflake, textChannelId: Snowflake) {
        val guildIdText = guildId.toString()
        val saved = store.lastSession(guildIdText)
            ?: throw IllegalStateException("Tiada sesi muzik lama.")
        val settings = store.settings(guildIdText)
        if (settings.requestChannelId != null && settings.requestChannelId != textChannelId.toString()) {
            throw IllegalStateException("Gunakan channel request muzik yang ditetapkan.")
        }

        val guild = kord.getGuild(guildId)
        val member = guild.getMember(userId)
        val permissions = member.getPermissions()
        val canRestoreFromOutsideVoice =
            Permission.ManageGuild in permissions || Permission.ManageMessages in permissions
        val memberVoiceId = member.getVoiceStateOrNull()?.channelId?.toString()
        if (!canRestoreFromOutsideVoice && memberVoiceId != saved.voiceChannelId) {
            throw IllegalStateException(
                "Masuk voice channel lama <#" + saved.voiceChannelId + "> dahulu untuk pulihkan sesi."
            )
        }

        val voiceChannel = guild.getChannel(Snowflake(saved.voiceChannelId)) as? BaseVoiceChannelBehavior
            ?: throw IllegalStateException("Voice channel sesi lama sudah tidak wujud.")
        val tracks = (listOfNotNull(saved.current) + saved.queue)
            .filter { it.url.startsWith("https://", true) || it.url.startsWith("http://", true) }
            .take(MAX_QUEUE + 1)
        if (tracks.isEmpty()) throw IllegalStateException("Tiada pautan lagu yang sah dalam sesi terakhir.")

        val player = player(guildIdText)
        if (player.current != null || player.queue.isNotEmpty()) {
            throw IllegalStateException("Hentikan sesi muzik aktif sebelum pulihkan sesi terakhir.")
        }

        // If an empty player is still connected to another channel, move it to
        // the saved session's original voice channel before starting the stream.
        if (player.connection != null && player.voiceId != saved.voiceChannelId) {
            disconnectVoice(player, leaveChannel = false)
        }

        player.client = kord
        player.voiceId = saved.voiceChannelId
        player.lastVoiceId = saved.voiceChannelId
        player.textId = textChannelId.toString()
        player.stopped = false
        player.loop = saved.loop
        player.autoplay = saved.autoplay
        player.resumeOffsetSeconds = saved.positionSeconds.coerceAtLeast(0L)
        player.resumePaused = false
        updateSettings(guildIdText) {
            it.copy(volume = saved.volume.coerceIn(10, 150))
        }

        try {
            connectState(player, kord, voiceChannel.id)
            cancelIdle(player)
            startCheckpoint(player)
            tracks.forEach { player.queue.addLast(ensureRequestId(it)) }
            val currentDuration = player.queue.firstOrNull()?.durationSeconds ?: 0.0
            if (!currentDuration.isFinite() || currentDuration <= 0.0 ||
                player.resumeOffsetSeconds >= currentDuration.toLong().coerceAtLeast(1L)
            ) {
                player.resumeOffsetSeconds = 0L
            }
            playNext(player)
            refreshPanel(player)
        } catch (error: Exception) {
            player.queue.clear()
            player.resumeOffsetSeconds = 0L
            if (player.current == null) {
                disconnectVoice(player, leaveChannel = false)
                player.voiceId = null
                player.textId = null
                player.stopped = true
            }
            throw error
        }
    }

    private suspend fun resolveMusicRequest(query: String, requesterId: String): MusicRequestResolution {
        if (YouTubeMusicPlaylistParser.isPlaylistUrl(query)) {
            val metadata = yt.inspectPlaylist(query, YouTubeMusicPlaylistParser.MAX_TRACKS + 1)
            val playlist = YouTubeMusicPlaylistParser.parse(metadata, query, requesterId)
            return MusicRequestResolution(playlist.tracks, playlist)
        }
        return MusicRequestResolution(resolveTracks(query, requesterId))
    }

    private fun playlistReceipt(
        playlist: YouTubeMusicPlaylist,
        accepted: List<MusicTrack>,
        player: Player
    ): String {
        val first = accepted.firstOrNull()
        val status = first?.let { playbackStatus(player, it) } ?: "✅ Queue dikemas kini"
        return "📃 **" + safe(playlist.title) + "** — **" + accepted.size + "** lagu dimasukkan ke queue.\n" +
            (first?.let { "▶️ " + status + ": **" + safe(it.title) + "** — " + safe(it.author) } ?: "")
    }

    private suspend fun resolveTracks(query: String, requesterId: String): List<MusicTrack> {
        val direct = query.startsWith("https://", true) || query.startsWith("http://", true)
        val results = if (direct) {
            listOf(yt.inspect(query))
        } else {
            yt.searchMusic(query, 5)
        }
        val tracks = results.mapNotNull { info ->
            // Match Kirin-Bots: direct stream URLs may be LIVE; ordinary music search
            // must not surface live broadcasts as song results.
            if (!MusicLiveTrackPolicy.shouldInclude(
                    isLive = info.optBoolean("is_live", false),
                    directUrlRequest = direct
                )
            ) return@mapNotNull null
            val url = info.optString("url").ifBlank { if (direct) query else "" }
            if (!url.startsWith("https://", true) && !url.startsWith("http://", true)) return@mapNotNull null
            MusicTrack(
                id = info.optString("id").ifBlank { url.hashCode().toString() },
                url = url,
                title = info.optString("title").ifBlank { "Unknown" },
                durationSeconds = info.optDouble("duration", 0.0).coerceAtLeast(0.0),
                thumbnail = info.optString("thumbnail").takeIf { it.isNotBlank() },
                author = info.optString("author").ifBlank { info.optString("uploader", "Unknown") },
                source = if (info.optBoolean("is_live", false)) {
                    "LIVE • " + info.optString("source").ifBlank { info.optString("extractor", "Live Audio") }
                } else {
                    info.optString("source").ifBlank { info.optString("extractor", "YouTube Audio") }
                },
                album = info.optString("album").takeIf { it.isNotBlank() },
                year = info.optString("year").takeIf { it.isNotBlank() },
                bitrate = info.optInt("bitrate").takeIf { it > 0 },
                requesterId = requesterId,
                requestId = java.util.UUID.randomUUID().toString()
            )
        }.distinctBy { it.url }.take(5)
        if (tracks.isEmpty()) throw IllegalStateException("Lagu music-only tidak dijumpai. Cuba tajuk dan artis yang lebih tepat.")
        return tracks
    }

    private fun ensureRequestId(track: MusicTrack): MusicTrack =
        if (track.requestId.isNullOrBlank()) {
            track.copy(requestId = java.util.UUID.randomUUID().toString())
        } else track

    private suspend fun enqueue(player: Player, track: MusicTrack): MusicTrack =
        player.queueMutationMutex.withLock {
            require(player.queue.size < MAX_QUEUE) {
                "Queue sudah penuh (maksimum " + MAX_QUEUE + " lagu)."
            }
            val accepted = ensureRequestId(track)
            player.queue.addLast(accepted)
            accepted.requesterId?.takeIf { it.isNotBlank() }?.let {
                store.recordRequest(player.guildId, it, accepted)
            }
            if (player.current == null) playNext(player) else save(player)
            refreshPanel(player)
            accepted
        }

    private suspend fun enqueueMany(player: Player, tracks: List<MusicTrack>): List<MusicTrack> =
        player.queueMutationMutex.withLock {
            require(tracks.isNotEmpty()) { "Playlist tidak mengandungi lagu yang boleh dimainkan." }
            val availableSlots = (MAX_QUEUE - player.queue.size).coerceAtLeast(0)
            require(tracks.size <= availableSlots) {
                "Queue hanya mempunyai ruang untuk " + availableSlots + " daripada " + tracks.size + " lagu playlist."
            }

            val accepted = tracks.map(::ensureRequestId)
            store.recordRequests(player.guildId, accepted)
            player.queue.addAll(accepted)
            if (player.current == null) playNext(player) else save(player)
            refreshPanel(player)
            accepted
        }

    private suspend fun playNext(player: Player) = player.advanceMutex.withLock {
        if (player.current != null) return@withLock
        val track = if (player.queue.isEmpty()) null else player.queue.pollFirst()
        if (track == null) {
            cancelPanelTicker(player)
            store.clearSession(player.guildId)
            scheduleIdle(player)
            return@withLock
        }
        cancelIdle(player)
        player.voiceOutputTaskId?.let { previousTask ->
            FfmpegLiveConsoleMonitor.finish(
                previousTask,
                false,
                "Playback cancelled: previous track ended before its voice-delivery trace was finalized."
            )
        }
        player.voiceOutputTaskId = FfmpegLiveConsoleMonitor.begin("Discord voice audio delivery")
        if (player.voiceTransportReady) {
            logVoiceTrace(player, "Koe voice transport is already connected and UDP-ready.")
        }
        player.generation += 1
        val generation = player.generation
        player.playbackTrace = MusicPlaybackTrace(generation)
        player.current = track
        player.stopped = false
        player.paused = player.resumePaused
        player.resumePaused = false
        player.positionOffsetSeconds = player.resumeOffsetSeconds.coerceAtLeast(0L)
        player.resumeOffsetSeconds = 0L
        player.playbackFailed = false
        player.delivered.set(0L)
        player.finished = -1
        player.notified = -1
        save(player)

        launchTrackProducer(player, track, generation)
        startPanelTicker(player)
    }

    private fun startPanelTicker(player: Player) {
        player.panelTicker?.cancel()
        player.panelTicker = scope.launch {
            while (isActive && player.current != null) {
                delay(1_000L)
                if (player.current != null) refreshPanel(player)
            }
        }
    }

    private fun cancelPanelTicker(player: Player) {
        player.panelTicker?.cancel()
        player.panelTicker = null
    }

    private fun launchTrackProducer(player: Player, track: MusicTrack, generation: Long) {
        val settings = store.settings(player.guildId)
        val seekFrom = if (track.source == RADIO_SOURCE) 0L else player.positionOffsetSeconds
        player.producer?.cancel()
        player.producer = scope.launch(Dispatchers.IO) {
            val trace = player.playbackTrace
                ?.takeIf { it.generation == generation }
                ?: MusicPlaybackTrace(generation).also {
                    if (generation == player.generation) player.playbackTrace = it
                }
            val opus = File(app.cacheDir, "music-" + player.guildId + "-" + generation + ".ogg")
            try {
                if (track.source == RADIO_SOURCE) {
                    streamRadioSegments(player, track, generation, opus, trace)
                    return@launch
                }
                trace.mark(MusicPlaybackStage.RESOLVER_STARTED)
                val resolved = yt.resolveAudioStream(track.url)
                trace.mark(MusicPlaybackStage.RESOLVER_COMPLETED)
                val streamUrl = resolved.optString("url")
                val isLive = resolved.optBoolean("is_live")
                val rawHeaders = resolved.optJSONObject("headers") ?: org.json.JSONObject()
                val headers = buildMap {
                    val keys = rawHeaders.keys()
                    while (keys.hasNext()) {
                        val key = keys.next()
                        put(key, rawHeaders.optString(key))
                    }
                }
                var progressiveFrames = 0L
                var progressiveTaskId: Long? = null
                try {
                    ff.streamOpusFromUrl(
                        inputUrl = streamUrl,
                        output = opus,
                        headers = headers,
                        bitrate = "128k",
                        filters = filters(settings),
                        seekSeconds = seekFrom,
                        onTaskStarted = { taskId -> progressiveTaskId = taskId }
                    ) { bytes ->
                        if (generation == player.generation && player.current != null) {
                            player.frames.send(FramePacket(generation, bytes))
                            progressiveFrames += 1L
                            if (progressiveFrames == 1L) {
                                logVoiceTrace(
                                    player,
                                    "First progressive Opus packet queued for Kord (" + bytes.size + " bytes)."
                                )
                            }
                        }
                    }

//                     ff.streamOpusFromUrlViaPipe(
//                         context = app,
//                         inputUrl = streamUrl,
//                         headers = headers,
//                         bitrate = "128k",
//                         filters = filters(settings),
//                         seekSeconds = seekFrom,
//                         onTaskStarted = { taskId -> progressiveTaskId = taskId },
//                         onFfmpegSessionStarted = {
//                             trace.mark(MusicPlaybackStage.FFMPEG_SESSION_STARTED)
//                         },
//                         onFirstOggPage = {
//                             trace.mark(MusicPlaybackStage.FIRST_OGG_PAGE)
//                         }
//                     ) { bytes ->
//                         if (generation == player.generation && player.current != null) {
//                             player.frames.send(FramePacket(generation, bytes))
//                             trace.mark(MusicPlaybackStage.FIRST_OPUS_PACKET_QUEUED)
//                             progressiveFrames += 1L
//                             if (progressiveFrames == 1L) {
//                                 logVoiceTrace(
//                                     player,
//                                     "First progressive Opus packet queued for Kord (" + bytes.size + " bytes)."
//                                 )
//                             }
//                         }
//                     }
                } catch (progressiveError: Exception) {
                    if (progressiveError is CancellationException) throw progressiveError
                    if (generation != player.generation || player.current == null) throw progressiveError

                    if (!MusicStreamingFallbackPolicy.canUseDownloadFallback(isLive, progressiveFrames)) {
                        throw progressiveError
                    }

                    RuntimeEventMonitor.warning(
                        "Media engine",
                        "Progressive audio stream failed before playback started; retrying this non-LIVE track through yt-dlp download and FFmpeg conversion.",
                        progressiveError
                    )
                    var source: File? = null
                    try {
                        trace.mark(MusicPlaybackStage.FALLBACK_DOWNLOAD_STARTED)
                        source = yt.downloadMusic(track.url)
                        trace.mark(MusicPlaybackStage.FALLBACK_DOWNLOAD_COMPLETED)
                        ff.convertToOpusOgg(
                            input = source,
                            output = opus,
                            bitrate = "128k",
                            filters = filters(settings),
                            seekSeconds = seekFrom
                        )
                        streamOpus(opus, generation, player, progressiveTaskId)
                    } catch (fallbackError: Exception) {
                        fallbackError.addSuppressed(progressiveError)
                        throw fallbackError
                    } finally {
                        source?.delete()
                    }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                if (generation == player.generation) {
                    player.playbackFailed = true
                    player.lastPlaybackError = (error.message ?: "Audio stream failed").take(180)
                    RuntimeEventMonitor.error("Media engine", "Progressive yt-dlp/FFmpeg audio streaming failed.", error)
                }
            } finally {
                opus.delete()
                if (generation == player.generation) player.finished = generation
            }
        }
    }

    private suspend fun streamRadioSegments(
        player: Player,
        track: MusicTrack,
        generation: Long,
        output: File,
        trace: MusicPlaybackTrace
    ) {
        val retryDelays = longArrayOf(2_000L, 4_000L, 8_000L, 16_000L, 30_000L)
        var retryIndex = 0
        trace.mark(MusicPlaybackStage.RESOLVER_STARTED)
        trace.mark(MusicPlaybackStage.RESOLVER_COMPLETED)

        while (
            generation == player.generation &&
            player.current?.id == track.id &&
            !player.paused
        ) {
            try {
                ff.streamOpusFromUrl(
                    inputUrl = track.url,
                    output = output,
                    headers = emptyMap(),
                    bitrate = "128k",
                    filters = radioFilters(player),
                    seekSeconds = 0L,
                    maxDurationSeconds = RADIO_SEGMENT_SECONDS,
                    onTaskStarted = { taskId -> player.voiceOutputTaskId = taskId }
                ) { bytes ->
                    if (
                        generation == player.generation &&
                        player.current?.id == track.id &&
                        !player.paused
                    ) {
                        player.frames.send(FramePacket(generation, bytes))
                    }
                }

                if (
                    generation != player.generation ||
                    player.current?.id != track.id ||
                    player.paused
                ) return

                // A segment reaching its planned boundary is a normal stream rollover.
                // Restart the HTTP input with a short gap to keep temporary Ogg files bounded.
                retryIndex = 0
                player.lastPlaybackError = null
                delay(RADIO_SEGMENT_RESTART_DELAY_MS)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                if (
                    generation != player.generation ||
                    player.current?.id != track.id ||
                    player.paused
                ) return

                val retryDelay = retryDelays[retryIndex]
                retryIndex = (retryIndex + 1).coerceAtMost(retryDelays.lastIndex)
                player.lastPlaybackError = "Radio reconnecting: " +
                    (error.message ?: error.javaClass.simpleName).take(120)
                RuntimeEventMonitor.warning(
                    "Kirin Radio",
                    "Radio stream ended unexpectedly; bounded reconnect scheduled.",
                    error
                )
                delay(retryDelay)
            }
        }
    }

    private fun restartCurrentStream(player: Player) {
        val track = player.current ?: return
        val listened = if (track.source == RADIO_SOURCE) 0L else
            player.positionOffsetSeconds + player.delivered.get() * FRAME_MS / 1000L
        player.positionOffsetSeconds = listened
        player.generation += 1
        val generation = player.generation
        player.playbackTrace = MusicPlaybackTrace(generation)
        player.producer?.cancel()
        while (player.frames.tryReceive().getOrNull() != null) Unit
        player.delivered.set(0L)
        player.finished = -1
        player.notified = -1
        player.playbackFailed = false
        player.lastPlaybackError = null
        player.provider.dispose()
        launchTrackProducer(player, track, generation)
        save(player)
        scope.launch { refreshPanel(player) }
    }

    private suspend fun streamOpus(
        file: File,
        generation: Long,
        player: Player,
        recoveredTaskId: Long? = null
    ) = withContext(Dispatchers.IO) {
        DataInputStream(BufferedInputStream(FileInputStream(file))).use { input ->
            val assembler = com.lanzkila.kirinbots.media.OggOpusPacketAssembler()
            var count = 0
            while (true) {
                val first = input.read()
                if (first < 0) break
                val header = ByteArray(27)
                header[0] = first.toByte()
                input.readFully(header, 1, 26)
                val segmentCount = header[26].toInt() and 0xff
                val lacing = ByteArray(segmentCount)
                input.readFully(lacing)
                val body = ByteArray(lacing.sumOf { it.toInt() and 0xff })
                input.readFully(body)
                val trace = player.playbackTrace?.takeIf { it.generation == generation }
                trace?.mark(MusicPlaybackStage.FIRST_OGG_PAGE)

                for (opusPacket in assembler.consumePage(header, lacing, body)) {
                    player.frames.send(FramePacket(generation, opusPacket))
                    trace?.mark(MusicPlaybackStage.FIRST_OPUS_PACKET_QUEUED)
                    count++
                    if (count == 1) {
                        logVoiceTrace(
                            player,
                            "First fallback Opus packet queued for Kord (" + opusPacket.size + " bytes)."
                        )
                        recoveredTaskId?.let { taskId ->
                            FfmpegLiveConsoleMonitor.markRecovered(
                                taskId,
                                "yt-dlp download and Opus conversion recovered playback; first raw Opus packet was queued."
                            )
                        }
                    }
                }
            }
            assembler.finish()
            check(count > 0) { "FFmpeg tidak menghasilkan Opus frame." }
        }
    }

    private suspend fun finishTrack(player: Player, generation: Long) {
        if (generation != player.generation) return
        val track = player.current ?: return
        val listened = player.positionOffsetSeconds + player.delivered.get() * FRAME_MS / 1000L
        val failed = player.playbackFailed
        val deliveredFrames = player.delivered.get()
        player.playbackTrace
            ?.takeIf { it.generation == generation }
            ?.finish(if (failed) "playback-failed" else "playback-complete")
            ?.let { RuntimeEventMonitor.info("Music latency", it) }
        val voiceSummary = when {
            deliveredFrames == 0L ->
                "Koe did not request any Opus frame from the audio provider."
            !player.voiceTransportReady ->
                "Koe received " + deliveredFrames + " Opus frame(s), but the Discord voice transport is not ready."
            failed ->
                "Playback ended with an error after Koe accepted " + deliveredFrames + " Opus frame(s)."
            else ->
                "Koe accepted " + deliveredFrames + " raw Opus frame(s); Discord voice Gateway and UDP transport were ready."
        }
        finishVoiceTrace(player, !failed && deliveredFrames > 0L && player.voiceTransportReady, voiceSummary)
        if (!failed && player.delivered.get() > 0L) {
            store.addHistory(player.guildId, track)
            track.requesterId?.takeIf { it.isNotBlank() }?.let {
                store.recordPlayed(player.guildId, it, track, listened)
            }
        }
        player.replayTrack = track
        player.current = null
        player.producer = null
        player.positionOffsetSeconds = 0L
        player.playbackFailed = false
        if (!failed && player.loop) player.queue.addFirst(track)
        if (!failed && player.queue.isEmpty() && player.autoplay) {
            runCatching { yt.searchMusic(track.title + " " + track.author + " audio", 1).firstOrNull() }
                .getOrNull()?.let { item ->
                    val url = item.optString("url")
                    if (url.startsWith("https://")) {
                        player.queue.addLast(
                            MusicTrack(
                                id = item.optString("id"),
                                url = url,
                                title = item.optString("title"),
                                durationSeconds = item.optDouble("duration"),
                                author = item.optString("author", "Unknown"),
                                source = item.optString("source", "YouTube Audio"),
                                requestId = java.util.UUID.randomUUID().toString()
                            )
                        )
                    }
                }
        }
        if (player.queue.isEmpty()) {
            store.clearSession(player.guildId)
            scheduleIdle(player)
        } else {
            playNext(player)
        }
        refreshPanel(player)
    }

    private fun skipCurrent(player: Player, next: MusicTrack? = null) {
        finishVoiceTrace(player, false, "Playback cancelled: track was skipped.")
        player.generation += 1
        player.producer?.cancel()
        player.current = null
        player.playbackFailed = false
        player.finished = -1
        player.notified = -1
        while (player.frames.tryReceive().getOrNull() != null) Unit
        if (next != null) player.queue.addFirst(next)
        scope.launch {
            playNext(player)
            refreshPanel(player)
        }
    }

    private suspend fun stopPlayer(player: Player, keepVoice: Boolean) {
        finishVoiceTrace(player, false, "Playback cancelled: player was stopped.")
        cancelPanelTicker(player)
        player.replayTrack = player.current ?: player.replayTrack ?: store.history(player.guildId, 1).firstOrNull()
        player.stopped = true
        player.generation += 1
        player.producer?.cancel()
        player.current = null
        player.queue.clear()
        player.paused = false
        player.playbackFailed = false
        player.positionOffsetSeconds = 0L
        player.resumeOffsetSeconds = 0L
        player.resumePaused = false
        player.finished = -1
        player.notified = -1
        while (player.frames.tryReceive().getOrNull() != null) Unit
        store.clearSession(player.guildId)
        cancelIdle(player)
        if (!keepVoice) {
            player.lastVoiceId = player.voiceId ?: player.lastVoiceId
            disconnectVoice(player, leaveChannel = true)
            player.voiceId = null
        }
        refreshPanel(player)
    }

    private fun scheduleIdle(player: Player, disconnectForEmptyVoice: Boolean = false) {
        cancelIdle(player)
        val settings = store.settings(player.guildId)
        if (settings.twentyFourSeven || settings.idleMinutes <= 0 || player.connection == null) return
        player.idle = scope.launch {
            delay(settings.idleMinutes * 60_000L)
            val stillEnabled = store.settings(player.guildId).twentyFourSeven
            if (stillEnabled) return@launch
            if (disconnectForEmptyVoice && player.voiceEmpty) {
                stopPlayer(player, keepVoice = false)
            } else if (!disconnectForEmptyVoice && player.current == null && player.queue.isEmpty()) {
                disconnectVoice(player, leaveChannel = true)
                player.lastVoiceId = player.voiceId ?: player.lastVoiceId
                player.voiceId = null
                store.clearSession(player.guildId)
                refreshPanel(player)
            }
        }
    }

    private fun cancelIdle(player: Player) {
        player.idle?.cancel()
        player.idle = null
    }

    private fun startCheckpoint(player: Player) {
        if (player.checkpoint?.isActive == true) return
        player.checkpoint = scope.launch {
            while (isActive) {
                delay(CHECKPOINT_MS)
                if (player.current != null || player.queue.isNotEmpty()) save(player)
            }
        }
    }

    private fun save(player: Player) {
        if (player.current?.source == RADIO_SOURCE) {
            store.clearSession(player.guildId)
            return
        }
        if (player.current == null && player.queue.isEmpty()) return
        val voice = player.voiceId ?: player.lastVoiceId ?: return
        store.saveSession(
            player.guildId,
            MusicSession(
                voiceChannelId = voice,
                textChannelId = player.textId,
                current = player.current,
                queue = player.queue.toList(),
                positionSeconds = player.positionOffsetSeconds + player.delivered.get() * FRAME_MS / 1000L,
                paused = player.paused,
                volume = store.settings(player.guildId).volume,
                loop = player.loop,
                autoplay = player.autoplay
            )
        )
    }

    private fun radioFilters(player: Player): List<String> {
        val settings = store.settings(player.guildId)
        val normalizedVolume = player.radioVolume.coerceIn(0, 150)
        val base = filters(settings.copy(volume = normalizedVolume.coerceIn(10, 150)))
        return if (player.radioMuted || normalizedVolume == 0) base + "volume=0" else base
    }

    private fun filters(settings: MusicSettings): List<String> {
        val result = mutableListOf<String>()
        when (settings.filter) {
            "bass" -> result += "bass=g=8:f=110:w=0.6"
            "nightcore" -> result += "asetrate=48000*1.15,aresample=48000,atempo=0.869565"
            "vaporwave" -> result += "asetrate=48000*0.85,aresample=48000,atempo=1.17647"
            "karaoke" -> result += "pan=stereo|c0=c0-c1|c1=c1-c0"
        }
        if (settings.bass != 0) result += "equalizer=f=100:t=o:w=2:g=" + settings.bass.coerceIn(-12, 12)
        if (settings.mid != 0) result += "equalizer=f=1000:t=o:w=2:g=" + settings.mid.coerceIn(-12, 12)
        if (settings.treble != 0) result += "equalizer=f=10000:t=o:w=2:g=" + settings.treble.coerceIn(-12, 12)
        if (settings.karaokeMode && settings.filter != "karaoke") result += "pan=stereo|c0=c0-c1|c1=c1-c0"
        result += MusicAudioFilters.volumeFilter(settings.volume.coerceIn(10, 150))
        return result
    }

    private suspend fun skipCommand(event: GuildChatInputCommandInteractionCreateEvent, player: Player) {
        if (player.current == null) {
            event.interaction.respondEphemeral { content = "Tiada lagu sedang dimainkan." }
            return
        }
        val settings = store.settings(player.guildId)
        val member = event.interaction.getGuild().getMember(event.interaction.user.id)
        val permissions = member.getPermissions()
        val privileged = Permission.ManageGuild in permissions || Permission.ManageMessages in permissions
        if (settings.voteSkip && !privileged) {
            val channel = event.interaction.getGuild()
                .getChannel(Snowflake(player.voiceId ?: "0")) as? BaseVoiceChannelBehavior
            val humans = channel?.voiceStates?.toList()?.count {
                val user = it.getMemberOrNull()
                user != null && !user.isBot
            } ?: 1
            player.votes.add(event.interaction.user.id.toString())
            val needed = ceil(humans * 0.5).toInt().coerceAtLeast(1)
            if (player.votes.size < needed) {
                event.interaction.respondEphemeral {
                    content = "🗳️ Vote skip: " + player.votes.size + "/" + needed
                }
                return
            }
        }
        player.votes.clear()
        skipCurrent(player)
        event.interaction.respondEphemeral { content = "⏭️ Lagu dilangkau." }
    }

    private suspend fun voteSkip(event: GuildChatInputCommandInteractionCreateEvent, player: Player) {
        if (!store.settings(player.guildId).voteSkip) {
            event.interaction.respondEphemeral { content = "Vote Skip belum diaktifkan oleh admin." }
            return
        }
        skipCommand(event, player)
    }


    private suspend fun sameVoice(kord: Kord, guildId: Snowflake, userId: Snowflake, player: Player): Boolean {
        val member = kord.getGuild(guildId).getMember(userId)
        val expectedVoice = player.voiceId ?: player.lastVoiceId
        return expectedVoice != null && member.getVoiceStateOrNull()?.channelId?.toString() == expectedVoice
    }

    private suspend fun canControlMusic(
        kord: Kord,
        guildId: Snowflake,
        userId: Snowflake,
        settings: MusicSettings
    ): Boolean {
        if (!settings.djMode) return true
        val member = kord.getGuild(guildId).getMember(userId)
        val permissions = member.getPermissions()
        return Permission.ManageGuild in permissions ||
            Permission.ManageMessages in permissions ||
            (settings.djRoleId != null && member.roleIds.any { it.toString() == settings.djRoleId })
    }

    private suspend fun canControl(kord: Kord, guildId: Snowflake, userId: Snowflake, player: Player): Boolean =
        canControlMusic(kord, guildId, userId, store.settings(player.guildId))

    private fun createPlaylistPanelSession(
        guildId: String,
        requesterId: String,
        screen: String = "library",
        page: Int = 0,
        libraryPage: Int = 0,
        playlistName: String? = null,
        notice: String? = null
    ): PendingPlaylistPanel {
        val now = System.currentTimeMillis()
        pendingPlaylistPanels.entries.removeIf { it.value.expiresAt <= now }
        while (pendingPlaylistPanels.size >= PLAYLIST_PANEL_MAX_SESSIONS) {
            val oldest = pendingPlaylistPanels.keys.firstOrNull() ?: break
            pendingPlaylistPanels.remove(oldest)
        }
        val token = selectionToken()
        return PendingPlaylistPanel(
            token = token,
            guildId = guildId,
            requesterId = requesterId,
            screen = screen,
            page = page,
            libraryPage = libraryPage,
            playlistName = playlistName,
            playlistNames = store.playlistLibrary(guildId, requesterId).map { it.name },
            notice = notice,
            expiresAt = now + PLAYLIST_PANEL_TTL_MS
        ).also { pendingPlaylistPanels[token] = it }
    }

    private fun updatePlaylistPanel(panel: PendingPlaylistPanel): PendingPlaylistPanel {
        pendingPlaylistPanels[panel.token] = panel
        return panel
    }

    private fun playlistLibraryPage(
        panel: PendingPlaylistPanel,
        page: Int,
        notice: String? = null
    ): PendingPlaylistPanel {
        val playlists = store.playlistLibrary(panel.guildId, panel.requesterId)
        val safePage = MusicPlaylistPanelPolicy.clampPage(
            page,
            playlists.size,
            PLAYLIST_LIBRARY_PAGE_SIZE
        )
        return panel.copy(
            screen = "library",
            page = safePage,
            libraryPage = safePage,
            playlistName = null,
            playlistNames = playlists.map { it.name },
            notice = notice
        )
    }

    private fun MessageBuilder.buildPlaylistPanel(panel: PendingPlaylistPanel) {
        content = null
        embeds = mutableListOf()
        components = mutableListOf()
        flags = MessageFlags(MessageFlag.IsComponentsV2)
        when (panel.screen) {
            "details" -> buildPlaylistDetailsPanel(panel)
            "delete" -> buildPlaylistDeletePanel(panel)
            else -> buildPlaylistLibraryPanel(panel)
        }
    }

    private fun MessageBuilder.buildPlaylistLibraryPanel(panel: PendingPlaylistPanel) {
        val playlists = store.playlistLibrary(panel.guildId, panel.requesterId)
        val pageCount = MusicPlaylistPanelPolicy.pageCount(
            playlists.size,
            PLAYLIST_LIBRARY_PAGE_SIZE
        )
        val page = MusicPlaylistPanelPolicy.clampPage(
            panel.page,
            playlists.size,
            PLAYLIST_LIBRARY_PAGE_SIZE
        )
        val start = page * PLAYLIST_LIBRARY_PAGE_SIZE
        val visible = playlists.drop(start).take(PLAYLIST_LIBRARY_PAGE_SIZE)
        container {
            accentColor = Color(0x5865F2)
            textDisplay(
                "-# 🎵 KIRIN MUSIC • YOUR COLLECTION\n" +
                    "## 💾 Playlist Library\n" +
                    "**" + playlists.size + " Playlist" + (if (playlists.size == 1) "" else "s") + "** • " +
                    "**" + playlists.sumOf { it.tracks.size } + " lagu tersimpan** • " +
                    "Page " + (page + 1) + "/" + pageCount +
                    (panel.notice?.takeIf { it.isNotBlank() }?.let { "\n-# ✅ " + safe(it).take(140) } ?: "")
            )
            if (visible.isEmpty()) {
                textDisplay(
                    "### Koleksi masih kosong\n" +
                        "Belum ada playlist tersimpan. Gunakan **Create Playlist** untuk menyimpan lagu semasa bersama queue."
                )
            } else {
                visible.forEachIndexed { index, playlist ->
                    val first = playlist.tracks.firstOrNull()
                    val duration = MusicPlaylistPanelPolicy.durationLabel(playlist.tracks)
                    val cardText =
                        "### " + safe(playlist.name).take(50) + "\n" +
                            "-# " + playlist.tracks.size + " lagu • " + duration + "\n" +
                            (first?.let {
                                safe(it.title).take(80) + " • " + safe(it.author).take(60)
                            } ?: "Belum ada lagu")
                    val artwork = first?.thumbnail?.let(::validPanelUrl)
                    if (artwork != null) {
                        section {
                            textDisplay(cardText)
                            thumbnailAccessory {
                                url = artwork
                                description = "Artwork playlist " + safe(playlist.name).take(80)
                            }
                        }
                    } else {
                        textDisplay(cardText)
                    }
                    val absoluteIndex = start + index
                    actionRow {
                        interactionButton(
                            ButtonStyle.Secondary,
                            "music:playlist:open:" + panel.token + ":" + absoluteIndex
                        ) {
                            label = "Open"
                        }
                        interactionButton(
                            ButtonStyle.Primary,
                            "music:playlist:load:" + panel.token + ":" + absoluteIndex
                        ) {
                            label = "Load Queue"
                        }
                    }
                }
            }
            actionRow {
                interactionButton(
                    ButtonStyle.Secondary,
                    "music:playlist:library-prev:" + panel.token
                ) {
                    label = "Previous"
                    disabled = page <= 0
                }
                interactionButton(
                    ButtonStyle.Primary,
                    "music:playlist:create:" + panel.token
                ) {
                    label = "Create Playlist"
                }
                interactionButton(
                    ButtonStyle.Secondary,
                    "music:playlist:library-next:" + panel.token
                ) {
                    label = "Next"
                    disabled = page >= pageCount - 1
                }
            }
        }
    }

    private fun MessageBuilder.buildPlaylistDetailsPanel(panel: PendingPlaylistPanel) {
        val name = panel.playlistName ?: ""
        val playlist = store.playlistLibrary(panel.guildId, panel.requesterId)
            .firstOrNull { it.name.equals(name, ignoreCase = true) }
        if (playlist == null) {
            container {
                accentColor = Color(0x5865F2)
                textDisplay("❌ Playlist itu tidak dijumpai. Buka semula Playlist Library.")
                actionRow {
                    interactionButton(ButtonStyle.Secondary, "music:playlist:back:" + panel.token) {
                        label = "Back to Library"
                    }
                }
            }
            return
        }
        val pageCount = MusicPlaylistPanelPolicy.pageCount(
            playlist.tracks.size,
            PLAYLIST_DETAILS_PAGE_SIZE
        )
        val page = MusicPlaylistPanelPolicy.clampPage(
            panel.page,
            playlist.tracks.size,
            PLAYLIST_DETAILS_PAGE_SIZE
        )
        val start = page * PLAYLIST_DETAILS_PAGE_SIZE
        val visible = playlist.tracks.drop(start).take(PLAYLIST_DETAILS_PAGE_SIZE)
        container {
            accentColor = Color(0x5865F2)
            textDisplay("-# 🎵 KIRIN MUSIC • PLAYLIST DETAILS\n## 📀 Playlist Details")
            val first = playlist.tracks.firstOrNull()
            val summary =
                "### " + safe(playlist.name).take(50) + "\n" +
                    "-# " + playlist.tracks.size + " TRACKS • " +
                    MusicPlaylistPanelPolicy.durationLabel(playlist.tracks) +
                    (first?.let { "\n" + safe(it.title).take(80) + " • " + safe(it.author).take(60) } ?: "")
            val artwork = first?.thumbnail?.let(::validPanelUrl)
            if (artwork != null) {
                section {
                    textDisplay(summary)
                    thumbnailAccessory {
                        url = artwork
                        description = "Artwork playlist " + safe(playlist.name).take(80)
                    }
                }
            } else {
                textDisplay(summary)
            }

            val lines = buildString {
                append("### Track List")
                if (visible.isEmpty()) {
                    append("\nPlaylist ini belum mempunyai lagu.")
                } else {
                    visible.forEachIndexed { index, track ->
                        val title = safe(track.title).take(100)
                        val url = validPanelUrl(track.url)
                        val linked = if (url != null) "[$title]($url)" else "**$title**"
                        append("\n\n**")
                            .append((start + index + 1).toString().padStart(2, '0'))
                            .append(" · ")
                            .append(linked)
                            .append("**\n-# ")
                            .append(safe(track.author).take(70))
                            .append(" • ")
                            .append(if (track.durationSeconds > 0) time(track.durationSeconds.toLong()) else "LIVE")
                    }
                }
            }
            textDisplay(lines)
            val showing = if (playlist.tracks.isEmpty()) "0"
                else (start + 1).toString() + "–" +
                    minOf(start + PLAYLIST_DETAILS_PAGE_SIZE, playlist.tracks.size)
            textDisplay(
                "-# Showing " + showing + " of " + playlist.tracks.size +
                    " tracks • Page " + (page + 1) + "/" + pageCount
            )
            panel.notice?.takeIf { it.isNotBlank() }?.let {
                textDisplay("-# ✅ " + safe(it).take(160))
            }
            actionRow {
                interactionButton(ButtonStyle.Primary, "music:playlist:play:" + panel.token) {
                    label = "Play All"
                }
                interactionButton(ButtonStyle.Primary, "music:playlist:queue:" + panel.token) {
                    label = "Add to Queue"
                }
            }
            actionRow {
                interactionButton(ButtonStyle.Secondary, "music:playlist:rename:" + panel.token) {
                    label = "Rename"
                }
                interactionButton(ButtonStyle.Danger, "music:playlist:delete:" + panel.token) {
                    label = "Delete Playlist"
                }
            }
            actionRow {
                interactionButton(ButtonStyle.Secondary, "music:playlist:details-prev:" + panel.token) {
                    label = "Previous"
                    disabled = page <= 0
                }
                interactionButton(ButtonStyle.Secondary, "music:playlist:back:" + panel.token) {
                    label = "Library"
                }
                interactionButton(ButtonStyle.Secondary, "music:playlist:details-next:" + panel.token) {
                    label = "Next"
                    disabled = page >= pageCount - 1
                }
            }
        }
    }

    private fun MessageBuilder.buildPlaylistDeletePanel(panel: PendingPlaylistPanel) {
        val name = panel.playlistName.orEmpty()
        content = null
        embeds = mutableListOf()
        components = mutableListOf()
        flags = MessageFlags(MessageFlag.IsComponentsV2)
        container {
            accentColor = Color(0xED4245)
            textDisplay(
                "-# 🎵 KIRIN MUSIC • PLAYLIST LIBRARY\n## 🗑️ Delete Playlist?\n" +
                    "Kau pasti mahu memadam **" + safe(name).take(50) + "**? " +
                    "Semua lagu dalam playlist ini akan dibuang daripada simpanan. " +
                    "Tindakan ini tidak boleh dibuat asal."
            )
            actionRow {
                interactionButton(ButtonStyle.Danger, "music:playlist:confirm-delete:" + panel.token) {
                    label = "Confirm Delete"
                }
                interactionButton(ButtonStyle.Secondary, "music:playlist:cancel-delete:" + panel.token) {
                    label = "Keep Playlist"
                }
            }
        }
    }

    private suspend fun handlePlaylistButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val parts = interaction.componentId.split(':')
        if (parts.size !in 4..5 || parts[0] != "music" || parts[1] != "playlist") {
            interaction.respondEphemeral { content = "Butang Playlist Library tidak sah." }
            return true
        }
        val action = parts[2]
        val token = parts[3]
        val panel = pendingPlaylistPanels[token]
        val now = System.currentTimeMillis()
        if (panel == null || panel.expiresAt <= now) {
            pendingPlaylistPanels.remove(token)
            interaction.respondEphemeral { content = "Panel playlist ini sudah tamat. Buka semula /music playlist list." }
            return true
        }
        if (panel.guildId != interaction.guildId.toString() ||
            panel.requesterId != interaction.user.id.toString()
        ) {
            interaction.respondEphemeral { content = "Panel playlist ini dibuka oleh pengguna lain." }
            return true
        }

        val requestedIndex = parts.getOrNull(4)?.toIntOrNull()
        when (action) {
            "library-prev", "library-next" -> {
                val delta = if (action == "library-next") 1 else -1
                val updated = playlistLibraryPage(panel, panel.page + delta)
                updatePlaylistPanel(updated)
                interaction.updateEphemeralMessage { buildPlaylistPanel(updated) }
                return true
            }
            "open" -> {
                if (panel.screen != "library" || requestedIndex == null || requestedIndex < 0) {
                    interaction.respondEphemeral { content = "Pilihan playlist tidak sah." }
                    return true
                }
                val selectedName = panel.playlistNames.getOrNull(requestedIndex)
                val playlist = selectedName?.let { selected ->
                    store.playlistLibrary(panel.guildId, panel.requesterId)
                        .firstOrNull { it.name.equals(selected, ignoreCase = true) }
                }
                if (playlist == null) {
                    interaction.respondEphemeral { content = "Playlist tidak dijumpai. Muat semula library." }
                    return true
                }
                val updated = panel.copy(
                    screen = "details",
                    page = 0,
                    libraryPage = panel.page,
                    playlistName = playlist.name,
                    notice = null
                )
                updatePlaylistPanel(updated)
                interaction.updateEphemeralMessage { buildPlaylistPanel(updated) }
                return true
            }
            "details-prev", "details-next" -> {
                if (panel.screen != "details") {
                    interaction.respondEphemeral { content = "Paparan butiran playlist sudah berubah." }
                    return true
                }
                val delta = if (action == "details-next") 1 else -1
                val tracks = panel.playlistName?.let {
                    store.playlist(panel.guildId, panel.requesterId, it)
                }.orEmpty()
                val maxPage = (MusicPlaylistPanelPolicy.pageCount(
                    tracks.size,
                    PLAYLIST_DETAILS_PAGE_SIZE
                ) - 1).coerceAtLeast(0)
                val updated = panel.copy(page = (panel.page + delta).coerceIn(0, maxPage), notice = null)
                updatePlaylistPanel(updated)
                interaction.updateEphemeralMessage { buildPlaylistPanel(updated) }
                return true
            }
            "back" -> {
                val updated = panel.copy(
                    screen = "library",
                    page = panel.libraryPage,
                    playlistName = null,
                    notice = null
                )
                updatePlaylistPanel(updated)
                interaction.updateEphemeralMessage { buildPlaylistPanel(updated) }
                return true
            }
            "create", "rename" -> {
                if (action == "rename") {
                    val currentName = panel.playlistName
                    if (panel.screen != "details" || currentName.isNullOrBlank() ||
                        store.playlist(panel.guildId, panel.requesterId, currentName) == null
                    ) {
                        interaction.respondEphemeral { content = "Playlist itu tidak dijumpai." }
                        return true
                    }
                }
                interaction.modal(
                    if (action == "create") "Create Playlist" else "Rename Playlist",
                    "music:playlist:" + action + ":" + token
                ) {
                    label(if (action == "create") "Nama playlist" else "Nama baharu") {
                        description = if (action == "create") {
                            "Simpan lagu semasa dan queue sebagai playlist."
                        } else {
                            "Tukar nama tanpa mengubah lagu dalam playlist."
                        }
                        textInput(TextInputStyle.Short, "music:playlist:name") {
                            placeholder = if (action == "create") "Contoh: My Playlist" else panel.playlistName.orEmpty()
                            allowedLength = 1..50
                            required = true
                        }
                    }
                }
                return true
            }
            "delete" -> {
                if (panel.screen != "details" || panel.playlistName.isNullOrBlank()) {
                    interaction.respondEphemeral { content = "Playlist itu tidak dijumpai." }
                    return true
                }
                val updated = panel.copy(screen = "delete", notice = null)
                updatePlaylistPanel(updated)
                interaction.updateEphemeralMessage { buildPlaylistPanel(updated) }
                return true
            }
            "cancel-delete" -> {
                val updated = panel.copy(screen = "details", notice = null)
                updatePlaylistPanel(updated)
                interaction.updateEphemeralMessage { buildPlaylistPanel(updated) }
                return true
            }
            "confirm-delete" -> {
                val name = panel.playlistName
                if (panel.screen != "delete" || name.isNullOrBlank()) {
                    interaction.respondEphemeral { content = "Pengesahan padam tidak sah." }
                    return true
                }
                val removed = store.deletePlaylist(panel.guildId, panel.requesterId, name)
                val updated = playlistLibraryPage(
                    panel,
                    panel.libraryPage,
                    if (removed) "Playlist " + name + " berjaya dipadam." else "Playlist tidak dijumpai."
                )
                updatePlaylistPanel(updated)
                interaction.updateEphemeralMessage { buildPlaylistPanel(updated) }
                return true
            }
            "load", "queue", "play" -> {
                val name = if (action == "load") {
                    if (panel.screen != "library" || requestedIndex == null || requestedIndex < 0) {
                        interaction.respondEphemeral { content = "Pilihan playlist tidak sah." }
                        return true
                    }
                    panel.playlistNames.getOrNull(requestedIndex)
                } else {
                    panel.playlistName
                }
                if (action != "load" && panel.screen != "details") {
                    interaction.respondEphemeral { content = "Buka butiran playlist dahulu." }
                    return true
                }
                if (name.isNullOrBlank()) {
                    interaction.respondEphemeral { content = "Playlist itu tidak dijumpai." }
                    return true
                }
                val tracks = store.playlist(panel.guildId, panel.requesterId, name).orEmpty()
                if (tracks.isEmpty()) {
                    interaction.respondEphemeral { content = "Playlist ini tiada lagu yang boleh dimainkan." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                try {
                    val player = connectForUser(
                        event.kord,
                        interaction.guildId,
                        interaction.user.id,
                        interaction.channelId
                    )
                    if (action == "play") {
                        stopPlayer(player, keepVoice = true)
                    }
                    val accepted = enqueueMany(
                        player,
                        tracks.map { it.copy(requesterId = panel.requesterId, requestId = null) }
                    )
                    val verb = if (action == "play") {
                        "mula dimainkan dan queue lama diganti"
                    } else {
                        "ditambah ke queue"
                    }
                    pendingPlaylistPanels.remove(panel.token)
                    val updated = createPlaylistPanelSession(
                        guildId = panel.guildId,
                        requesterId = panel.requesterId,
                        screen = if (action == "load") "library" else "details",
                        page = panel.page,
                        libraryPage = panel.libraryPage,
                        playlistName = if (action == "load") null else name,
                        notice = accepted.size.toString() + " lagu daripada " + name + " " + verb + "."
                    )
                    refreshPanel(player)
                    response.respond { buildPlaylistPanel(updated) }
                } catch (error: Exception) {
                    response.respond {
                        content = "❌ " + safe(error.message ?: "Tindakan playlist gagal.")
                    }
                }
                return true
            }
            else -> {
                interaction.respondEphemeral { content = "Tindakan Playlist Library tidak dikenali." }
                return true
            }
        }
    }

    private suspend fun handlePlaylistModalSubmit(
        event: GuildModalSubmitInteractionCreateEvent,
        action: String,
        token: String
    ): Boolean {
        val interaction = event.interaction
        if (action !in setOf("create", "rename")) return false
        val panel = pendingPlaylistPanels[token]
        if (panel == null || panel.expiresAt <= System.currentTimeMillis()) {
            pendingPlaylistPanels.remove(token)
            interaction.respondEphemeral { content = "Borang playlist ini sudah tamat. Buka semula /music playlist list." }
            return true
        }
        if (panel.guildId != interaction.guildId.toString() ||
            panel.requesterId != interaction.user.id.toString()
        ) {
            interaction.respondEphemeral { content = "Borang playlist ini bukan milik pengguna ini." }
            return true
        }
        if ((action == "create" && panel.screen != "library") ||
            (action == "rename" && (panel.screen != "details" || panel.playlistName.isNullOrBlank()))
        ) {
            interaction.respondEphemeral { content = "Paparan playlist sudah berubah. Buka semula tindakan itu." }
            return true
        }
        val name = interaction.textInputs["music:playlist:name"]?.value?.trim().orEmpty()
        if (name.length !in 1..50) {
            interaction.respondEphemeral { content = "Nama playlist mesti 1–50 aksara." }
            return true
        }
        try {
            val updated = if (action == "create") {
                val player = players[panel.guildId]
                    ?: throw IllegalStateException("Tiada player muzik. Tambah lagu dahulu sebelum membuat playlist.")
                val tracks = listOfNotNull(player.current) + player.queue.toList()
                if (tracks.isEmpty()) {
                    throw IllegalStateException("Tiada lagu dalam player untuk disimpan. Tambah lagu dahulu.")
                }
                store.createPlaylist(panel.guildId, panel.requesterId, name, tracks)
                pendingPlaylistPanels.remove(panel.token)
                createPlaylistPanelSession(
                    panel.guildId,
                    panel.requesterId,
                    screen = "library",
                    page = 0,
                    notice = "Playlist " + name + " berjaya dibuat."
                )
            } else {
                val oldName = panel.playlistName
                    ?: throw IllegalStateException("Playlist asal tidak dijumpai.")
                val renamed = store.renamePlaylist(panel.guildId, panel.requesterId, oldName, name)
                pendingPlaylistPanels.remove(panel.token)
                createPlaylistPanelSession(
                    guildId = panel.guildId,
                    requesterId = panel.requesterId,
                    screen = "details",
                    page = 0,
                    libraryPage = panel.libraryPage,
                    playlistName = renamed,
                    notice = "Nama playlist ditukar kepada " + renamed + "."
                )
            }
            updatePlaylistPanel(updated)
            interaction.respondEphemeral { buildPlaylistPanel(updated) }
        } catch (error: Exception) {
            interaction.respondEphemeral {
                content = "❌ " + safe(error.message ?: "Playlist gagal dikemas kini.")
            }
        }
        return true
    }

    private fun historyText(guildId: String): String {
        val tracks = store.history(guildId, 15)
        if (tracks.isEmpty()) return "Belum ada history lagu."
        return "## 🕘 Music History\n" + tracks.mapIndexed { index, track ->
            (index + 1).toString() + ". **" + safe(track.title) + "** — " + safe(track.author)
        }.joinToString("\n")
    }

    private fun favoritesText(userId: String): String {
        val tracks = store.favorites(userId, 25)
        if (tracks.isEmpty()) return "Belum ada lagu favourite."
        return "## ⭐ Favourite Music\n" + tracks.mapIndexed { index, track ->
            (index + 1).toString() + ". **" + safe(track.title) + "** — " + safe(track.author)
        }.joinToString("\n")
    }

    private fun playlistText(guildId: String, userId: String): String {
        val lists = store.listPlaylists(guildId, userId)
        if (lists.isEmpty()) return "Belum ada playlist tersimpan."
        return "## 💾 Playlist Saya\n" + lists.joinToString("\n") {
            "• **" + safe(it.first) + "** — " + it.second + " lagu"
        }
    }

    private suspend fun sameVoice(event: GuildChatInputCommandInteractionCreateEvent, player: Player): Boolean {
        val member = event.interaction.getGuild().getMember(event.interaction.user.id)
        val expectedVoice = player.voiceId ?: player.lastVoiceId
        return expectedVoice != null && member.getVoiceStateOrNull()?.channelId?.toString() == expectedVoice
    }

    private suspend fun canControl(event: GuildChatInputCommandInteractionCreateEvent, player: Player): Boolean {
        val settings = store.settings(player.guildId)
        if (!settings.djMode) return true
        val member = event.interaction.getGuild().getMember(event.interaction.user.id)
        val permissions = member.getPermissions()
        return Permission.ManageGuild in permissions ||
            Permission.ManageMessages in permissions ||
            (settings.djRoleId != null && member.roleIds.any { it.toString() == settings.djRoleId })
    }

    private suspend fun requireManageGuild(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val member = event.interaction.getGuild().getMember(event.interaction.user.id)
        if (Permission.ManageGuild !in member.getPermissions()) {
            event.interaction.respondEphemeral { content = "❌ Perintah ini memerlukan permission Manage Server." }
            return false
        }
        return true
    }

    private fun updateSettings(guildId: String, change: (MusicSettings) -> MusicSettings) {
        store.updateSettings(guildId, change(store.settings(guildId)))
    }

    private fun dev.kord.rest.builder.message.MessageBuilder.queueCard(player: Player, requestedPage: Int = 0) {
        val settings = store.settings(player.guildId)
        val queued = player.queue.toList()
        val currentTrack = player.current
        val totalPages = maxOf(1, (queued.size + QUEUE_PAGE_SIZE - 1) / QUEUE_PAGE_SIZE)
        val page = requestedPage.coerceIn(0, totalPages - 1)
        val start = page * QUEUE_PAGE_SIZE
        val pageTracks = queued.drop(start).take(QUEUE_PAGE_SIZE)

        content = null
        embeds = mutableListOf()
        embed {
            color = currentPlayerAccent(player, settings)
            title = "📜 Music Queue"
            description = queueText(player, page, queued, currentTrack)
                .removePrefix("## 📜 Music Queue\n")
                .take(4090)
        }

        val titleButtons = mutableListOf<QueueTitleReveal>()
        if (page == 0) {
            currentTrack?.takeIf { MusicQueueTitlePolicy.needsReveal(it.title) }?.let { track ->
                titleButtons += QueueTitleReveal(index = -1, track = track, label = "Now…")
            }
        }
        pageTracks.forEachIndexed { index, track ->
            if (MusicQueueTitlePolicy.needsReveal(track.title)) {
                titleButtons += QueueTitleReveal(
                    index = start + index,
                    track = track,
                    label = (start + index + 1).toString() + "…"
                )
            }
        }

        // Discord allows at most five action rows. Fifteen queue entries plus
        // the current track require no more than four reveal rows and one page row.
        titleButtons.chunked(5).forEach { rowButtons ->
            actionRow {
                rowButtons.forEach { button ->
                    val fingerprint = MusicQueueTitlePolicy.fingerprint(button.track)
                    interactionButton(
                        ButtonStyle.Secondary,
                        "music:queuetitle:" + button.index + ":" + fingerprint
                    ) {
                        label = button.label
                    }
                }
            }
        }

        if (totalPages > 1) {
            actionRow {
                interactionButton(ButtonStyle.Secondary, "music:queuepage:" + (page - 1)) {
                    label = "Previous"
                    disabled = page <= 0
                }
                interactionButton(ButtonStyle.Secondary, "music:queuepage:" + (page + 1)) {
                    label = "Next"
                    disabled = page >= totalPages - 1
                }
            }
        }
    }

    private fun MessageBuilder.musicJoinNoticeCard(player: Player, requesterId: String) {
        val voiceId = player.voiceId ?: player.lastVoiceId ?: "0"
        embed {
            color = Color(0x57F287)
            title = "🎧 Bot Masuk Music Channel"
            description = "Bot berjaya masuk ke <#" + voiceId + ">.\n\n" +
                "Status: **✅ Connected**\nDiminta oleh: <@" + requesterId + ">"
        }
    }

    private fun queueText(
        player: Player,
        page: Int,
        queued: List<MusicTrack>,
        currentTrack: MusicTrack?
    ): String = buildString {
        val totalPages = maxOf(1, (queued.size + QUEUE_PAGE_SIZE - 1) / QUEUE_PAGE_SIZE)
        val safePage = page.coerceIn(0, totalPages - 1)
        val start = safePage * QUEUE_PAGE_SIZE
        append("## 📜 Music Queue\n")
        if (safePage == 0) {
            currentTrack?.let {
                val status = when {
                    player.playbackFailed -> "❌ Audio gagal diproses"
                    player.delivered.get() > 0L -> "▶️ Now Playing"
                    else -> "⏳ Menyediakan audio"
                }
                append("**").append(status).append(":** ")
                    .append(MusicQueueTitlePolicy.escapeMarkdown(MusicQueueTitlePolicy.preview(it.title)))
                    .append(" — ").append(safe(it.author).take(80)).append("\n")
            } ?: append(
                if (player.playbackFailed || player.lastPlaybackError != null) {
                    "❌ Lagu terakhir gagal diproses: " + (player.lastPlaybackError ?: "Semak Console.") + "\n"
                } else "Tiada lagu sedang dimainkan.\n"
            )
        }

        val pageTracks = queued.drop(start).take(QUEUE_PAGE_SIZE)
        if (pageTracks.isEmpty()) append("\nQueue kosong.")
        else {
            pageTracks.forEachIndexed { index, track ->
                append(start + index + 1).append(". **")
                    .append(MusicQueueTitlePolicy.escapeMarkdown(MusicQueueTitlePolicy.preview(track.title)))
                    .append("** — ").append(safe(track.author).take(80)).append("\n")
            }
        }
        append("\n-# ").append(if (queued.isEmpty()) 0 else start + 1)
            .append("–").append(minOf(start + QUEUE_PAGE_SIZE, queued.size))
            .append(" / ").append(queued.size).append(" lagu menunggu • Halaman ")
            .append(safePage + 1).append("/").append(totalPages)
    }

    private fun nowPlaying(player: Player): String {
        val track = player.current ?: return if (player.playbackFailed || player.lastPlaybackError != null) {
            "❌ Lagu terakhir gagal diproses: " + (player.lastPlaybackError ?: "Semak Console untuk diagnostik.")
        } else {
            "Tiada lagu sedang dimainkan."
        }
        val duration = if (track.durationSeconds > 0) time(track.durationSeconds.toLong()) else "LIVE"
        val status = when {
            player.playbackFailed -> "❌ Audio gagal diproses"
            player.delivered.get() > 0L -> "🎵 Now Playing"
            else -> "⏳ Audio sedang disediakan"
        }
        return "## $status\n**" + safe(track.title) + "**\n" + safe(track.author) +
            "\n" + time(player.positionOffsetSeconds + player.delivered.get() * FRAME_MS / 1000L) + " / " + duration +
            "\n🔊 " + store.settings(player.guildId).volume + "% · 📜 " + player.queue.size + " lagu"
    }

    private fun playerInfoText(player: Player): String {
        val settings = store.settings(player.guildId)
        val skin = MusicPlayerSkin.label(MusicPlayerSkin.fromStored(settings.playerColor, settings.playerColorMode))
        val track = player.current
        return buildString {
            append("## ℹ️ Music Player Info\n")
            append("Voice: ").append((player.voiceId ?: player.lastVoiceId)?.let { "<#" + it + ">" } ?: "Tidak bersambung").append("\n")
            append("Status: ").append(
                when {
                    player.playbackFailed -> "Playback gagal"
                    track == null -> "Idle / tiada lagu semasa"
                    player.paused -> "Dijeda"
                    player.delivered.get() > 0L -> "Sedang dimainkan"
                    else -> "Audio sedang disediakan"
                }
            ).append("\n")
            append("Skin: ").append(skin).append("\n")
            append("Volume: ").append(settings.volume).append("%\n")
            append("Filter: ").append(settings.filter.uppercase()).append("\n")
            append("Equalizer: Bass ").append(settings.bass).append(" dB · Mid ")
                .append(settings.mid).append(" dB · Treble ").append(settings.treble).append(" dB\n")
            append("Karaoke: ").append(if (settings.karaokeMode) "ON" else "OFF").append("\n")
            append("DJ Mode: ").append(if (settings.djMode) "ON" else "OFF").append("\n")
            append("24/7: ").append(if (settings.twentyFourSeven) "ON" else "OFF").append("\n")
            append("Idle disconnect: ").append(if (settings.idleMinutes == 0) "OFF" else settings.idleMinutes.toString() + " minit")
            if (player.lastPlaybackError != null) append("\nLast error: ").append(safe(player.lastPlaybackError.orEmpty()))
        }
    }

    private fun configText(settings: MusicSettings): String =
        "## 🎚️ Music Config\nRequest Channel: " +
            (settings.requestChannelId?.let { "<#" + it + ">" } ?: "Semua channel") +
            "\n24/7 Voice: " + (if (settings.twentyFourSeven) "ON" else "OFF") +
            "\nVote Skip: " + (if (settings.voteSkip) "ON" else "OFF") +
            "\nFilter: " + settings.filter.uppercase() +
            "\nKaraoke: " + (if (settings.karaokeMode) "ON" else "OFF") +
            "\nEqualizer: Bass " + settings.bass + " dB · Mid " + settings.mid + " dB · Treble " + settings.treble + " dB" +
            "\nPlayer Skin: " + MusicPlayerSkin.label(
                MusicPlayerSkin.fromStored(settings.playerColor, settings.playerColorMode)
            ) +
            "\nVolume: " + settings.volume + "%"

    private fun djText(settings: MusicSettings): String =
        "## 🎧 DJ Settings\nDJ Mode: " + (if (settings.djMode) "ON" else "OFF") +
            "\nIdle Disconnect: " +
            (if (settings.idleMinutes == 0) "OFF" else settings.idleMinutes.toString() + " minit")

    private fun safe(value: String): String =
        value.replace("@", "@\u200B").replace("\n", " ").take(220)

    private fun time(seconds: Long): String {
        val safeSeconds = seconds.coerceAtLeast(0L)
        val hours = safeSeconds / 3600L
        val minutes = (safeSeconds % 3600L) / 60L
        val secs = safeSeconds % 60L
        return if (hours > 0) "%d:%02d:%02d".format(hours, minutes, secs)
        else "%d:%02d".format(minutes, secs)
    }

    private companion object {
        const val TAG = "KirinBotsMusic"
        const val MAX_QUEUE = 100
        const val QUEUE_PAGE_SIZE = 15
        const val FRAME_MS = 20L
        const val VOICE_STATE_RESET_SUPPRESSION_MS = 45_000L
        const val CHECKPOINT_MS = 30_000L
        const val SELECTION_TTL_MS = 5 * 60_000L
        const val LYRICS_TTL_MS = 15 * 60_000L
        const val PLAYLIST_PANEL_TTL_MS = 15 * 60_000L
        const val RADIO_SEGMENT_SECONDS = 300L
        const val RADIO_SEGMENT_RESTART_DELAY_MS = 750L
        const val PLAYLIST_PANEL_MAX_SESSIONS = 500
        const val PLAYLIST_LIBRARY_PAGE_SIZE = 4
        const val PLAYLIST_DETAILS_PAGE_SIZE = 5
    }
}
