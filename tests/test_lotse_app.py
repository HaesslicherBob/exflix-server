"""Die ganze App mit Lotse als Unterbau (Katalog und Nutzerdaten aus einem nachgebauten Medienlotsen)."""
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from recommender import config
from recommender.index import Index
from recommender.lotse import Lotse
from recommender.main import create_app
from recommender.media_lotse import build_router
from recommender.tmdb import Tmdb
from tests.lotse_fake import katalog_antwort
from tests.test_lotse import ANNA, INFO, KATALOG, M, S, F1, F2

U = "0f" * 16
PIN_PROFIL = "2" * 32
GERAETE = {          # Schlüssel -> Antwort von /intern/geraete/pruefen
    "tv-schluessel": {"id": "g1", "name": "TV", "sichtbar": [U, PIN_PROFIL, "3" * 32], "zugriff": [U]},
    "kind-schluessel": {"id": "g2", "name": "Kinderzimmer", "sichtbar": [U], "zugriff": [U]},
}
ANFRAGEN = {"geheim-ok": {"status": "ok", "token": "neuer-schluessel"}, "geheim-wartet": {"status": "wartet"}}
HEADER = {"Authorization": "Bearer tv-schluessel"}
BILDER = []
ZEIT = {"rest_s": None, "text": None}
FEHLEND = {"staffeln": [{"staffel": 0, "name": "Extras", "anzahl": 2, "datum": "2021-02-01", "kommt": False, "extras": True, "wunsch": None},
                        {"staffel": 2, "name": "Staffel 2", "anzahl": 4, "datum": "2021-06-01", "kommt": False, "extras": False,
                         "wunsch": {"id": -3, "status": "offen", "notiz": ""}},
                        {"staffel": 3, "name": "Staffel 3", "anzahl": 6, "datum": "", "kommt": True, "extras": False, "wunsch": None}],
           "folgen": [{"staffel": 1, "folge": 3, "name": "Teil 3", "beschreibung": "Text", "datum": "2021-01-03", "kommt": False, "wunsch": None}],
           "gruppen": [{"id": "g1", "name": "DVD", "typ": 3, "typ_text": "DVD", "folgen": 3, "gruppen": 1}]}
GRUPPE = {"id": "g1", "name": "DVD", "gruppen": [{"name": "Disc 1", "vorhanden": 1, "folgen": [
    {"nr": 1, "staffel": 1, "folge": 1, "name": "Teil 1", "datum": "", "id": F1}, {"nr": 2, "staffel": 1, "folge": 3, "name": "Teil 3", "datum": "", "id": None}]}]}
HINWEIS = [None]    # Wartungshinweis des Fake-Medienlotsen
EMPFEHLUNG = [{"id": 9, "von": "2" * 32, "von_name": "Luke", "titel": M, "seit": "2026-12-23T10:00:00", "notiz": "Unbedingt schauen"}]
EMPFEHLUNGEN = []
GESCHMACK = {"urteile": {}, "unbewertet": []}      # Titel -> Urteil im Fake-Medienlotsen
WUENSCHE = [{"id": 5, "art": "serie", "tmdb": 1396, "titel": "Breaking Bad", "jahr": 2008, "poster": "/abcde.jpg", "profil": "x", "zeit": "2026-12-20T10:00:00",
             "status": "offen", "notiz": "", "kennung": None}]


ZUSTAND = [{}]
NEUE_PROFILE = []       # Profile, die der Medienlotse erst nach dem Start anlegt


STARTSEITE = {"aus": [], "filter": []}


