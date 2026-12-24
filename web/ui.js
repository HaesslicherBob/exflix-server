// Bausteine: DOM-Helfer, Karten, Zeilen.
import { icon } from "./icons.js";
import { focus, focusFirst } from "./nav.js";

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat().filter((c) => c != null && c !== false));
  return el;
}

export const sized = (path, w) => `${path}&w=${w}`;

export function picture(path, w, fallback, cls = "pic") {
  const text = () => h("span", { class: "fallback" }, fallback);
  const box = h("span", { class: cls });
  if (!path) box.append(text());
  else {
    const img = h("img", { loading: "lazy", decoding: "async", alt: "" });
    img.onerror = () => img.replaceWith(text());
    img.onload = () => img.classList.toggle("hoch", img.naturalHeight > img.naturalWidth * 1.1);   // Hochkantbild in Breitbildfläche: nicht zuschneiden
    img.src = sized(path, w);
    box.append(img);
  }
  return box;
}

// Knopf mit Symbol (`icon`) und Text. `bare`: nur Symbol, der Text erscheint als Hinweis bei Fokus und Maus.
export function button(text, onclick, props = {}) {
  const { primary, icon: name, bare, ...rest } = props;
  const el = h("button", { type: "button", class: `btn${primary ? " primary" : ""}${bare ? " bare" : ""}`, onclick, ...rest });
  relabel(el, text, name);
  return el;
}
export function relabel(el, text, name) {
  if (el.classList.contains("bare")) {
    if (el.getAttribute("aria-label") === text) return;
    el.setAttribute("aria-label", text);
    return el.replaceChildren(icon(name));
  }
  const svg = name ? icon(name) : el.querySelector(".icon");
  el.replaceChildren(...(svg ? [svg] : []), ...(Array.isArray(text) ? text : [h("span", { class: "label" }, text)]));
}

export const backButton = (onclick) => button("Zurück", onclick, { icon: "back", "data-key": "back" });

// ---- Vollbild: die ganze Seite, damit es beim Wechsel zur nächsten Folge bleibt ----
export const fullscreen = {
  get on() { return !!document.fullscreenElement; },
  async set(on) {
    try {
      if (on && !this.on) await document.documentElement.requestFullscreen({ navigationUI: "hide" });
      if (!on && this.on) await document.exitFullscreen();
    } catch { toast("Vollbild ist hier nicht möglich"); }
  },
  toggle() { return this.set(!this.on); },
  button() {
    if (!document.fullscreenEnabled) return null;
    const look = () => [this.on ? "Vollbild beenden" : "Vollbild", this.on ? "window" : "full"];
    const el = button(look()[0], () => this.toggle(), { icon: look()[1], bare: true, "data-key": "full" });
    el.classList.add("full");
    el.repaint = () => relabel(el, ...look());
    return el;
  },
};
document.addEventListener("fullscreenchange", () => document.querySelectorAll(".btn.full").forEach((b) => b.repaint()));

// Zweitaktion einer Karte: Rechtsklick, langes Drücken oder Entf-Taste.
function onMenu(el, onmenu) {
  let timer, fired = false;
  const fire = () => { fired = true; onmenu(el); };
  el.addEventListener("contextmenu", (e) => { e.preventDefault(); fire(); });
  el.addEventListener("pointerdown", () => { fired = false; timer = setTimeout(fire, 600); });
  for (const t of ["pointerup", "pointerleave", "pointercancel"]) el.addEventListener(t, () => clearTimeout(timer));
  el.addEventListener("click", (e) => { if (fired) { e.stopImmediatePropagation(); e.preventDefault(); fired = false; } }, true);
  el.addEventListener("keydown", (e) => { if (e.key === "Delete") { e.preventDefault(); fire(); } });
}

