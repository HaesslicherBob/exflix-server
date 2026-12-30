"""Entdecken (Wischen, Zweiervergleich, Bewertung): Verdrahtung und die reinen Regeln."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent / "web"


def test_entdecken_ist_verdrahtet():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'import { discoverScreen } from "./entdecken.js"' in app and 'page === "entdecken"' in app and '"#/entdecken"' in app
    assert '/web/discover.css' in (WEB / "index.html").read_text(encoding="utf-8")
    src = (WEB / "entdecken.js").read_text(encoding="utf-8")
    assert "/taste/swipe" in src and "/taste/duel" in src and "/taste/answer" in src
    player = (WEB / "player.js").read_text(encoding="utf-8")
    assert "info?.rate" in player and "/api/v1/taste/answer" in player and '"bewertung"' in player


def test_kompass_nutzt_den_geschmack():
    src = (WEB / "kompass.js").read_text(encoding="utf-8")
    assert "taste.scores(" in src and "tasteBonus(" in src


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_logik():
    script = f"""
import {{ keyAnswer, swipeAnswer, progressText, learnedText }} from "{(WEB / 'entdecken-logik.js').as_posix()}";
import {{ tasteBonus, reasons }} from "{(WEB / 'kompass-logik.js').as_posix()}";
console.log(JSON.stringify([
  keyAnswer("swipe", "ArrowLeft"), keyAnswer("swipe", "ArrowRight"), keyAnswer("swipe", "ArrowUp"), keyAnswer("swipe", "ArrowDown"), keyAnswer("swipe", "x"),
  keyAnswer("duel", "ArrowLeft"), keyAnswer("duel", "ArrowRight"), keyAnswer("duel", "ArrowUp"), keyAnswer("duel", "ArrowDown"),
  swipeAnswer(120, 10), swipeAnswer(-120, 10), swipeAnswer(30, 5), swipeAnswer(10, -150), swipeAnswer(10, 150), swipeAnswer(100, -200),
  progressText({{ ready: false, left: 4, known: 2 }}), progressText({{ ready: false, left: 1, known: 5 }}), progressText({{ ready: true, known: 8 }}), progressText({{ ready: true, known: 20 }}),
  learnedText({{ likes: ["Komödie", "Krimi"], dislikes: ["Horror"], decades: ["1990er"] }}), learnedText({{}}),
  tasteBonus([]), tasteBonus([0.2]), tasteBonus([0.3, -0.4]), tasteBonus([-0.1]),
  reasons({{ type: "movie", genres: ["Krimi"] }}, {{ unplayedForAll: false, names: ["A"], taste: 0.3 }}),
  reasons({{ type: "movie", genres: ["Krimi"] }}, {{ unplayedForAll: false, names: ["A", "B"], taste: 0.3 }}),
]));
"""
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert r[:5] == ["dislike", "like", "love", "skip", None]
    assert r[5:9] == ["a", "b", "both", "none"]
    assert r[9:15] == ["like", "dislike", None, "love", None, "love"], "die vorherrschende Richtung zählt, oben braucht eine längere Strecke"
    assert "Noch 4 Antworten" in r[15] and "Noch eine Antwort" in r[16] and "schon besser" in r[17] and "richtet sich nach deinem Geschmack" in r[18]
    assert r[19] == ["Du magst: Komödie, Krimi", "Am liebsten aus den 1990er Jahren", "Eher nicht: Horror"] and r[20] == []
    assert r[21] == 0 and r[22] == pytest.approx(1.2) and r[23] == pytest.approx(-3.3) and r[24] == pytest.approx(-0.6)
    assert r[25] == ["Passt zu deinem Geschmack", "Krimi"] and r[26] == ["Passt zum Geschmack von euch", "Krimi"]
