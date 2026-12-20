// Live-TV: Senderliste mit Kategorien und Suche, Wiedergabe als MPEG-TS (mpegts.js) über das Backend, Hoch/Runter wechselt den Sender.
import { api, session } from "./api.js";
import { backButton, button, h, toast, waiting } from "./ui.js";

let data = null, loadedAt = 0, shown = [];   // `shown`: Sender in der Reihenfolge der zuletzt gezeigten Liste (Zapping)
const state = { category: "", query: "" };

async function channels() {
  if (!data || Date.now() - loadedAt > 30_000) { data = await api.live(); loadedAt = Date.now(); }
  return data;
}

export function liveScreen(navBar, openChannel) {
  const chips = h("div", { class: "chips", "data-nav": "x" }), list = h("div", { class: "channels", "data-nav": "grid" });
  const note = h("p", { class: "muted", style: { padding: "0 var(--safe-x)" } });
  let timer;
  const draw = () => {
    const q = state.query.trim().toLowerCase();
    const found = data.channels.filter((c) => (!state.category || c.categories.includes(state.category)) && (!q || c.name.toLowerCase().includes(q)));
    shown = found.map((c) => c.id);
    list.replaceChildren(...found.map((c) => h("button", { type: "button", class: "channel", "data-key": "k" + c.id, onclick: () => openChannel(c.id) },
      c.logo ? h("img", { src: c.logo, alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : h("span", { class: "no" }, c.number ?? ""),
      h("span", { class: "n" }, c.name))));
    note.textContent = found.length ? "" : data.channels.length ? "Kein Sender passt." : "Noch keine Sender eingerichtet.";
    for (const b of chips.children) b.setAttribute("aria-pressed", String((b.dataset.cat || "") === state.category));
  };
  const input = h("input", { type: "search", placeholder: "Sender suchen", "aria-label": "Sender suchen", autocomplete: "off", "data-key": "q", value: state.query,
    oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => { state.query = e.target.value; draw(); }, 250); } });
  const el = h("section", { class: "screen scroll live favorites" }, navBar("live"), h("div", { class: "head" }, h("h1", {}, "Live-TV")),
    h("div", { class: "searchbar", "data-nav": "y" }, input), chips, note, list);
  const load = async () => {
    const d = await channels();
    chips.replaceChildren(...["", ...d.categories].map((name) => h("button", { type: "button", class: "btn", "data-cat": name, "data-key": "c-" + name,
      onclick: () => { state.category = name; draw(); } }, name || "Alle")));
    draw();
  };
  return { el, load };
}

export function livePlayer(id, { leave, zap }) {
  const video = h("video", { playsinline: true, autoplay: true });
  const title = h("h1"), sub = h("p", { class: "muted" }), msg = h("p", { class: "livemsg", role: "status" });
  const osd = h("div", { class: "osd" }, h("header", {}, h("div", { class: "buttons", "data-nav": "x" }, backButton(leave)), title, sub));
  const screen = h("section", { class: "screen player show" }, video, msg, osd);
  let player = null, hide;
  const poke = () => { screen.classList.add("show"); clearTimeout(hide); hide = setTimeout(() => screen.classList.remove("show"), 4000); };
  const step = (d) => {
    const i = shown.indexOf(id);
    if (i < 0 || shown.length < 2) return false;
    zap(shown[(i + d + shown.length) % shown.length]);
    return true;
  };
  screen.onKey = (e) => {
    poke();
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
    player = mpegts.createPlayer({ type: "mpegts", isLive: true, url: api.liveUrl(id) }, { enableWorker: false, liveBufferLatencyChasing: true, lazyLoad: false });
    player.on(mpegts.Events.ERROR, () => { msg.textContent = "Der Sender liefert gerade kein Bild."; });
    video.addEventListener("playing", () => { msg.textContent = ""; }, { once: true });
    player.attachMediaElement(video);
    player.load();
    player.play().catch(() => { msg.textContent = "Zum Starten antippen."; video.addEventListener("click", () => { video.play(); msg.textContent = ""; }, { once: true }); });
    poke();
  }
  const close = () => { clearTimeout(hide); if (player) { player.destroy(); player = null; } video.removeAttribute("src"); };
  return { screen, open, close };
}
