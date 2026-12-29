// „Startseite anpassen“: Zeilen ein- und ausblenden, gespeicherte Filter-Zeilen löschen. Gilt je Profil und auf allen Geräten.
import { api } from "./api.js";
import { backButton, button, h, toast } from "./ui.js";
import { designButton } from "./design.js";

export function layoutScreen(navBar, back) {
  const list = h("div", { class: "layout-rows", "data-nav": "y" });
  const el = h("section", { class: "screen scroll" }, navBar("home"), h("div", { class: "head", style: { padding: "1rem var(--safe-x) 0" } }, h("h1", {}, "Startseite anpassen")),
    h("p", { class: "muted", style: { padding: "0 var(--safe-x)" } }, "Was dieses Profil auf der Startseite sieht. Eigene Zeilen entstehen in Filme oder Serien mit „Als Zeile speichern“."),
    list, h("div", { class: "buttons", "data-nav": "x", style: { padding: "1rem var(--safe-x)" } }, backButton(back), designButton()));
  let rows = [];

  async function save(next) {
    try {
      const l = await api.homeLayoutSet(next.filter((r) => r.hidden).map((r) => r.id));
      rows = l.rows; draw();
    } catch (e) { toast(e.message); }
  }
  function draw() {
    list.replaceChildren(...(rows.length ? rows.map((r) => h("div", { class: "layout-row" + (r.hidden ? " off" : "") },
      h("span", { class: "t" }, r.title + (r.custom ? " (eigener Filter)" : "")),
      button(r.hidden ? "Ausgeblendet · einblenden" : "Sichtbar · ausblenden", () => save(rows.map((x) => x.id === r.id ? { ...x, hidden: !x.hidden } : x)), { "data-key": `lr-${r.id}` }),
      r.custom ? button("Löschen", async () => { try { rows = (await api.homeFilterDelete(r.id.slice(2))).rows; draw(); } catch (e) { toast(e.message); } }, { "data-key": `ld-${r.id}` }) : "")) : [h("p", { class: "muted" }, "Noch keine Zeilen.")]));
  }
  return { el, async load() { rows = (await api.homeLayout()).rows; draw(); } };
}
