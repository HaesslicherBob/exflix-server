import { api, session } from "./api.js";
import { focus, focusFirst, setBack, setRoot } from "./nav.js";
import { showLibrary } from "./library.js";
import { openPlayer } from "./player.js";
import { trailerButton } from "./trailer.js";
import { missingSection } from "./missing.js";
import { collectionRow } from "./collection.js";
import { wishScreen } from "./wishes.js";
import { layoutScreen } from "./layout.js";
import { applyDesign, current as design_, design, designButton, registerDesign } from "./design.js";
import { liveScreen, livePlayer } from "./live.js";
import { applyKompassLook, kompassStart, lookButton } from "./kompass.js";
import { discoverScreen } from "./entdecken.js";
import { backButton, button, card, drawer, fullscreen, h, meta, person, poster, relabel, row, sized, title, toast, waiting } from "./ui.js";

const HERO_DELAY = 400;
const KINDS = { filme: "movies", serien: "series" };
const PATHS = { home: "#/", movies: "#/filme", series: "#/serien" };
const screens = document.getElementById("screens");
const kept = {};                 // Start und Suche bleiben im Speicher, damit „Zurück“ sofort da ist
const remembered = new Map();    // Adresse -> data-key des letzten Fokus
let current = null, renderNo = 0;

// ---- Adressen ---------------------------------------------------------------
const depth = () => (history.state && history.state.depth) || 0;
function go(hash, replace = false) {
  remember();
  const state = { depth: replace ? depth() : depth() + 1 };
  history[replace ? "replaceState" : "pushState"](state, "", hash);
  render();
}
function back() {
  if (current?.name === "home") return focus(current.el.querySelector("[data-home]"));
  if (current?.name === "profiles" && !session.profile) return;
  if (depth()) { remember(); history.back(); } else go("#/", true);
}
const remember = () => {
  const key = document.activeElement?.dataset?.key;
  if (current && key) remembered.set(current.hash, key);
};
setBack(back);
window.addEventListener("popstate", render);

function mount(name, el, close) {
  if (current) {
    current.close?.();
    if (Object.values(kept).includes(current.el)) current.el.hidden = true;
    else current.el.remove();
  }
  el.hidden = false;
  if (!el.isConnected) screens.append(el);
  current = { name, el, close, hash: location.hash };
  setRoot(el);
}
function refocus() {
  const key = remembered.get(location.hash);
  const el = key && current.el.querySelector(`[data-key="${CSS.escape(key)}"]`);
  el ? focus(el, true) : focusFirst();
}
// Verständlicher Text statt roher Serverantwort; die Rohfassung bleibt als kleine Zeile darunter (hilft bei der Fehlersuche).
const friendly = (e) => {
  const raw = e && e.message ? e.message : "";
  if (e && e.status === 0) return { text: "Keine Verbindung zum Server", hint: "Prüfe das Netzwerk und versuche es erneut." };
  if (e && (e.status === 404 || e.status === 400 || e.status === 422)) return { text: "Das gibt es nicht mehr oder ist für dieses Profil nicht verfügbar.", hint: raw };
  if (e && e.status >= 500) return { text: "Der Server hat ein Problem", hint: "Versuche es gleich noch einmal." + (raw && raw !== "Der Server meldet einen Fehler" ? " (" + raw + ")" : "") };
  return { text: raw || "Etwas ist schiefgegangen", hint: "" };
};
const message = (text, action, hint) => h("section", { class: "screen center" }, h("h1", {}, text), hint ? h("p", { class: "hint" }, hint) : null,
  h("div", { class: "buttons", "data-nav": "x", style: { marginTop: "2rem" } }, action));

async function render() {
  const no = ++renderNo;
  const [, page, id] = location.hash.split("?")[0].split("/");
  const fresh = () => no === renderNo;
  try {
    if (!session.profile || page === "profil") return await showProfiles(fresh);
    { const own = design_().pages?.[page]; if (own) return await own({ id, fresh, go, open, play, mount, navBar, back, showStart: () => showStart(undefined, null, fresh) }); }   // eigener Bildschirm des gewählten Designs
    if (page === "titel" && id) return await showDetail(id, fresh);
    if (page === "person" && id) return await showPerson(id, fresh);
    if (page === "spielen" && id) return showPlayer(id);
    if (page === "suche") return showSearch();
    if (page === "live" && id) return showLivePlayer(id);
    if (page === "live") return await showLive();
    if (page === "wuensche") return await showWishes();
    if (page === "entdecken") return await discoverScreen({ fresh, mount, navBar, open, refocus });
    if (page === "startseite") return await showLayout();
    if (page === "verlauf") return await showHistory(fresh);
    if (page === "favoriten") return await showFavorites(fresh);
    if (page === "merkliste") return await showFavorites(fresh);   // alter Name: Favoriten und Merkliste sind „Meine Liste“
    const kind = KINDS[page];
    if (kind && id === "alle") return await showLibrary(kind, shared, fresh);
    return await showStart(kind, kind && new URLSearchParams(location.hash.split("?")[1]).get("genre"), fresh);
  } catch (e) {
    if (!fresh()) return;
    if (e && e.status === 401 && e.device) return showDevice(fresh);          // dieses Gerät ist (noch) nicht freigegeben
    if (e && e.status === 423) { session.profile = null; localStorage.removeItem("kino.profil"); return go("#/profil", true); }   // PIN dieses Profils fehlt
    { const f = friendly(e); mount("error", message(f.text, [button("Erneut versuchen", render, { icon: "restart" }), button("Zur Startseite", () => go("#/", true), { icon: "home" })], f.hint)); }
    focusFirst();
  }
}

