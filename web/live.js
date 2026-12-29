// Live-TV: Senderliste mit Kategorien und Suche, Wiedergabe als MPEG-TS (mpegts.js) über das Backend, Hoch/Runter wechselt den Sender.
import { api, session } from "./api.js";
import { backButton, button, h, toast, waiting } from "./ui.js";
import { focus, focusFirst } from "./nav.js";

let data = null, loadedAt = 0, shown = [];   // `shown`: Sender in der Reihenfolge der zuletzt gezeigten Liste (Zapping)
const FAV = "\u2605 Favoriten";   // Kennung des Favoriten-Reiters (kein echter Kategoriename)
const state = { category: "", query: "" };

async function channels() {
  if (!data || Date.now() - loadedAt > 30_000) {
    data = await api.live(); loadedAt = Date.now();
    data.skew = typeof data.time === "number" ? data.time * 1000 - Date.now() : 0;   // Serveruhr statt Geräteuhr: Boxen gehen oft falsch
  }
  return data;
}
const nowSec = () => (Date.now() + (data?.skew || 0)) / 1000;

// ---- Zeitangaben (rein, damit sie sich einzeln prüfen lassen) ----------------------
export const clock = (sec) => new Date(sec * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
export const minutes = (m) => (m < 60 ? `${m} Min.` : `${Math.floor(m / 60)} Std.${m % 60 ? ` ${m % 60} Min.` : ""}`);
export function relative(p, now) {
  if (p.start <= now && now < p.stop) return "läuft";
  if (p.stop <= now) return `vor ${minutes(Math.max(1, Math.round((now - p.stop) / 60)))}`;
  return `in ${minutes(Math.max(1, Math.round((p.start - now) / 60)))}`;
}
export const progress = (p, now) => (p ? Math.max(0, Math.min(100, ((now - p.start) / (p.stop - p.start)) * 100)) : 0);
const day = (sec) => new Date(sec * 1000).toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" });
const sameDay = (a, b) => new Date(a * 1000).toDateString() === new Date(b * 1000).toDateString();

// Bild laden und als data:-Adresse liefern (die Seite darf nur eigene Bilder und data: zeigen); `age`: Alter in Sekunden, falls der Server es nennt.
async function fetchImage(url) {
  try {
    const r = await fetch(url);
    if (!r.ok) return null;
    const blob = await r.blob();
    const data = await new Promise((ok, no) => { const f = new FileReader(); f.onload = () => ok(f.result); f.onerror = no; f.readAsDataURL(blob); });
    return { data, age: Number(r.headers.get("x-alter") || 0) };
  } catch { return null; }
}
export const ageText = (age) => (age < 90 ? "" : age < 3600 ? `Standbild von vor ${Math.round(age / 60)} Min.` : `Standbild von vor ${minutes(Math.round(age / 60))}`);

export function liveScreen(navBar, openChannel) {
  const chips = h("div", { class: "chips", "data-nav": "x" }), list = h("div", { class: "channels", "data-nav": "y" });
  const epgBox = h("div", { class: "epg", "data-nav": "y" }), detail = h("div", { class: "epgdetail" });
  const shotImg = h("img", { alt: "" }), shotNote = h("span", { class: "shotnote" }), shot = h("div", { class: "shot", hidden: true }, shotImg, shotNote);
  const previews = new Map();   // Sender -> { zeit, bild } (bild: { data, age } oder null)
  let shotToken = 0;
  // Vorschau: Standbild (nur aus einem Strom, der ohnehin läuft, oder das zuletzt gesicherte), sonst Sendungsbild, sonst Senderlogo.
  const showShot = async (c, p) => {
    if (!c) { shot.hidden = true; return; }
    const token = ++shotToken;
    let hit = previews.get(c.id);
    if (!hit || Date.now() - hit.zeit > 20_000) {
      hit = { zeit: Date.now(), bild: await fetchImage(api.livePreviewUrl(c.id)) };
      previews.set(c.id, hit);
      if (token !== shotToken) return;
    }
    let img = hit.bild, note = img ? ageText(img.age) : "", contain = false;
    if (!img && p?.has_image) { img = await fetchImage(api.liveProgrammeImageUrl(c.id, p.start)); if (token !== shotToken) return; }
    if (!img && c.logo) { img = { data: c.logo }; contain = true; }
    shot.hidden = !img;
    shot.classList.toggle("logo", contain);
    if (img) { shotImg.src = img.data; shotNote.textContent = note; }
  };
  const favBtn = h("button", { type: "button", class: "btn", "data-key": "fav", hidden: true, onclick: async () => {
    const c = rows.get(selected)?.c;
    if (!c) return;
    const on = !c.favorite;
    try { await api.liveFavorite(c.id, on); } catch (e) { return toast(e.message); }
    c.favorite = on; rows.get(c.id).star.hidden = !on; paintFav(c);
    if (state.category === FAV && !on) { draw(); focusFirst(); }
  } });
  const paintFav = (c) => { favBtn.hidden = !c; if (c) favBtn.textContent = c.favorite ? "\u2605 Aus Favoriten entfernen" : "\u2606 Zu Favoriten"; };
  const note = h("p", { class: "muted", style: { padding: "0 var(--safe-x)" } });
  const rows = new Map(), epgCache = new Map();   // Sender-Kennung -> Zeile bzw. { zeit, programm }
  let timer, selected = "", epgTimer, ticker, refreshing = false;

  const paint = (c) => {
    const r = rows.get(c.id);
    if (!r) return;
    r.now.textContent = c.now?.title ?? "";
    r.bar.style.width = `${progress(c.now, nowSec())}%`;
    r.bar.parentElement.hidden = !c.now;
  };
  const tick = async () => {
    if (!data) return;
    data.channels.forEach(paint);
    const t = nowSec();
    if (!refreshing && data.channels.some((c) => c.now && c.now.stop <= t)) {   // Sendung vorbei: Liste neu holen
      refreshing = true;
      try {
        loadedAt = 0;
        const fresh = await channels();
        for (const c of fresh.channels) { const old = rows.get(c.id)?.c; if (old) Object.assign(old, { now: c.now, next: c.next }); }
        data.channels.forEach(paint);
        if (selected) epgCache.delete(selected), showEpg(selected);
      } catch { /* beim nächsten Takt wieder */ } finally { refreshing = false; }
    }
  };

  const showDetail = (p, c) => {
    showShot(c, p); paintFav(c);
    detail.replaceChildren(
      h("p", { class: "muted" }, c ? `${c.number ? c.number + "  " : ""}${c.name}` : ""),
      h("h2", {}, p?.title ?? "Keine Programmdaten"),
      p ? h("p", { class: "muted" }, `${sameDay(p.start, nowSec()) ? "" : day(p.start) + " "}${clock(p.start)}–${clock(p.stop)} · ${minutes(Math.round((p.stop - p.start) / 60))}`) : null,
      p ? h("p", { class: "desc" }, p.description || "Keine Beschreibung.") : null,
      p?.catchup && p.stop <= nowSec() ? h("p", { class: "muted" }, "Im Archiv: OK spielt die Sendung von vorn (ohne Spulen).") : null);
  };
  async function showEpg(id) {
    const c = rows.get(id)?.c, hit = epgCache.get(id);
    let list_ = hit && Date.now() - hit.zeit < 60_000 ? hit.programm : null;
    if (!list_) {
      epgBox.replaceChildren(h("p", { class: "muted" }, "Programm wird geladen …"));
      try { list_ = (await api.liveEpg(id)).programmes; epgCache.set(id, { zeit: Date.now(), programm: list_ }); } catch { list_ = null; }
      if (id !== selected) return;   // inzwischen anderer Sender markiert
    }
    if (!list_?.length) {
      epgBox.replaceChildren(h("p", { class: "muted" }, list_ ? "Für diesen Sender gibt es kein Programm." : "Programm nicht erreichbar."));
      return showDetail(null, c);
    }
    const t = nowSec();
    let current = null, lastDay = null;
    const nodes = [];
    for (const p of list_) {
      const d = new Date(p.start * 1000).toDateString();
      if (d !== lastDay && !sameDay(p.start, t)) nodes.push(h("p", { class: "epgday" }, day(p.start)));
      lastDay = d;
      const running = p.start <= t && t < p.stop;
      const b = h("button", { type: "button", class: `prog${running ? " now" : ""}${p.stop <= t ? " past" : ""}`, "data-key": `p${id}-${p.start}`,
        onfocus: () => showDetail(p, c), onclick: () => { if (running) openChannel(id); else if (p.catchup) openChannel(id, p.start); } },
        h("span", { class: "time" }, `${clock(p.start)}–${clock(p.stop)}`), h("span", { class: "rel" }, relative(p, t) + (p.catchup && !running ? " · Archiv" : "")), h("span", { class: "t" }, p.title));
      if (running) current = b;
      nodes.push(b);
    }
    epgBox.replaceChildren(...nodes);
    showDetail(list_.find((p) => p.start <= t && t < p.stop) ?? list_.find((p) => p.start > t) ?? list_[0], c);
    if (current) epgBox.scrollTop = Math.max(0, current.offsetTop - epgBox.offsetTop - 60);
  }
  const select = (id) => {
    if (id === selected) return;
    selected = id;
    clearTimeout(epgTimer);
    epgTimer = setTimeout(() => showEpg(id), 200);   // beim Durchblättern nicht jeden Sender abfragen
  };
  list.addEventListener("focusin", (e) => { const b = e.target.closest(".channel"); if (b) select(b.dataset.id); });

  const draw = () => {
    const q = state.query.trim().toLowerCase();
    const found = data.channels.filter((c) => (!state.category || (state.category === FAV ? c.favorite : c.categories.includes(state.category))) && (!q || c.name.toLowerCase().includes(q)));
    shown = found.map((c) => c.id);
    rows.clear();
    list.replaceChildren(...found.map((c) => {
      const now = h("small", { class: "now" }), bar = h("i"), star = h("span", { class: "star", hidden: !c.favorite, "aria-label": "Favorit" }, "\u2605"), r = { c, now, bar, star };
      rows.set(c.id, r);
      return h("button", { type: "button", class: "channel", "data-key": "k" + c.id, "data-id": c.id, onclick: () => openChannel(c.id) },
        c.logo ? h("img", { src: c.logo, alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : h("span", { class: "no" }, c.number ?? ""),
        h("span", { class: "n" }, h("b", {}, c.name), now, h("span", { class: "nowbar" }, bar)), star);
    }));
    found.forEach(paint);
    note.textContent = found.length ? "" : state.category === FAV ? "Noch keine Favoriten: Sender markieren und „Zu Favoriten“ wählen." : data.channels.length ? "Kein Sender passt." : "Noch keine Sender eingerichtet.";
    for (const b of chips.children) b.setAttribute("aria-pressed", String((b.dataset.cat || "") === state.category));
    if (found.length && !rows.has(selected)) { selected = ""; select(found[0].id); }
    if (!found.length) { epgBox.replaceChildren(); detail.replaceChildren(); }
  };
  const input = h("input", { type: "search", placeholder: "Sender suchen", "aria-label": "Sender suchen", autocomplete: "off", "data-key": "q", value: state.query,
    oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => { state.query = e.target.value; draw(); }, 250); } });
  const slotsEl = h("p", { class: "muted slots", role: "status", hidden: true });
  const el = h("section", { class: "screen scroll live favorites" }, navBar("live"), h("div", { class: "head" }, h("h1", {}, "Live-TV"), slotsEl),
    h("div", { class: "searchbar", "data-nav": "y" }, input), chips, note, h("div", { class: "livegrid" }, list, epgBox, h("div", { class: "liveside" }, shot, favBtn, detail)));
  // Rechts springt von der Senderliste ins Programm, links zurück.
  el.onKey = (e) => {
    const inList = list.contains(document.activeElement), inEpg = epgBox.contains(document.activeElement);
    if (e.key === "ArrowRight" && inList) { const t = epgBox.querySelector(".now") || epgBox.querySelector(".prog"); if (t) { focus(t); return true; } }
    if (e.key === "ArrowLeft" && inEpg) { focus(rows.get(selected) ? list.querySelector(`[data-id="${CSS.escape(selected)}"]`) : list.querySelector(".channel")); return true; }
    return false;
  };
  const load = async () => {
    const d = await channels();
    if (d.slots) {     // belegte Anbieter-Plätze, wie der Medienlotse sie zählt
      slotsEl.hidden = false; slotsEl.classList.toggle("full", !d.slots.free);
      slotsEl.textContent = "Anbieter: " + d.slots.text + (d.slots.free ? "" : ". Wer jetzt einen weiteren Sender öffnet, braucht freie Plätze.");
    }
    chips.replaceChildren(...["", FAV, ...d.categories].map((name) => h("button", { type: "button", class: "btn", "data-cat": name, "data-key": "c-" + name,
      onclick: () => { state.category = name; draw(); } }, name || "Alle")));
    draw();
    ticker = setInterval(tick, 20_000);
  };
  const close = () => { clearInterval(ticker); clearTimeout(epgTimer); clearTimeout(timer); };
  return { el, load, close };
}

export function livePlayer(id, { leave, zap, start }) {   // `start`: Beginn einer Sendung aus dem Archiv (Catchup), sonst live
  const video = h("video", { playsinline: true, autoplay: true });
  const title = h("h1"), sub = h("p", { class: "muted" }), msg = h("p", { class: "livemsg", role: "status" });
  const streamBtn = button("Stream wählen", () => openStreams(), { icon: "versions", bare: true, hidden: true, style: { display: "none" } });
  const osd = h("div", { class: "osd" }, h("header", {}, h("div", { class: "buttons", "data-nav": "x" }, backButton(leave), streamBtn), title, sub));
  const overlay = h("div"), numBox = h("div", { class: "livenum", "aria-live": "polite" }), wait = h("div", { class: "livewait", hidden: true }, h("i"));
  const screen = h("section", { class: "screen player show" }, video, msg, wait, numBox, osd, overlay);
  let player = null, hide;
  const poke = () => { screen.classList.add("show"); clearTimeout(hide); hide = setTimeout(() => screen.classList.remove("show"), 4000); };
  const step = (d) => {
    const i = shown.indexOf(id);
    if (start || i < 0 || shown.length < 2) return false;
    zap(shown[(i + d + shown.length) % shown.length]);
    return true;
  };
  // ---- Sender per Zifferneingabe: 1–4 Ziffern, nach kurzer Pause (oder OK) wird umgeschaltet --------------
  let num = "", numTimer;
  const goNumber = () => {
    clearTimeout(numTimer);
    const n = Number(num); num = ""; numBox.textContent = "";
    const c = data?.channels.find((x) => x.number === n);
    if (!c) return toast(`Kein Sender ${n}`);
    if (c.id !== id) zap(c.id);
  };
  const digit = (d) => { num = (num + d).slice(-4); numBox.textContent = num; clearTimeout(numTimer); numTimer = setTimeout(goNumber, 1600); };
  // ---- Wartehinweis: Wenn das Bild fehlt, erklärt der Player, was gerade passiert (Wechsel der Quelle, Wartezeit) ----------------
  let waitSince = 0, watch = null;
  const stalled = (on) => {
    if (on && !waitSince) waitSince = Date.now();
    if (!on) { waitSince = 0; wait.hidden = true; }
  };
  const hint = async () => {
    if (!waitSince || Date.now() - waitSince < 2500) return;
    const s = await api.liveStreams(id).catch(() => null);
    if (!waitSince) return;
    const sec = Math.round((Date.now() - waitSince) / 1000), st = s?.status;
    let text = `${start ? "Sendung" : "Sender"} lädt … ${sec} s`;
    if (st?.state === "wechselt") text = `Sender hakt${st.reason ? ` (${st.reason})` : ""} – es geht gleich weiter, wechsle die Quelle … ${sec} s`;
    else if (st?.state === "wartet") text = `Gerade liefert keine Quelle – ich versuche es weiter … ${sec} s`;
    else if (st?.alternatives?.length && sec > 12) text = `Sender lädt langsam … ${sec} s. Falls es nicht besser wird: „Stream wählen“ (Alternative: ${st.alternatives[0]})`;
    msg.textContent = text;
    wait.hidden = false; wait.firstChild.style.width = `${Math.min(100, (sec / 15) * 100)}%`;
    poke();
  };
  // ---- Stream wählen: die Alternativen des zusammengefassten Senders -----------------
  let streams = null, opener = null;
  async function loadStreams() {
    streams = await api.liveStreams(id).catch(() => null);
    const many = !!streams && streams.streams.length > 1;
    streamBtn.hidden = !many; streamBtn.style.display = many ? "" : "none";
  }
  async function openStreams() {
    await loadStreams();
    if (!streams || streams.streams.length < 2) return;
    opener = streamBtn;
    const pick = async (s) => {
      closeStreams();
      if (s.id === streams.current) return;
      msg.textContent = "Stream wird gewechselt …";
      try { await api.liveSelect(id, s.id); } catch (e) { msg.textContent = ""; return toast(e.message); }
      setTimeout(() => { if (msg.textContent === "Stream wird gewechselt …") msg.textContent = ""; }, 6000);
      setTimeout(loadStreams, 3000);
    };
    overlay.replaceChildren(h("div", { class: "menu scroll", "data-modal": true, "data-nav": "y" }, h("h2", {}, "Stream"),
      ...streams.streams.map((s) => button(s.disturbed ? `${s.label} – zuletzt gestört` : s.label, () => pick(s),
        { "aria-pressed": String(s.id === streams.current), "data-autofocus": s.id === streams.current, class: "btn" })),
      h("p", { class: "muted", style: { marginTop: ".8rem" } }, "Gilt für alle, die diesen Sender gerade sehen.")));
    focusFirst(); poke();
  }
  function closeStreams() { overlay.replaceChildren(); focus(opener || streamBtn); poke(); }
  screen.onKey = (e) => {
    poke();
    if (overlay.firstChild) return ["Escape", "Backspace", "GoBack", "BrowserBack"].includes(e.key) ? (closeStreams(), true) : false;
    if (!start && /^[0-9]$/.test(e.key)) { digit(e.key); return true; }
    if (num && e.key === "Enter") { goNumber(); return true; }   // Menü offen: Hoch/Runter wählen dort, nicht den Sender
    if (["ArrowUp", "ChannelUp", "PageUp"].includes(e.key)) return step(-1) || true;
    if (["ArrowDown", "ChannelDown", "PageDown"].includes(e.key)) return step(1) || true;
    return false;
  };
  screen.addEventListener("pointermove", poke);
  async function open() {
    const d = await channels().catch((e) => { msg.textContent = e.message; return null; });
    const c = d?.channels.find((x) => x.id === id);
    if (!c) { msg.textContent ||= "Sender nicht gefunden"; return; }
    if (!shown.includes(id)) shown = d.channels.map((x) => x.id);
    title.textContent = `${c.number ? c.number + "  " : ""}${c.name}`;
    sub.textContent = c.categories.join(" · ");
    if (!window.mpegts || !mpegts.isSupported()) { msg.textContent = "Dieser Browser kann Live-TV nicht abspielen."; return; }
    msg.textContent = "Sender wird geöffnet …";
    player = mpegts.createPlayer({ type: "mpegts", isLive: true, url: start ? api.liveCatchupUrl(id, start) : api.liveUrl(id) },
      { enableWorker: false, liveBufferLatencyChasing: !start, lazyLoad: false });
    player.on(mpegts.Events.ERROR, () => { stalled(false); msg.textContent = start ? "Die Sendung ist im Archiv gerade nicht abrufbar (vielleicht ist kein Anbieterplatz frei)." : "Der Sender liefert gerade kein Bild."; });
    video.addEventListener("playing", () => { msg.textContent = ""; stalled(false); });
    for (const ev of ["waiting", "stalled"]) video.addEventListener(ev, () => stalled(true));
    stalled(true); watch = setInterval(hint, 2000);
    if (start) {
      api.liveEpg(id).then((e) => { const p = e.programmes.find((x) => x.start === start); if (p) sub.textContent = `Archiv: ${p.title} · ${clock(p.start)}–${clock(p.stop)}`; }).catch(() => {});
      sub.textContent = "Archiv";
    } else loadStreams();
    player.attachMediaElement(video);
    player.load();
    player.play().catch(() => { msg.textContent = "Zum Starten antippen."; video.addEventListener("click", () => { video.play(); msg.textContent = ""; }, { once: true }); });
    poke();
  }
  const close = () => { clearTimeout(hide); clearTimeout(numTimer); clearInterval(watch); if (player) { player.destroy(); player = null; } video.removeAttribute("src"); };
  return { screen, open, close };
}
