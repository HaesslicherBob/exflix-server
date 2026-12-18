"""Die ganze App mit Lotse als Unterbau (Katalog und Nutzerdaten aus einem nachgebauten Medienlotsen)."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from recommender.index import Index
from recommender.lotse import Lotse
from recommender.main import create_app
from recommender.media_lotse import build_router
from recommender.tmdb import Tmdb
from tests.test_lotse import KATALOG, M, S, F1

U = "0f" * 16
BILDER = []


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
        if self.headers.get("Authorization") != "Bearer geheim":
            return self._json({"detail": "Kein Zugang"}, 401)
        if self.path.startswith("/img/"):
            BILDER.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", "5")
            self.end_headers()
            return self.wfile.write(b"BILD!")
        if self.path.endswith("/stand"):
            return self._json({"stand": "s1"})
        if self.path.startswith("/intern/profile"):
            return self._json([{"id": U, "name": "Markus"}])
        if self.path.startswith("/intern/nutzerdaten"):
            return self._json({"daten": {}, "favoriten": []})
        self._json(KATALOG)

    def do_PUT(self):
        import json
        n = int(self.headers.get("Content-Length") or 0)
        Medienlotse.schreib.append((self.path, json.loads(self.rfile.read(n))))
        self._json({})

    do_POST = do_PUT

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Medienlotse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    lotse = Lotse(f"http://127.0.0.1:{server.server_port}", "geheim")
    app = create_app(lotse, Index("x").load_data(lotse.index_daten()), Tmdb(""), 600, tmp_path_factory.mktemp("d") / "catalog.json",
                     media_router=build_router(lotse))
    with TestClient(app) as c:
        for _ in range(100):
            if app.state.service.ready:
                break
            time.sleep(0.05)
        assert app.state.service.ready, app.state.service.last_error
        yield c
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
    assert [c["title"] for c in client.get("/api/v1/search", params={"q": "mat", "profile_id": U}).json()["items"]] == ["Matrix"]
    seite = client.get("/api/v1/library/movies", params={"profile_id": U, "sort": "name"}).json()
    assert [c["title"] for c in seite["items"]] == ["Alter Film", "Matrix"] and seite["total"] == 2


def test_bild_geht_durch_und_wiedergabe_ist_noch_nicht_da(client):
    r = client.get(f"/api/v1/img/{M}", params={"type": "Primary", "w": 300})
    assert r.status_code == 200 and r.content == b"BILD!" and r.headers["content-type"] == "image/jpeg"
    assert BILDER[-1] == f"/img/{M}?type=poster&w=300"
    client.get(f"/api/v1/img/{F1}", params={"type": "Primary"})
    assert BILDER[-1].startswith(f"/img/{F1}?type=thumb")
    assert client.get(f"/api/v1/img/{M}", params={"type": "Logo"}).status_code == 404
    assert client.get(f"/api/v1/stream/{M}").status_code == 501
    r = client.post("/api/v1/playback", json={"item_id": M, "profile_id": U, "client": {"containers": ["mp4"], "video_codecs": ["h264"],
                                                                                      "audio_codecs": ["aac"], "max_bitrate": 20_000_000}})
    assert r.status_code == 501 and "A07" in r.json()["detail"]


def test_gesehen_markieren_geht_zum_medienlotsen(client):
    Medienlotse.schreib.clear()
    r = client.put(f"/api/v1/items/{M}/favorite", json={"profile_id": U, "on": True})
    assert r.status_code == 200
    assert (f"/intern/status", {"profil": U, "titel": M, "favorit": True}) in Medienlotse.schreib
