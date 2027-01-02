package com.lanzkila.kirinbots.runtime.feeds.shared
import com.lanzkila.kirinbots.runtime.feeds.*
abstract class RssBackedProvider(final override val type:String,protected val http:PublicHttpsClient,protected val reader:RssFeedReader):FeedProvider {
 protected fun checked(value:String)=PublicHttpsClient.validatePublicHttps(value)
 override suspend fun fetch(feed:FeedSubscription):List<FeedItem> = reader.read(feed.feedUrl.ifBlank { feed.url },feed.source)
}
