// Gesamtansicht „Alle Filme“ / „Alle Serien“. Filter, Sortierungen und Texte kommen vom Server.
import { api } from "./api.js";
import { focus, focusFirst } from "./nav.js";
import { button, drawer as sideMenu, h, picture, poster, relabel, toast, waiting } from "./ui.js";

const PAGE = 63; // neun Reihen zu sieben
const BACK = ["Escape", "Backspace", "GoBack", "BrowserBack"];

export async function showLibrary(kind, ui, fresh) {
  const slot = "all-" + kind;
  const genre = new URLSearchParams(location.hash.split("?")[1]).get("genre");
  if (ui.kept[slot] && ui.kept[slot].genre === genre) {
    ui.mount(slot, ui.kept[slot]);
    return ui.refocus();
  }
  ui.mount("loading", h("section", { class: "screen" }, waiting("Wird geladen …")));
  const options = await api.options(kind);
  if (!fresh()) return;
  ui.kept[slot]?.remove();
  const el = build(kind, options, genre, ui);
  el.genre = genre;
  ui.kept[slot] = el;
  ui.mount(slot, el);
  focusFirst();
}

function build(kind, options, genre, ui) {
  const state = { sort: options.sorts[0], order: options.sorts[0].default_order, letter: null, filters: new Map() };
  const labels = new Map(); // "filter:wert" -> Beschriftung
  const learn = (list) => list.forEach((f) => f.options.forEach((o) => labels.set(f.id + ":" + o.id, o.label)));
  learn(options.filters);
  if (genre) state.filters.set("genre", [genre]);

  const total = h("span", { class: "total" }), note = h("p", { class: "note" });
  const grid = h("div", { class: "grid posters", "data-nav": "grid" });
  const sortBtn = button("", () => openSort(), { icon: "sort", "data-key": "sort", "data-autofocus": true });
  const filterBtn = button("", () => openFilters(), { icon: "filter", "data-key": "filter" });
  const surpriseBtn = button("Überrasch mich", () => surprise(), { icon: "dice", "data-key": "surprise" });
  const saveBtn = button("Als Zeile speichern", () => saveRow(), { icon: "bookmark", "data-key": "saverow" });
  const resetBtn = button("Zurücksetzen", async () => { const lib = state.filters.has("library"); state.filters.clear(); state.letter = null; focus(filterBtn); if (lib) await switchLibrary(); load(); }, { icon: "close", "data-key": "reset" });
  const letters = h("div", { class: "letters", "data-nav": "x" }, options.letters.map((l) => button(l, () => {
    state.letter = state.letter === l ? null : l;
    load();
  }, { "data-key": "letter-" + l, "aria-label": `Titel mit ${l}` })));
  const list = h("div", { class: "screen scroll" }, h("div", { class: "head", "data-block": true }, h("h1", {}, options.title), total,
    h("div", { class: "buttons", "data-nav": "x" }, sortBtn, filterBtn, surpriseBtn, saveBtn, resetBtn)), letters, note, grid);
  const el = h("section", { class: "screen library" }, list, ui.navBar(kind));
  // Menü liegt im Bild oben, soll aber zuerst in der Reihenfolge kommen und mitrollen
  list.prepend(el.lastChild);

  let next = 0, busy = false, loadNo = 0;

  async function load() {
    const no = ++loadNo;
    next = 0;
    busy = false;
    paintHead();
    grid.style.opacity = ".4";
    await more(no, true);
    if (no === loadNo) grid.style.opacity = "";
  }

  async function more(no = loadNo, first = false) {
    if (busy || next == null) return;
    busy = true;
    const q = new URLSearchParams({ sort: state.sort.id, order: state.order, start: next, limit: PAGE });
    if (state.letter) q.set("letter", state.letter);
    for (const [id, values] of state.filters) values.forEach((v) => q.append("f", `${id}:${v}`));
    try {
      const d = await api.library(kind, q);
      if (no !== loadNo) return;
      const cards = d.items.map((c) => poster(c, () => ui.open(c)));
      first ? grid.replaceChildren(...cards) : grid.append(...cards);
      next = d.next_start;
      total.textContent = d.total_text;
      note.textContent = d.message || "";
    } catch (e) {
      if (no === loadNo) first ? (note.textContent = e.message, grid.replaceChildren()) : toast(e.message);
    } finally {
      if (no === loadNo) busy = false;
    }
  }

  function paintHead() {
    const count = [...state.filters.values()].reduce((n, v) => n + v.length, 0);
    relabel(sortBtn, `Sortieren: ${state.sort.label} ${state.order === "asc" ? "↑" : "↓"}`);
    relabel(filterBtn, count ? `Filter (${count})` : "Filter");
    saveBtn.style.display = count ? "" : "none";
    resetBtn.style.display = count || state.letter ? "" : "none";
    resetBtn.disabled = !(count || state.letter);
    letters.childNodes.forEach((b) => b.setAttribute("aria-pressed", String(b.textContent === state.letter)));
  }

  // Nachladen, sobald es auf das Ende zugeht
  list.addEventListener("scroll", () => { if (list.scrollTop + list.clientHeight * 2.5 > list.scrollHeight) more(); }, { passive: true });
  grid.addEventListener("focusin", (e) => { if ([...grid.children].indexOf(e.target) > grid.children.length - 22) more(); });

  // ---- Als Zeile auf der Startseite speichern: die gewählten Filter und die Sortierung --------------------------
  async function saveRow() {
    const filters = [], names = [];
    for (const [id, values] of state.filters) values.forEach((v) => { filters.push(`${id}:${v}`); names.push(labels.get(`${id}:${v}`) || v); });
    if (!filters.length) return;
    const name = `${options.title}: ${names.join(", ")}`.slice(0, 40);
    try { await api.homeFilterAdd({ name, kind, filters, sort: state.sort.id }); toast(`Gespeichert: „${name}“ erscheint auf der Startseite`); delete ui.kept.home; }
    catch (e) { toast(e.message); }
  }

  // ---- Überrasch mich: ein zufälliger Titel mit den gewählten Filtern ---------
  async function surprise() {
    const q = new URLSearchParams();
    for (const [id, values] of state.filters) values.forEach((v) => q.append("f", `${id}:${v}`));
    let menu = null;
    const draw = async () => {
      let c;
      try { c = await api.surprise(kind, q); } catch (e) { menu?.close(); return toast(e.message); }
      const parts = [picture(c.images.card || c.images.poster, 600, c.title, "pic surprise-pic"), h("h3", { class: "surprise-title" }, c.title),
        h("p", { class: "muted" }, [c.subtitle, ...c.meta].filter(Boolean).join(" · ")), h("p", { class: "clamp" }, c.overview || ""),
        button(c.play_label, () => ui.go(`#/spielen/${c.id}`), { primary: true, icon: "play", "data-key": "s-play", "data-autofocus": true }),
        button("Mehr Infos", () => ui.open(c), { icon: "info", "data-key": "s-info" }),
        button("Nochmal", () => draw(), { icon: "dice", "data-key": "s-again" })];
      menu ? menu.show("Überrasch mich", parts) : (menu = sideMenu(el, "Überrasch mich", parts, surpriseBtn));
    };
    await draw();
  }

  // ---- Seitliche Menüs -----------------------------------------------------
  let drawer = null, up = null;
  function show(title, parts, onUp, backLabel) {
    const body = h("div", { class: "list scroll", "data-nav": "y" }, parts);
    const head = [backLabel && button(backLabel, () => onUp(), { icon: "back", "data-key": "back" }), h("h2", {}, title)].filter(Boolean);
    const box = h("aside", { class: "drawer", "data-modal": true, "aria-label": title }, head, body);
    drawer?.remove();
    drawer = box;
    up = onUp;
    el.append(box);
    focusFirst();
    return { box, body };
  }
  function close(target) { drawer?.remove(); drawer = up = null; focus(target); }
  el.addEventListener("click", (e) => { // daneben geklickt: schließen, sonst nichts auslösen
    if (!drawer || drawer.contains(e.target)) return;
    e.stopPropagation();
    e.preventDefault();
    close(filterBtn);
  }, true);
  el.onKey = (e) => {
    if (!drawer || !BACK.includes(e.key)) return false;
    if (e.key === "Backspace" && e.target.tagName === "INPUT" && e.target.value) return false;
    up();
    return true;
  };
  const tick = () => h("span", { class: "tick" });

  function openSort() {
    const done = () => close(sortBtn);
    const dirs = [["asc", "Aufsteigend"], ["desc", "Absteigend"]];
    show("Sortieren", [
      options.sorts.map((s) => button([tick(), s.label], () => { state.sort = s; state.order = s.default_order; done(); load(); },
        { "aria-pressed": String(s === state.sort), "data-autofocus": s === state.sort })),
      h("h2", {}, "Reihenfolge"),
      dirs.map(([id, text]) => button([tick(), text], () => { state.order = id; done(); load(); }, { "aria-pressed": String(id === state.order) })),
    ].flat(), done);
  }

  function openFilters(at) {
    const done = () => close(filterBtn);
    show("Filter", options.filters.map((f) => button([f.label, h("span", { class: "value" },
      (state.filters.get(f.id) || []).map((v) => labels.get(f.id + ":" + v) || v).join(", ") || "Alle")],
    () => openFilter(f), { "data-autofocus": f.id === at })), done);
  }

  function openFilter(f) {
    const chosen = () => state.filters.get(f.id) || [];
    const option = (o) => {
      labels.set(f.id + ":" + o.id, o.label);
      const b = button([tick(), o.label], async () => {
        const had = chosen().includes(o.id);
        const now = had ? chosen().filter((v) => v !== o.id) : f.multi ? [...chosen(), o.id] : [o.id];
        now.length ? state.filters.set(f.id, now) : state.filters.delete(f.id);
        body.querySelectorAll("[data-value]").forEach((x) => x.setAttribute("aria-pressed", String(now.includes(x.dataset.value))));
        if (f.id === "library") await switchLibrary();
        load();
      }, { "aria-pressed": String(chosen().includes(o.id)), "data-value": o.id });
      return b;
    };
    const known = () => chosen().map((id) => ({ id, label: labels.get(f.id + ":" + id) || id }));
    const { box, body } = show(f.label, f.searchable ? known().map(option) : f.options.map(option), () => openFilters(f.id), "‹ Zurück zu den Filtern");
    if (!f.searchable) return;
    let timer, no = 0;
    const find = async (q) => {
      const mine = ++no;
      try {
        const found = await api.findOptions(kind, f.id, q, (state.filters.get("library") || [])[0]);
        const keep = known();
        if (mine === no) body.replaceChildren(...[...keep, ...found.filter((o) => !keep.some((k) => k.id === o.id))].map(option));
      } catch (e) { toast(e.message); }
    };
    const input = h("input", { type: "search", placeholder: `${f.label} suchen`, "aria-label": `${f.label} suchen`, autocomplete: "off",
      oninput: () => { clearTimeout(timer); timer = setTimeout(() => find(input.value), 300); } });
    box.insertBefore(h("div", { "data-nav": "x" }, input), body);
    focus(input);
    find("");
  }

  async function switchLibrary() { // andere Bibliothek, andere Genres, Jahre und Freigaben
    const library = (state.filters.get("library") || [])[0];
    try {
      const fresh = await api.options(kind, library);
      learn(fresh.filters);
      options.filters = fresh.filters;
      for (const [id, values] of state.filters) {
        const f = fresh.filters.find((x) => x.id === id);
        const ok = f ? values.filter((v) => f.searchable || f.options.some((o) => o.id === v)) : [];
        ok.length ? state.filters.set(id, ok) : state.filters.delete(id);
      }
    } catch (e) { toast(e.message); }
  }

  load();
  return el;
}