class Medienlotse(BaseHTTPRequestHandler):
    """Kleiner Ersatz: Katalog, Profile, Nutzerdaten und Bilder."""
    schreib = []

    def _json(self, daten, code=200):
        import json
        roh = json.dumps(daten).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def do_GET(self):
        if self.path == "/live/abc123.ts":
            BILDER.append(("live", self.headers.get("Authorization")))
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.end_headers()
            return self.wfile.write(b"\x47TS")
        if self.path == "/archiv/abc123/100.ts":
            BILDER.append(("archiv", self.headers.get("Authorization")))
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.end_headers()
            return self.wfile.write(b"\x47ARCHIV")
        if self.path.startswith("/archiv/"):
            self.send_response(404)
            self.end_headers()
            return
        if self.path == "/logo.png":
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", "4")
            self.end_headers()
            return self.wfile.write(b"LOGO")
        if self.path.startswith("/p/"):
            BILDER.append(("p", self.headers.get("Authorization"), self.headers.get("Range")))
            self.send_response(206)
            self.send_header("Content-Type", "video/x-matroska")
            self.send_header("Content-Range", "bytes 0-3/100")
            self.send_header("Content-Length", "4")
            self.end_headers()
            return self.wfile.write(b"MKV!")
        if self.headers.get("Authorization") != "Bearer geheim":
            return self._json({"detail": "Kein Zugang"}, 401)
        if self.path.startswith("/intern/profil/") and self.path.endswith("/startseite"):
            return self._json(STARTSEITE)
        if self.path == "/intern/plaetze":
            return self._json({"gesamt": 3, "belegt": 2, "hintergrund": 1, "wiedergabe": 1})
        if self.path.split("?")[0] == "/intern/kanaele":
            return self._json({"kategorien": ["Sport", "Nachrichten"], "kanaele": [
                {"id": 3, "nummer": 1, "name": "Tagesschau", "logo": f"http://{self.headers['Host']}/logo.png", "url": "http://192.168.1.110:8099/live/abc123.ts",
                 "gruppe": "DE", "kategorien": ["Nachrichten"], "archiv_tage": 3, "favorit": "profil=" in self.path,
                 "jetzt": {"start": 100.0, "stop": 200.0, "titel": "Tagesschau", "beschreibung": "x", "bild": None},
                 "danach": {"start": 200.0, "stop": 300.0, "titel": "Wetter", "beschreibung": None, "bild": None}},
                {"id": 4, "nummer": 2, "name": "Sport 1", "logo": "", "url": "http://x/live/def456.ts", "gruppe": "DE", "kategorien": ["Sport"]}]})
        if self.path.startswith("/intern/kanaele/3/epg"):
            BILDER.append(("epg", self.path))
            return self._json({"jetzt": 150.0, "sendungen": [
                {"start": 100.0, "stop": 200.0, "titel": "Tagesschau", "beschreibung": "Nachrichten", "bild": None, "archiv": True},
                {"start": 200.0, "stop": 300.0, "titel": "Wetter", "beschreibung": None, "bild": None}]})
        if self.path == "/intern/kanaele/3/standbild" or self.path.startswith("/intern/kanaele/3/sendungsbild?start="):
            BILDER.append(("bild", self.path))
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("X-Alter", "300")
            self.send_header("Content-Length", "4")
            self.end_headers()
            return self.wfile.write(b"\xff\xd8ok")
        if self.path == "/intern/kanaele/3/streams":
            return self._json({"aktuell": 11, "status": {"zustand": "wechselt", "grund": "8 s kein Signal", "seit": 5.0, "wechsel": 2, "ohne_bild_s": 3.5,
                                                         "quelle": "2 Stream", "alternativen": ["1 Stream"]}, "streams": [{"id": 10, "quelle": "1 Stream", "name": "DE RTL FHD", "gestoert": True},
                                                          {"id": 11, "quelle": "2 Stream", "name": "", "gestoert": False}]})
        if self.path.startswith("/intern/wuensche"):
            return self._json({"wuensche": WUENSCHE})
        if self.path.startswith("/intern/wunschsuche"):
            return self._json({"treffer": [{"art": "serie", "tmdb": 1396, "titel": "Breaking Bad", "jahr": 2008, "poster": "/abcde.jpg", "text": "Chemie", "kennung": None, "gewuenscht": False},
                                           {"art": "film", "tmdb": 603, "titel": "Matrix", "jahr": 1999, "poster": None, "text": "", "kennung": M, "gewuenscht": False}]})
        if self.path.endswith("/info") and self.path.startswith("/intern/trickplay/"):
            return self._json({"intervall_ms": 10000, "breite": 240, "hoehe": 136, "anzahl": 7})
        if self.path.startswith("/intern/trickplay/"):
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", "4")
            self.end_headers()
            return self.wfile.write(b"TRIC")
        if self.path.startswith("/intern/wunschbild"):
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", "4")
            self.end_headers()
            return self.wfile.write(b"JPEG")
        if self.path.endswith("/zustand"):
            return self._json(ZUSTAND[0])
        if self.path == "/intern/hinweis":
            return self._json({"hinweis": HINWEIS[0]})
        if self.path.endswith("/zeit"):
            return self._json(ZEIT)
        if self.path.startswith("/intern/profil/"):
            BILDER.append(self.path)
            if self.path != f"/intern/profil/{U}/bild":
                return self._json({"detail": "Kein Profilbild"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", "4")
            self.end_headers()
            return self.wfile.write(b"PNG!")
        if self.path.startswith("/img/"):
            BILDER.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", "5")
            self.end_headers()
            return self.wfile.write(b"BILD!")
        if self.path.endswith("/stand"):
            return self._json({"stand": "s1"})
        if self.path.startswith("/intern/downloads/anbieter"):
            if "0" * 32 in self.path:
                return self._json({"detail": "Unbekannte Kennung"}, 404)
            return self._json({"gesamt": 1, "anbieter": [
                {"quelle_id": 3, "anbieter": "Erster", "fassung": "1080p", "erreichbar": True, "stellen": 1, "groesse": 5, "standard": 1},
                {"quelle_id": 4, "anbieter": "Zweiter", "fassung": "720p", "erreichbar": False, "stellen": 1, "groesse": 3, "standard": 0}]})
        if self.path == "/intern/downloads":
            return self._json({"bereit": True, "im_fenster": True, "aktuell": 7, "liste": [
                {"id": 7, "kennung": M, "name": "Matrix", "staffel": None, "folge": None, "status": "lädt", "geladen": 420, "gesamt": 1000,
                 "fehler": None, "sofort": False, "tempo": 5, "anbieter": "Erster", "anbieter_stand": "genutzt"},
                {"id": 8, "kennung": F1, "name": "Teil 1", "staffel": 1, "folge": 1, "status": "wartet", "geladen": 0, "gesamt": None,
                 "fehler": "wartet auf freie Verbindung", "sofort": False, "tempo": 0, "anbieter": "Zweiter", "anbieter_stand": "gewählt"}]})
        if self.path.startswith("/intern/person/"):
            return self._json(INFO)
        if self.path.startswith("/intern/profile"):
            return self._json([{"id": U, "name": "Markus", "bild": "u123"}, {"id": "2" * 32, "name": "Luke", "bild": None, "pin": True}, *NEUE_PROFILE])
        if self.path.startswith("/intern/verlauf"):
            return self._json({"verlauf": [{"titel": S, "art": "serie", "zuletzt": "2026-12-23T10:00:00+00:00", "gesehen": True, "folge": F1, "staffel": 1, "nummer": 1},
                                           {"titel": M, "art": "film", "zuletzt": "2026-01-01T10:00:00+00:00", "gesehen": False, "folge": None, "staffel": None, "nummer": None}]})
        if self.path.startswith("/intern/empfehlungen"):
            return self._json({"empfehlungen": EMPFEHLUNGEN})
        if self.path.startswith("/intern/geschmack"):
            sig = [{"titel": t, "wert": float(u), "quelle": "swipe", "grund": "ausdrücklich"} for t, u in GESCHMACK["urteile"].items()]
            return self._json({"urteile": [], "signale": sig, "unbewertet": GESCHMACK["unbewertet"]})
        if self.path.startswith("/intern/nutzerdaten"):
            return self._json({"daten": {}, "favoriten": []})
        if self.path.startswith("/intern/wiedergabe"):
            return self._json({"weg": "umpacken", "sitzung": "ab" * 8} if "geraet=browser" in self.path else {"weg": "direkt"})
        if self.path.startswith("/intern/hls/"):
            for sid, code in (("cd" * 8, 404), ("ee" * 8, 503)):
                if sid in self.path:
                    self.send_response(code)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            if self.path.endswith("index.m3u8"):
                text = b"#EXTM3U\n#EXTINF:6,\nseg0.ts\n#EXT-X-ENDLIST\n"
            else:
                text = b"TSDATA"
            self.send_response(200)
            self.send_header("Content-Length", str(len(text)))
            self.end_headers()
            return self.wfile.write(text)
        if self.path.startswith("/intern/untertitel/"):
            self.send_response(200)
            self.send_header("Content-Type", "text/vtt")
            self.send_header("Content-Length", "6")
            self.end_headers()
            return self.wfile.write(b"WEBVTT")
        if "/fehlend" in self.path and self.path.startswith(f"/intern/serie/{S}/"):
            return self._json(FEHLEND)
        if self.path.startswith(f"/intern/film/{M}/reihe"):
            return self._json({"name": "Matrix-Reihe", "vorhanden": 1, "teile": [
                {"tmdb": 604, "titel": "Reloaded", "jahr": 2003, "datum": "2003-05-15", "poster": "/r.jpg", "kommt": False, "beschreibung": "", "wunsch": {"id": 7, "status": "offen"}},
                {"tmdb": 999, "titel": "Bald", "jahr": None, "datum": "", "poster": None, "kommt": True, "beschreibung": "", "wunsch": None}]})
        if self.path.startswith(f"/intern/serie/{S}/gruppe/"):
            return self._json(GRUPPE) if self.path.endswith("/g1") else self._json({"detail": "x"}, 404)
        self._json(katalog_antwort(self.path, KATALOG))

    def do_PUT(self):
        import json
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n))
        if self.path == "/intern/folgen":
            return self._json(katalog_antwort(self.path, KATALOG, "POST", body))
        if self.path == "/intern/geschmack":
            Medienlotse.schreib.append((self.path, body))
            GESCHMACK["urteile"][body["titel"]] = body["urteil"]
            return self._json({"titel": body["titel"]})
        if self.path.startswith("/intern/profil/") and self.path.endswith("/startseite"):
            STARTSEITE.update(body)
            return self._json(STARTSEITE)
        if self.path == "/intern/wuensche":
            Medienlotse.schreib.append((self.path, body))
            return self._json({"id": 5, "wuensche": WUENSCHE})
        if self.path == f"/intern/serie/{S}/wunsch":
            Medienlotse.schreib.append((self.path, body))
            if body["staffel"] == 99:
                return self._json({"detail": "x"}, 400)
            return self._json({"id": -4, **{**FEHLEND, "folgen": [{**FEHLEND["folgen"][0], "wunsch": {"id": -4, "status": "offen", "notiz": ""}}]}})
        if self.path.endswith("/sehzeit") or self.path == "/intern/abspann":
            Medienlotse.schreib.append((self.path, body))
            return self._json(ZEIT)
        if self.path == "/intern/schaut":
            Medienlotse.schreib.append((self.path, body))
            return self._json({"hinweis": HINWEIS[0]})
        if self.path == "/intern/geraete/pruefen":
            g = GERAETE.get(body.get("token"))
            return self._json(g, 200) if g else self._json({"detail": "Unbekanntes Gerät"}, 401)
        if self.path == "/intern/geraete/anfrage":
            Medienlotse.schreib.append((self.path, body))
            return self._json({"code": "ABCD-EFGH", "geheim": "geheim-wartet", "gueltig_s": 600})
        if self.path == "/intern/geraete/abfrage":
            return self._json(ANFRAGEN.get(body.get("geheim"), {"status": "unbekannt"}))
        if self.path == f"/intern/profil/{PIN_PROFIL}/pin":
            Medienlotse.schreib.append((self.path, body))
            if body["pin"] == "1234":
                GERAETE["tv-schluessel"]["zugriff"] = [U, PIN_PROFIL]
            return self._json({"ok": body["pin"] == "1234", "warten": 30 if body["pin"] == "gesperrt" else 0})
        if self.path == f"/intern/profil/{PIN_PROFIL}/sperren":
            GERAETE["tv-schluessel"]["zugriff"] = [U]
            return self._json({"ok": True})
        if self.path == "/intern/kanaele/3/wechseln":
            Medienlotse.schreib.append((self.path, body))
            return self._json({"detail": "weg"}, 409 if body["stream"] == 12 else 404 if body["stream"] == 13 else 200)
        if self.path == "/intern/downloads":
            Medienlotse.schreib.append((self.path, body))
            if body["kennung"] == "0" * 32:
                return self._json({"detail": "Bitte zuerst in den Einstellungen einen Download-Ordner festlegen."}, 400)
            return self._json({"anzahl": 1})
        Medienlotse.schreib.append((self.path, body))
        self._json({})

    do_POST = do_PUT

    def do_DELETE(self):
        Medienlotse.schreib.append((self.path, None))
        if self.path.startswith("/intern/geschmack"):
            ziel = self.path.split("titel=")[1] if "titel=" in self.path else None
            n = len(GESCHMACK["urteile"]) if ziel is None else int(GESCHMACK["urteile"].pop(ziel, None) is not None)
            if ziel is None:
                GESCHMACK["urteile"].clear()
            return self._json({"geloescht": n})
        self._json({"wuensche": []} if self.path.startswith("/intern/wuensche") else {"ok": True})

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Medienlotse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    lotse = Lotse(f"http://127.0.0.1:{server.server_port}", "geheim")
    app = create_app(lotse, Index().load_data(lotse.index_daten()), Tmdb(""), 600, tmp_path_factory.mktemp("d") / "catalog.json",
                     media_router=build_router(lotse))
    stoer = pytest.MonkeyPatch()
    stoer.setattr(config, "LOGO_INTERN", True)       # das Logo des Test-Medienlotsen liegt auf 127.0.0.1
    with TestClient(app, headers=HEADER) as c:
        for _ in range(100):
            if app.state.service.ready:
                break
            time.sleep(0.05)
        assert app.state.service.ready, app.state.service.last_error
        yield c
    stoer.undo()
    server.shutdown()