// ---- Gerät freigeben ----------------------------------------------------------
// Der Browser zeigt einen Code, ein Administrator gibt ihn im Medienlotsen frei („Geräte“). Getippt wird hier nichts.
let deviceTimer = 0;
async function showDevice(fresh) {
  clearTimeout(deviceTimer);
  const codeBox = h("p", { class: "device-code", "aria-live": "polite" }, "…");
  const info = h("p", { class: "hint" }, "Dieses Gerät ist noch nicht freigegeben.");
  mount("device", h("section", { class: "screen center" }, h("h1", {}, "Gerät freigeben"), info, codeBox,
    h("p", { class: "hint" }, "Gib diesen Code im Medienlotsen unter „Geräte“ ein. Danach geht es hier von selbst weiter."),
    h("div", { class: "buttons", "data-nav": "x" }, button("Neuer Code", () => showDevice(fresh), { icon: "restart", "data-key": "device-new" }))));
  focusFirst();
  let start;
  try { start = await api.authStart(location.hostname || "Browser"); } catch (e) { info.textContent = e.message; return; }
  codeBox.textContent = start.code;
  const until = Date.now() + start.expires_in * 1000;
  const poll = async () => {
    if (current?.name !== "device") return;
    try {
      const r = await api.authPoll(start.poll);
      if (r.status === "ok") return location.reload();
      if (r.status !== "wartet" || Date.now() > until) { codeBox.textContent = "Abgelaufen"; return; }
    } catch (e) { info.textContent = e.message; }
    deviceTimer = setTimeout(poll, start.interval * 1000);
  };
  deviceTimer = setTimeout(poll, start.interval * 1000);
}

// ---- Profile ----------------------------------------------------------------
async function showProfiles(fresh) {
  const list = await api.profiles();
  if (!fresh()) return;
  mount("profiles", h("section", { class: "screen center profiles" }, h("h1", {}, "Wer schaut?"),
    h("div", { class: "list", "data-nav": "x" }, list.map((p) => h("button", {
      type: "button", class: "profile", "data-autofocus": p.id === session.profile?.id, onclick: () => (p.pin && p.id !== session.profile?.id ? askPin(p) : choose(p)) },
      h("span", { style: { background: p.color } }, p.avatar ? h("img", { src: p.avatar, alt: "" }) : p.initial), p.name))),
    h("div", { class: "app-download", id: "app-download", "data-nav": "x", hidden: true }),
    h("div", { class: "buttons", "data-nav": "x", style: { marginTop: "2rem" } }, designButton())));
  focusFirst();
  appDownload();
}
// Die aktuelle Android-App zum Herunterladen (Tablet, Handy); fehlt sie auf dem Server, bleibt der Bereich weg.
async function appDownload() {
  let u;
  try { u = await api.appUpdate(); } catch { return; }
  const box = document.getElementById("app-download");
  if (!box || !u || !u.url) return;
  const mb = u.size ? ` · ${(u.size / 1048576).toFixed(1).replace(".", ",")} MB` : "";
  box.replaceChildren(
    h("a", { class: "btn", href: u.url, download: "", "data-key": "app-download" }, `Android-App herunterladen (Version ${u.version_name})`),
    h("p", { class: "hint" }, `APK${mb}. Nach dem Download öffnen und die Installation bestätigen; der Browser braucht dafür einmalig die Erlaubnis „Unbekannte Apps installieren“.`),
    h("p", { class: "hint" }, `SHA-256: ${u.sha256}`));
  box.hidden = false;
}
// Wechsel in ein PIN-Profil: erst die PIN, die der Server prüft (und nach Fehlversuchen sperrt).
function askPin(p) {
  const field = h("input", { type: "password", inputmode: "numeric", autocomplete: "off", maxlength: 32, "aria-label": `PIN für ${p.name}`, "data-autofocus": true });
  const msg = h("p", { class: "pin-msg", role: "alert" });
  const submit = async () => {
    if (!field.value) return;
    try {
      const r = await api.checkPin(p.id, field.value);
      if (r.ok) return choose(p);
      msg.textContent = r.message || "Falsche PIN.";
    } catch (e) { msg.textContent = e.message; }
    field.value = "";
    focus(field);
  };
  field.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
  mount("profiles", h("section", { class: "screen center profiles pin" }, h("h1", {}, `PIN für ${p.name}`), field, msg,
    h("div", { class: "pin-actions", "data-nav": "x" }, button("Weiter", submit, { "data-key": "pin-ok" }), button("Abbrechen", () => showProfiles(() => true), { "data-key": "pin-cancel" }))));
  focusFirst();
}
function choose(p) {
  const left = session.profile;
  if (left && left.pin && left.id !== p.id) api.lockProfile(left.id);       // das verlassene Profil mit PIN wieder zusperren
  session.profile = p;
  localStorage.setItem("kino.profil", JSON.stringify(p));
  for (const k of Object.keys(kept)) { kept[k].remove(); delete kept[k]; }
  remembered.clear();
  go("#/", true);
}

