// Trailer-Knopf der Titelansicht. Der Server sagt, ob Trailer an sind (Status) und liefert Einbettung oder Stream.
import { api } from "./api.js";
import { button, h, toast } from "./ui.js";

let enabled = null;   // "off" | "embed" | "stream", einmal gelesen
const mode = () => (enabled ??= api.status().then((s) => s.trailers || "off", () => "off"));

function close(box, opener) {
  box.remove();
  document.removeEventListener("keydown", box.guard, true);
  opener?.focus();
}

function open(t, opener) {
  const media = t.stream_url
    ? h("video", { src: t.stream_url, controls: true, autoplay: true, class: "trailer-media" })
    : h("iframe", { src: t.embed_url, class: "trailer-media", allow: "autoplay; encrypted-media; picture-in-picture; fullscreen",
                    allowfullscreen: true, referrerpolicy: "strict-origin-when-cross-origin", title: t.name });
  const box = h("div", { class: "trailer", "data-modal": true, role: "dialog", "aria-label": t.name }, media,
    button("Schließen", () => close(box, opener), { icon: "back", "data-key": "trailer-close", "data-autofocus": true }));
  // Zurück-Tasten schließen nur den Trailer, nicht die Titelansicht dahinter.
  box.guard = (e) => {
    if (!["Escape", "Backspace", "GoBack", "BrowserBack"].includes(e.key)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    close(box, opener);
  };
  document.addEventListener("keydown", box.guard, true);
  document.body.append(box);
  box.querySelector("button").focus();
}

// Liefert den Knopf (zunächst versteckt) oder nichts, wenn Trailer aus sind.
export async function trailerButton(itemId, props = {}) {
  if ((await mode()) === "off") return null;
  const b = button("Trailer", async () => {
    b.disabled = true;
    try { open(await api.trailer(itemId), b); }
    catch (e) { toast(e.message); }
    finally { b.disabled = false; }
  }, { icon: "trailer", "data-key": "trailer", ...props });
  return b;
}
