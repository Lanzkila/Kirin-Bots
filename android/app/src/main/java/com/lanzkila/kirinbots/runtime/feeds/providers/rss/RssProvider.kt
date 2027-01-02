package com.lanzkila.kirinbots.runtime.feeds.providers.rss
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
class RssProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("rss",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition { val u=checked(value.trim()); return FeedDefinition(type,u,u,u) }
}