// ---- Gemeinsames ------------------------------------------------------------
const NAV = [["home", "Start", "#/", "home"], ["movies", "Filme", "#/filme", "film"], ["series", "Serien", "#/serien", "tv"],
  ["favorites", "Meine Liste", "#/favoriten", "heart"], ["live", "Live-TV", "#/live", "live"], ["history", "Verlauf", "#/verlauf", "clock"], ["wishes", "Wünsche", "#/wuensche", "gift"], ["discover", "Entdecken", "#/entdecken", "dice"], ["search", "Suche", "#/suche", "search"]];
const navButton = (active, [id, text, hash, icon], extra = {}) => button(text, () => { if (location.hash !== hash) go(hash); },
  { icon, title: text, "data-home": id === "home", "data-key": "nav-" + id, "aria-pressed": String(active === id), ...extra });
const brand = () => h("span", { class: "brand" }, document.title.split(/(ex)/i).map((t) => (/^ex$/i.test(t) ? h("b", {}, t) : t)));
// Abendlicht: die fünf häufigsten Ziele in der Pille, Suche als Symbol, alles Übrige hinter „Mehr“.
function moreMenu(trigger, active) {
  const to = (hash) => () => { dr.close(); if (location.hash !== hash) go(hash); };
  const dr = drawer(current.el, "Mehr", [], trigger);
  const entry = (text, fn, icon, key) => button(text, fn, { icon, "data-key": key });
  dr.show("Mehr", [
    ...NAV.filter(([id]) => ["history", "wishes", "discover"].includes(id)).map(([id, text, hash, icon]) => entry(text, to(hash), icon, "more-" + id)),
    entry("Startseite anpassen", to("#/startseite"), "filter", "more-layout"),
    entry("Profil wechseln", to("#/profil"), "user", "more-profile"),
    ...(design() === "kompass" ? [entry("Alle Reihen (Katalog)", to("#/alles"), "grid", "more-catalog"), lookButton()] : []),
    designButton(), entry("Vollbild ein/aus", () => { dr.close(); fullscreen.toggle(); }, "full", "more-fullscreen")]);
}
const eveningNav = (active) => h("nav", { class: "nav", "data-nav": "x" }, brand(),
    h("div", { class: "pill" }, NAV.filter(([id]) => ["home", "movies", "series", "live", "favorites"].includes(id)).map((n) => navButton(active, n))),
    navButton(active, NAV.find(([id]) => id === "search"), { bare: true }),
    button("Mehr", (e) => moreMenu(e.currentTarget, active), { icon: "more", bare: true, "data-key": "nav-more" }),
    button((session.profile.name || "?").trim().charAt(0).toUpperCase(), () => go("#/profil"), { "data-avatar": true, style: { background: session.profile.color || "" }, "data-key": "nav-profile", "aria-label": `Profil wechseln, aktuell ${session.profile.name}` }));
const classicNav = (active) => h("nav", { class: "nav", "data-nav": "x" }, brand(), NAV.map((n) => navButton(active, n)),
    button(session.profile.name, () => go("#/profil"), { icon: "user", "data-key": "nav-profile", "aria-label": `Profil wechseln, aktuell ${session.profile.name}` }), fullscreen.button());
registerDesign({ id: "abendlicht", nav: eveningNav });
const kompassNav = (active) => h("nav", { class: "nav", "data-nav": "x" }, brand(),
    ...[["home", "Kompass", "#/", "home"], ...NAV.filter(([id]) => ["movies", "series", "live", "favorites"].includes(id))].map((n) => navButton(active, n)),
    navButton(active, NAV.find(([id]) => id === "search"), { bare: true }),
    button("Mehr", (e) => moreMenu(e.currentTarget, active), { icon: "more", bare: true, "data-key": "nav-more" }),
    button((session.profile.name || "?").trim().charAt(0).toUpperCase(), () => go("#/profil"), { "data-avatar": true, style: { background: session.profile.color || "" }, "data-key": "nav-profile", "aria-label": `Profil wechseln, aktuell ${session.profile.name}` }));
const kompassPage = (ctx) => kompassStart(ctx);
registerDesign({ id: "kompass", name: "Kompass", nav: kompassNav, pages: { "": kompassPage, undefined: kompassPage, alles: (ctx) => ctx.showStart() } });
const navBar = (active) => (design_().nav || classicNav)(active);
// Folgen (z. B. „Weiterschauen“) öffnen ihre Serie mit dieser Folge vorgewählt, samt Wiedergabeposition.
const open = (c) => go(c.type === "episode" && c.series_id ? `#/titel/${c.series_id}?episode=${c.id}` : `#/titel/${c.id}`);
const play = (id, restart, version) => {
  const q = new URLSearchParams([...(restart ? [["neu", "1"]] : []), ...(version ? [["fassung", version]] : [])]).toString();
  go(`#/spielen/${id}${q ? "?" + q : ""}`);
};

