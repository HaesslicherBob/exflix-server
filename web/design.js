// Wählbares Design (gilt je Gerät/Browser, gespeichert im Browser). „Klassisch“ ist das bisherige Aussehen.
import { button } from "./ui.js";

// Register der Designs. Jedes Design hat id und Namen; zusätzlich darf es eine eigene Navigation (`nav(active)`) und
// eigene Bildschirme (`pages`: Seitenname -> Funktion) mitbringen, die app.js statt der klassischen nimmt.
// Ein neues Design: `registerDesign({ id, name, nav, pages })` und eine CSS-Datei mit `[data-design="<id>"]`.
const registry = new Map();
export function registerDesign(def) { registry.set(def.id, { ...registry.get(def.id), ...def }); }
export const DESIGNS = { get length() { return registry.size; }, [Symbol.iterator]: () => [...registry.values()][Symbol.iterator](),
  some: (f) => [...registry.values()].some(f), find: (f) => [...registry.values()].find(f), findIndex: (f) => [...registry.values()].findIndex(f), at: (i) => [...registry.values()][i] };
registerDesign({ id: "klassisch", name: "Klassisch" });
registerDesign({ id: "abendlicht", name: "Abendlicht" });
registerDesign({ id: "kompass", name: "Kompass" });
/** Eintrag des gewählten Designs (nav, pages), sonst leer. */
export const current = () => registry.get(design()) || {};
const KEY = "kino.design";

export function design() {
  try { const v = localStorage.getItem(KEY); return DESIGNS.some((d) => d.id === v) ? v : "klassisch"; } catch { return "klassisch"; }
}
export const designName = () => DESIGNS.find((d) => d.id === design()).name;

export function applyDesign() {
  document.documentElement.dataset.design = design();
  const m = document.querySelector('meta[name="theme-color"]');
  if (m) m.content = { abendlicht: "#0a0c14", kompass: "#1c1611" }[design()] || "#101012";
}

// Nächstes Design wählen; die Seite lädt neu, damit alles (Navigation, Aufbau) neu entsteht.
export function nextDesign() {
  const i = DESIGNS.findIndex((d) => d.id === design());
  try { localStorage.setItem(KEY, DESIGNS.at((i + 1) % DESIGNS.length).id); } catch { /* gesperrter Speicher: bleibt beim alten Design */ }
  location.reload();
}

export const designButton = () => button(`Design: ${designName()}`, nextDesign, { icon: "palette", "data-key": "design" });
