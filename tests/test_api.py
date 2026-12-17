"""Tests gegen ein nachgebautes Jellyfin (echter HTTP-Server, kein Zugriff aufs Heimnetz)."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from recommender.index import Index
from recommender.jellyfin import Jellyfin, norm_id
from recommender.main import create_app
from recommender.media import strip_key
from recommender.playback import safe_query
from recommender.present import age_text, clean_name, duration_text
from recommender.service import distinct
from recommender.tmdb import Tmdb

KEY = "geheim00geheim00geheim00geheim00"
USER, MOVIE, SERIES, SEASON, EP1, EP2, TWIN = (c * 32 for c in "a1234b5")
H = 36_000_000_000  # eine Stunde in Ticks
VIDEO = bytes(range(256)) * 8


def dashed(i):
    return f"{i[:8]}-{i[8:12]}-{i[12:16]}-{i[16:20]}-{i[20:]}".upper()


class Fake(BaseHTTPRequestHandler):
    writes: list = []
    seen: list = []
    runtime = H
    direct = False

    def log_message(self, *a): ...

    def out(self, data, status=200, ctype="application/json", **headers):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def item(self, i):
        base = {"Id": i, "ImageTags": {"Primary": "p"}, "BackdropImageTags": ["b"], "Overview": "Text",
                "Genres": ["Drama"], "ProviderIds": {"Tmdb": "7"}, "UserData": {}}
        if i == MOVIE:
            return {**base, "Type": "Movie", "Name": "Film (2003) [tmdbid-7]", "ProductionYear": 2003,
                    "RunTimeTicks": self.runtime, "OfficialRating": "FSK-16", "CommunityRating": 7.08,
                    "MediaSources": [{"Id": TWIN, "Name": "Stream"}, {"Id": MOVIE, "Name": "NAS"}],
                    "UserData": {"PlaybackPositionTicks": H // 4, "PlayCount": 2}}
        if i == SERIES:
            return {**base, "Type": "Series", "Name": "Serie"}
        if i in (EP1, EP2):
            n = 1 if i == EP1 else 2
            return {**base, "Type": "Episode", "Name": f"Teil {n}", "SeriesName": "Serie", "SeriesId": SERIES,
                    "SeasonId": SEASON, "ParentIndexNumber": 1, "IndexNumber": n, "RunTimeTicks": H}
        return None

    def handle_any(self):
        u = urlparse(self.path)
        q, p = {k: v[0] for k, v in parse_qs(u.query).items()}, u.path
        assert KEY not in self.path, "Key darf nie in der URL stehen"
        if KEY not in self.headers.get("Authorization", ""):
            return self.out({}, 401)
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else None
        Fake.seen.append((self.command, p, q, body))
        items = lambda ids: self.out({"Items": [x for x in map(self.item, ids) if x]})
        if p == "/Users":
            return self.out([{"Id": USER, "Name": "Test"}])
        if p == "/UserItems/Resume":
            return items([MOVIE])
        if p == "/Items":
            if "ids" in q:
                return items(q["ids"].split(","))
            if q.get("Filters") == "IsPlayed":
                return items([EP1])
            return items([MOVIE] if q.get("searchTerm") == "film" or q.get("Filters") == "IsFavorite" else [])
        if p.endswith("/PlaybackInfo"):
            if body.get("MediaSourceId") == TWIN:  # ausgefallene Quelle
                return self.out({}, 500)
            url = f"/videos/{dashed(MOVIE)}/master.m3u8?DeviceId=kino-000000000000&ApiKey={KEY}&VideoCodec=h264"
            return self.out({"PlaySessionId": "c" * 32, "MediaSources": [{
                "Id": MOVIE, "Name": "NAS", "SupportsDirectPlay": self.direct, "TranscodingUrl": url,
                "RunTimeTicks": H, "DefaultAudioStreamIndex": 1, "MediaStreams": [
                    {"Type": "Audio", "Index": 1, "DisplayTitle": "Deutsch"},
                    {"Type": "Subtitle", "Index": 2, "DisplayTitle": "Text", "IsTextSubtitleStream": True},
                    {"Type": "Subtitle", "Index": 3, "DisplayTitle": "Bild", "IsTextSubtitleStream": False}]}]})
        if p.endswith(".m3u8"):
            return self.out(f'#EXTM3U\n#EXT-X-MAP:URI="hls1/main/-1.mp4?ApiKey={KEY}"\n'
                            f"hls1/main/0.mp4?a=1&ApiKey={KEY}&b=2\n".encode(), ctype="application/x-mpegurl")
        if "/hls1/" in p:
            return self.out(b"segment", ctype="video/mp4")
        if p.endswith("/stream"):
            rng = self.headers.get("Range")
            if rng:
                a, b = rng.removeprefix("bytes=").split("-")
                part = VIDEO[int(a):int(b) + 1]
                return self.out(part, 206, "video/mp4", Content_Range=f"bytes {a}-{b}/{len(VIDEO)}")
            return self.out(VIDEO, ctype="video/mp4", Accept_Ranges="bytes")
        if "/Images/" in p:
            return self.out(b"bild", ctype="image/jpeg")
        if p.endswith("/Seasons"):
            return self.out({"Items": [{"Id": SEASON, "Name": "Staffel 1"}]})
        if p == "/Shows/NextUp":
            return items([EP2])
        if p.endswith("/Episodes"):
            return items([EP1, EP2] if q.get("startItemId") != EP2 else [EP2])
        if p.startswith("/UserItems/"):
            if self.command == "POST":
                Fake.writes.append((p, body))
                return self.out({})
            return self.out({"PlayCount": 2})
        if p.startswith("/Sessions/"):
            return self.out(b"", 204)
        if p.startswith("/Items/"):
            found = self.item(p.split("/")[2])
            return self.out(found or {}, 200 if found else 404)
        self.out({}, 404)

    do_GET = do_POST = do_HEAD = handle_any


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    path = tmp_path_factory.mktemp("d") / "index.json"
    row = lambda i, t, tmdb: {"id": dashed(i), "name": "x", "type": t, "year": 2003, "genres": "Drama|Krimi",
                              "tmdb": tmdb, "date_created": "2026-01-01"}
    path.write_text(json.dumps({"items": [row(MOVIE, "Movie", "7"), row(SERIES, "Series", "7"),
                                          row(TWIN, "Movie", "7")]}))
    app = create_app(Jellyfin(f"http://127.0.0.1:{server.server_port}", KEY), Index(path).load(), Tmdb(""))
    with TestClient(app) as c:
        for _ in range(100):
            if app.state.service.ready:
                break
            time.sleep(0.05)
        assert app.state.service.ready, app.state.service.last_error
        yield c
    server.shutdown()


@pytest.fixture(autouse=True)
def reset():
    Fake.writes, Fake.seen, Fake.runtime, Fake.direct = [], [], H, False


P = {"profile_id": USER}


def test_texts():
    assert clean_name("Matrix (2003) [tmdbid-604]", 2003) == "Matrix"
    assert [age_text(x) for x in ("FSK-16", "DE-12", "0", "TV-MA", None)] == ["FSK 16", "FSK 12", "FSK 0", "TV-MA", None]
    assert [duration_text(m * 60_000) for m in (45, 60, 138)] == ["45 Min.", "1 Std.", "2 Std. 18 Min."]


def test_norm_id():
    assert norm_id(dashed(MOVIE)) == MOVIE
    for bad in ("", "../../Users", "x" * 32, None):
        with pytest.raises(ValueError):
            norm_id(bad)


def test_movie_and_series_with_same_tmdb_id_stay_apart(client):
    index = client.app.state.service.rec.index
    assert index.by_tmdb_refs([("Series", "7")]) == [SERIES]
    item = lambda i, t: {"Id": i, "Type": t, "ProviderIds": {"Tmdb": "7"}}
    found = distinct([item(MOVIE, "Movie"), item(TWIN, "Movie"), item(SERIES, "Series")])
    assert [i["Id"] for i in found] == [MOVIE, SERIES]


def test_hidden_titles_never_show(client):
    """TWIN steht im Index, ist für das Profil aber nicht sichtbar (Kindersicherung)."""
    for path, params in (("/api/v1/home", P), ("/api/rows", {"userId": USER})):
        assert TWIN not in client.get(path, params=params).text
    for path in (f"/api/v1/items/{TWIN}?profile_id={USER}", f"/api/play?id={TWIN}&userId={USER}"):
        assert client.get(path).status_code == 404
    assert client.post("/api/v1/playback", json={"item_id": TWIN, "profile_id": USER}).status_code == 404


def test_home(client):
    home = client.get("/api/v1/home", params=P).json()
    rows = {r["id"]: r for r in home["rows"]}
    c = rows["weiterschauen"]["items"][0]
    assert (c["title"], c["progress"], c["play_label"]) == ("Film", 0.25, "Fortsetzen")
    assert c["progress_text"] == "Noch 45 Min." and c["meta"] == ["2003", "1 Std.", "FSK 16", "★ 7,1"]
    # Folge gesehen -> Genres der Serie zählen, Serie selbst ist ausgeschlossen
    assert [i["id"] for i in rows["fuer_dich"]["items"]] == [MOVIE]
    assert home["hero"]["id"]


def test_series_detail(client):
    d = client.get(f"/api/v1/items/{SERIES}", params=P).json()
    assert d["play_item_id"] == EP2 and d["play_hint"] == "S1 F2 · Teil 2" and d["selected_season_id"] == SEASON
    e = client.get(f"/api/v1/series/{SERIES}/episodes", params={**P, "season_id": SEASON}).json()
    assert [i["title"] for i in e["items"]] == ["1. Teil 1", "2. Teil 2"]


def test_search(client):
    assert client.get("/api/v1/search", params={**P, "q": "film"}).json()["items"][0]["id"] == MOVIE
    assert "Keine Treffer" in client.get("/api/v1/search", params={**P, "q": "zzz"}).json()["message"]


def test_key_never_leaves(client):
    play = client.post("/api/v1/playback", json={"item_id": MOVIE, "profile_id": USER})
    texts = [play.text, client.get(play.json()["url"]).text]
    for path in ("/api/v1/home", "/api/v1/profiles", f"/api/v1/items/{MOVIE}"):
        texts.append(client.get(path, params=P).text)
    texts += [client.get("/api/rows", params={"userId": USER}).text,
              client.get("/api/play", params={"userId": USER, "id": MOVIE}).text]
    assert all(KEY not in t and "apikey" not in t.lower() for t in texts)


def test_playlist_stays_usable(client):
    text = client.get(f"/api/v1/hls/{MOVIE}/main.m3u8?x=1").text
    assert 'URI="hls1/main/-1.mp4"' in text and "hls1/main/0.mp4?a=1&b=2" in text
    assert client.get(f"/api/v1/hls/{MOVIE}/hls1/main/0.mp4").content == b"segment"


@pytest.mark.parametrize("path", ["../../Users", "..%2f..%2fUsers", "hls1/../../../Users", "stream", "hls1/main/x.mp4"])
def test_hls_is_no_open_proxy(client, path):
    assert client.get(f"/api/v1/hls/{MOVIE}/{path}").status_code == 404
    assert not any(p == "/Users" for _, p, _, _ in Fake.seen)


def test_query_filter():
    assert safe_query(f"ApiKey={KEY}&api_key=x&a=1&b=h264,hevc&c=%0d%0aX") == "a=1&b=h264%2Chevc"
    assert strip_key(f"x?ApiKey={KEY}", KEY) == "x"


def test_stream_range(client):
    r = client.get(f"/api/v1/stream/{MOVIE}", headers={"Range": "bytes=10-19"})
    assert r.status_code == 206 and r.content == VIDEO[10:20] and r.headers["content-range"].endswith(f"/{len(VIDEO)}")
    assert client.head(f"/api/v1/stream/{MOVIE}").headers["content-length"] == str(len(VIDEO))


def test_playback(client):
    d = client.post("/api/v1/playback", json={"item_id": MOVIE, "profile_id": USER}).json()
    assert d["mode"] == "hls" and d["start_ms"] == 900_000
    # Erste Version fällt aus -> die zweite spielt; eine ausdrücklich gewählte wird nicht ersetzt
    assert [(v["label"], v["selected"]) for v in d["versions"]] == [("Stream", False), ("NAS", True)]
    assert client.post("/api/v1/playback", json={"item_id": MOVIE, "profile_id": USER,
                                                 "version_id": TWIN}).status_code == 502
    assert [bool(s["url"]) for s in d["subtitle_tracks"]] == [True, False]
    Fake.direct = True
    d = client.post("/api/v1/playback", json={"item_id": SERIES, "profile_id": USER, "start_ms": 0}).json()
    assert (d["mode"], d["item_id"], d["start_ms"]) == ("direct", EP2, 0)


def report(client, event, ms, duration=3_600_000):
    return client.post("/api/v1/progress", json={"item_id": MOVIE, "profile_id": USER, "event": event,
                                                 "position_ms": ms, "duration_ms": duration}).json()


def test_progress(client):
    assert report(client, "start", 0) == {"saved": False, "played": False}
    assert report(client, "progress", 5_000)["saved"] is False  # alte Position bleibt
    assert Fake.writes == []
    assert report(client, "stop", None)["saved"] is False  # vor dem ersten Bild abgebrochen
    assert Fake.writes == []
    report(client, "progress", 1_200_000)
    path, body = Fake.writes[-1]
    assert path == f"/UserItems/{MOVIE}/UserData" and body["PlaybackPositionTicks"] == 12_000_000_000
    assert report(client, "stop", 3_500_000)["played"] is True
    assert Fake.writes[-1][1]["Played"] is True and Fake.writes[-1][1]["PlayCount"] == 3


def test_progress_without_known_runtime(client):
    Fake.runtime = None
    assert report(client, "stop", 60_000, None) == {"saved": True, "played": False}


def test_old_app_contract(client):
    rows = client.get("/api/rows", params={"userId": USER}).json()
    assert "generated_at" in rows[-1]
    for row in rows[:-1]:
        for i in row["items"]:
            assert i["id"] and i["name"] and i["type"] in ("Movie", "Series", "Episode")
            assert i["image_url"].startswith("http://testserver/api/v1/img/")
            for form in (i["id"], dashed(i["id"])):
                p = client.get("/api/play", params={"id": form, "userId": USER})
                assert p.status_code == 200 and set(p.json()) == {"item_id", "name", "stream_url"}


def test_bad_input(client):
    assert client.get("/api/v1/home", params={"profile_id": "f" * 32}).status_code == 404
    assert client.get("/api/v1/items/..%2fUsers", params=P).status_code in (400, 404)
    assert client.get(f"/api/v1/img/{MOVIE}?type=Config").status_code == 422
