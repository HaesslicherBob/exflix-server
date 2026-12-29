// Dünner Zugriff auf /api/v1. Alle Regeln und Texte kommen vom Server.
async function call(path, options) {
  let res;
  try {
    // X-Exflix: Ohne diesen Kopf nimmt der Server keine Änderungen aus dem Browser an (Schutz vor fremden Seiten).
    res = await fetch("/api/v1" + path, { ...options, headers: { "X-Exflix": "1", ...(options && options.headers) } });
  } catch {
    throw Object.assign(new Error("Keine Verbindung zum Server"), { status: 0 });
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const text = typeof data.detail === "string" ? data.detail : "Der Server meldet einen Fehler";
    throw Object.assign(new Error(text), { status: res.status, device: res.headers.get("X-Exflix-Fehler") === "geraet" });
  }
  return data;
}
const post = (path, body, keepalive = false, method = "POST") =>
  call(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive });

// Nach einem Stopp erst das Speichern abwarten, sonst zeigen die nächsten Seiten den alten Stand.
let saved = Promise.resolve();
const after = (path) => saved.then(() => call(path));

export const session = { profile: null };
const pid = () => "profile_id=" + session.profile.id;

// Lesezugriffe für ein anderes (freigeschaltetes) Profil, z. B. „Kompass“ mit mehreren Zuschauern; PIN-Profile antworten 423, solange sie gesperrt sind.
export const asProfile = (id) => ({
  item: (itemId) => call(`/items/${itemId}?profile_id=${id}`),
  watchlist: () => call(`/watchlist?profile_id=${id}`),
  time: () => call(`/time?profile_id=${id}`),
});

export const api = {
  profiles: () => call("/profiles"),
  checkPin: (id, pin) => post(`/profiles/${id}/pin`, { pin }),
  lockProfile: (id) => post(`/profiles/${id}/lock`, {}, true).catch(() => {}),
  authStart: (name) => post("/auth/start", { name }),
  authPoll: (poll) => post("/auth/poll", { poll, cookie: true }),
  me: () => call("/me"),
  appUpdate: () => call("/app/update?app=com.haesslicherbob.exflix"),
  home: () => after(`/home?${pid()}`),
  item: (id, episode) => after(`/items/${id}?${pid()}${episode ? "&episode_id=" + episode : ""}`),
  person: (id) => call(`/persons/${id}?${pid()}`),
  similar: (id) => call(`/items/${id}/similar?${pid()}`),
  episodes: (id, season, episode) => after(`/series/${id}/episodes?season_id=${season}&${pid()}${episode ? "&episode_id=" + episode : ""}`),
  missing: (id) => call(`/series/${id}/missing?${pid()}`),
  missingWish: (id, body) => post(`/series/${id}/missing/wish`, { profile_id: session.profile.id, ...body }),
  homeLayout: () => call(`/home/layout?${pid()}`),
  homeLayoutSet: (hidden) => post("/home/layout", { profile_id: session.profile.id, hidden }, false, "PUT"),
  homeFilterAdd: (body) => post("/home/filters", { profile_id: session.profile.id, ...body }),
  homeFilterDelete: (id) => call(`/home/filters/${encodeURIComponent(id)}?${pid()}`, { method: "DELETE" }),
  collection: (id) => call(`/movies/${id}/collection?${pid()}`),
  order: (id, order) => call(`/series/${id}/orders/${encodeURIComponent(order)}?${pid()}`),
  search: (q) => call(`/search?q=${encodeURIComponent(q)}&${pid()}`),
  browse: (kind, genre) => after(`/browse/${kind}?${pid()}${genre ? "&genre=" + encodeURIComponent(genre) : ""}`),
  favorites: () => call(`/favorites?${pid()}`),
  watchlist: () => call(`/watchlist?${pid()}`),
  time: () => call(`/time?${pid()}`),
  history: () => call(`/history?${pid()}`),
  recommend: (id, to, note) => post(`/items/${id}/recommend`, { profile_id: session.profile.id, to_profile_id: to, note }),
  hideRecommendation: (id) => call(`/items/${id}/recommendation?${pid()}`, { method: "DELETE" }),
  surprise: (kind, query) => call(`/library/${kind}/surprise?${pid()}&${query}`),
  live: () => call(`/live?${pid()}`),
  liveEpg: (id) => call(`/live/${encodeURIComponent(id)}/epg?${pid()}`),
  livePreviewUrl: (id) => `/api/v1/live/${encodeURIComponent(id)}/preview?${pid()}`,
  liveProgrammeImageUrl: (id, start) => `/api/v1/live/${encodeURIComponent(id)}/programme-image?start=${start}&${pid()}`,
  liveCatchupUrl: (id, start) => `/api/v1/live/${encodeURIComponent(id)}/catchup?start=${start}&${pid()}`,
  liveStreams: (id) => call(`/live/${encodeURIComponent(id)}/streams?${pid()}`),
  liveFavorite: (id, favorite) => post(`/live/${encodeURIComponent(id)}/favorite`, { profile_id: session.profile.id, favorite }, false, "PUT"),
  liveSelect: (id, stream) => post(`/live/${encodeURIComponent(id)}/streams`, { profile_id: session.profile.id, stream }),
  liveUrl: (id) => `/api/v1/live/${encodeURIComponent(id)}/stream?${pid()}`,
  wishes: () => call(`/wishes?${pid()}`),
  wishSearch: (q) => call(`/wishes/search?q=${encodeURIComponent(q)}&${pid()}`),
  wishAdd: (body) => post("/wishes", { profile_id: session.profile.id, ...body }),
  wishRemove: (id) => call(`/wishes/${id}?${pid()}`, { method: "DELETE" }),
  options: (kind, library) => call(`/library/${kind}/options?${pid()}${library ? "&library_id=" + library : ""}`),
  findOptions: (kind, filter, q, library) =>
    call(`/library/${kind}/options/${filter}?${pid()}&q=${encodeURIComponent(q)}${library ? "&library_id=" + library : ""}`),
  library: (kind, query) => call(`/library/${kind}?${pid()}&${query}`),
  flag: (id, flag, on) => post(`/items/${id}/${flag}`, { profile_id: session.profile.id, on }, false, "PUT"),
  hideContinue: (id) => call(`/items/${id}/continue?${pid()}`, { method: "DELETE" }),
  status: () => call("/status"),
  trailer: (id) => call(`/items/${id}/trailer?${pid()}`),
  downloads: () => call("/downloads"),
  downloadProviders: (id) => call(`/items/${id}/download/providers`),
  download: (id, provider) => post(`/items/${id}/download`, provider == null ? {} : { provider }),
  downloadControl: (id, action) => post(`/downloads/${id}/${action}`, {}),
  playback: (body) => post("/playback", { profile_id: session.profile.id, ...body }),
  playbackHint: (itemId, versionId) => call(`/playback/hint?${pid()}&item_id=${encodeURIComponent(itemId)}${versionId ? "&version_id=" + encodeURIComponent(versionId) : ""}`),
  progress: (body, last) => {
    const sent = post("/progress", { profile_id: session.profile.id, ...body }, last);
    if (body.event === "stop") saved = Promise.race([sent.catch(() => {}), new Promise((r) => setTimeout(r, 4000))]);
    return sent;
  },
};