function backdrop() {
  const el = h("div", { class: "backdrop" });
  let no = 0;
  el.show = (path) => {
    const mine = ++no;
    const old = [...el.children];
    const swap = (img) => {
      if (mine !== no) return;
      old.forEach((o) => { o.classList.remove("on"); setTimeout(() => o.remove(), 500); });
      if (img) { el.append(img); requestAnimationFrame(() => requestAnimationFrame(() => img.classList.add("on"))); }
    };
    if (!path) return swap(null);
    const img = h("img", { alt: "", decoding: "async" });
    img.onload = () => swap(img);
    img.onerror = () => swap(null);
    img.src = sized(path, 1280);
  };
  return el;
}

// ---- Start, Filme, Serien ---------------------------------------------------
async function showStart(kind, genre, fresh) {
  const slot = kind || "home";
  const load = () => (kind ? api.browse(kind, genre) : api.home());
  if (kept[slot] && kept[slot].genre === genre) {
    const el = kept[slot];
    mount(slot, el);
    refocus();
    load().then((d) => { if (kept[slot] === el) el.update(d); }).catch(() => {}); // alte Zeilen bleiben stehen
    return;
  }
  const inPlace = current?.name === slot; // Genre gewechselt: alte Seite bleibt bis zum Laden sichtbar
  if (inPlace) current.el.classList.add("busy");
  else mount("loading", h("section", { class: "screen" }, waiting("Wird geladen …")));
  let data;
  while (!data) {
    try { data = await load(); } catch (e) {
      if (e.status !== 503) { if (inPlace) current?.el.classList.remove("busy"); throw e; }
      if (!fresh()) return;
      mount("loading", h("section", { class: "screen" }, waiting(`${e.message} …`)));
      await new Promise((r) => setTimeout(r, 4000));
    }
    if (!fresh()) return;
  }
  const old = kept[slot];
  const el = buildStart(slot, data);
  el.genre = genre;
  kept[slot] = el;
  mount(slot, el);
  old?.remove();
  const chip = inPlace && el.querySelector('.chips [aria-pressed="true"]');
  chip ? focus(chip, true) : refocus();
}

// Karte aus „Weiterschauen“ nehmen (Rechtsklick, langes Drücken, Entf): kein „gesehen“, der Fortschritt bleibt.
const hideFromContinue = (el) => hideCard(el, api.hideContinue, "Aus Weiterschauen entfernt");
const hideFromRecommended = (el) => hideCard(el, api.hideRecommendation, "Empfehlung ausgeblendet");
async function hideCard(el, request, text) {
  const next = el.nextElementSibling || el.previousElementSibling;
  try {
    await request(el.dataset.key);
  } catch (e) { return toast(e.message); }
  const track = el.parentElement;
  el.remove();
  if (!track.children.length) track.closest("section")?.remove();
  else if (next) focus(next, true);
  toast(text);
}

function chips(slot, data) {
  const pick = (genre) => go(PATHS[slot] + (genre ? "?genre=" + encodeURIComponent(genre) : ""), true);
  const all = PATHS[slot] + "/alle" + (data.genre ? "?genre=" + encodeURIComponent(data.genre) : "");
  return h("div", { class: "seasons chips", "data-nav": "x", "data-block": true },
    button(data.all_label, () => go(all), { icon: "grid", primary: true, "data-key": "all" }),
    button("Alle Genres", () => pick(null), { "aria-pressed": String(!data.genre), "data-key": "genre-" }),
    data.genres.map((g) => button(g, () => pick(g), { "aria-pressed": String(g === data.genre), "data-key": "genre-" + g })));
}

function buildStart(slot, data) {
  const bg = backdrop(), hero = h("div", { class: "hero" }), rows = h("div", { class: "rows scroll", "data-align": "start" });
  let shown = null, timer;
  const setHero = (c) => {
    if (!c || c.id === shown) return;
    shown = c.id;
    bg.show(c.images.backdrop);
    hero.replaceChildren(title(c), meta([c.subtitle, ...c.meta, c.progress_text].filter(Boolean)),
      h("p", { class: "clamp" }, c.overview || ""),
      h("div", { class: "buttons", "data-nav": "x" },
        button(c.play_label, () => play(c.id), { primary: true, icon: "play", "data-key": "hero-play", "data-autofocus": true }),
        button("Mehr Infos", () => open(c), { icon: "info", "data-key": "hero-info" })));
  };
  const follow = (c) => { clearTimeout(timer); timer = setTimeout(() => setHero(c), HERO_DELAY); };
  const fill = (d) => {
    rows.replaceChildren(...(d.genres?.length ? [chips(slot, d)] : []), ...(d.message || d.rows.length ? (d.message ? [h("h2", { class: "note" }, d.message)] : [])
      : [h("h2", { class: "note" }, "Hier gibt es noch nichts zu sehen."), h("p", { class: "hint note" }, "Für Kinderprofile gibt der Administrator Titel im Medienlotsen frei.")]), ...d.rows.map((r) => row(r.title, r.items.map((c) =>
      card(c, { onclick: () => open(c), onfocus: () => follow(c), onmenu: r.id === "weiterschauen" ? hideFromContinue : r.id === "empfohlen" ? hideFromRecommended : null })), "row-" + r.id)), slot === "home" ? h("div", { class: "buttons", "data-nav": "x", style: { padding: "1rem var(--safe-x)" } }, button("Startseite anpassen", () => go("#/startseite"), { icon: "filter", "data-key": "layout" })) : "", h("div", { class: "end" }));
  };
  setHero(data.hero);
  fill(data);
  const el = h("section", { class: "screen" }, bg, navBar(slot), hero, rows);
  el.stamp = signature(data);
  el.update = (d) => { // nur neu zeichnen, wenn sich etwas geändert hat
    if (signature(d) === el.stamp) return;
    el.stamp = signature(d);
    const key = document.activeElement?.dataset?.key, inRows = rows.contains(document.activeElement);
    fill(d);
    if (inRows && current.el === el) {
      const again = rows.querySelector(`[data-key="${CSS.escape(key || "")}"]`);
      again ? focus(again, true) : focusFirst();
    }
  };
  return el;
}
const signature = (d) => JSON.stringify(d.rows.map((r) => [r.id, r.items.map((c) => [c.id, c.progress, c.played, c.badge])]));

