// Reine Regeln für „Entdecken“ (ohne Bildschirm, mit node testbar): Tasten, Wischrichtung, Texte.
export const MODES = [["swipe", "Wischen"], ["duel", "Zwei zur Wahl"]];
export const KIND_CHOICES = [["all", "Filme und Serien"], ["movies", "Filme"], ["series", "Serien"]];

/** Taste -> Antwort. Wischen: links kein Interesse, rechts interessiert, oben „Liebe ich“, unten überspringen. Zweiervergleich: links/rechts wählt, oben beide, unten keinen. */
export function keyAnswer(mode, key) {
  const map = mode === "duel" ? { ArrowLeft: "a", ArrowRight: "b", ArrowUp: "both", ArrowDown: "none" }
    : { ArrowLeft: "dislike", ArrowRight: "like", ArrowUp: "love", ArrowDown: "skip" };
  return map[key] || null;
}

/** Wischgeste (Verschiebung in Pixeln) -> Antwort oder null, wenn zu kurz. */
export function swipeAnswer(dx, dy, threshold = 90) {
  if (Math.abs(dx) >= Math.abs(dy)) return dx >= threshold ? "like" : dx <= -threshold ? "dislike" : null;
  return dy <= -threshold * 1.2 ? "love" : null;
}

export const progressText = (s) => {
  if (!s) return "";
  if (s.ready) return s.known >= 12 ? "Deine Startseite richtet sich nach deinem Geschmack. Jede Antwort macht sie besser." : "Die Vorschläge werden schon besser. Weiter so.";
  return s.left === 1 ? "Noch eine Antwort, dann passt sich die Startseite an." : `Noch ${s.left} Antworten, dann passt sich die Startseite an.`;
};

export const learnedText = (s) => {
  const out = [];
  if (s?.likes?.length) out.push(`Du magst: ${s.likes.join(", ")}`);
  if (s?.decades?.length) out.push(`Am liebsten aus den ${s.decades.join(" und ")} Jahren`);
  if (s?.dislikes?.length) out.push(`Eher nicht: ${s.dislikes.join(", ")}`);
  return out;
};
