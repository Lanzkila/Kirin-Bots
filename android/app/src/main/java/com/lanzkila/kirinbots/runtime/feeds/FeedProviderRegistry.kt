package com.lanzkila.kirinbots.runtime.feeds
import android.content.Context
import com.lanzkila.kirinbots.runtime.feeds.providers.bluesky.BlueskyProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.github.GitHubProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.instagram.InstagramProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.mastodon.MastodonProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.medium.MediumProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.rss.RssProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.substack.SubstackProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.tiktok.TikTokProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.tumblr.TumblrProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.twitch.TwitchProvider
import com.lanzkila.kirinbots.runtime.feeds.providers.youtube.YouTubeProvider
import com.lanzkila.kirinbots.runtime.feeds.shared.*
class FeedProviderRegistry(context:Context) {
 private val http=PublicHttpsClient()
 private val reader=RssFeedReader(http)
 private val providers:Map<String,FeedProvider> = listOf(
  YouTubeProvider(http,reader),TwitchProvider(context),GitHubProvider(http,reader),TikTokProvider(reader),
  InstagramProvider(http,reader),BlueskyProvider(http,reader),MastodonProvider(http,reader),
  MediumProvider(http,reader),TumblrProvider(http,reader),SubstackProvider(http,reader),RssProvider(http,reader)
 ).associateBy(FeedProvider::type)
 fun types()=providers.keys
 fun get(type:String)=providers[type.lowercase()] ?: throw IllegalArgumentException("Source tidak disokong. Pilih platform dalam /notify add.")
 suspend fun resolve(type:String,value:String)=get(type).resolve(value)
 suspend fun fetch(feed:FeedSubscription)=get(feed.type).fetch(feed)
 suspend fun tiktokSnapshot(feed:FeedSubscription)=(get(feed.type) as? TikTokFeedProvider
  ?:throw IllegalArgumentException("Provider TikTok tidak tersedia.")).fetchSnapshot(feed)
}
