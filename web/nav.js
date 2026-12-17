// Fokusnavigation per Fernbedienung (Regeln: SCREENS.md).
// Jede Gruppe trägt data-nav="x" (Zeile), "y" (Liste) oder "grid" (Raster).
// Hoch/Runter wechselt zur nächsten Gruppe und dort auf das zuletzt fokussierte Element.
const FOCUSABLE = "button:not([disabled]), input";
const DIRS = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
const last = new WeakMap();
let root = document.body;
let onBack = () => {};

export const setRoot = (el) => { root = el; };
export const setBack = (fn) => { onBack = fn; };

const scope = () => root.querySelector("[data-modal]") || root;
const items = (group) => [...group.querySelectorAll(FOCUSABLE)];
const groups = () => [...scope().querySelectorAll("[data-nav]")].filter((g) => items(g).length);

export function focus(el, instant = false) {
  if (!el) return;
  el.focus({ preventScroll: true });
  reveal(el, instant);
}

export function focusFirst(instant = true) {
  const wish = scope().querySelector("[data-autofocus]");
  focus(wish || (groups()[0] && items(groups()[0])[0]), instant);
}

function reveal(el, instant) {
  const behavior = instant ? "auto" : "smooth";
  const track = el.closest(".track, .seasons, .letters");
  if (track) {
    const pad = parseFloat(getComputedStyle(track).paddingLeft);
    const left = el.getBoundingClientRect().left - track.getBoundingClientRect().left + track.scrollLeft - pad;
    track.scrollTo({ left, behavior });
  }
  const box = el.closest(".scroll");
  if (!box) return;
  const block = el.closest("[data-block]") || el;
  const y = block.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
  const room = box.dataset.align === "start" ? 0 : Math.max(0, (box.clientHeight - block.offsetHeight) / 2);
  box.scrollTo({ top: y - room, behavior });
}

function leaveGroup(group, step, instant) {
  const all = groups();
  const next = all[all.indexOf(group) + step];
  if (!next) return;
  const known = last.get(next);
  focus(known && next.contains(known) ? known : items(next)[0], instant);
}

export function move(dir, instant = false) {
  const el = document.activeElement;
  const group = el && scope().contains(el) ? el.closest("[data-nav]") : null;
  if (!group) return focusFirst();
  const list = items(group);
  const i = list.indexOf(el);
  const kind = group.dataset.nav;
  const horizontal = dir === "left" || dir === "right";
  const step = dir === "left" || dir === "up" ? -1 : 1;
  if (kind === "y" ? !horizontal : horizontal && kind === "x") {
    if (list[i + step]) return focus(list[i + step], instant);
    return horizontal ? undefined : leaveGroup(group, step, instant);
  }
  if (kind === "grid") {
    const cols = list.filter((n) => n.offsetTop === list[0].offsetTop).length;
    if (horizontal) {
      const sameRow = Math.floor(i / cols) === Math.floor((i + step) / cols);
      return sameRow ? focus(list[i + step], instant) : undefined;
    }
    const target = i + step * cols;
    if (list[target]) return focus(list[target], instant);
    const lastRow = Math.floor((list.length - 1) / cols);
    if (step > 0 && Math.floor(i / cols) < lastRow) return focus(list[list.length - 1], instant);
  }
  if (!horizontal) leaveGroup(group, step, instant);
}

document.addEventListener("focusin", (e) => {
  const group = e.target.closest("[data-nav]");
  if (group) last.set(group, e.target);
});

document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  const typing = e.target.tagName === "INPUT";
  if (root.onKey && root.onKey(e)) return e.preventDefault();
  if (["Escape", "GoBack", "BrowserBack"].includes(e.key) || (e.key === "Backspace" && !(typing && e.target.value))) {
    e.preventDefault();
    return onBack();
  }
  const dir = DIRS[e.key];
  if (!dir || (typing && (dir === "left" || dir === "right"))) return;
  e.preventDefault();
  move(dir, e.repeat);
});

// Maus: Überfahren fokussiert, aber nur bei echter Bewegung (nicht, wenn die Seite unter dem Zeiger scrollt).
document.addEventListener("pointermove", (e) => {
  if (e.pointerType !== "mouse" || (!e.movementX && !e.movementY)) return;
  const el = e.target.closest && e.target.closest("button");
  if (el && el !== document.activeElement && scope().contains(el) && document.activeElement.tagName !== "INPUT") {
    el.focus({ preventScroll: true });
  }
});
