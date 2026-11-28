const ui = require('./anime-cards');
const PREFIX = 'anime_compare';

async function fromAniList(variables, options = {}) {
  const data = await ui.gql(`query($search:String,$id:Int){Media(search:$search,id:$id,type:ANIME,isAdult:false){${ui.ANIME_FIELDS}}}`, variables, options);
  if (!ui.id(data.Media?.id) || data.Media.isAdult || (variables.id && data.Media.id !== variables.id)) throw new Error('Anime tidak dijumpai.');
  return data.Media;
}

async function fromMal(name, malId = null, options = {}) {
  const url = malId ? `https://api.jikan.moe/v4/anime/${malId}/full` : `https://api.jikan.moe/v4/anime?q=${encodeURIComponent(name)}&limit=1&sfw=true`;
  const body = await ui.fetchJson(url, { headers: { 'user-agent': 'KirinDiscordBot/2.1' }, signal: options.signal });
  const media = malId ? body.data : body.data?.[0];
  if (!ui.id(media?.mal_id) || (malId && media.mal_id !== malId)) throw new Error('Data MAL tidak dijumpai.');
  return media;
}

function ids(data) { return [ui.id(data.ani?.id) || 0, ui.id(data.mal?.mal_id) || ui.id(data.ani?.idMal) || 0]; }
function key(aniId, malId) { return `compare:${aniId}:${malId}`; }
function remember(data) { const [a, m] = ids(data); return ui.remember(key(a, m), data); }

function durationMinutes(value) {
  const hours = /([0-9]+)\s*hr/i.exec(String(value || ''));
  const minutes = /([0-9]+)\s*min/i.exec(String(value || ''));
  return hours || minutes ? Number(hours?.[1] || 0) * 60 + Number(minutes?.[1] || 0) : null;
}

function anime(data) {
  if (data.ani) return data.ani;
  const m = data.mal;
  return {
    title: { english: m.title_english || m.title, romaji: m.title, native: m.title_japanese },
    format: m.type, status: ({ 'Finished Airing': 'FINISHED', 'Currently Airing': 'RELEASING', 'Not yet aired': 'NOT_YET_RELEASED' })[m.status] || m.status,
    episodes: m.episodes, duration: durationMinutes(m.duration), season: m.season, seasonYear: m.year,
    studios: { nodes: m.studios || [] }, genres: (m.genres || []).map(item => item.name), source: m.source,
    description: m.synopsis
  };
}

function aniScore(ani) { return typeof ani?.averageScore === 'number' && ani.averageScore > 0 ? String(ani.averageScore) : '—'; }
function malScore(mal) { return typeof mal?.score === 'number' && mal.score > 0 ? mal.score.toFixed(2) : '—'; }

function render(data) {
  const { ani, mal } = data;
  const media = anime(data);
  const [a, m] = ids(data);
  const romaji = media.title?.romaji && media.title.romaji !== ui.title(media) ? `${ui.safe(media.title.romaji, 150)}\n` : '';
  const studio = (media.studios?.nodes || []).map(item => ui.plain(item.name)).filter(Boolean).join(', ') || 'Studio belum diketahui';
  const buttons = [];
  if (a) buttons.push(ui.linkButton('AniList', `https://anilist.co/anime/${a}/`));
  if (m) buttons.push(ui.linkButton('MAL', `https://myanimelist.net/anime/${m}`));
  buttons.push(ui.infoButton(`${PREFIX}:info:${a}:${m}`));
  return ui.card({
    author: 'Anime Compare', heading: ui.title(media), color: 0x9b59b6,
    url: a ? `https://anilist.co/anime/${a}/` : `https://myanimelist.net/anime/${m}`,
    image: ani?.coverImage?.large || mal?.images?.jpg?.large_image_url,
    description: `${romaji}${ui.label(media.format)} · ${media.episodes || '?'} episod · ${ui.status(media.status)}\n${ui.season(media)} · ${ui.safe(studio, 150)}`,
    fields: [
      { name: 'AniList', value: ani ? `**${aniScore(ani)}** / 100\nPengguna senarai · **${ui.number(ani.popularity)}**\nKegemaran · **${ui.number(ani.favourites)}**` : 'Data belum tersedia.', inline: true },
      { name: 'MyAnimeList', value: mal ? `**${malScore(mal)}** / 10\nMembers · **${ui.number(mal.members)}**\nKegemaran · **${ui.number(mal.favorites)}**` : 'Data belum tersedia.', inline: true }
    ], buttons,
    footer: 'AniList + MyAnimeList melalui Jikan · Skor mengikut skala asal'
  });
}

