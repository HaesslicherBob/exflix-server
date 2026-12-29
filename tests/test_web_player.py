"""Regressionstest: castStyle und cfg müssen vor dem Aufbau von `screen` deklariert sein (sonst TDZ-Fehler im Browser)."""
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "web" / "player.js").read_text(encoding="utf-8")


def test_cast_style_und_cfg_vor_screen_deklariert():
    screen = SRC.index('const screen = h("section"')
    assert SRC.index("const cfg = loadSettings()") < SRC.index("const castStyle") < screen


def test_hls_404_startet_sofort_neu_und_feste_gruende_ohne_wiederholen():
    assert "d.response?.code === 404" in SRC and "return recover()" in SRC, "beendete HLS-Sitzung: nicht 15 s dasselbe Segment versuchen"
    assert "fail(e.message, e.status !== 409)" in SRC, "Fernsehzeit/Quelle offline: kein nutzloser „Erneut versuchen“-Knopf"