def test_profile_detail_suche_und_liste(client):
    assert client.get("/api/v1/profiles").json()[0]["name"] == "Markus"
    d = client.get(f"/api/v1/items/{M}", params={"profile_id": U}).json()
    assert (d["title"], d["year"], d["genres"], d["play_item_id"]) == ("Matrix", 1999, ["Action", "SciFi"], M)
    assert d["cast"][0]["name"] == "Anna" and d["tagline"] == "Wach auf"
    s = client.get(f"/api/v1/items/{S}", params={"profile_id": U}).json()
    assert [x["title"] for x in s["seasons"]] == ["Staffel 1"] and s["play_item_id"] == F1
    eps = client.get(f"/api/v1/series/{S}/episodes", params={"profile_id": U, "season_id": s["seasons"][0]["id"]}).json()
    assert [e["title"] for e in eps["items"]] == ["1. Teil 1", "2. Folge 2"]
    # „Weiterschauen“ öffnet die Serie mit der gewählten Folge vorgewählt
    w = client.get(f"/api/v1/items/{S}", params={"profile_id": U, "episode_id": F2}).json()
    assert w["type"] == "series" and w["play_item_id"] == F2 and [x["title"] for x in w["seasons"]] == ["Staffel 1"]
    eps2 = client.get(f"/api/v1/series/{S}/episodes", params={"profile_id": U, "season_id": s["seasons"][0]["id"], "episode_id": F2}).json()
    assert eps2["focus_index"] == 1
    assert client.get(f"/api/v1/items/{S}", params={"profile_id": U, "episode_id": M}).json()["play_item_id"] == F1   # fremde Id: ignoriert
    assert [c["title"] for c in client.get("/api/v1/search", params={"q": "mat", "profile_id": U}).json()["items"]] == ["Matrix"]
    seite = client.get("/api/v1/library/movies", params={"profile_id": U, "sort": "name"}).json()
    assert [c["title"] for c in seite["items"]] == ["Alter Film", "Matrix"] and seite["total"] == 2


def test_bild_geht_durch(client):
    r = client.get(f"/api/v1/img/{M}", params={"type": "Primary", "w": 300})
    assert r.status_code == 200 and r.content == b"BILD!" and r.headers["content-type"] == "image/jpeg"
    assert BILDER[-1] == f"/img/{M}?type=poster&w=300"
    client.get(f"/api/v1/img/{F1}", params={"type": "Primary"})
    assert BILDER[-1].startswith(f"/img/{F1}?type=thumb")
    assert client.get(f"/api/v1/img/{M}", params={"type": "Logo"}).status_code == 404


def caps(*containers):
    return {"containers": list(containers), "video_codecs": ["h264"], "audio_codecs": ["aac"], "max_bitrate": 20_000_000, "reads_tracks": True}


def test_direkte_wiedergabe_und_range(client):
    r = client.post("/api/v1/playback", json={"item_id": F1, "profile_id": U, "client": {**caps("mkv", "mp4", "ts"), "video_codecs": ["h264", "hevc"], "audio_codecs": ["aac", "eac3"]}})
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["mode"], p["url"].split("?")[0]) == ("direct", f"/api/v1/stream/{F1}")
    assert isinstance(p["duration_estimated"], bool), "Laufzeit-Herkunft wird gemeldet (gemessen oder nur TMDB-Minuten)"
    v = client.get(p["url"], headers={"Range": "bytes=0-3"})
    assert v.status_code == 206 and v.content == b"MKV!" and v.headers["content-range"] == "bytes 0-3/100"
    assert BILDER[-1] == ("p", None, "bytes=0-3"), "Range geht durch, der Schlüssel nicht"
    assert p["intro"] == {"start_ms": 62500, "end_ms": 82500}, "Intro der Folge in Millisekunden"
    assert p["outro"] == {"lead_ms": 45000, "auto_ms": 8000}, "Abspann: Vorlauf und Frist in Millisekunden"
    t = p["trickplay"]
    assert (t["interval_ms"], t["width"], t["height"], t["count"]) == (10000, 240, 136, 7)
    b = client.get(t["url_template"].replace("{n}", "3"))
    assert b.status_code == 200 and b.content == b"TRIC" and b.headers["content-type"] == "image/jpeg"
    assert client.get(t["url_template"].replace("{n}", "-1")).status_code == 404


def test_hls_playlist_und_segmente(client):
    r = client.post("/api/v1/playback", json={"item_id": M, "profile_id": U, "version_id": "c" * 32, "audio_index": 2, "client": caps("mp4")})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["mode"] == "hls" and p["url"].startswith(f"/api/v1/hls/{M}/master.m3u8?")
    assert p["retry_max"] == 3   # Fehlversuche, bevor der Player einen Fehler zeigt (PLAYBACK_RETRIES)
    sid = "ab" * 8
    pl = client.get(p["url"])
    assert pl.status_code == 200 and f"{sid}/seg0.ts" in pl.text
    seg = client.get(f"/api/v1/hls/{M}/{sid}/seg0.ts")
    assert seg.status_code == 200 and seg.content == b"TSDATA"
    assert client.get(f"/api/v1/hls/{M}/../../etc/passwd").status_code in (404, 400) and client.get(f"/api/v1/hls/{M}/{sid}/a%2Fb").status_code == 404
    assert client.get(f"/api/v1/hls/{M}/master.m3u8?sid=zz").status_code == 404
    assert client.get(f"/api/v1/hls/{M}/master.m3u8?sid={'cd' * 8}").status_code == 404, "echte Ursache statt pauschal 502"
    assert client.get(f"/api/v1/hls/{M}/master.m3u8?sid={'ee' * 8}").status_code == 503
    assert client.get(f"/api/v1/hls/{M}/{'cd' * 8}/s00041.ts").status_code == 404
    assert client.get(f"/api/v1/subtitles/{M}/{'c' * 32}/3.vtt").content == b"WEBVTT"
    assert client.get(f"/api/v1/subtitles/{M}/{'c' * 32}/3.vtt?offset_ms=1500").content == b"WEBVTT"
    client.post("/api/v1/progress", json={"item_id": M, "profile_id": U, "session_id": p["session_id"], "event": "stop", "position_ms": None, "duration_ms": None})


def test_gesehen_markieren_geht_zum_medienlotsen(client):
    Medienlotse.schreib.clear()
    r = client.put(f"/api/v1/items/{M}/favorite", json={"profile_id": U, "on": True})
    assert r.status_code == 200
    assert (f"/intern/status", {"profil": U, "titel": M, "merkliste": True}) in Medienlotse.schreib   # Favoriten = Meine Liste


def test_downloads(client):
    d = client.get("/api/v1/downloads").json()
    assert d["ready"] is True
    assert [(x["id"], x["item_id"], x["status"], x["progress"], x["text"]) for x in d["items"]] == [
        (7, M, "lädt", 0.42, "Lädt 42 %"), (8, F1, "wartet", None, "Wartet (wartet auf freie Verbindung)")]
    assert [(x["provider"], x["provider_state"], x["provider_text"]) for x in d["items"]] == [
        ("Erster", "used", "Anbieter: Erster (genutzt)"), ("Zweiter", "chosen", "Anbieter: Zweiter (gewählt)")]
    a = client.get(f"/api/v1/items/{M}/download/providers").json()
    assert a["total"] == 1 and [(x["id"], x["name"], x["version"], x["reachable"], x["first_choice"]) for x in a["providers"]] == [
        (3, "Erster", "1080p", True, True), (4, "Zweiter", "720p", False, False)]
    assert client.get("/api/v1/items/" + "0" * 32 + "/download/providers").status_code == 404
    assert client.post(f"/api/v1/items/{M}/download").json() == {"count": 1}
    assert (("/intern/downloads", {"kennung": M, "sofort": False})) in Medienlotse.schreib
    assert client.post(f"/api/v1/items/{M}/download", json={"provider": 4}).json() == {"count": 1}
    assert (("/intern/downloads", {"kennung": M, "sofort": False, "anbieter": 4})) in Medienlotse.schreib
    r = client.post("/api/v1/items/" + "0" * 32 + "/download")
    assert r.status_code == 400 and "Download-Ordner" in r.json()["detail"]
    assert client.post("/api/v1/downloads/7/pause").json() == {"ok": True}
    assert ("/intern/downloads/7/pause", {}) in Medienlotse.schreib
    assert client.post("/api/v1/downloads/7/loeschen").status_code == 422


