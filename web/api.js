// Dünner Zugriff auf /api/v1. Alle Regeln und Texte kommen vom Server.
async function call(path, options) {
  let res;
  try {
    res = await fetch("/api/v1" + path, options);
  } catch {
    throw Object.assign(new Error("Keine Verbindung zum Server"), { status: 0 });
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const text = typeof data.detail === "string" ? data.detail : "Der Server meldet einen Fehler";
    throw Object.assign(new Error(text), { status: res.status });
  }
  return data;
}
const post = (path, body, keepalive = false) =>
  call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive });

export const session = { profile: null };
const pid = () => "profile_id=" + session.profile.id;

export const api = {
  profiles: () => call("/profiles"),
  home: () => call(`/home?${pid()}`),
  item: (id) => call(`/items/${id}?${pid()}`),
  similar: (id) => call(`/items/${id}/similar?${pid()}`),
  episodes: (id, season) => call(`/series/${id}/episodes?season_id=${season}&${pid()}`),
  search: (q) => call(`/search?q=${encodeURIComponent(q)}&${pid()}`),
  playback: (body) => post("/playback", { profile_id: session.profile.id, ...body }),
  progress: (body, last) => post("/progress", { profile_id: session.profile.id, ...body }, last),
};
