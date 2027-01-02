package com.lanzkila.kirinbots.runtime.feeds

data class FeedDefinition(
    val type: String,
    val source: String,
    val url: String,
    val feedUrl: String = url
)

data class FeedItem(
    val key: String,
    val title: String,
    val author: String,
    val description: String,
    val link: String,
    val publishedAt: Long?,
    val imageUrl: String? = null,
    val liveStatus: String? = null
)

data class TikTokSnapshot(
    val videos: List<FeedItem>,
    val live: FeedItem?,
    val errors: List<String> = emptyList()
)

data class FeedSubscription(
    val id: String,
    val type: String,
    val source: String,
    val url: String,
    val feedUrl: String,
    val channelId: String,
    val roleId: String? = null,
    val lastKey: String? = null,
    val lastSeenAt: Long? = null,
    val lastCheckedAt: Long? = null,
    val lastError: String? = null,
    val createdAt: Long = System.currentTimeMillis(),
    val lastVideoKey: String? = null,
    val lastVideoSeenAt: Long? = null,
    val lastLiveStatus: String? = null,
    val lastLiveKey: String? = null
) {
    fun definition() = FeedDefinition(type, source, url, feedUrl)
}

interface FeedProvider {
    val type: String
    fun resolve(value: String): FeedDefinition
    suspend fun fetch(feed: FeedSubscription): List<FeedItem>
}

interface TikTokFeedProvider : FeedProvider {
    suspend fun fetchSnapshot(feed: FeedSubscription): TikTokSnapshot
    override suspend fun fetch(feed: FeedSubscription): List<FeedItem> = fetchSnapshot(feed).videos
}