def test_person_endpunkt(client):
    r = client.get(f"/api/v1/persons/{ANNA}", params={"profile_id": U})
    assert r.status_code == 200
    d = r.json()
    assert (d["name"], d["biography"], d["image"]) == ("Anna", "Leben von Anna", f"/api/v1/img/{ANNA}?type=Primary&tag=p")
    assert d["facts"][0].startswith("Geboren: 3. Februar 1980 in Wien, Österreich (") and d["facts"][0].endswith(" Jahre)")
    assert [(c["title"], c["meta"][0]) for c in d["items"]][1] == ("Matrix", "als Eva")
    assert client.get(f"/api/v1/persons/{'9' * 32}", params={"profile_id": U}).status_code == 404
    assert client.get(f"/api/v1/img/{ANNA}", params={"type": "Primary"}).status_code == 200
    assert any(isinstance(b, str) and b.startswith(f"/img/{ANNA}?type=person") for b in BILDER)


def test_profilbild_geht_durch(client):
    p = {x["name"]: x for x in client.get("/api/v1/profiles").json()}
    assert p["Markus"]["avatar"] == f"/api/v1/avatar/{U}?tag=u123" and p["Luke"]["avatar"] is None
    r = client.get(p["Markus"]["avatar"])
    assert r.status_code == 200 and r.content == b"PNG!" and r.headers["content-type"] == "image/png" and "max-age=31536000" in r.headers["cache-control"]
    assert BILDER[-1] == f"/intern/profil/{U}/bild"
    assert client.get(f"/api/v1/avatar/{'2' * 32}").status_code == 404
    assert client.get("/api/v1/avatar/nix").status_code == 400


def test_profil_pin(client):
    profile = {p["name"]: p for p in client.get("/api/v1/profiles").json()}
    assert profile["Luke"]["pin"] is True and profile["Markus"]["pin"] is False
    luke = "2" * 32
    assert client.post(f"/api/v1/profiles/{luke}/pin", json={"pin": "1234"}).json() == {"ok": True, "wait_s": 0, "message": None}
    falsch = client.post(f"/api/v1/profiles/{luke}/pin", json={"pin": "0"}).json()
    assert falsch["ok"] is False and falsch["message"] == "Falsche PIN."
    gesperrt = client.post(f"/api/v1/profiles/{luke}/pin", json={"pin": "gesperrt"}).json()
    assert gesperrt["wait_s"] == 30 and "30 Sekunden" in gesperrt["message"]
    assert client.post(f"/api/v1/profiles/{'9' * 32}/pin", json={"pin": "1"}).status_code == 404


def test_merkliste_umschalten_und_anzeigen(client):
    Medienlotse.schreib.clear()
    r = client.put(f"/api/v1/items/{M}/watchlist", json={"profile_id": U, "on": True})
    assert r.status_code == 200
    assert (f"/intern/status", {"profil": U, "titel": M, "merkliste": True}) in Medienlotse.schreib
    d = client.get(f"/api/v1/items/{M}", params={"profile_id": U}).json()
    assert d["watchlist_label"] == "" and d["favorite_label"] == "Auf Meine Liste"      # ein Knopf; der Fake meldet noch eine leere Liste
    assert r.json()["favorite_label"] in ("Auf Meine Liste", "Von Meiner Liste entfernen") and r.json()["watchlist_label"] == ""
    assert client.get("/api/v1/watchlist", params={"profile_id": U}).json()["message"].startswith("Meine Liste ist leer")
    assert client.get("/api/v1/favorites", params={"profile_id": U}).json()["message"].startswith("Meine Liste ist leer")


def test_wiedergabe_nimmt_voreinstellung_des_profils(client, monkeypatch):
    def spuren(wunsch, **req):
        monkeypatch.setattr(Lotse, "profile_prefs", lambda self, uid: wunsch)
        d = client.post("/api/v1/playback", json={"item_id": M, "profile_id": U, **req}).json()
        return [t["index"] for t in d["audio_tracks"] if t["selected"]], [t["index"] for t in d["subtitle_tracks"] if t["selected"]]
    assert spuren({"audio": "", "mode": "aus", "subtitle": "de"}) == ([1], [])
    assert spuren({"audio": "en", "mode": "immer", "subtitle": "de"}) == ([2], [3])
    assert spuren({"audio": "en", "mode": "immer", "subtitle": "de"}, subtitle_index=-1) == ([1], []), "ausdrückliche Wahl des Geräts gilt"


def test_zeit_endpunkt_fuer_mehrere_profile(client):
    ZEIT.update(rest_s=600, text="Noch 10 Minuten.")
    try:
        assert client.get("/api/v1/time", params={"profile_id": U}).json() == {"rest_s": 600, "text": "Noch 10 Minuten."}
        ZEIT.update(rest_s=None, text=None)
        assert client.get("/api/v1/time", params={"profile_id": U}).json() == {"rest_s": None, "text": None}
    finally:
        ZEIT.update(rest_s=None, text=None)


def test_sehzeit_sperrt_start_und_meldet_rest(client):
    Medienlotse.schreib.clear()
    ZEIT.update(rest_s=0, text="Die Fernsehzeit für heute ist aufgebraucht.")
    try:
        r = client.post("/api/v1/playback", json={"item_id": M, "profile_id": U})
        assert r.status_code == 409 and r.json()["detail"] == "Die Fernsehzeit für heute ist aufgebraucht."
        ZEIT.update(rest_s=240, text=None)
        assert client.post("/api/v1/playback", json={"item_id": M, "profile_id": U}).status_code == 200
        kopf = {"item_id": M, "profile_id": U, "session_id": "sitzung-1"}
        a = client.post("/api/v1/progress", json={**kopf, "event": "start"}).json()
        assert a["time_left_s"] == 240
        b = client.post("/api/v1/progress", json={**kopf, "event": "progress", "position_ms": 60_000}).json()
        assert b["time_left_s"] == 240
        assert any(p.endswith("/sehzeit") for p, _ in Medienlotse.schreib), "Zeit wird gemeldet"
        ZEIT.update(rest_s=None)
        assert client.post("/api/v1/progress", json={**kopf, "event": "stop", "position_ms": 70_000}).json()["time_left_s"] is None
    finally:
        ZEIT.update(rest_s=None, text=None)


def test_wer_schaut_und_wartungshinweis(client):
    Medienlotse.schreib.clear()
    HINWEIS[0] = None
    kopf = {"item_id": M, "profile_id": U, "session_id": "sitzung-3"}
    r = client.post("/api/v1/progress", json={**kopf, "event": "progress", "position_ms": 90_000, "duration_ms": 3_600_000}).json()
    assert r["notice"] is None
    assert ("/intern/schaut", {"profil": U, "titel": M, "ereignis": "progress", "position_ms": 90_000, "dauer_ms": 3_600_000}) in Medienlotse.schreib
    HINWEIS[0] = {"text": "Wartung in 5 Minuten", "in_s": 300, "ab": 1, "gesetzt": 0}
    try:
        r = client.post("/api/v1/progress", json={**kopf, "event": "progress", "position_ms": 100_000}).json()
        assert r["notice"] == {"text": "Wartung in 5 Minuten", "in_s": 300}
        assert client.post("/api/v1/progress", json={**kopf, "event": "start"}).json()["notice"]["in_s"] == 300, "auch beim Start"
        assert client.get("/api/v1/status").json()["notice"]["text"] == "Wartung in 5 Minuten"
    finally:
        HINWEIS[0] = None


def test_naechste_folge_meldet_abspann(client):
    Medienlotse.schreib.clear()
    kopf = {"item_id": M, "profile_id": U, "session_id": "sitzung-2", "event": "stop", "position_ms": 1_400_000, "duration_ms": 1_500_000}
    client.post("/api/v1/progress", json=kopf)
    assert not any(p == "/intern/abspann" for p, _ in Medienlotse.schreib), "ohne Klick wird nichts gemeldet"
    client.post("/api/v1/progress", json={**kopf, "next_pressed": True})
    assert [b for p, b in Medienlotse.schreib if p == "/intern/abspann"] == [{"titel": M, "position_ms": 1_400_000, "dauer_ms": 1_500_000}]