// ---- Live-TV ----------------------------------------------------------------
async function showLive() {
  const { el, load, close } = liveScreen(navBar, (id, start) => go(start ? `#/live/${id}?start=${start}` : `#/live/${id}`));
  await load();
  mount("live", el, close);
  refocus();
}
function showLivePlayer(id) {
  const start = Number(new URLSearchParams(location.hash.split("?")[1] || "").get("start")) || 0;
  const p = livePlayer(id, { leave: back, start, zap: (next) => go(`#/live/${next}`, true) });
  mount("liveplayer", p.screen, () => p.close());
  p.open();
  focusFirst();
}

// ---- Wunschliste ------------------------------------------------------------
async function showLayout() {
  const { el, load } = layoutScreen(navBar, () => { delete kept.home; go("#/"); });
  await load();
  mount("layout", el);
  refocus();
}

async function showWishes() {
  const { el, load } = wishScreen(navBar, open);
  await load();
  mount("wishes", el);
  refocus();
}

// ---- Verlauf „Zuletzt gesehen“ ------------------------------------------------
async function showHistory(fresh) {
  if (current?.name !== "history") mount("loading", h("section", { class: "screen" }, waiting("")));
  const d = await api.history();
  if (!fresh()) return;
  const el = h("section", { class: "screen favorites scroll" }, navBar("history"), h("div", { class: "head" }, h("h1", {}, "Zuletzt gesehen")),
    d.message && h("p", { class: "note" }, d.message),
    h("div", { class: "grid posters", "data-nav": "grid" }, d.items.map((c) => poster(c, () => open(c)))), h("div", { class: "end" }));
  mount("history", el);
  refocus();
}

// ---- Favoriten --------------------------------------------------------------
async function showFavorites(fresh, name = "favorites", heading = "Meine Liste") {
  if (current?.name !== name) mount("loading", h("section", { class: "screen" }, waiting("")));
  const d = await api[name]();
  if (!fresh()) return;
  const el = h("section", { class: "screen favorites scroll" }, navBar(name), h("div", { class: "head" }, h("h1", {}, heading)),
    d.message && h("p", { class: "note" }, d.message),
    d.rows.map((r) => [h("h2", { class: "note" }, r.title), h("div", { class: "grid posters", "data-nav": "grid" }, r.items.map((c) => poster(c, () => open(c))))]).flat());
  mount(name, el);
  refocus();
}

// Markenfarben als Rahmen (kein Logo: Marken geschützt). TMDB verlangt für die Anbieterdaten die Nennung von JustWatch.
const BRAND = { "netflix": "#e50914", "amazon prime video": "#00a8e1", "disney plus": "#113ccf", "apple tv plus": "#a2aaad", "max": "#002be7", "paramount plus": "#0064ff", "rtl plus": "#ff3c1e", "wow": "#00b4dc" };
function availability(names) {
  return h("div", { class: "avail" }, h("span", { class: "lead" }, "Auch verfügbar bei"),
    names.map((n) => h("span", { class: "chip", style: { "--brand": BRAND[n.toLowerCase()] || "" } }, n)), h("span", { class: "src" }, "Anbieterdaten: JustWatch"));
}

