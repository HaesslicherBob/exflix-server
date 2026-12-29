// „Fehlt noch“: Folgen und Staffeln, die bei TMDB stehen, aber nicht in der Bibliothek liegen (ausgegraut, nur Anzeige und Wunsch),
// dazu andere Folgenreihenfolgen (z. B. DVD). Alle Texte kommen vom Server.
import { api } from "./api.js";
import { button, card, h, row, toast } from "./ui.js";

const gray = (id, title, sub, badge, onclick) => {
  const el = card({ id, title, subtitle: sub, overview: sub, images: {}, progress: null, badge, played: false }, { onclick, long: true });
  el.classList.add("missing");
  return el;
};

export function missingSection(seriesId, play) {
  const seasonsBox = h("div"), epsBox = h("div"), extrasBox = h("div"), ordersBox = h("div"), orderView = h("div");
  const el = h("div", { class: "missing-part" }, epsBox, seasonsBox, extrasBox, ordersBox, orderView);
  let data = null, season = null, openOrder = null;

  async function wish(x, episode) {
    try {
      if (x.wish) {
        await api.wishRemove(x.wish.id);
        data = await api.missing(seriesId);
        toast("Wunsch zurückgezogen");
      } else {
        data = await api.missingWish(seriesId, { season: x.season, episode });
        toast("Gewünscht: der Administrator entscheidet");
      }
      draw();
    } catch (e) { toast(e.message); }
  }
  const badge = (x) => x.upcoming ? "Noch nicht erschienen" : x.wish ? (x.wish.status === "verfuegbar" ? "Jetzt verfügbar" : "✓ " + x.wish.status_text) : "Wünschen";
  const onclick = (x, episode) => () => {
    if (x.upcoming) return toast("Das gibt es noch nicht");
    if (x.wish?.status === "verfuegbar") return toast("Jetzt verfügbar: Seite neu laden");
    wish(x, episode);
  };

  function draw() {
    const eps = data.episodes.filter((e) => e.season === season && e.season !== 0);
    epsBox.replaceChildren(...(eps.length ? [row("Fehlt noch in dieser Staffel", eps.map((e) =>
      gray(`m-${e.season}-${e.episode}`, `${e.episode}. ${e.title}`, [e.subtitle, e.overview].filter(Boolean).join(" · "), badge(e), onclick(e, e.episode))), "missing-row")] : []));
    const regular = data.seasons.filter((s) => !s.extras);
    seasonsBox.replaceChildren(...(regular.length ? [row("Staffeln, die fehlen", regular.map((s) =>
      gray(`ms-${s.season}`, s.title, s.subtitle, badge(s), onclick(s, null))), "missing-row")] : []));
    // Extras (Staffel 0) stehen für sich: eine fehlende Extras-Staffel und einzelne fehlende Extras
    const extras = [...data.seasons.filter((s) => s.extras).map((s) => gray(`ms-${s.season}`, s.title, s.subtitle, badge(s), onclick(s, null))),
      ...data.episodes.filter((e) => e.season === 0).map((e) => gray(`m-0-${e.episode}`, `${e.episode}. ${e.title}`, [e.subtitle, e.overview].filter(Boolean).join(" · "), badge(e), onclick(e, e.episode)))];
    extrasBox.replaceChildren(...(extras.length ? [row("Extras, die fehlen", extras, "missing-row")] : []));
    ordersBox.replaceChildren(...(data.orders.length ? [h("div", { class: "seasons", "data-nav": "x", "data-block": true },
      h("span", { class: "muted", style: { alignSelf: "center" } }, "Andere Reihenfolge:"),
      ...data.orders.map((o) => button(o.title, () => showOrder(o.id), { "data-key": `o-${o.id}`, "aria-pressed": String(openOrder === o.id), title: o.subtitle })))] : []));
  }

  async function showOrder(id) {
    if (openOrder === id) { openOrder = null; orderView.replaceChildren(); return draw(); }
    openOrder = id;
    draw();
    try {
      const o = await api.order(seriesId, id);
      if (openOrder !== id) return;
      orderView.replaceChildren(...o.groups.map((g) => row(`${o.title}: ${g.title} (${g.available} von ${g.items.length} da)`, g.items.map((x) => x.item
        ? card({ ...x.item, title: `${x.number}. ${x.title}`, subtitle: `S${x.season} F${x.episode}` }, { onclick: () => play(x.item.id) })
        : gray(`mo-${x.number}`, `${x.number}. ${x.title}`, `S${x.season} F${x.episode}`, "Fehlt", () => toast("Diese Folge liegt nicht in der Bibliothek"))))));
    } catch (e) { toast(e.message); }
  }

  api.missing(seriesId).then((d) => { data = d; draw(); }).catch(() => {});
  return { el, setSeason(nr) { season = nr; if (data) draw(); } };
}