def test_wunschliste(client):
    Medienlotse.schreib.clear()
    q = {"profile_id": U}
    liste = client.get("/api/v1/wishes", params=q).json()
    assert [(w["title"], w["status_text"], w["kind"]) for w in liste["items"]] == [("Breaking Bad", "Wartet auf Freigabe", "series")]
    assert liste["items"][0]["image"] == "/api/v1/wishes/image?path=/abcde.jpg"
    treffer = client.get("/api/v1/wishes/search", params={**q, "q": "bad"}).json()["items"]
    assert [(t["title"], t["item_id"], t["wished"]) for t in treffer] == [("Breaking Bad", None, False), ("Matrix", M, False)]
    assert client.get("/api/v1/wishes/search", params={**q, "q": "b"}).json()["message"] == "Gib mindestens zwei Zeichen ein."
    neu = client.post("/api/v1/wishes", json={**q, "kind": "series", "tmdb_id": 1396, "title": "Breaking Bad", "year": 2008, "image_path": "/abcde.jpg"})
    assert neu.status_code == 200 and neu.json()["items"][0]["id"] == 5
    assert ("/intern/wuensche", {"profil": U, "art": "serie", "tmdb": 1396, "titel": "Breaking Bad", "jahr": 2008, "poster": "/abcde.jpg"}) in Medienlotse.schreib
    weg = client.delete("/api/v1/wishes/5", params=q).json()
    assert weg["items"] == [] and "Noch nichts gewünscht" in weg["message"]
    bild = client.get("/api/v1/wishes/image", params={"path": "/abcde.jpg", "w": 400})
    assert bild.status_code == 200 and bild.content == b"JPEG"
    assert client.get("/api/v1/wishes/image", params={"path": "/../x"}).status_code == 400


def test_fehlende_folgen_und_reihenfolgen(client):
    Medienlotse.schreib.clear()
    q = {"profile_id": U}
    s = client.get(f"/api/v1/items/{S}", params=q).json()
    assert s["seasons"][0]["number"] == 1
    f = client.get(f"/api/v1/series/{S}/missing", params=q).json()
    assert [(x["season"], x["title"], x["subtitle"], x["upcoming"], x["extras"]) for x in f["seasons"]] == [
        (0, "Extras", "2 Folgen", False, True), (2, "Staffel 2", "4 Folgen", False, False), (3, "Staffel 3", "6 Folgen · noch ohne Termin", True, False)]
    assert f["seasons"][1]["wish"] == {"id": -3, "status": "offen", "status_text": "Wartet auf Freigabe"} and f["seasons"][0]["wish"] is None
    assert [(x["season"], x["episode"], x["title"], x["subtitle"]) for x in f["episodes"]] == [(1, 3, "Teil 3", "S1 F3 · 3. 1. 2021")]
    assert f["orders"] == [{"id": "g1", "title": "DVD", "subtitle": "DVD · 3 Folgen"}]
    neu = client.post(f"/api/v1/series/{S}/missing/wish", json={**q, "season": 1, "episode": 3})
    assert neu.status_code == 200 and neu.json()["episodes"][0]["wish"]["id"] == -4
    assert (f"/intern/serie/{S}/wunsch", {"profil": U, "staffel": 1, "folge": 3}) in Medienlotse.schreib
    assert client.post(f"/api/v1/series/{S}/missing/wish", json={**q, "season": 99}).status_code == 400
    assert client.post(f"/api/v1/series/{'9' * 32}/missing/wish", json={**q, "season": 2}).status_code == 404
    assert client.get(f"/api/v1/series/{M}/missing", params=q).json() == {"series_id": M, "seasons": [], "episodes": [], "orders": []}
    o = client.get(f"/api/v1/series/{S}/orders/g1", params=q).json()
    g = o["groups"][0]
    assert o["title"] == "DVD" and g["available"] == 1 and [(x["number"], x["episode"], x["item"] is not None) for x in g["items"]] == [(1, 1, True), (2, 3, False)]
    assert g["items"][0]["item"]["id"] == F1
    assert client.get(f"/api/v1/series/{S}/orders/nein", params=q).status_code == 404


def test_wunsch_jetzt_verfuegbar_wird_hervorgehoben(client, monkeypatch):
    da = [{**WUENSCHE[0], "status": "verfuegbar", "kennung": M}]
    monkeypatch.setattr(sys.modules[__name__], "WUENSCHE", da)
    liste = client.get("/api/v1/wishes", params={"profile_id": U}).json()
    assert liste["available"] == 1 and liste["items"][0]["status_text"] == "Jetzt verfügbar" and liste["items"][0]["item_id"] == M
    zeilen = client.get("/api/v1/home", params={"profile_id": U}).json()["rows"]
    assert zeilen[0]["id"] == "wunsch_da" and zeilen[0]["title"] == "Dein Wunsch ist da"
    assert [c["id"] for c in zeilen[0]["items"]] == [M] and zeilen[0]["items"][0]["badge"] == "Jetzt verfügbar"


def test_aus_weiterschauen_entfernen(client):
    Medienlotse.schreib.clear()
    r = client.delete(f"/api/v1/items/{M}/continue", params={"profile_id": U})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert ("/intern/status", {"profil": U, "titel": M, "weiter_aus": True}) in Medienlotse.schreib
    assert client.delete(f"/api/v1/items/{'9' * 32}/continue", params={"profile_id": U}).status_code == 404

def test_verlauf(client):
    r = client.get("/api/v1/history", params={"profile_id": U}).json()
    assert [(c["type"], c["id"]) for c in r["items"]] == [("episode", F1), ("movie", M)]
    assert r["items"][0]["badge"] and r["items"][1]["badge"].startswith("Vor ") and r["items"][1]["title"] == "Matrix"


def test_empfehlungen(client, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "EMPFEHLUNGEN", EMPFEHLUNG)
    Medienlotse.schreib.clear()
    q = {"profile_id": U}
    r = client.get("/api/v1/recommendations", params=q).json()["items"]
    assert [(c["id"], c["badge"], c["subtitle"]) for c in r] == [(M, "Von Luke", "Unbedingt schauen")]
    zeilen = client.get("/api/v1/home", params=q).json()["rows"]
    assert zeilen[0]["id"] == "empfohlen" and zeilen[0]["items"][0]["badge"] == "Von Luke"
    ok = client.post(f"/api/v1/items/{M}/recommend", json={**q, "to_profile_id": "2" * 32, "note": "  Schau mal "})
    assert ok.status_code == 200 and "Luke" in ok.json()["message"]
    assert ("/intern/empfehlungen", {"von": U, "an": "2" * 32, "titel": M, "notiz": "Schau mal"}) in Medienlotse.schreib
    assert client.get(f"/api/v1/items/{M}", params=q).json()["recommendation_label"] == "Empfehlung ausblenden"
    assert client.get(f"/api/v1/items/{S}", params=q).json()["recommendation_label"] == ""
    assert client.delete(f"/api/v1/items/{M}/recommendation", params=q).json() == {"ok": True}
    assert ("/intern/empfehlungen/9?profil=" + U, None) in Medienlotse.schreib
    assert client.post(f"/api/v1/items/{'9' * 32}/recommend", json={**q, "to_profile_id": "2" * 32}).status_code == 404


def test_ueberrasch_mich(client):
    q = {"profile_id": U}
    c = client.get("/api/v1/library/movies/surprise", params=q)
    assert c.status_code == 200 and c.json()["type"] == "movie"
    assert {client.get("/api/v1/library/movies/surprise", params=q).json()["id"] for _ in range(30)} >= {M}, "wechselt zwischen den Filmen"
    assert client.get("/api/v1/library/series/surprise", params=q).json()["id"] == S
    assert client.get("/api/v1/library/movies/surprise", params={**q, "f": "genre:Western"}).status_code == 404
    assert client.get("/api/v1/library/movies/surprise", params={**q, "f": "unbekannt:x"}).status_code == 400