// ---- Detail -----------------------------------------------------------------
async function showDetail(id, fresh) {
  if (current?.name !== "detail") mount("loading", h("section", { class: "screen" }, waiting("")));
  const episode = new URLSearchParams(location.hash.split("?")[1] || "").get("episode");
  const [d, trailer] = await Promise.all([api.item(id, episode), trailerButton(id)]);
  if (!fresh()) return;
  const bg = backdrop(), below = h("div"), eps = h("div");
  bg.show(d.images.backdrop);
  // Gewählte Fassung; leer = die vorgewählte, dann darf der Server bei einem Ausfall auf die nächste ausweichen.
  let chosen = remembered.get(`${location.hash}#fassung`) || null;
  const pick = () => (chosen && chosen !== d.versions.find((v) => v.selected)?.id ? chosen : null);
  const dlHint = h("p", { class: "hint", hidden: true });   // Anbieter des Downloads, vom Download-Knopf befüllt
  const actions = h("div", { class: "buttons", "data-nav": "x" },
    d.play_item_id && button(d.play_label, () => play(d.play_item_id, false, pick()), { primary: true, icon: "play", "data-key": "play", "data-autofocus": true }),
    d.play_item_id && d.position_ms > 0 && button("Von vorn", () => play(d.play_item_id, true, pick()), { icon: "restart", "data-key": "restart" }),
    d.play_item_id && downloadButton(d.play_item_id, fresh, () => el, dlHint), trailer, toggle(d, "favorite"), d.watchlist_label && toggle(d, "watchlist"), toggle(d, "played"),
    d.continue_label && hideButton(d), d.recommendation_label && hideRecommendationButton(d), d.type !== "episode" && recommendButton(d, () => el));
  const versions = versionPicker(d.versions, chosen, (id) => { chosen = id; remembered.set(`${location.hash}#fassung`, id); });
  const el = h("section", { class: "screen detail scroll" }, bg,
    h("nav", { class: "nav", "data-nav": "x" }, backButton(back)),
    h("div", { class: "top", "data-block": true }, title(d), meta(d.meta), d.genres.length > 0 && h("p", { class: "muted" }, d.genres.join(" · ")),
      h("p", { class: "clamp", style: { marginTop: ".8rem" } }, d.overview || "Keine Beschreibung vorhanden."),
      d.facts.map((f) => h("p", { class: "muted" }, f)),
      d.available_at?.length > 0 && availability(d.available_at),
      d.progress != null && h("div", { class: "wide" }, h("i", { style: { width: `${d.progress * 100}%` } })),
      (d.play_hint || d.progress_text) && h("p", { class: "muted", style: { marginTop: ".6rem" } }, [d.play_hint, d.progress_text].filter(Boolean).join(" · ")),
      actions, dlHint, versions), eps, below, h("div", { class: "end" }));
  mount("detail", el);

  let seasonNo = 0;
  const missing = d.type === "series" ? missingSection(d.id, play) : null;
  const numbers = new Map(d.seasons.map((s) => [s.id, s.number]));
  const showSeason = async (season, buttons) => {
    const no = ++seasonNo;
    missing?.setSeason(numbers.get(season));
    buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.key === season)));
    const list = await api.episodes(d.id, season, episode);
    if (no !== seasonNo || current?.el !== el) return;
    const line = row(null, list.items.map((c) => card(c, { long: true, onclick: () => play(c.id) })), "episodes");
    eps.querySelector(".episodes")?.remove();
    eps.insertBefore(line, missing?.el ?? null);
    const first = line.querySelectorAll(".card")[list.focus_index];
    if (first && list.focus_index) first.closest(".track").scrollLeft = first.offsetLeft - line.querySelector(".card").offsetLeft;
  };
  let seasonReady;
  // Extras (Staffel 0) stehen als eigene Zeile unter den Folgen, nicht als Staffel im Umschalter (nur wenn es auch echte Staffeln gibt).
  const extraSeason = d.seasons.length > 1 ? d.seasons.find((s) => s.number === 0) : null;
  const seasonList = extraSeason ? d.seasons.filter((s) => s !== extraSeason) : d.seasons;
  const selected = seasonList.some((s) => s.id === d.selected_season_id) ? d.selected_season_id : seasonList[0]?.id;
  const extrasBox = h("div");
  if (extraSeason) api.episodes(d.id, extraSeason.id).then((l) => {
    if (l.items.length) extrasBox.replaceChildren(row(`Extras (${l.items.length})`, l.items.map((c) => card(c, { long: true, onclick: () => play(c.id) })), "episodes"));
  }).catch(() => {});
  if (seasonList.length) {
    const buttons = seasonList.map((s) => button(s.title, () => showSeason(s.id, buttons).catch((e) => toast(e.message)), { "data-key": s.id }));
    eps.append(h("div", { class: "seasons", "data-nav": "x" }, buttons));
    seasonReady = showSeason(selected, buttons).catch((e) => toast(e.message));
  }
  if (missing) eps.append(missing.el);
  eps.append(extrasBox);
  if (d.cast.length) below.append(row("Besetzung", d.cast.map((p) => person(p, () => go(`#/person/${p.id}`)))));
  focusFirst();
  await seasonReady;
  if (fresh() && remembered.has(location.hash)) refocus();
  api.similar(d.id).then((s) => {
    if (s.items.length) below.append(row("Ähnliche Titel", s.items.map((c) => card(c, { onclick: () => open(c) }))));
  }).catch(() => {});
  if (d.type === "movie") collectionRow(d.id).then((el) => { if (el && fresh()) below.prepend(el); });
}

// ---- Person -----------------------------------------------------------------
// Name, Bild, Lebenslauf und die Titel der Person aus der eigenen Bibliothek (nur Anzeige, alle Texte kommen vom Server).
async function showPerson(id, fresh) {
  if (current?.name !== "person") mount("loading", h("section", { class: "screen" }, waiting("")));
  const d = await api.person(id);
  if (!fresh()) return;
  const el = h("section", { class: "screen person-page scroll" }, h("nav", { class: "nav", "data-nav": "x" }, backButton(back)),
    h("div", { class: "who", "data-block": true }, h("div", { class: "portrait" }, d.image ? h("img", { alt: d.name, src: sized(d.image, 400) }) : d.name.slice(0, 1)),
      h("div", { class: "text" }, h("h1", {}, d.name), d.facts.map((f) => h("p", { class: "muted" }, f)),
        d.biography && h("p", { class: "clamp bio", tabindex: 0, "data-key": "bio", onclick: (e) => e.currentTarget.classList.toggle("open") }, d.biography))),
    h("h2", { class: "note" }, `Titel in deiner Bibliothek (${d.items.length})`), d.message && h("p", { class: "note" }, d.message),
    h("div", { class: "grid posters", "data-nav": "grid" }, d.items.map((c) => poster(c, () => open(c)))), h("div", { class: "end" }));
  mount("person", el);
  refocus();
}

