// „Entdecken“: Das System lernt den Geschmack. Zwei Wege:
//  - Wischen: eine Karte mit Beschreibung, „Interessiert mich“ oder „Kein Interesse“ (Pfeiltasten oder Finger)
//  - Zwei zur Wahl: zwei Titel nebeneinander, der mit dem größeren Interesse gewinnt
// Dazu „Wie war …?“ für zu Ende gesehene Titel. Alles Rechnen macht der Server (/taste); hier wird nur gefragt und angezeigt.
import { session } from "./api.js";
import { button, h, picture, toast, waiting } from "./ui.js";
import { focusFirst } from "./nav.js";
import { KIND_CHOICES, MODES, keyAnswer, learnedText, progressText, swipeAnswer } from "./entdecken-logik.js";

const KEY = "kino.entdecken";
const load = () => { try { return { mode: "swipe", kind: "all", ...JSON.parse(localStorage.getItem(KEY)) }; } catch { return { mode: "swipe", kind: "all" }; } };
const save = (c) => { try { localStorage.setItem(KEY, JSON.stringify(c)); } catch { /* gesperrter Speicher */ } };
const pid = () => session.profile.id;
const call = (path, method, body) => fetch("/api/v1" + path, { method, headers: { "X-Exflix": "1", "Content-Type": "application/json" }, body: body && JSON.stringify(body) })
  .then(async (r) => { const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Der Server meldet einen Fehler"); return d; });
export const taste = {
  state: () => call(`/taste?profile_id=${pid()}`),
  swipe: (kind, exclude) => call(`/taste/swipe?profile_id=${pid()}&kind=${kind}&count=6&exclude=${exclude.join(",")}`),
  duel: (kind, exclude) => call(`/taste/duel?profile_id=${pid()}&kind=${kind}&exclude=${exclude.join(",")}`),
  answer: (id, answer, source) => call("/taste/answer", "POST", { profile_id: pid(), id, answer, source }),
  pick: (a, b, pick) => call("/taste/duel", "POST", { profile_id: pid(), a, b, pick }),
  scores: (id, ids) => call("/taste/scores", "POST", { profile_id: id, ids }),
  forget: () => call(`/taste?profile_id=${pid()}`, "DELETE"),
};

const info = (c) => [c.meta.join(" · "), c.genres.join(", ")].filter(Boolean);

function face(c, cls = "") {
  return h("div", { class: `d-card ${cls}` }, picture(c.images.card || c.images.backdrop || c.images.poster, 800, c.title, "pic"),
    h("div", { class: "d-text" }, h("h2", {}, c.title), ...info(c).map((t) => h("p", { class: "d-meta" }, t)), h("p", { class: "d-over" }, c.overview || "Keine Beschreibung.")));
}

export async function discoverScreen({ fresh, mount, navBar, open, refocus }) {
  const cfg = load();
  const state = { s: null };
  const queue = [], shown = [];
  let duel = null, busy = false, ended = false;
  const stage = h("div", { class: "d-stage" });
  const bar = h("div", { class: "d-bar" });
  const learned = h("div", { class: "d-learned", "data-block": true });
  const rate = h("div", { class: "d-rate" });
  const head = h("div", { class: "d-head" }, h("h1", {}, "Entdecken"), bar);
  const el = h("section", { class: "screen discover scroll", "data-align": "start" }, navBar("discover"), h("div", { class: "d-all", "data-block": true }, head, rate, stage), learned);
  mount("discover", el);

  const paintState = () => {
    bar.replaceChildren(h("p", { class: "muted" }, progressText(state.s)));
    learned.replaceChildren(...learnedText(state.s).map((t) => h("p", {}, t)),
      state.s && state.s.known ? button("Gelernten Geschmack zurücksetzen", resetAsk, { icon: "restart", "data-key": "d-reset" }) : null);
    rate.replaceChildren(...(state.s?.to_rate || []).slice(0, 3).map((c) => h("div", { class: "d-rateitem", "data-nav": "x" },
      h("span", {}, `Wie war „${c.title}“?`),
      button("Super", () => rated(c, "love"), { icon: "heart", "data-key": "r-love-" + c.id }),
      button("Gut", () => rated(c, "like"), { icon: "check", "data-key": "r-like-" + c.id }),
      button("Nicht gut", () => rated(c, "dislike"), { icon: "close", "data-key": "r-bad-" + c.id }))));
  };
  const resetAsk = (e) => {
    const b = e.currentTarget;
    if (b.dataset.sure) { return taste.forget().then((s) => { state.s = s; queue.length = 0; shown.length = 0; paintState(); next(); toast("Geschmack vergessen"); }).catch((x) => toast(x.message)); }
    b.dataset.sure = "1";
    b.querySelector(".label").textContent = "Wirklich alles vergessen? Nochmal drücken";
  };
  async function rated(c, answer) {
    try { state.s = await taste.answer(c.id, answer, "bewertung"); paintState(); toast("Gemerkt"); focusFirst(); } catch (e) { toast(e.message); }
  }

  const controls = () => {
    const kinds = h("div", { class: "d-chips", "data-nav": "x" }, ...MODES.map(([id, label]) => button(label, () => { cfg.mode = id; save(cfg); queue.length = 0; duel = null; start(); }, { "aria-pressed": String(cfg.mode === id), "data-key": "d-mode-" + id })),
      ...KIND_CHOICES.map(([id, label]) => button(label, () => { cfg.kind = id; save(cfg); queue.length = 0; duel = null; start(); }, { "aria-pressed": String(cfg.kind === id), "data-key": "d-kind-" + id })));
    return kinds;
  };

  async function fill() {
    if (cfg.mode === "duel") {
      const r = await taste.duel(cfg.kind, shown.slice(-40));
      state.s = r.state;
      duel = r.a ? [r.a, r.b] : null;
      if (!duel) ended = true, state.msg = r.message;
      return;
    }
    if (queue.length > 2) return;
    const r = await taste.swipe(cfg.kind, [...queue.map((c) => c.id), ...shown.slice(-40)]);
    state.s = r.state;
    queue.push(...r.items);
    if (!queue.length) ended = true, state.msg = r.message;
  }

  async function start() {
    ended = false; state.msg = "";
    stage.replaceChildren(waiting(""));
    try { await fill(); } catch (e) { stage.replaceChildren(h("p", { class: "note" }, e.message)); return; }
    paintState();
    draw();
  }
  const next = () => start();

  function draw() {
    stage.replaceChildren(controls());
    if (ended) { stage.append(h("p", { class: "note" }, state.msg || "Das war alles für den Moment.")); return refocus(); }
    cfg.mode === "duel" ? drawDuel() : drawSwipe();
    refocus();
  }

  function drawSwipe() {
    const c = queue[0];
    const card = face(c, "swipe");
    card.setAttribute("tabindex", "-1");
    attachDrag(card, (a) => answer(a));
    const row = h("div", { class: "buttons d-actions", "data-nav": "x" },
      button("Kein Interesse", () => answer("dislike"), { icon: "close", "data-key": "d-no" }),
      button("Später", () => answer("skip"), { icon: "next", "data-key": "d-skip" }),
      button("Interessiert mich", () => answer("like"), { icon: "heart", primary: true, "data-key": "d-yes", "data-autofocus": true }),
      button("Liebe ich", () => answer("love"), { icon: "heart", "data-key": "d-love" }),
      button("Details", () => open(c), { icon: "info", "data-key": "d-open" }));
    stage.append(card, row, h("p", { class: "muted d-keys" }, "Pfeiltasten: ← kein Interesse · → interessiert · ↑ liebe ich · ↓ später. Auf dem Handy: wischen."));
  }

  function drawDuel() {
    const [a, b] = duel;
    const pick = (c, which) => h("button", { type: "button", class: "d-pick", "data-key": "d-pick-" + which, onclick: () => answer(which), "data-autofocus": which === "a" ? true : null }, face(c, "duel"));
    stage.append(h("p", { class: "d-ask" }, "Was weckt mehr Interesse?"), h("div", { class: "d-duel", "data-nav": "x" }, pick(a, "a"), pick(b, "b")),
      h("div", { class: "buttons d-actions", "data-nav": "x" },
        button("Beide gern", () => answer("both"), { icon: "heart", "data-key": "d-both" }),
        button("Keins von beiden", () => answer("none"), { icon: "close", "data-key": "d-none" }),
        button("Details links", () => open(a), { icon: "info", "data-key": "d-open-a" }), button("Details rechts", () => open(b), { icon: "info", "data-key": "d-open-b" })));
  }

  async function answer(a) {
    if (busy) return;
    busy = true;
    try {
      if (cfg.mode === "duel") {
        const [x, y] = duel;
        shown.push(x.id, y.id);
        state.s = await taste.pick(x.id, y.id, a);
        duel = null;
      } else {
        const c = queue.shift();
        shown.push(c.id);
        if (a !== "skip") state.s = await taste.answer(c.id, a, "swipe");
      }
      await fill();
      paintState();
      draw();
    } catch (e) { toast(e.message); }
    busy = false;
  }

  // Wischen mit dem Finger oder der Maus: Karte folgt dem Zeiger, ab einer Strecke zählt es als Antwort.
  function attachDrag(card, done) {
    let x0 = 0, y0 = 0, drag = false;
    card.addEventListener("pointerdown", (e) => { if (e.target.closest("button")) return; drag = true; x0 = e.clientX; y0 = e.clientY; card.setPointerCapture(e.pointerId); card.style.transition = "none"; });
    card.addEventListener("pointermove", (e) => { if (!drag) return; const dx = e.clientX - x0, dy = Math.min(0, e.clientY - y0); card.style.transform = `translate(${dx}px, ${dy}px) rotate(${dx / 30}deg)`; card.dataset.hint = swipeAnswer(dx, dy) || ""; });
    const end = (e) => {
      if (!drag) return;
      drag = false;
      card.style.transition = "";
      const a = swipeAnswer(e.clientX - x0, e.clientY - y0);
      card.style.transform = "";
      card.dataset.hint = "";
      if (a) done(a);
    };
    card.addEventListener("pointerup", end);
    card.addEventListener("pointercancel", () => { drag = false; card.style.transform = ""; card.dataset.hint = ""; });
  }

  el.onKey = (e) => {
    if (e.target.tagName === "INPUT" || e.target.closest?.("[data-modal]")) return false;
    const a = keyAnswer(cfg.mode, e.key);
    if (!a || ended || busy) return false;
    // Pfeile gehören der Antwort, solange keine Knopfzeile fokussiert ist, die sie braucht (Umschalter oben)
    if (e.target.closest?.(".d-chips")) return false;
    answer(a);
    return true;
  };

  try {
    state.s = await taste.state();
  } catch (e) {
    if (!fresh()) return;
    stage.replaceChildren(h("p", { class: "note" }, e.message));
    return;
  }
  if (!fresh()) return;
  paintState();
  await start();
}
