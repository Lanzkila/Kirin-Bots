const { EmbedBuilder } = require('discord.js');

async function fetchJson(url, options = {}, timeout = 12000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(url, { ...options, signal: controller.signal });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return body;
  } finally {
    clearTimeout(timer);
  }
}

async function fromAniList(name) {
  const query = `query($search:String!){Media(search:$search,type:ANIME,isAdult:false){id idMal siteUrl format status episodes season seasonYear averageScore popularity favourites title{romaji english}coverImage{large}studios(isMain:true){nodes{name}}}}`;
  const body = await fetchJson('https://graphql.anilist.co', {
    method: 'POST',
    headers: { 'content-type': 'application/json', accept: 'application/json' },
    body: JSON.stringify({ query, variables: { search: name } })
  });
  if (body.errors?.length) throw new Error(body.errors[0].message);
  return body.data?.Media || null;
}

async function fromMal(name, malId = null) {
  const url = malId
    ? `https://api.jikan.moe/v4/anime/${malId}/full`
    : `https://api.jikan.moe/v4/anime?q=${encodeURIComponent(name)}&limit=1&sfw=true`;
  const body = await fetchJson(url, { headers: { 'user-agent': 'KirinDiscordBot/2.1' } });
  return malId ? body.data : body.data?.[0] || null;
}

function label(value) {
  return value ? String(value).replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, x => x.toUpperCase()) : 'Tidak diketahui';
}

async function compare(name) {
  let ani = null;
  let mal = null;
  let aniError = null;
  let malError = null;

  try { ani = await fromAniList(name); } catch (error) { aniError = error; }
  try { mal = await fromMal(name, ani?.idMal || null); } catch (error) { malError = error; }

  if (!ani && !mal) {
    throw new Error(`Anime tidak dijumpai. AniList: ${aniError?.message || 'tiada data'} • MAL: ${malError?.message || 'tiada data'}`);
  }

  const title = ani?.title?.english || ani?.title?.romaji || mal?.title_english || mal?.title || name;
  const embed = new EmbedBuilder()
    .setColor(0x9B59B6)
    .setTitle(`⚖️ MAL vs AniList • ${title}`)
    .addFields(
      {
        name: 'AniList',
        value: ani
          ? [
              `Score: **${ani.averageScore ? `${ani.averageScore}%` : 'N/A'}**`,
              `Popularity: **${ani.popularity || 0}**`,
              `Favourites: **${ani.favourites || 0}**`,
              `Format: ${label(ani.format)} • ${ani.episodes || '?'} ep`,
              `Studio: ${ani.studios?.nodes?.map(x => x.name).join(', ') || 'N/A'}`,
              `[Buka AniList](${ani.siteUrl})`
            ].join('\n')
          : `❌ Tidak tersedia${aniError ? ` (${aniError.message})` : ''}`,
        inline: true
      },
      {
        name: 'MyAnimeList',
        value: mal
          ? [
              `Score: **${mal.score ?? 'N/A'}**`,
              `Rank: **${mal.rank ? `#${mal.rank}` : 'N/A'}**`,
              `Members: **${mal.members || 0}**`,
              `Type: ${mal.type || 'N/A'} • ${mal.episodes || '?'} ep`,
              `Studio: ${mal.studios?.map(x => x.name).join(', ') || 'N/A'}`,
              `[Buka MAL](${mal.url})`
            ].join('\n')
          : `❌ Tidak tersedia${malError ? ` (${malError.message})` : ''}`,
        inline: true
      },
      {
        name: 'Season / Status',
        value: `${ani?.season && ani?.seasonYear ? `${label(ani.season)} ${ani.seasonYear}` : mal?.season && mal?.year ? `${label(mal.season)} ${mal.year}` : 'Tidak diketahui'} • ${label(ani?.status || mal?.status)}`
      }
    )
    .setFooter({ text: 'Data daripada AniList + Jikan/MyAnimeList' });

  const image = ani?.coverImage?.large || mal?.images?.jpg?.large_image_url;
  if (image) embed.setThumbnail(image);
  return { embeds: [embed] };
}

module.exports = { compare };
