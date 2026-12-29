// „Fehlt in dieser Reihe“: Teile der Filmreihe (TMDB-Sammlung), die nicht in der Bibliothek liegen. Ausgegraut, nur Anzeige und Wunsch.
import { api } from "./api.js";
import { card, h, row, toast } from "./ui.js";

export async function collectionRow(movieId) {
  let data;
  try { data = await api.collection(movieId); } catch { return null; }
  if (!data.parts.length) return null;
  const box = h("div", { class: "missing-part" });

  async function wish(p) {
    try {
      if (p.wish) { await api.wishRemove(p.wish.id); toast("Wunsch zurückgezogen"); }
      else { await api.wishAdd({ kind: "movie", tmdb_id: p.tmdb_id, title: p.title, year: p.year, image_path: p.image_path }); toast("Gewünscht: der Administrator entscheidet"); }
      data = await api.collection(movieId);
      draw();
    } catch (e) { toast(e.message); }
  }
  const badge = (p) => p.upcoming ? "Noch nicht erschienen" : p.wish ? (p.wish.status === "verfuegbar" ? "Jetzt verfügbar" : "✓ " + p.wish.status_text) : "Wünschen";
  function draw() {
    box.replaceChildren(...(data.parts.length ? [row(`Fehlt in der Reihe „${data.name}“`, data.parts.map((p) => {
      const el = card({ id: `mc-${p.tmdb_id}`, title: p.title, subtitle: p.subtitle, overview: p.subtitle, images: {}, progress: null, badge: badge(p), played: false },
        { onclick: () => p.upcoming ? toast("Das gibt es noch nicht") : p.wish?.status === "verfuegbar" ? toast("Jetzt verfügbar: Seite neu laden") : wish(p), long: true });
      el.classList.add("missing");
      return el;
    }), "missing-row")] : []));
  }
  draw();
  return box;
}