// Fassung vor dem Abspielen wählen: Quelle, Bild und Ton auf einen Blick, nicht verfügbare mit Grund.
function versionPicker(list, chosen, onPick) {
  if (list.length < 2 && list.every((v) => v.available)) return null;
  const current = () => chosen || list.find((v) => v.selected)?.id;
  const info = h("p", { class: "muted version-info" });
  const describe = (v) => info.replaceChildren(...[v.note && h("strong", {}, v.note), ...v.details].filter(Boolean).map((t, n) => n ? [h("br"), t] : t).flat());
  const buttons = list.map((v) => {
    const b = button([h("span", { class: "label" }, v.label), ...(v.note ? [h("span", { class: "note" }, v.note)] : [])], () => {
      if (!v.available) return toast(`${v.label}: ${v.note}`);
      chosen = v.id;
      onPick(v.id);
      buttons.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.key === `fassung:${current()}`)));
    }, { "data-key": `fassung:${v.id}`, "aria-pressed": String(v.id === current()), class: `btn${v.available ? "" : " off"}` });
    b.addEventListener("focus", () => describe(v));
    b.addEventListener("blur", () => describe(list.find((x) => x.id === current()) || v));
    return b;
  });
  describe(list.find((v) => v.id === current()) || list[0]);
  return h("div", { class: "versions" }, h("h2", { class: "note" }, "Fassung"), h("div", { class: "seasons", "data-nav": "x" }, buttons), info);
}

const flagIcon = (d, flag) => ({ favorite: "heart", played: "check", watchlist: "bookmark" })[flag] + (d[flag] ? "Full" : "");
// Download neben „Abspielen“: lädt die Datei auf den Server (Medienlotse); Status kommt fertig formuliert vom Server.
// Vor dem Start zeigt eine Auswahl, welche Anbieter den Titel liefern und welcher erste Wahl ist; der Anbieter eines
// Downloads steht danach (genutzt / gewählt / voraussichtlich) unter den Knöpfen.
function downloadButton(itemId, fresh, host, hint) {
  let state = null, timer = null;
  const start = async (provider) => {
    try { await api.download(itemId, provider); await refresh(); } catch (e) { toast(e.message); }
  };
  const choose = async () => {
    let list;
    try { list = await api.downloadProviders(itemId); } catch (e) { return toast(e.message); }
    if (!list.providers.length) return start();   // nichts zu wählen: der Server meldet selbst, warum nichts lädt
    const dr = drawer(host(), "Herunterladen von …", [], b);
    const entry = (p) => button(`${p.name} · ${p.version}${p.first_choice ? " (erste Wahl)" : ""}${p.reachable ? "" : " (nicht erreichbar)"}`,
      async () => { dr.close(); await start(p.first_choice ? undefined : p.id); }, { icon: "download", "data-key": "provider-" + p.id });
    dr.show("Herunterladen von …", list.providers.map(entry));
  };
  const b = button("Herunterladen", async () => {
    try {
      if (!state) return await choose();
      if (state.status === "fehler") await api.downloadControl(state.id, "weiter");
      else if (state.status === "wartet" || state.status === "lädt") await api.downloadControl(state.id, "pause");
      else if (state.status === "pausiert") await api.downloadControl(state.id, "weiter");
      await refresh();
    } catch (e) { toast(e.message); }
  }, { icon: "download", "data-key": "download" });
  const refresh = async () => {
    clearTimeout(timer);
    if (!b.isConnected && state) return;
    try {
      state = (await api.downloads()).items.find((x) => x.item_id === itemId) || null;
      relabel(b, state ? state.text : "Herunterladen", "download");
      b.disabled = state?.status === "fertig";
      if (hint) { hint.textContent = state?.provider_text || ""; hint.hidden = !state?.provider_text; }
      if (state && ["wartet", "lädt"].includes(state.status) && fresh()) timer = setTimeout(refresh, 3000);
    } catch { b.hidden = true; }   // Backend ohne Downloads (501): Knopf weglassen
  };
  refresh();
  return b;
}

// Empfehlen: anderes Profil wählen, optional ein kurzer Gruß; der Titel steht dort dann auf der Startseite.
function recommendButton(d, host) {
  const b = button("Empfehlen", async () => {
    let others;
    try { others = (await api.profiles()).filter((p) => p.id !== session.profile.id); } catch (e) { return toast(e.message); }
    if (!others.length) return toast("Es gibt kein anderes Profil");
    const dr = drawer(host(), "Empfehlen an …", [], b);
    const pickNote = (p) => {
      const note = h("input", { type: "text", maxlength: 140, placeholder: "Kurzer Gruß (optional)", "aria-label": "Kurzer Gruß", "data-autofocus": true, "data-key": "note" });
      const send = async () => {
        try { const r = await api.recommend(d.id, p.id, note.value); dr.close(); toast(r.message); } catch (e) { toast(e.message); }
      };
      note.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
      dr.show(`An ${p.name}`, [note, button("Senden", send, { icon: "send", primary: true, "data-key": "send" }), button("Anderes Profil", pickProfile, { icon: "back", "data-key": "other" })]);
    };
    const pickProfile = () => dr.show("Empfehlen an …", others.map((p) => button(p.name, () => pickNote(p), { icon: "user", "data-key": "to-" + p.id })));
    pickProfile();
  }, { icon: "send", "data-key": "recommend" });
  return b;
}