def test_live_tv(client):
    q = {"profile_id": U}
    d = client.get("/api/v1/live", params=q).json()
    assert d["categories"] == ["Sport", "Nachrichten"]
    assert d["channels"][0] == {"id": "3", "number": 1, "name": "Tagesschau", "logo": "/api/v1/live/3/logo", "group": "DE", "categories": ["Nachrichten"], "archive_days": 3, "favorite": True,
                                  "now": {"title": "Tagesschau", "start": 100.0, "stop": 200.0}, "next": {"title": "Wetter", "start": 200.0, "stop": 300.0}}
    assert d["channels"][1]["now"] is None and abs(d["time"] - time.time()) < 5
    assert d["slots"] == {"used": 2, "total": 3, "background": 1, "free": 1, "text": "2 von 3 Plätzen belegt (1 davon Hintergrund, weicht der Wiedergabe)"}
    e = client.get("/api/v1/live/3/epg", params={**q, "von": 50}).json()
    assert e["time"] == 150.0 and e["programmes"][0] == {"title": "Tagesschau", "start": 100.0, "stop": 200.0, "description": "Nachrichten", "has_image": False, "catchup": True}
    assert e["programmes"][1]["description"] is None and ("epg", "/intern/kanaele/3/epg?von=50.0") in BILDER
    assert client.get("/api/v1/live/99/epg", params=q).status_code == 404
    pv = client.get("/api/v1/live/3/preview", params=q)
    assert pv.status_code == 200 and pv.content == b"\xff\xd8ok" and pv.headers["x-alter"] == "300" and pv.headers["content-type"] == "image/jpeg"
    assert client.get("/api/v1/live/3/programme-image", params={**q, "start": 100}).status_code == 200
    assert ("bild", "/intern/kanaele/3/sendungsbild?start=100.0") in BILDER
    assert client.get("/api/v1/live/99/preview", params=q).status_code == 404
    assert e["programmes"][0]["has_image"] is False and e["programmes"][1]["catchup"] is False
    assert d["channels"][0]["archive_days"] == 3 and d["channels"][1]["archive_days"] == 0
    ar = client.get("/api/v1/live/3/catchup", params={**q, "start": 100})
    assert ar.status_code == 200 and ar.content == b"\x47ARCHIV" and ("archiv", None) in BILDER
    assert client.get("/api/v1/live/3/catchup", params={**q, "start": 101}).status_code == 404
    assert client.get("/api/v1/live/99/catchup", params={**q, "start": 100}).status_code == 404
    st = client.get("/api/v1/live/3/streams", params=q).json()
    assert st["status"] == {"state": "wechselt", "reason": "8 s kein Signal", "since": 5.0, "switches": 2, "seconds_without_picture": 3.5, "source": "2 Stream",
                            "alternatives": ["1 Stream"]}
    st.pop("status")
    assert st == {"current": "11", "streams": [{"id": "10", "label": "1 Stream · DE RTL FHD", "disturbed": True}, {"id": "11", "label": "2 Stream", "disturbed": False}]}
    assert client.post("/api/v1/live/3/streams", json={"profile_id": U, "stream": "10"}).json() == {"ok": True}
    assert ("/intern/kanaele/3/wechseln", {"stream": 10}) in Medienlotse.schreib
    assert client.post("/api/v1/live/3/streams", json={"profile_id": U, "stream": "12"}).status_code == 409
    assert client.post("/api/v1/live/3/streams", json={"profile_id": U, "stream": "13"}).status_code == 404
    assert client.post("/api/v1/live/3/streams", json={"profile_id": U, "stream": "x"}).status_code == 400
    assert client.post("/api/v1/live/99/streams", json={"profile_id": U, "stream": "10"}).status_code == 404
    assert client.put("/api/v1/live/3/favorite", json={"profile_id": U, "favorite": True}).json() == {"ok": True}
    assert ("/intern/kanaele/3/favorit", {"profil": U, "favorit": True}) in Medienlotse.schreib
    assert client.put("/api/v1/live/99/favorite", json={"profile_id": U, "favorite": True}).status_code == 404
    assert d["channels"][1]["logo"] is None and "marke" not in d["channels"][0] and "url" not in d["channels"][0]
    logo = client.get("/api/v1/live/3/logo")
    assert logo.status_code == 200 and logo.content == b"LOGO" and logo.headers["content-type"] == "image/png"
    assert client.get("/api/v1/live/4/logo").status_code == 404
    r = client.get("/api/v1/live/3/stream", params=q)
    assert r.status_code == 200 and r.content == b"\x47TS" and r.headers["content-type"] == "video/mp2t"
    assert ("live", None) in BILDER   # der Schlüssel geht nicht mit zum öffentlichen Live-Weg
    assert client.get("/api/v1/live/99/stream", params=q).status_code == 404


def test_live_tv_nicht_fuer_profile_mit_altersgrenze(client, monkeypatch):
    lotse = client.app.state.service.jf
    monkeypatch.setattr(lotse, "_profile", [{"id": U, "name": "Kind", "max_alter": 6}], raising=True)
    monkeypatch.setattr(lotse, "auffrischen", lambda *a, **k: None)
    assert client.get("/api/v1/live", params={"profile_id": U}).status_code == 403
    assert client.get("/api/v1/live/3/stream", params={"profile_id": U}).status_code == 403
    assert client.get("/api/v1/live/3/epg", params={"profile_id": U}).status_code == 403
    assert client.get("/api/v1/live/3/streams", params={"profile_id": U}).status_code == 403
    assert client.get("/api/v1/live/3/preview", params={"profile_id": U}).status_code == 403
    assert client.get("/api/v1/live/3/catchup", params={"profile_id": U, "start": 100}).status_code == 403
    assert client.post("/api/v1/live/3/streams", json={"profile_id": U, "stream": "10"}).status_code == 403


# ---- Trailer und Name ----

def test_name_comes_from_one_place(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "APP_NAME", "A & B")
    assert "<title>A &amp; B</title>" in client.get("/").text
    assert client.get("/api/v1/status").json()["name"] == "A & B"


def _tmdb_videos(monkeypatch, antworten):
    """TMDB nachgebaut: antworten[Sprache] = Trefferliste. Zählt die Abrufe."""
    abrufe = []

    def get(self, path, **params):
        abrufe.append((path, params.get("language")))
        return {"results": antworten.get(params.get("language"), [])}

    monkeypatch.setattr(Tmdb, "enabled", property(lambda s: True))
    monkeypatch.setattr(Tmdb, "_get", get)
    return abrufe


def test_trailer_standardmaessig_aus(client):
    assert client.get("/api/v1/status").json()["trailers"] == "off"
    assert client.get(f"/api/v1/items/{M}/trailer", params={"profile_id": U}).status_code == 404


def test_trailer_embed_waehlt_deutschen_trailer(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "TRAILER_MODE", "embed")
    abrufe = _tmdb_videos(monkeypatch, {"de-DE": [
        {"site": "Vimeo", "key": "vimeo", "type": "Trailer"},
        {"site": "YouTube", "key": "teaser1", "type": "Teaser", "official": True},
        {"site": "YouTube", "key": "dekey", "type": "Trailer", "official": True, "name": "Offizieller Trailer"}]})
    assert client.get("/api/v1/status").json()["trailers"] == "embed"
    r = client.get(f"/api/v1/items/{S}/trailer", params={"profile_id": U}).json()
    assert r["key"] == "dekey" and r["name"] == "Offizieller Trailer" and r["stream_url"] is None
    assert r["embed_url"].startswith("https://www.youtube-nocookie.com/embed/dekey")
    assert abrufe[0][0] == "/tv/9/videos"
    n = len(abrufe)
    client.get(f"/api/v1/items/{S}/trailer", params={"profile_id": U})
    assert len(abrufe) == n  # zweiter Abruf kommt aus dem Zwischenspeicher


def test_trailer_englisch_als_ausweg_und_stream(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "TRAILER_MODE", "stream")
    monkeypatch.setattr(config, "TRAILER_STREAM_URL", "http://127.0.0.1:3010/y/{key}")
    _tmdb_videos(monkeypatch, {"en-US": [{"site": "YouTube", "key": "enkey", "type": "Trailer"}]})
    r = client.get(f"/api/v1/items/{M}/trailer", params={"profile_id": U}).json()
    assert (r["key"], r["language"], r["stream_url"]) == ("enkey", "en-US", "http://127.0.0.1:3010/y/enkey")


def test_trailer_ohne_treffer_ist_404(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "TRAILER_MODE", "embed")
    _tmdb_videos(monkeypatch, {})
    assert client.get(f"/api/v1/items/{"3" * 32}/trailer", params={"profile_id": U}).status_code == 404

# ---- Geräte-Zugang ------------------------------------------------------------------------------------------