export function card(c, { onclick, onfocus, onmenu, long = false } = {}) {
  const pic = picture(c.images.card, 400, c.title);
  if (c.progress) pic.append(h("span", { class: "bar" }, h("i", { style: { width: `${c.progress * 100}%` } })));
  const badge = c.badge || (c.played && c.progress == null && "Gesehen");
  if (badge) pic.append(h("span", { class: "seen" }, badge));
  const sub = long ? c.overview || "" : c.subtitle || c.progress_text;
  const el = h("button", { type: "button", class: "card", "data-key": c.id, onclick, onfocus }, pic,
    h("span", { class: "name" }, c.title), sub != null && h("span", { class: "sub" }, sub));
  if (onmenu) onMenu(el, onmenu);
  return el;
}

export function poster(c, onclick) {
  const pic = picture(c.images.poster || c.images.card, 300, c.title);
  if (c.progress) pic.append(h("span", { class: "bar" }, h("i", { style: { width: `${c.progress * 100}%` } })));
  const badge = c.badge || (c.played && c.progress == null && "Gesehen");
  if (badge) pic.append(h("span", { class: "seen" }, badge));
  return h("button", { type: "button", class: "card poster", "data-key": c.id, onclick }, pic,
    h("span", { class: "name" }, c.title), h("span", { class: "sub" }, c.meta.join(" · ")));
}

export function row(title, cards, cls = "") {
  return h("section", { class: `row ${cls}`, "data-block": true }, title && h("h2", {}, title),
    h("div", { class: "track", "data-nav": "x" }, cards));
}

export function person(p, onclick) {
  return h("button", { type: "button", class: "card person", "data-key": p.id, onclick },
    picture(p.image, 200, p.name.slice(0, 1)), h("span", { class: "name" }, p.name),
    p.role && h("span", { class: "sub" }, p.role));
}

export const title = (c) => {
  if (!c.images.logo) return h("h1", {}, c.title);
  const img = h("img", { class: "logo", alt: c.title, src: sized(c.images.logo, 600) });
  img.onerror = () => img.replaceWith(h("h1", {}, c.title));
  return h("h1", {}, img);
};
export const meta = (parts) => h("p", { class: "meta" }, parts.map((t) => h("span", {}, t)));

// `share` (0 bis 1) zeigt zusätzlich einen Fortschrittsbalken, z. B. Versuche beim Neuaufbau oder Puffer beim Stocken.
export const waiting = (text, share) => h("div", { class: "center wait", style: { height: "100%" } },
  h("div", { class: "spinner" }), h("p", {}, text), share == null ? "" : bar(share));

export const bar = (share) => h("div", { class: "bar", role: "progressbar", "aria-valuenow": Math.round(share * 100) },
  h("i", { style: { width: `${Math.round(Math.min(1, Math.max(0, share)) * 100)}%` } }));

let toastTimer;
export function toast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  el.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("on"), 4000);
}

export function clock(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const two = (n) => String(n).padStart(2, "0");
  const hours = Math.floor(s / 3600);
  return (hours ? `${hours}:${two(Math.floor(s / 60) % 60)}` : `${Math.floor(s / 60)}`) + `:${two(s % 60)}`;
}

// Seitliches Menü über einer Seite (Fokus bleibt darin, Zurück schließt). `host` ist die Seite, `back` der Knopf, der danach den Fokus bekommt.
const BACK_KEYS = ["Escape", "Backspace", "GoBack", "BrowserBack"];
export function drawer(host, title, parts, back) {
  let box = null;
  const before = host.onKey;
  const close = () => { box?.remove(); box = null; host.onKey = before; if (back?.isConnected) focus(back); };
  const show = (heading, content) => {
    box?.remove();
    box = h("aside", { class: "drawer fixed", "data-modal": true, "aria-label": heading }, h("h2", {}, heading), h("div", { class: "list scroll", "data-nav": "y" }, content));
    host.append(box);
    host.onKey = (e) => {
      if (!BACK_KEYS.includes(e.key) || (e.key === "Backspace" && e.target.tagName === "INPUT" && e.target.value)) return false;
      close();
      return true;
    };
    focusFirst();
  };
  show(title, parts);
  return { close, show };
}
