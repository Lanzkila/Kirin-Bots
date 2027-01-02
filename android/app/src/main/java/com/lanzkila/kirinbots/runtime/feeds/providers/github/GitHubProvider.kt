package com.lanzkila.kirinbots.runtime.feeds.providers.github
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class GitHubProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("github",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u)
  require(uri.host.lowercase() in setOf("github.com","www.github.com")) { "Untuk source GitHub, masukkan URL repository GitHub." }
  val p=uri.path.trim('/').split('/').filter(String::isNotBlank)
  require(p.size>=2) { "URL GitHub mesti mengandungi owner dan nama repository." }
  val owner=p[0]; val repo=p[1].removeSuffix(".git")
  require(OWNER.matches(owner)&&REPO.matches(repo)) { "Nama repository GitHub tidak sah." }
  val source="$owner/$repo"; val canonical="https://github.com/$source"
  return FeedDefinition(type,source,canonical,"$canonical/releases.atom")
 }
 companion object {
  private val OWNER=Regex("^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
  private val REPO=Regex("^[A-Za-z0-9_.-]{1,100}$")
 }
}
