// Bausteine: DOM-Helfer, Karten, Zeilen.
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
    img.src = sized(path, w);
    box.append(img);
  }
  return box;
}

export function button(label, onclick, props = {}) {
  const { primary, ...rest } = props;
  return h("button", { type: "button", class: primary ? "btn primary" : "btn", onclick, ...rest }, label);
}

export const backButton = (onclick) => button([h("span", { class: "arrow" }), "Zurück"], onclick, { "data-key": "back" });

export function card(c, { onclick, onfocus, long = false } = {}) {
  const pic = picture(c.images.card, 400, c.title);
  if (c.progress != null) pic.append(h("span", { class: "bar" }, h("i", { style: { width: `${c.progress * 100}%` } })));
  if (c.played) pic.append(h("span", { class: "seen" }, "Gesehen"));
  const sub = long ? c.overview || "" : c.subtitle || c.progress_text;
  return h("button", { type: "button", class: "card", "data-key": c.id, onclick, onfocus }, pic,
    h("span", { class: "name" }, c.title), sub != null && h("span", { class: "sub" }, sub));
}

export function poster(c, onclick) {
  const pic = picture(c.images.poster || c.images.card, 300, c.title);
  if (c.progress != null) pic.append(h("span", { class: "bar" }, h("i", { style: { width: `${c.progress * 100}%` } })));
  if (c.played) pic.append(h("span", { class: "seen" }, "Gesehen"));
  return h("button", { type: "button", class: "card poster", "data-key": c.id, onclick }, pic,
    h("span", { class: "name" }, c.title), h("span", { class: "sub" }, c.meta.join(" · ")));
}

export function row(title, cards, cls = "") {
  return h("section", { class: `row ${cls}`, "data-block": true }, title && h("h2", {}, title),
    h("div", { class: "track", "data-nav": "x" }, cards));
}

export function person(p) {
  return h("button", { type: "button", class: "card person", "data-key": p.id },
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

export const waiting = (text) => h("div", { class: "center wait", style: { height: "100%" } },
  h("div", { class: "spinner" }), h("p", {}, text));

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
