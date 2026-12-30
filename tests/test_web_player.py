"""Regressionstest: castStyle und cfg müssen vor dem Aufbau von `screen` deklariert sein (sonst TDZ-Fehler im Browser)."""
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "web" / "player.js").read_text(encoding="utf-8")


def test_cast_style_und_cfg_vor_screen_deklariert():
    screen = SRC.index('const screen = h("section"')
    assert SRC.index("const cfg = loadSettings()") < SRC.index("const castStyle") < screen


def test_hls_404_startet_sofort_neu_und_feste_gruende_ohne_wiederholen():
    assert "d.response?.code === 404" in SRC and "return recover()" in SRC, "beendete HLS-Sitzung: nicht 15 s dasselbe Segment versuchen"
    assert "fail(e.message, e.status !== 409)" in SRC, "Fernsehzeit/Quelle offline: kein nutzloser „Erneut versuchen“-Knopf"


def test_schaust_du_noch_einschlaf_timer_und_nachtmodus_sind_verdrahtet():
    # Zähler und Timer liegen außerhalb des Players (jede Folge ist ein neuer Player) und stehen vor `openPlayer`
    assert SRC.index("const autoplay = {") < SRC.index("export function openPlayer")
    # Beide automatischen Wechsel (Folgenende und Abspann-Frist) gehen über die Rückfrage, nur der Knopf nicht
    assert 'video.addEventListener("ended", () => { if (info?.next) advance(); else if (info?.rate) rateFilm(); else leave(); });' in SRC
    assert "advance(); }, wait);" in SRC
    assert "function goNext() { nextPressed = true; autoplay.chain = 0;" in SRC
    assert "autoplay.chain = 0; if (night.ctx" in SRC, "jede Eingabe beginnt die Kette neu"
    assert "const night = { ctx: null }" in SRC and "night.ctx?.close()" in SRC


def test_neue_seiten_sind_eingebunden():
    app = (Path(__file__).resolve().parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    assert 'page === "startseite"' in app and 'import { layoutScreen }' in app and 'import { collectionRow }' in app


def test_waehlbares_design_ist_verdrahtet():
    web = Path(__file__).resolve().parent.parent / "web"
    app = (web / "app.js").read_text(encoding="utf-8")
    assert 'import { applyDesign, current as design_, design, designButton, registerDesign } from "./design.js"' in app and "applyDesign();" in app
    assert 'registerDesign({ id: "abendlicht", nav: eveningNav })' in app and "designButton()" in app and "design_().nav" in app
    assert '/web/abendlicht.css' in (web / "index.html").read_text(encoding="utf-8")
    css = (web / "abendlicht.css").read_text(encoding="utf-8")
    assert all(l.startswith(('[data-design="abendlicht"]', "@media", "/*", "  [data-design", " ", "}")) or not l.strip() or l.startswith(("  ", "}")) for l in css.splitlines())
    assert '"klassisch"' in (web / "design.js").read_text(encoding="utf-8")
