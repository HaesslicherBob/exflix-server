"""T03: eigene Nutzerdaten, Doppelschreiben, Übernahme und Vergleich."""
import threading
from http.server import ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from recommender import nutzerdaten
from recommender.index import Index
from recommender.jellyfin import Jellyfin
from recommender.main import create_app
from recommender.store import Store
from recommender.tmdb import Tmdb
from tests.test_api import EP1, KEY, MOVIE, TWIN, USER, Fake, H, P, dashed, report
import json

A, B = "a" * 32, "b" * 32


def test_store_rules(tmp_path):
    s = Store(tmp_path / "x.db")
    s.apply_progress(USER, MOVIE, saved=False, played=False, position_ms=5_000)
    assert s.get(USER, MOVIE)["position_ms"] == 0  # nichts gespeichert
    s.apply_progress(USER, MOVIE, True, False, 45_000)
    assert s.get(USER, MOVIE)["position_ms"] == 45_000 and s.resumable(USER) == [MOVIE]
    s.apply_progress(USER, MOVIE, True, True, 3_500_000)
    g = s.get(USER, MOVIE)
    assert (g["played"], g["position_ms"], g["count"]) == (True, 0, 1) and s.resumable(USER) == []
    s.apply_progress(USER, MOVIE, True, True, 3_500_000)
    assert s.get(USER, MOVIE)["count"] == 2
    s.set_played(USER, MOVIE, False)
    assert s.get(USER, MOVIE)["played"] is False and s.get(USER, MOVIE)["count"] == 0
    s.set_favorite(USER, MOVIE, True)
    s.set_favorite(USER, MOVIE, True)  # doppelt ist harmlos
    assert s.favorites(USER) == [MOVIE] and s.counts(USER)["favoriten"] == 1
    s.set_favorite(USER, MOVIE, False)
    assert s.favorites(USER) == []


def test_store_survives_reopen(tmp_path):
    Store(tmp_path / "x.db").set_favorite(A, B, True)
    assert Store(tmp_path / "x.db").favorites(A) == [B]


@pytest.fixture()
def dual(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    idx = tmp_path / "index.json"
    idx.write_text(json.dumps({"items": [{"id": dashed(MOVIE), "name": "x", "type": "Movie", "year": 2003, "genres": "Drama",
                                          "tmdb": "7", "date_created": "2026-01-01"}]}))
    store = Store(tmp_path / "exflix.db")
    app = create_app(Jellyfin(f"http://127.0.0.1:{server.server_port}", KEY), Index(idx).load(), Tmdb(""), store=store)
    Fake.writes, Fake.seen, Fake.runtime, Fake.direct, Fake.resumable, Fake.series_date, Fake.placeholder = [], [], H, False, True, "", False
    with TestClient(app) as c:
        yield c, store
    server.shutdown()


def test_dual_write(dual):
    client, store = dual
    assert client.get("/api/v1/profiles").status_code == 200
    report(client, "stop", 45_000)
    assert store.get(USER, MOVIE)["position_ms"] == 45_000  # Jellyfin und eigene Tabelle gleich
    assert Fake.writes[-1][1]["PlaybackPositionTicks"] == 450_000_000
    report(client, "stop", 5_000)  # kurz: weder hier noch dort
    assert store.get(USER, MOVIE)["position_ms"] == 45_000
    assert report(client, "stop", 3_500_000)["played"] is True
    assert store.get(USER, MOVIE)["played"] is True
    client.put(f"/api/v1/items/{MOVIE}/favorite", json={"profile_id": USER, "on": True})
    assert store.favorites(USER) == [MOVIE]
    client.put(f"/api/v1/items/{MOVIE}/played", json={"profile_id": USER, "on": False})
    assert store.get(USER, MOVIE)["played"] is False
    # Titel, den das Profil nicht sehen darf: Jellyfin lehnt ab, eigene Tabelle bleibt unberührt
    assert client.put(f"/api/v1/items/{TWIN}/favorite", json={"profile_id": USER, "on": True}).status_code == 404
    assert store.favorites(USER) == [MOVIE]


class Stub:
    """Jellyfin-Attrappe mit festen Nutzerdaten für Übernahme und Vergleich."""
    def __init__(self, n=0):
        self.n = n

    def users(self):
        return [{"Id": dashed(A), "Name": "Eins"}]

    def get(self, path, **q):
        assert path == "/Items" and q["userId"] == dashed(A) or q["userId"] == A
        flt = q["Filters"]
        everything = {"IsPlayed": [(B, {"Played": True, "PlayCount": 2, "LastPlayedDate": "2026-12-01T00:00:00Z"})],
                      "IsResumable": [("c" * 32, {"PlaybackPositionTicks": 600_000_000, "LastPlayedDate": "2026-12-02T00:00:00Z"})],
                      "IsFavorite": [(B, {"Played": True, "IsFavorite": True, "PlayCount": 2})]}[flt]
        start, limit = q["StartIndex"], q["Limit"]
        return {"Items": [{"Id": i, "UserData": u} for i, u in everything][start:start + limit]}


def test_import_and_compare(tmp_path):
    store = Store(tmp_path / "x.db")
    jf = Stub()
    assert nutzerdaten.compare(jf, store)[0]["gleich"] is False  # vor der Übernahme
    assert nutzerdaten.import_all(jf, store) == {"Eins": 2}
    row = nutzerdaten.compare(jf, store)[0]
    assert row["gleich"] and row["eigen"] == {"gesehen": 1, "angefangen": 1, "favoriten": 1}
    assert store.get(A, "c" * 32)["position_ms"] == 60_000 and store.get(A, B)["count"] == 2
