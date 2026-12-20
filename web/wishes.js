// Wunschliste: Titel suchen und wünschen, eigene Wünsche ansehen. Entscheiden tut der Administrator im Medienlotsen.
import { api } from "./api.js";
import { button, card, h, toast } from "./ui.js";

const asCard = (x) => ({ id: "w" + x.tmdb_id, title: x.title, subtitle: [x.year, x.status_text || (x.item_id ? "In der Bibliothek" : x.wished ? "Schon gewünscht" : "Antippen zum Wünschen")].filter(Boolean).join(" · "), meta: [],
  images: { card: x.image, poster: x.image }, genres: [], played: false, progress: null });

export function wishScreen(navBar, open) {
  const mine = h("div", { class: "wishes", "data-nav": "y" }), results = h("div", { class: "grid", "data-nav": "grid" });
  const note = h("p", { class: "muted", style: { padding: "0 var(--safe-x)" } });
  let timer, no = 0;

  function drawMine(list) {
    mine.replaceChildren(...list.items.map((w) => h("div", { class: "wish" + (w.status === "verfuegbar" ? " ready" : "") },
      h("span", { class: "t" }, `${w.title}${w.year ? ` (${w.year})` : ""}`), h("span", { class: "s" }, [w.status === "verfuegbar" ? "✓ " + w.status_text : w.status_text, w.note].filter(Boolean).join(" · ")),
      w.item_id ? button(w.status === "verfuegbar" ? "Jetzt ansehen" : "Öffnen", () => open({ id: w.item_id }), { "data-key": `wo-${w.id}` })
        : button("Zurückziehen", async () => { try { drawMine(await api.wishRemove(w.id)); } catch (e) { toast(e.message); } }, { "data-key": `wr-${w.id}` }))));
    if (!list.items.length) mine.replaceChildren(h("p", { class: "muted" }, list.message || ""));
  }

  async function run(q) {
    const mineNo = ++no;
    try {
      const res = await api.wishSearch(q);
      if (mineNo !== no) return;
      note.textContent = res.message || "";
      results.replaceChildren(...res.items.map((x) => card(asCard(x), { onclick: async () => {
        if (x.item_id) return open({ id: x.item_id });
        if (x.wished) return toast("Das hast du dir schon gewünscht");
        try {
          drawMine(await api.wishAdd({ kind: x.kind, tmdb_id: x.tmdb_id, title: x.title, year: x.year, image_path: x.image_path }));
          x.wished = true;
          toast(`„${x.title}“ gewünscht`);
        } catch (e) { toast(e.message); }
      } })));
    } catch (e) { if (mineNo === no) note.textContent = e.message; }
  }

  const input = h("input", { type: "search", placeholder: "Titel suchen, den du gern hättest", "aria-label": "Titel für die Wunschliste suchen", autocomplete: "off",
    "data-autofocus": true, "data-key": "q", oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => run(e.target.value), 450); } });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(timer); run(input.value); } });
  const el = h("section", { class: "screen search scroll" }, navBar("wishes"),
    h("div", { class: "head", "data-nav": "x", "data-block": true }, input), note, results,
    h("h2", { class: "note", style: { padding: "0 var(--safe-x)" } }, "Deine Wünsche"), mine);
  const load = async () => { try { drawMine(await api.wishes()); } catch (e) { mine.replaceChildren(h("p", { class: "muted" }, e.message)); } };
  return { el, load };
}