function detailsModal(data, userId) {
  const { ani, mal } = data;
  const media = anime(data);
  const [a, m] = ids(data);
  const aniText = ani
    ? `Skor · ${aniScore(ani)} / 100\nPengguna senarai · ${ui.number(ani.popularity)}\nKegemaran · ${ui.number(ani.favourites)}\nID AniList · ${a}` : 'Data AniList belum tersedia.';
  const malText = mal
    ? `Skor · ${malScore(mal)} / 10\nRank · ${mal.rank > 0 ? `#${mal.rank}` : 'Belum tersedia'}\nMembers · ${ui.number(mal.members)}\nKegemaran · ${ui.number(mal.favorites)}\nID MAL · ${m}` : 'Data MyAnimeList belum tersedia.';
  const sources = [a ? `[AniList](https://anilist.co/anime/${a}/)` : '', m ? `[MyAnimeList](https://myanimelist.net/anime/${m})` : ''].filter(Boolean).join(' · ');
  return ui.modal(PREFIX, userId, 'Maklumat perbandingan', [
    ui.animeTitles(media), ui.animeDetails(media), `**AniList**\n${aniText}`, `**MyAnimeList**\n${malText}`,
    `**Sinopsis**\n${ui.safe(media.description || 'Sinopsis belum tersedia.', 1400)}\n\n-# Skor dan jumlah pengguna datang daripada komuniti setiap platform.\n-# ${sources}\n-# Hanya kau boleh lihat popup ini.`
  ]);
}

async function compare(name) {
  let ani = null, mal = null;
  try { ani = await fromAniList({ search: name }); } catch {}
  try {
    // Only compare the linked MAL ID. A separate title search could select another season or remake.
    if (ui.id(ani?.idMal)) mal = await fromMal(name, ui.id(ani.idMal));
    else if (!ani) mal = await fromMal(name);
  } catch {}
  if (!ani && !mal) throw new Error('Anime tidak dijumpai atau kedua-dua sumber belum tersedia. Cuba nama lain atau semak lagi sebentar nanti.');
  return render(remember({ ani, mal }));
}

async function component(i) {
  return ui.infoInteraction(i, PREFIX, async (customId, signal) => {
    const match = /^anime_compare:info:(\d{1,10}):(\d{1,10})$/.exec(customId);
    if (!match) throw new Error('Invalid ID');
    const a = Number(match[1]), m = Number(match[2]);
    if ((a && !ui.id(a)) || (m && !ui.id(m)) || (!a && !m)) throw new Error('Invalid ID');
    const cached = ui.recalled(key(a, m));
    if (cached) return cached;
    const [aniResult, malResult] = await Promise.allSettled([
      a ? fromAniList({ id: a }, { signal }) : Promise.resolve(null),
      m ? fromMal(null, m, { signal }) : Promise.resolve(null)
    ]);
    const ani = aniResult.status === 'fulfilled' ? aniResult.value : null;
    let mal = malResult.status === 'fulfilled' ? malResult.value : null;
    if (ani && mal && ui.id(ani.idMal) !== mal.mal_id) mal = null;
    if (!ani && !mal) throw new Error('Missing data');
    const data = { ani, mal };
    // Retain the original button key when a temporary source failure leaves partial data.
    return ui.remember(key(a, m), data);
  }, detailsModal);
}

module.exports = { compare, component };
