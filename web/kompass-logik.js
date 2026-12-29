// Reine Regeln für „Kompass“ (ohne Bildschirm, mit node testbar): Auswahl, Punkte, Begründungen.
export const WHO_TIME = [["kurz", "unter 30 Min.", 30], ["mittel", "ca. 90 Min.", 100], ["lang", "Abendfüllend", 0], ["egal", "egal", 0]];
export const KINDS = [["film", "Film"], ["serie", "Serie"], ["egal", "egal"]];
// Stimmung: Namen von Genres (Teiltreffer, Groß/Klein egal) und eine Jahresgrenze
export const MOODS = [
  { id: "locker", label: "Locker", genres: ["komödie", "familie", "animation", "romant", "abenteuer"] },
  { id: "spannend", label: "Spannend", genres: ["thriller", "krimi", "action", "mystery", "crime"] },
  { id: "lachen", label: "Zum Lachen", genres: ["komödie", "comedy"] },
  { id: "frueher", label: "Wie früher", genres: [], before: 2000 },
  { id: "egal", label: "Überrasch uns", genres: [] },
];
export const DEFAULTS = { time: "mittel", kind: "film", mood: "egal" };

/** Passt die Laufzeit (ms)? `rest_s` ist die kleinste Restzeit der gewählten Profile (null = keine Grenze). Serien: Länge der Folgen unbekannt, sie gelten als passend. */
export function fitsTime(card, time, restS) {
  const min = card.runtime_ms ? card.runtime_ms / 60000 : null;
  if (card.type === "series") return true;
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
export function reasons(card, { listNames = [], unplayedForAll = true, names = [] } = {}) {
  const out = [];
  if (listNames.length) out.push(listNames.length === names.length && names.length > 1 ? "Steht auf der Liste von euch allen" : `Steht auf der Liste von ${listNames.join(" und ")}`);
  if (unplayedForAll) out.push(names.length > 1 ? "Noch keiner von euch hat es gesehen" : "Noch nicht gesehen");
  if (card.type === "movie" && card.runtime_ms) out.push(`Läuft ca. ${Math.round(card.runtime_ms / 60000)} Min.`);
  if (card.type === "series") out.push("Serie: eine Folge zum Probieren");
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
