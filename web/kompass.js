// Design „Kompass“: Der Start fragt „Was schauen wir heute Abend?“ (wer, wie lange, welche Stimmung) und zeigt drei Vorschläge mit Begründung.
// Mehrere Zuschauer: Ein Titel kommt nur in Frage, wenn ihn JEDES gewählte Profil sehen darf (der Server prüft Freigaben und Kinderfilter je Profil),
// ein Profil mit PIN lässt sich nur mit PIN dazuwählen, und die kleinste Restzeit der Profile begrenzt die Laufzeit.
import { api, asProfile, session } from "./api.js";
import { button, drawer, h, picture, toast, waiting } from "./ui.js";
import { focus, focusFirst } from "./nav.js";
import { trailerButton } from "./trailer.js";
import { taste } from "./entdecken.js";
import { DEFAULTS, KINDS, MOODS, WHO_TIME, choiceText, dayKey, episodeReasons, fitsTime, lookFor, matchesGenres, matchesMood, reasons, score, tally, tasteBonus, toggleGenre, timeState } from "./kompass-logik.js";

const KEY = "kino.kompass", LOOK = "kino.kompass.look";
const load = () => { try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY)) }; } catch { return { ...DEFAULTS }; } };
const DAYS = "kino.kompass.tage";
const dayMap = () => { try { return JSON.parse(localStorage.getItem(DAYS)) || {}; } catch { return {}; } };
const rememberDay = (profileId, c) => { try { const m = dayMap(); m[dayKey(profileId, new Date().getDay())] = { time: c.time, kind: c.kind, mood: c.mood, with: c.with || [], without: c.without || [] }; localStorage.setItem(DAYS, JSON.stringify(m)); } catch { /* gesperrter Speicher */ } };
const lastDay = (profileId) => dayMap()[dayKey(profileId, new Date().getDay())] || null;
const save = (c) => { try { localStorage.setItem(KEY, JSON.stringify({ time: c.time, kind: c.kind, mood: c.mood, with: c.with || [], without: c.without || [] })); } catch { /* gesperrter Speicher */ } };

// ---- Helligkeit: gedämpft (Standard, blendet abends nicht), hell oder nach Uhrzeit ----
const LOOKS = [["dunkel", "Gedämpft"], ["hell", "Hell"], ["auto", "Nach Uhrzeit"]];
export const lookSetting = () => { try { const v = localStorage.getItem(LOOK); return LOOKS.some(([id]) => id === v) ? v : "dunkel"; } catch { return "dunkel"; } };
export function applyKompassLook() {
  document.documentElement.dataset.look = lookFor(lookSetting(), new Date().getHours());
  const m = document.querySelector('meta[name="theme-color"]');
  if (m && document.documentElement.dataset.design === "kompass") m.content = document.documentElement.dataset.look === "hell" ? "#f3ecdf" : "#1c1611";
}
export const lookButton = () => button(`Helligkeit: ${LOOKS.find(([id]) => id === lookSetting())[1]}`, (e) => {
  const i = LOOKS.findIndex(([id]) => id === lookSetting());
  try { localStorage.setItem(LOOK, LOOKS[(i + 1) % LOOKS.length][0]); } catch { /* bleibt */ }
  applyKompassLook();
  e.currentTarget.querySelector(".label").textContent = `Helligkeit: ${LOOKS.find(([id]) => id === lookSetting())[1]}`;
}, { icon: "sliders", "data-key": "kompass-look" });
setInterval(() => { if (lookSetting() === "auto") applyKompassLook(); }, 600000);

const chips = (items, selected, onpick, multi) => h("div", { class: "k-chips", "data-nav": "x" }, items.map(([id, label, extra]) =>
  button(label, () => onpick(id), { "data-key": "k-" + id, "aria-pressed": String(multi ? selected.has(id) : selected === id), ...(extra || {}) })));