def test_ohne_geraet_geht_nichts(client):
    """Jede Route unter /api (außer Anmeldung des Geräts, Status und App-Update) verlangt ein freigegebenes Gerät; so bleibt es auch bei neuen Routen."""
    offen = ("/api/v1/auth/", "/api/v1/app/", "/api/v1/status")
    fremd = TestClient(client.app)       # ohne Schlüssel
    geprueft = 0
    for pfad, ops in client.app.openapi()["paths"].items():       # (die Schema-Seite im Netz ist aus, die Beschreibung selbst nicht)
        if not pfad.startswith("/api/") or pfad.startswith(offen):
            continue
        for methode in (m.upper() for m in ops):
            url = pfad.replace("{id}", M).replace("{kanal}", "3").replace("{wish_id}", "5").replace("{download_id}", "7").replace("{n}", "0") \
                .replace("{season_id}", "x").replace("{kind}", "movies").replace("{filter_id}", "genre").replace("{version}", M).replace("{index}", "0") \
                .replace("{path}", "master.m3u8").replace("{action}", "pause")
            r = fremd.request(methode, url, json={} if methode in ("POST", "PUT", "DELETE") else None)
            assert r.status_code == 401, f"{methode} {pfad} ist ohne Gerät erreichbar ({r.status_code})"
            assert r.headers["x-exflix-fehler"] == "geraet"
            geprueft += 1
    assert geprueft > 40
    assert fremd.get("/api/v1/img/" + M, headers={"Authorization": "Bearer falsch"}).status_code == 401
    assert fremd.get("/api/v1/stream/" + M).status_code == 401, "Originaldatei nur mit Gerät"
    for alt in ("/api/users", "/api/rows?userId=x", "/api/play?id=x&userId=y", "/api/status"):
        assert fremd.get(alt).status_code == 404, f"alter Endpunkt {alt} muss weg sein"
    for doku in ("/docs", "/redoc", "/openapi.json"):
        assert fremd.get(doku).status_code == 404
    assert fremd.get("/healthz").json() == {"ok": True} and fremd.get("/").status_code == 200


def test_status_ohne_geraet_zeigt_nur_den_namen(client):
    fremd = TestClient(client.app)
    d = fremd.get("/api/v1/status").json()
    assert d["name"] and d["index"] == {} and d["last_error"] is None and d["tmdb"] is False
    assert client.get("/api/v1/status").json()["index"] != {}


def test_geraet_anmelden_per_code(client):
    fremd = TestClient(client.app)
    r = fremd.post("/api/v1/auth/start", json={"name": "Wohnzimmer"})
    assert r.status_code == 200 and r.json()["code"] == "ABCD-EFGH" and r.json()["poll"] == "geheim-wartet"
    assert Medienlotse.schreib[-1][1]["name"] == "Wohnzimmer"
    assert fremd.post("/api/v1/auth/poll", json={"poll": "geheim-wartet"}).json() == {"status": "wartet", "token": None}
    assert fremd.post("/api/v1/auth/poll", json={"poll": "irgendwas"}).json()["status"] == "unbekannt"
    # TV: Schlüssel in der Antwort
    assert fremd.post("/api/v1/auth/poll", json={"poll": "geheim-ok"}).json() == {"status": "ok", "token": "neuer-schluessel"}
    # Browser: Schlüssel nur im HttpOnly-Cookie
    r = fremd.post("/api/v1/auth/poll", json={"poll": "geheim-ok", "cookie": True})
    assert r.json() == {"status": "ok", "token": None}
    set_cookie = r.headers["set-cookie"].lower()
    assert "exflix_geraet=neuer-schluessel" in set_cookie and "httponly" in set_cookie and "samesite=strict" in set_cookie


def test_anfragen_je_ip_begrenzt(client):
    fremd = TestClient(client.app)
    codes = [fremd.post("/api/v1/auth/start", json={}).status_code for _ in range(8)]
    assert 4 <= codes.count(200) <= 5 and codes[-1] == 429, codes      # (eine Anfrage hat der Test davor schon verbraucht)


def test_cookie_braucht_kopf_fuer_aenderungen(client, monkeypatch):
    GERAETE["cookie-schluessel"] = {"id": "g3", "name": "Browser", "sichtbar": [U], "zugriff": [U]}
    b = TestClient(client.app, cookies={"exflix_geraet": "cookie-schluessel"})
    assert b.get("/api/v1/me").json() == {"name": "Browser", "profile_ids": [U]}
    assert b.put(f"/api/v1/items/{M}/favorite", json={"profile_id": U, "on": True}).status_code == 403, "ohne X-Exflix kein Schreiben per Cookie"
    assert b.put(f"/api/v1/items/{M}/favorite", json={"profile_id": U, "on": True}, headers={"X-Exflix": "1"}).status_code == 200
    # Mit Kopf (TV-App) braucht es das nicht
    assert client.put(f"/api/v1/items/{M}/favorite", json={"profile_id": U, "on": True}).status_code == 200


def test_entferntes_geraet_ist_gesperrt(client):
    GERAETE["wegdamit"] = {"id": "g9", "name": "weg", "sichtbar": [U], "zugriff": [U]}
    c = TestClient(client.app, headers={"Authorization": "Bearer wegdamit"})
    assert c.get("/api/v1/me").status_code == 200
    del GERAETE["wegdamit"]
    client.app.state.zugang._cache.clear()           # (die Zwischenspeicherzeit abwarten wäre dasselbe)
    assert c.get("/api/v1/me").status_code == 401


def test_profil_mit_pin_ist_serverseitig_gesperrt(client):
    GERAETE["tv-schluessel"]["zugriff"] = [U]
    client.app.state.zugang._cache.clear()
    luke = PIN_PROFIL
    # PIN-Profil ist sichtbar, aber gesperrt: 423 statt Daten
    assert [p["id"] for p in client.get("/api/v1/profiles").json()] == [U, luke]
    r = client.get("/api/v1/home", params={"profile_id": luke})
    assert r.status_code == 423 and "PIN" in r.json()["detail"]
    assert client.get("/api/v1/search", params={"profile_id": luke, "q": "matrix"}).status_code == 423
    assert client.get("/api/v1/live", params={"profile_id": luke}).status_code == 423
    assert client.post("/api/v1/progress", json={"profile_id": luke, "item_id": M, "event": "stop", "position_ms": 1}).status_code == 423
    assert client.post("/api/v1/profiles/" + luke + "/pin", json={"pin": "0"}).json()["ok"] is False
    assert client.get("/api/v1/home", params={"profile_id": luke}).status_code == 423
    assert client.post("/api/v1/profiles/" + luke + "/pin", json={"pin": "1234"}).json()["ok"] is True
    assert client.get("/api/v1/search", params={"profile_id": luke, "q": "matrix"}).status_code == 200, "nach der PIN sofort offen"
    assert client.post("/api/v1/profiles/" + luke + "/lock").json() == {"ok": True}
    assert client.get("/api/v1/search", params={"profile_id": luke, "q": "matrix"}).status_code == 423, "nach dem Sperren wieder zu"


def test_kindergeraet_kennt_andere_profile_nicht(client):
    k = TestClient(client.app, headers={"Authorization": "Bearer kind-schluessel"})
    assert [p["id"] for p in k.get("/api/v1/profiles").json()] == [U]
    assert k.get("/api/v1/home", params={"profile_id": PIN_PROFIL}).status_code == 404
    assert k.post(f"/api/v1/profiles/{PIN_PROFIL}/pin", json={"pin": "1234"}).status_code == 404, "auch die PIN lässt sich dort nicht probieren"
    assert k.get("/api/v1/live", params={"profile_id": PIN_PROFIL}).status_code == 404


def test_logo_nur_von_oeffentlichen_rechnern():
    from recommender.media_lotse import _oeffentlich
    monkey = pytest.MonkeyPatch()
    monkey.setattr(config, "LOGO_INTERN", False)
    try:
        for intern in ("http://127.0.0.1/x.png", "http://192.168.1.9:8006/", "http://169.254.169.254/latest", "http://[::1]/", "ftp://x/y", "nichts"):
            assert not _oeffentlich(intern), intern
    finally:
        monkey.undo()



def test_vtt_verschieben():
    from recommender.media_lotse import vtt_verschieben
    vtt = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.500 line:90%\nHallo 00:00:09.000\n\n01:59:59.900 --> 02:00:00.000\nEnde"
    out = vtt_verschieben(vtt, 1500)
    assert "00:00:02.500 --> 00:00:04.000 line:90%" in out and "Hallo 00:00:09.000" in out and "02:00:01.400 --> 02:00:01.500" in out
    assert "00:00:00.000 --> 00:00:01.000" in vtt_verschieben(vtt, -1500), "nie unter 0"


