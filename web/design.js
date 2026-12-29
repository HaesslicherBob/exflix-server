// Wählbares Design (gilt je Gerät/Browser, gespeichert im Browser). „Klassisch“ ist das bisherige Aussehen.
import { button } from "./ui.js";

export const DESIGNS = [
  { id: "klassisch", name: "Klassisch" },
  { id: "abendlicht", name: "Abendlicht" },
];
const KEY = "kino.design";

export function design() {
  try { const v = localStorage.getItem(KEY); return DESIGNS.some((d) => d.id === v) ? v : "klassisch"; } catch { return "klassisch"; }
}
export const designName = () => DESIGNS.find((d) => d.id === design()).name;

export function applyDesign() {
  document.documentElement.dataset.design = design();
  const m = document.querySelector('meta[name="theme-color"]');
  if (m) m.content = design() === "abendlicht" ? "#0a0c14" : "#101012";
}

// Nächstes Design wählen; die Seite lädt neu, damit alles (Navigation, Aufbau) neu entsteht.
export function nextDesign() {
  const i = DESIGNS.findIndex((d) => d.id === design());
  try { localStorage.setItem(KEY, DESIGNS[(i + 1) % DESIGNS.length].id); } catch { /* gesperrter Speicher: bleibt beim alten Design */ }
  location.reload();
}

export const designButton = () => button(`Design: ${designName()}`, nextDesign, { icon: "palette", "data-key": "design" });