export async function kompassStart({ fresh, mount, navBar, play, open }) {
  const cfg = load();
  const profiles = await api.profiles();
  if (!fresh()) return;
  const me = session.profile;
  const who = new Set([me.id]), unlocked = new Set();          // gewählte Profile; per PIN freigeschaltete (werden beim Verlassen wieder gesperrt)
  let genreNames = [];                                           // alle Genres des Katalogs (Filme + Serien) für die Genre-Regeln
  Promise.all(["movies", "series"].map((k) => api.options(k).catch(() => null))).then((o) => {
    genreNames = [...new Set(o.flatMap((x) => x?.filters.find((f) => f.id === "genre")?.options.map((g) => g.label) || []))].sort((a, b) => a.localeCompare(b, "de"));
    if (body.querySelector(".k-body > h1, h1")?.textContent.startsWith("Was schauen")) ask();
  });
  const names = () => profiles.filter((p) => who.has(p.id)).map((p) => p.name);
  const body = h("div", { class: "k-body", "data-block": true });
  const el = h("section", { class: "screen kompass scroll", "data-align": "start" }, navBar("home"), body);
  mount("home", el, () => unlocked.forEach((id) => api.lockProfile(id)));
  const weekday = new Date().toLocaleDateString("de-DE", { weekday: "long" });
  const clock = new Date().toLocaleDateString("de-DE", { weekday: "long" }) + ", " + new Date().toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) + " Uhr";

  function askPin(p, done) {
    const field = h("input", { type: "password", inputmode: "numeric", autocomplete: "off", maxlength: 32, "aria-label": `PIN für ${p.name}` });
    const msg = h("p", { class: "pin-msg", role: "alert" });
    let dr;
    const submit = async () => {
      if (!field.value) return;
      try {
        const r = await api.checkPin(p.id, field.value);
        if (r.ok) { unlocked.add(p.id); who.add(p.id); dr.close(); return done(); }
        msg.textContent = r.message || "Falsche PIN.";
      } catch (e) { msg.textContent = e.message; }
      field.value = "";
      focus(field);
    };
    field.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
    dr = drawer(el, `PIN für ${p.name}`, [field, msg, button("Weiter", submit, { "data-key": "pin-ok" }), button("Abbrechen", () => dr.close(), { "data-key": "pin-cancel" })]);
  }

  function ask() {
    const toggle = (id) => {
      const p = profiles.find((x) => x.id === id);
      if (id === me.id) return;                                   // wer angemeldet ist, schaut immer mit
      if (who.has(id)) { who.delete(id); if (unlocked.delete(id)) api.lockProfile(id); return ask(); }
      if (p.pin) return askPin(p, ask);                           // ohne PIN kein Verlauf und keine Liste dieses Profils
      who.add(id); ask();
    };
    const wait = h("div", { class: "k-continue" });
    body.replaceChildren(
      h("p", { class: "k-kicker" }, clock), h("h1", {}, "Was schauen wir heute Abend?"),
      h("h2", {}, "Wer schaut?"), chips(profiles.map((p) => [p.id, p.pin && !who.has(p.id) ? `${p.name} (PIN)` : p.name]), who, toggle, true),
      h("h2", {}, "Was darf es sein?"), chips(KINDS, cfg.kind, (v) => { cfg.kind = v; ask(); }),
      h("h2", {}, "Wie viel Zeit?"), chips(WHO_TIME, cfg.time, (v) => { cfg.time = v; ask(); }),
      h("h2", {}, "Stimmung"), chips(MOODS.map((m) => [m.id, m.label]), cfg.mood, (v) => { cfg.mood = v; ask(); }),
      ...(genreNames.length ? [
        h("h2", {}, "Muss enthalten"), h("div", { class: "k-genres" }, chips(genreNames.map((g) => [g, g]), new Set(cfg.with), (g) => { Object.assign(cfg, toggleGenre(cfg, "with", g)); ask(); }, true)),
        h("h2", {}, "Auf keinen Fall"), chips(genreNames.map((g) => ["x:" + g, g]), new Set(cfg.without.map((g) => "x:" + g)), (id) => { Object.assign(cfg, toggleGenre(cfg, "without", id.slice(2))); ask(); }, true)] : []),
      h("div", { class: "buttons", "data-nav": "x" }, button("Vorschläge zeigen", () => { save(cfg); suggest(); }, { primary: true, icon: "play", "data-key": "k-go", "data-autofocus": true }),
        ...(lastDay(me.id) ? [button(`Wie letzten ${weekday}: ${choiceText(lastDay(me.id))}`, () => { Object.assign(cfg, { with: [], without: [] }, lastDay(me.id)); save(cfg); suggest(); }, { icon: "clock", "data-key": "k-day" })] : [])),
      wait);
    continueRow(wait);
    focusFirst();
  }
  async function continueRow(box) {                              // „Weiterschauen“ bleibt ein Schritt entfernt
    try {
      const home = await api.home();
      const c = home.rows.find((r) => r.id === "weiterschauen")?.items?.[0];
      if (c && box.isConnected) box.append(button(`Weiter: ${c.title}${c.subtitle ? " · " + c.subtitle : ""}${c.progress_text ? " · " + c.progress_text : ""}`, () => open(c), { icon: "play", "data-key": "k-continue" }));
    } catch { /* ohne Verlauf bleibt die Zeile weg */ }
  }

  // ---- Vorschläge ----
  async function pool(kinds) {
    const out = new Map();
    const add = (c) => c && !out.has(c.id) && out.set(c.id, c);
    for (const kind of kinds) {
      const opt = await api.options(kind).catch(() => null);
      const genre = opt?.filters.find((f) => f.id === "genre")?.options || [];
      const mood = MOODS.find((m) => m.id === cfg.mood);
      const wanted = genre.filter((g) => cfg.with.some((w) => w.toLowerCase() === g.label.toLowerCase()));
      if (cfg.with.length && !wanted.length) continue;        // dieses Genre gibt es in dieser Art nicht
      const ids = cfg.with.length ? wanted.slice(0, 2) : genre.filter((g) => mood.genres.some((w) => g.label.toLowerCase().includes(w))).slice(0, 4);
      const queries = ids.length ? ids.map((g) => ({ f: `genre:${g.id}`, limit: cfg.with.length ? 120 : 40 })) : [{ limit: mood.before ? 200 : 80 }];
      const pages = await Promise.all(queries.map((q) => { const u = new URLSearchParams({ sort: "random", limit: q.limit }); if (q.f) u.append("f", q.f); return api.library(kind, u).catch(() => ({ items: [] })); }));
      pages.flatMap((d) => d.items).forEach(add);
    }
    return out;
  }
  async function suggest() {
    body.replaceChildren(waiting("Ich suche passende Titel …"));
    const picked = profiles.filter((p) => who.has(p.id));
    const others = picked.filter((p) => p.id !== me.id);
    const kinds = cfg.kind === "film" ? ["movies"] : cfg.kind === "serie" ? ["series"] : ["movies", "series"];
    rememberDay(me.id, cfg);
    const resume = async () => new Map(((await api.home().catch(() => ({ rows: [] }))).rows.find((r) => r.id === "weiterschauen")?.items || []).map((c) => [c.id, c]));   // Serienabend: die angefangenen Serien
    const [times, lists, cards] = await Promise.all([
      Promise.all(picked.map(async (p) => ({ name: p.name, ...(await (p.id === me.id ? api.time() : asProfile(p.id).time()).catch(() => ({ rest_s: null }))) }))),
      Promise.all(picked.map(async (p) => ({ name: p.name, ids: new Set(((await (p.id === me.id ? api.watchlist() : asProfile(p.id).watchlist()).catch(() => ({ rows: [] }))).rows || []).flatMap((r) => r.items.map((c) => c.id))) }))),
      cfg.kind === "weiter" ? resume() : pool(kinds)]);
    if (!el.isConnected) return;
    const keyOf = (c) => c.series_id || c.id;
    // Gelernter Geschmack je gewähltem Profil (Wert -1 bis +1); wer noch zu wenig beantwortet hat, zählt nicht mit
    const likes = (await Promise.all(picked.map((p) => taste.scores(p.id, [...new Set([...cards.values()].map(keyOf))].slice(0, 300)).catch(() => null)))).filter((r) => r?.ready);
    const tasteOf = (c) => likes.map((r) => r.scores[keyOf(c)]).filter((v) => v != null);
    const { restS, over } = timeState(times);
    if (over.length) return notice(`Für ${over.join(" und ")} ist die Fernsehzeit für jetzt aufgebraucht. Wählt ohne ${over.length > 1 ? "sie" : over[0]}.`);
    const ranked = [...cards.values()].filter((c) => fitsTime(c, cfg.time, restS) && cfg.kind === "weiter" || (matchesGenres(c, cfg) && matchesMood(c, cfg.mood)))
      .map((c) => ({ c, on: lists.filter((l) => l.ids.has(c.id)).map((l) => l.name) })).map((x) => ({ ...x, taste: tasteOf(x.c), s: score(x.c, x.on) + tasteBonus(tasteOf(x.c)) })).sort((a, b) => b.s - a.s);
    const shown = new Set();
    const nextThree = async () => {                              // jedes andere Profil muss den Titel sehen dürfen (404 = nicht freigegeben) und darf ihn noch nicht gesehen haben
      const found = [];
      while (found.length < 3) {
        const batch = ranked.filter((x) => !shown.has(x.c.id)).slice(0, 6);
        if (!batch.length) break;
        const checked = await Promise.all(batch.map(async (x) => {
          shown.add(x.c.id);
          if (!others.length) return { ...x, ok: true, all: !x.c.played };
          const res = await Promise.all(others.map((p) => asProfile(p.id).item(x.c.series_id || x.c.id).then((d) => ({ played: d.played }), () => null)));
          return { ...x, ok: res.every(Boolean), all: !x.c.played && res.every((r) => r && !r.played) };
        }));
        found.push(...checked.filter((x) => x.ok));
      }
      return found.slice(0, 3);
    };
    const first = await nextThree();
    if (!el.isConnected) return;
    show(first, nextThree, times);
  }
  function notice(text) {
    body.replaceChildren(h("h1", {}, "Gerade nichts zu schlagen."), h("p", { class: "hint k-note" }, text),
      h("div", { class: "buttons", "data-nav": "x" }, button("Anders wählen", ask, { icon: "back", primary: true, "data-key": "k-again", "data-autofocus": true })));
    focusFirst();
  }
  function show(list, more, times, heading) {
    if (!list.length) return notice("Für diese Auswahl gibt es nichts, das für alle passt. Lockert Zeit, Stimmung oder Genre-Regeln, oder nehmt ein Profil heraus.");
    const n = names();
    const cardFor = (x, big) => {
      const c = x.c, movie = c.type === "movie", episode = c.type === "episode";
      const trailer = h("span", { class: "k-trailer" });   // Knopf erscheint, sobald klar ist, dass der Server Trailer anbietet
      trailerButton(c.series_id || c.id, { bare: true, "data-key": "k-trailer-" + c.id }).then((b) => b && trailer.replaceWith(b)).catch(() => {});
      return h("article", { class: `k-card${big ? " big" : ""}` },
        picture(c.images.card || c.images.poster, big ? 800 : 480, c.title, "pic"),
        h("h3", {}, c.title), h("p", { class: "hint" }, (c.meta?.length ? c.meta.slice(0, 3) : [c.year]).filter(Boolean).join(" · ")),
        h("ul", { class: "k-why" }, (episode ? episodeReasons(c, cfg.time) : reasons(c, { listNames: x.on, unplayedForAll: x.all, names: n, taste: x.taste?.length ? x.taste.reduce((a, b) => a + b, 0) / x.taste.length : 0 })).map((t) => h("li", {}, t))),
        h("div", { class: "buttons", "data-nav": "x" },
          button(episode ? "Weiterschauen" : movie ? "Starten" : "Ansehen", () => (movie || episode ? play(c.id) : open(c)), { primary: true, icon: "play", "data-key": "k-play-" + c.id, "data-autofocus": big }),
          button("Details", () => open(c), { icon: "info", bare: true, "data-key": "k-info-" + c.id }), trailer,
          button("Merken", async () => { try { await api.flag(c.id, "watchlist", true); toast("Auf Meine Liste gesetzt"); } catch (e) { toast(e.message); } }, { icon: "heart", bare: true, "data-key": "k-keep-" + c.id })));
    };
    const rest = times.filter((t) => t.rest_s != null);
    body.replaceChildren(h("div", { class: "k-head" }, h("div", {}, h("p", { class: "k-kicker" }, `${n.join(" & ")}`), h("h1", {}, heading || (list.length === 1 ? "Ein Vorschlag." : `${list.length} Vorschläge.`))),
        h("div", { class: "buttons", "data-nav": "x" },
          button("Noch drei", async () => { body.replaceChildren(waiting("Einen Moment …")); const next = await more(); if (!el.isConnected) return; show(next, more, times); }, { icon: "restart", "data-key": "k-more" }),
          ...(n.length > 1 && list.length > 1 ? [button("Abstimmen", () => vote(list, more, times), { icon: "check", "data-key": "k-vote" })] : []),
          button("Anders wählen", ask, { icon: "back", "data-key": "k-again" }))),
      h("div", { class: "k-cards" }, list.map((x, i) => cardFor(x, i === 0))),
      ...(n.length > 1 ? [h("p", { class: "hint k-note" }, `Es laufen nur Titel, die alle ${n.length} sehen dürfen.${rest.length ? " Die Länge richtet sich nach der kürzesten Restzeit." : ""} Gezählt wird die Fernsehzeit von ${me.name}.`)] : []));
    focusFirst();
  }
  // Abstimmung reihum: jeder wählt für sich (die Fernbedienung wandert), bei Gleichstand gewinnt der besser bewertete Vorschlag.
  function vote(list, more, times) {
    const voters = names(), votes = [];
    const turn = (i) => {
      if (i >= voters.length) {
        const winner = list.find((x) => x.c.id === tally(votes, list.map((y) => y.c.id)));
        return show([winner], more, times, `Gewählt: ${winner.c.title}`);
      }
      body.replaceChildren(h("p", { class: "k-kicker" }, `Stimme ${i + 1} von ${voters.length}`), h("h1", {}, `${voters[i]}, was möchtest du?`),
        h("div", { class: "k-cards vote", "data-nav": "x" }, list.map((x, k) => h("button", { type: "button", class: "card k-vote", "data-key": "k-v-" + x.c.id, "data-autofocus": k === 0, onclick: () => { votes.push(x.c.id); turn(i + 1); } },
          picture(x.c.images.card || x.c.images.poster, 480, x.c.title, "pic"), h("span", { class: "name" }, x.c.title)))));
      focusFirst();
    };
    turn(0);
  }
  ask();
}