def test_ladehinweis_in_worten_ohne_adresse(client):
    q = {"item_id": M, "profile_id": U}
    ZUSTAND[0] = {"phase": "laedt", "rate_mbs": 0.8, "geladen_mb": 50, "gesamt_mb": 200, "grenze_mbs": 3.0, "hinweis": {"code": "langsam", "rate_mbs": 0.8}}
    r = client.get("/api/v1/playback/hint", params=q).json()
    assert r["code"] == "langsam" and r["severity"] == "warn" and r["loaded_percent"] == 25
    assert r["text"] == "Der Anbieter lädt gerade nur mit 0,8 MB/s (gewünscht: ab 3,0 MB/s). Das dauert etwas länger."
    ZUSTAND[0] = {"hinweis": {"code": "anbieter_aus", "art": "http", "status": 503, "gewechselt": True}}
    r = client.get("/api/v1/playback/hint", params=q).json()
    assert r["text"] == "Der Anbieter antwortet mit Fehler 503. Ein anderer Anbieter springt ein." and r["severity"] == "warn"
    ZUSTAND[0] = {"hinweis": {"code": "abbruch", "art": "zeit", "prozent": 40}}
    assert "bei 40 %" in client.get("/api/v1/playback/hint", params=q).json()["text"]
    ZUSTAND[0] = {"phase": "laedt", "rate_mbs": 8.0}
    r = client.get("/api/v1/playback/hint", params=q).json()
    assert r["code"] is None and r["text"] is None and r["rate_mbs"] == 8.0
    assert client.get("/api/v1/playback/hint", params={"item_id": "unbekannt", "profile_id": U}).status_code in (404, 400, 422)
    ZUSTAND[0] = {}


def test_ladehinweis_reicht_pufferabschnitte_durch(client):
    q = {"item_id": M, "profile_id": U}
    ZUSTAND[0] = {"phase": "laedt", "abschnitte": [[0, 0.4], [0.7, 0.75], [0.9, 0.9], ["x"], [0.95, 1.4]]}
    r = client.get("/api/v1/playback/hint", params=q).json()
    assert r["buffered"] == [[0.0, 0.4], [0.7, 0.75], [0.95, 1.0]]
    ZUSTAND[0] = {}
    assert client.get("/api/v1/playback/hint", params=q).json()["buffered"] == []


def test_neues_profil_ist_sofort_da(client):
    """Im Medienlotsen frisch angelegtes Profil: nicht bis zur nächsten Erneuerung (10 Minuten) „Unbekanntes Profil“."""
    neu = "3" * 32
    svc = client.app.state.service
    assert client.get(f"/api/v1/home?profile_id={neu}").status_code == 404
    NEUE_PROFILE.append({"id": neu, "name": "Mia", "bild": None})
    alt = GERAETE["tv-schluessel"]["zugriff"]
    GERAETE["tv-schluessel"]["zugriff"] = [U, neu]
    try:
        svc._neu_zeit = -1e9                      # die Sperre gegen erfundene Kennungen gilt nur für kurz Zurückliegendes
        svc.jf._profile_zeit = None               # Profilliste und Geräterechte sind sonst bis zu 10 bzw. 15 Sekunden zwischengespeichert
        client.app.state.zugang._cache.clear()
        r = client.get(f"/api/v1/home?profile_id={neu}")
        assert r.status_code == 200 and r.json()["profile_id"] == neu
    finally:
        NEUE_PROFILE.clear()
        GERAETE["tv-schluessel"]["zugriff"] = alt


def test_abbruch_beim_senden_wird_nicht_als_serverfehler_protokolliert():
    import logging
    from recommender.main import _abbruch_ist_kein_fehler as f

    def satz(ex):
        return logging.LogRecord("uvicorn.error", logging.ERROR, "x", 1, "Exception in ASGI application", None, (type(ex), ex, None) if ex else None)
    assert f(satz(RuntimeError("Response content shorter than Content-Length")) ) is False
    assert f(satz(RuntimeError("Too little data for declared Content-Length"))) is False
    assert f(satz(RuntimeError("etwas anderes"))) is True and f(satz(None)) is True


def test_fehlende_teile_der_filmreihe(client):
    q = {"profile_id": U}
    r = client.get(f"/api/v1/movies/{M}/collection", params=q).json()
    assert r["name"] == "Matrix-Reihe" and r["available"] == 1
    assert [(p["tmdb_id"], p["title"], p["subtitle"], p["upcoming"]) for p in r["parts"]] == [(604, "Reloaded", "2003", False), (999, "Bald", "noch ohne Termin", True)]
    assert r["parts"][0]["wish"] == {"id": 7, "status": "offen", "status_text": "Wartet auf Freigabe"} and r["parts"][0]["image_path"] == "/r.jpg"
    assert r["parts"][1]["wish"] is None


def test_startseite_zeilen_ausblenden_und_filter_als_zeile(client):
    q = {"profile_id": U}
    STARTSEITE.update({"aus": [], "filter": []})
    ids = [r["id"] for r in client.get("/api/v1/home", params=q).json()["rows"]]
    assert ids
    lay = client.get("/api/v1/home/layout", params=q).json()
    assert [r["id"] for r in lay["rows"]] == ids and not any(r["hidden"] for r in lay["rows"])
    lay = client.put("/api/v1/home/layout", json={**q, "hidden": [ids[0]]}).json()
    assert [r["hidden"] for r in lay["rows"]][0] is True
    assert ids[0] not in [r["id"] for r in client.get("/api/v1/home", params=q).json()["rows"]]
    neu = client.post("/api/v1/home/filters", json={**q, "name": "Ungesehene Filme", "kind": "movies", "filters": ["status:unplayed"], "sort": "added"})
    assert neu.status_code == 200
    eigene = [r for r in neu.json()["rows"] if r["custom"]]
    assert [(r["title"], r["kind"]) for r in eigene] == [("Ungesehene Filme", "movies")]
    zeilen = client.get("/api/v1/home", params=q).json()["rows"]
    assert eigene[0]["id"] in [r["id"] for r in zeilen]
    assert client.post("/api/v1/home/filters", json={**q, "name": "x", "kind": "movies", "filters": ["nix:1"]}).status_code == 400
    fid = eigene[0]["id"][2:]
    weg = client.delete(f"/api/v1/home/filters/{fid}", params=q).json()
    assert not [r for r in weg["rows"] if r["custom"]]
    assert client.delete(f"/api/v1/home/filters/{fid}", params=q).status_code == 404
    STARTSEITE.update({"aus": [], "filter": []})


def test_geschmack_wischen_duell_und_vergessen(client):
    GESCHMACK["urteile"].clear()
    q = {"profile_id": U}
    r = client.get("/api/v1/taste", params=q).json()
    assert r["known"] == 0 and r["ready"] is False and r["left"] == 6
    sw = client.get("/api/v1/taste/swipe", params=q).json()
    ids = {c["id"] for c in sw["items"]}
    assert ids == {M, S}, "nur Titel mit Bild und Beschreibung"
    assert {c["id"] for c in client.get("/api/v1/taste/swipe", params={**q, "kind": "series"}).json()["items"]} == {S}
    assert client.get("/api/v1/taste/swipe", params={**q, "exclude": f"{M},{S}"}).json()["items"] == []
    d = client.get("/api/v1/taste/duel", params=q).json()
    assert d["a"] is None and d["b"] is None and d["message"], "ein Film und eine Serie bilden kein Paar"

    Medienlotse.schreib.clear()
    a = client.post("/api/v1/taste/answer", json={**q, "id": M, "answer": "love"}).json()
    assert a["known"] == 1 and ("/intern/geschmack", {"profil": U, "titel": M, "urteil": 2, "quelle": "swipe"}) in Medienlotse.schreib
    client.post("/api/v1/taste/answer", json={**q, "id": S, "answer": "dislike", "source": "bewertung"})
    assert GESCHMACK["urteile"] == {M: 2, S: -1}
    assert client.post("/api/v1/taste/answer", json={**q, "id": "9" * 32, "answer": "like"}).status_code == 404
    assert client.post("/api/v1/taste/answer", json={**q, "id": M, "answer": "super"}).status_code == 422

    GESCHMACK["urteile"].clear()
    client.post("/api/v1/taste/duel", json={**q, "a": M, "b": S, "pick": "a"})
    assert GESCHMACK["urteile"] == {M: 1, S: -1}
    client.post("/api/v1/taste/duel", json={**q, "a": M, "b": S, "pick": "both"})
    assert GESCHMACK["urteile"] == {M: 1, S: 1}
    assert client.post("/api/v1/taste/duel", json={**q, "a": M, "b": M, "pick": "a"}).status_code == 400

    sc = client.post("/api/v1/taste/scores", json={**q, "ids": [M, S]}).json()
    assert sc == {"ready": False, "scores": {}}, "zu wenig Antworten: keine Werte"
    assert client.delete(f"/api/v1/taste/{M}", params=q).json()["known"] == 1
    assert client.delete("/api/v1/taste", params=q).json()["known"] == 0 and GESCHMACK["urteile"] == {}


def test_geschmack_bewertung_nach_film(client):
    GESCHMACK["urteile"].clear()
    GESCHMACK["unbewertet"] = [{"titel": M, "art": "film", "zuletzt": "2026-12-30T10:00:00"}]
    try:
        r = client.get("/api/v1/taste", params={"profile_id": U}).json()
        assert [c["id"] for c in r["to_rate"]] == [M]
    finally:
        GESCHMACK["unbewertet"] = []