function hideRecommendationButton(d) {
  const b = button(d.recommendation_label, async () => {
    try {
      await api.hideRecommendation(d.id);
      d.recommendation_label = "";
      b.hidden = true;
      toast("Empfehlung ausgeblendet");
      const sibling = b.parentElement.querySelector("button:not([hidden])");
      if (sibling) focus(sibling, true);
    } catch (e) { toast(e.message); }
  }, { icon: "close", "data-key": "hide-recommendation" });
  return b;
}

function hideButton(d) {
  const b = button(d.continue_label, async () => {
    try {
      await api.hideContinue(d.id);
      d.continue_label = "";
      b.hidden = true;
      toast("Aus Weiterschauen entfernt");
      const sibling = b.parentElement.querySelector("button:not([hidden])");
      if (sibling) focus(sibling, true);
    } catch (e) { toast(e.message); }
  }, { icon: "close", "data-key": "hide-continue" });
  return b;
}

function toggle(d, flag) {
  const b = button(d[flag + "_label"], async () => {
    try {
      const now = await api.flag(d.id, flag, !d[flag]);
      Object.assign(d, now);
      b.closest(".buttons").querySelectorAll("[data-flag]").forEach((x) => relabel(x, d[x.dataset.flag + "_label"], flagIcon(d, x.dataset.flag)));
    } catch (e) { toast(e.message); }
  }, { icon: flagIcon(d, flag), "data-key": flag, "data-flag": flag });
  return b;
}

// ---- Suche ------------------------------------------------------------------
function showSearch() {
  if (!kept.search) {
    const grid = h("div", { class: "grid", "data-nav": "grid" }), note = h("p", { class: "muted", style: { padding: "0 var(--safe-x)" } });
    let timer, no = 0;
    const run = async (q) => {
      const mine = ++no;
      try {
        const res = await api.search(q);
        if (mine !== no) return;
        note.textContent = res.message || "";
        grid.replaceChildren(...res.items.map((c) => card(c, { onclick: () => open(c) })));
      } catch (e) { if (mine === no) note.textContent = e.message; }
    };
    const input = h("input", { type: "search", placeholder: "Film oder Serie suchen", "aria-label": "Film oder Serie suchen",
      autocomplete: "off", "data-autofocus": true, "data-key": "q", oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => run(e.target.value), 350); } });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(timer); run(input.value); } });
    kept.search = h("section", { class: "screen search scroll" }, navBar("search"),
      h("div", { class: "head", "data-nav": "x", "data-block": true }, input), note, grid);
  }
  mount("search", kept.search);
  refocus();
}

// ---- Player -----------------------------------------------------------------
let ownFullscreen = false; // vom Player eingeschaltet: beim Verlassen wieder aus
function showPlayer(id) {
  if (current?.name !== "player") ownFullscreen = !fullscreen.on;
  const q = new URLSearchParams(location.hash.split("?")[1] || "");
  const player = openPlayer(id, { restart: q.has("neu"), version: q.get("fassung"), leave: () => { if (ownFullscreen) fullscreen.set(false); back(); }, replace: (next) => go(`#/spielen/${next}`, true) });
  mount("player", player.screen, () => player.close());
  player.open();
}

const shared = { go, open, mount, navBar, refocus, kept, PATHS, current: () => current };

// ---- Vollbild mit Taste F -----------------------------------------------------
document.addEventListener("keydown", (e) => {
  if (e.key.toLowerCase() !== "f" || e.repeat || e.ctrlKey || e.altKey || e.metaKey || e.target.tagName === "INPUT") return;
  e.preventDefault();
  fullscreen.toggle();
});

// ---- Browserzoom -------------------------------------------------------------
// Alle Maße hängen an der Fenstergröße, deshalb bliebe Strg +/- ohne Wirkung. Andere Verhältnisse
// als echte Zoomstufen (etwa eine Seitenleiste) zählen nicht.
const ZOOMS = [.25, .33, .5, .67, .75, .8, .9, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3];
function applyZoom() {
  const ratio = window.outerWidth / window.innerWidth;
  document.documentElement.style.setProperty("--zoom", ZOOMS.find((z) => Math.abs(ratio / z - 1) < .015) || 1);
  document.documentElement.classList.toggle("tight", window.innerWidth / parseFloat(getComputedStyle(document.documentElement).fontSize) < 100);
}
window.addEventListener("resize", applyZoom);
applyZoom();

// ---- Los --------------------------------------------------------------------
applyDesign();
applyKompassLook();
try { session.profile = JSON.parse(localStorage.getItem("kino.profil")); } catch { /* Profilauswahl zeigen */ }
render();
