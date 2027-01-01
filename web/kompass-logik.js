// Reine Regeln für „Kompass“ (ohne Bildschirm, mit node testbar): Auswahl, Punkte, Begründungen.
export const WHO_TIME = [["kurz", "unter 30 Min.", 30], ["mittel", "ca. 90 Min.", 100], ["lang", "Abendfüllend", 0], ["egal", "egal", 0]];
export const KINDS = [["film", "Film"], ["serie", "Serie"], ["weiter", "Serienabend"], ["egal", "egal"]];
// Stimmung: Namen von Genres (Teiltreffer, Groß/Klein egal) und eine Jahresgrenze
export const MOODS = [
  { id: "locker", label: "Locker", genres: ["komödie", "familie", "animation", "romant", "abenteuer"] },
  { id: "spannend", label: "Spannend", genres: ["thriller", "krimi", "action", "mystery", "crime"] },
  { id: "lachen", label: "Zum Lachen", genres: ["komödie", "comedy"] },
  { id: "frueher", label: "Wie früher", genres: [], before: 2000 },
  { id: "egal", label: "Überrasch uns", genres: [] },
];
export const DEFAULTS = { time: "mittel", kind: "film", mood: "egal", with: [], without: [] };

/** Genre-Regeln: `with` = muss ALLE diese Genres enthalten, `without` = darf KEIN einziges davon enthalten (Groß/Klein egal). Titel ohne Genre-Angabe fallen nur bei `with` heraus. */
export function matchesGenres(card, { with: need = [], without: ban = [] } = {}) {
  const have = new Set((card.genres || []).map((g) => g.toLowerCase()));
  return need.every((g) => have.has(g.toLowerCase())) && !ban.some((g) => have.has(g.toLowerCase()));
}
/** Auswahl umschalten: ein Genre steht nie zugleich in „muss“ und „auf keinen Fall“. */
export function toggleGenre(cfg, side, genre) {
  const other = side === "with" ? "without" : "with";
  const list = cfg[side] || [];
  return { ...cfg, [side]: list.includes(genre) ? list.filter((g) => g !== genre) : [...list, genre], [other]: (cfg[other] || []).filter((g) => g !== genre) };
}

/** Passt die Laufzeit (ms)? `rest_s` ist die kleinste Restzeit der gewählten Profile (null = keine Grenze). Serien: Länge der Folgen unbekannt, sie gelten als passend. */
export function fitsTime(card, time, restS) {
  const min = card.runtime_ms ? card.runtime_ms / 60000 : null;
  if (card.type === "series" || card.type === "episode") return true;
  if (restS != null && min != null && min * 60 > restS) return false;
  if (min == null) return true;
  if (time === "kurz") return min <= 35;
  if (time === "mittel") return min >= 60 && min <= 115;
  if (time === "lang") return min >= 110;
  return true;
}
export const matchesMood = (card, mood) => {
  const m = MOODS.find((x) => x.id === mood) || MOODS[4];
  if (m.before && !(card.year && card.year < m.before)) return false;
  if (!m.genres.length) return true;
  const have = (card.genres || []).map((g) => g.toLowerCase());
  return m.genres.some((w) => have.some((g) => g.includes(w)));
};

/** Punkte: Liste der gewählten Profile zählt am meisten, Ungesehenes vor Gesehenem, etwas Zufall. */
export function score(card, listNames, rnd = Math.random()) {
  return listNames.length * 3 + (card.played ? -4 : 2) + (card.progress ? 1 : 0) + rnd * 2;
}
/** Geschmack der gewählten Profile (Werte -1 bis +1 je Profil mit genug gelernten Antworten): Mittel zählt, wem es klar nicht gefällt, drückt stark. Leer = keine Angabe. */
export function tasteBonus(values) {
  if (!values.length) return 0;
  const mean = values.reduce((a, b) => a + b, 0) / values.length;
  return mean * 6 - (Math.min(...values) < -0.25 ? 3 : 0);
}
export function reasons(card, { listNames = [], unplayedForAll = true, names = [], taste = 0 } = {}) {
  const out = [];
  if (listNames.length) out.push(listNames.length === names.length && names.length > 1 ? "Steht auf der Liste von euch allen" : `Steht auf der Liste von ${listNames.join(" und ")}`);
  if (unplayedForAll) out.push(names.length > 1 ? "Noch keiner von euch hat es gesehen" : "Noch nicht gesehen");
  if (card.type === "movie" && card.runtime_ms) out.push(`Läuft ca. ${Math.round(card.runtime_ms / 60000)} Min.`);
  if (card.type === "series") out.push("Serie: eine Folge zum Probieren");
  if (taste > 0.12) out.push(names.length > 1 ? "Passt zum Geschmack von euch" : "Passt zu deinem Geschmack");
  if (card.genres?.length) out.push(card.genres.slice(0, 2).join(", "));
  return out;
}
/** Fernsehzeit: kleinste Restzeit; `over` = Namen mit aufgebrauchter Zeit. */
export function timeState(list) {
  const known = list.filter((x) => x.rest_s != null);
  return { restS: known.length ? Math.min(...known.map((x) => x.rest_s)) : null, over: list.filter((x) => x.rest_s != null && x.rest_s <= 0).map((x) => x.name) };
}
/** Helligkeit: "dunkel" | "hell" | "auto" (hell zwischen 8 und 17 Uhr). */
export const lookFor = (setting, hour) => (setting === "hell" ? "hell" : setting === "auto" && hour >= 8 && hour < 17 ? "hell" : "dunkel");

// ---- Serienabend: wie viele Folgen passen in die gewählte Zeit? ----
const BUDGET = { kurz: 30, mittel: 90, lang: 150 };
export function episodesFit(card, time) {
  const budget = BUDGET[time], min = card.runtime_ms ? card.runtime_ms / 60000 : null;
  return budget && min ? Math.max(1, Math.floor(budget / min)) : null;
}
export const episodeReasons = (card, time) => [
  [card.subtitle, card.progress_text].filter(Boolean).join(" · "),
  episodesFit(card, time) ? `Zeit für ${episodesFit(card, time)} ${episodesFit(card, time) === 1 ? "Folge" : "Folgen"}` : null,
].filter(Boolean);

// ---- Abend-Assistent: letzte Wahl je Profil und Wochentag ----
export const dayKey = (profileId, weekday) => `${profileId}:${weekday}`;
export const choiceText = (c) => [KINDS.find((k) => k[0] === c.kind)?.[1], WHO_TIME.find((t) => t[0] === c.time)?.[1], MOODS.find((m) => m.id === c.mood)?.label, c.with?.length ? `mit ${c.with.join(" + ")}` : null, c.without?.length ? `ohne ${c.without.join(", ")}` : null].filter(Boolean).join(" · ");

// ---- Abstimmung reihum: Stimmen sind Titel-Kennungen, `order` die Rangfolge der Vorschläge (bei Gleichstand gewinnt der bessere) ----
export function tally(votes, order) {
  const count = new Map();
  votes.forEach((v) => count.set(v, (count.get(v) || 0) + 1));
  return [...order].sort((a, b) => (count.get(b) || 0) - (count.get(a) || 0) || order.indexOf(a) - order.indexOf(b))[0];
}
