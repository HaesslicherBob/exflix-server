"""Design „Kompass“: Verdrahtung und die reinen Regeln (Strengste-Regel-Prinzip, Zeit, Helligkeit)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent / "web"


def test_kompass_ist_verdrahtet():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'registerDesign({ id: "kompass", name: "Kompass", nav: kompassNav' in app and "applyKompassLook();" in app
    assert '/web/kompass.css' in (WEB / "index.html").read_text(encoding="utf-8")
    assert 'registerDesign({ id: "kompass", name: "Kompass" })' in (WEB / "design.js").read_text(encoding="utf-8")
    css = (WEB / "kompass.css").read_text(encoding="utf-8")
    assert all(l.startswith(('[data-design="kompass"]', 'html[data-design="kompass"]', "@media", "/*", " ", "}")) or not l.strip() for l in css.splitlines())


def test_mehrere_profile_regeln_im_code():
    src = (WEB / "kompass.js").read_text(encoding="utf-8")
    assert "p.pin" in src and "askPin(p, ask)" in src, "Profil mit PIN nur nach PIN-Eingabe"
    assert "lockProfile" in src, "per PIN freigeschaltete Profile beim Verlassen wieder sperren"
    assert "asProfile(p.id).item(" in src and "res.every(Boolean)" in src, "jedes andere Profil muss den Titel sehen dürfen"
    assert "timeState(times)" in src and "over.length" in src, "aufgebrauchte Fernsehzeit stoppt die Vorschläge"


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_logik():
    script = f"""
import {{ fitsTime, matchesMood, timeState, lookFor, reasons, score }} from "{(WEB / 'kompass-logik.js').as_posix()}";
const m = (min, extra = {{}}) => ({{ type: "movie", runtime_ms: min * 60000, genres: ["Komödie"], year: 1990, ...extra }});
console.log(JSON.stringify([
  fitsTime(m(90), "mittel", null), fitsTime(m(90), "mittel", 3600), fitsTime(m(20), "kurz", null), fitsTime(m(150), "lang", null),
  fitsTime({{ type: "series" }}, "kurz", 60),
  matchesMood(m(90), "lachen"), matchesMood(m(90, {{ genres: ["Drama"] }}), "lachen"), matchesMood(m(90), "frueher"), matchesMood(m(90, {{ year: 2010 }}), "frueher"),
  timeState([{{ name: "A", rest_s: null }}, {{ name: "K", rest_s: 1200 }}, {{ name: "B", rest_s: 5000 }}]),
  timeState([{{ name: "K", rest_s: 0 }}]).over,
  lookFor("dunkel", 12), lookFor("hell", 22), lookFor("auto", 12), lookFor("auto", 20),
  reasons(m(105), {{ listNames: ["Anna"], unplayedForAll: true, names: ["Markus", "Anna"] }}),
  score({{ played: true }}, []) < score({{ played: false }}, []),
]));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout
    r = json.loads(out)
    assert r[:5] == [True, False, True, True, True]
    assert r[5:9] == [True, False, True, False]
    assert r[9] == {"restS": 1200, "over": []} and r[10] == ["K"]
    assert r[11:15] == ["dunkel", "hell", "hell", "dunkel"]
    assert r[15] == ["Steht auf der Liste von Anna", "Noch keiner von euch hat es gesehen", "Läuft ca. 105 Min.", "Komödie"]
    assert r[16] is True
