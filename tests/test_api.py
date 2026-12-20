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
from recommender.library import distinct
from recommender.tmdb import Tmdb

KEY = "geheim00geheim00geheim00geheim00"
USER, MOVIE, SERIES, SEASON, EP1, EP2, TWIN = (c * 32 for c in "a1234b5")
LIB, LIB_SMALL, LIB_SERIES = (c * 32 for c in "def")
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
                    "MediaSources": [{"Id": TWIN, "Name": "Stream"},
                                     {"Id": MOVIE, "Name": "NAS", "Protocol": "File", "Path": "/lotse/Film - 4 NAS.mkv"}],
                    "UserData": {"PlaybackPositionTicks": H // 4, "PlayCount": 2, "LastPlayedDate": "2026-12-10T10:00:00Z"}}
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
            assert q["parentId"] in (LIB, LIB_SMALL, LIB_SERIES)  # ohne Bibliothek fehlen Titel
            return items([MOVIE] if q["parentId"] == LIB and Fake.resumable else [])
        if p == "/Library/VirtualFolders":
            return self.out([{"Name": "Klein", "CollectionType": "movies", "ItemId": dashed(LIB_SMALL)},
                             {"Name": "Filme", "CollectionType": "movies", "ItemId": dashed(LIB)},
                             {"Name": "Serien", "CollectionType": "tvshows", "ItemId": LIB_SERIES}, {"Name": "Im Aufbau"}])
        if p == "/Genres":
            return self.out({"Items": [{"Name": "Drama"}, {"Name": "Krimi"}]})
        if p == "/Items/Filters":
            return self.out({"Genres": ["Drama"], "Years": [1994, 2003, 2024], "OfficialRatings": ["FSK-12", "DE-12", "FSK-6"],
                             "Tags": ["space war", "war", "love"]})
        if p == "/Items/Filters2":
            return self.out({"AudioLanguages": [{"Name": "German (deu)", "Value": "deu"}, {"Name": "German (ger)", "Value": "ger"}]})
        if p.startswith(("/UserFavoriteItems/", "/UserPlayedItems/")):
            Fake.writes.append((self.command, p, q.get("userId")))
            return self.out({})
        if p == "/Items" and q.get("parentId") == SERIES:
            return self.out({"Items": [{"Id": EP1, "UserData": {"LastPlayedDate": Fake.series_date}}]})
        if p == "/Items" and "parentId" in q:
            if q.get("Limit") == "0":
                assert q.get("userId")  # ohne Profil zählt Jellyfin falsch
                return self.out({"Items": [], "TotalRecordCount": {LIB: 900, LIB_SMALL: 5, LIB_SERIES: 70}[q["parentId"]]})
            if q.get("searchTerm") not in (None, "film"):
                return self.out({"Items": [], "TotalRecordCount": 0})
            assert q["collapseBoxSetItems"] == "false"
            one = SERIES if q["IncludeItemTypes"] == "Series" else MOVIE
            return self.out({"Items": [self.item(one)], "TotalRecordCount": 1234})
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
            if Fake.placeholder:  # NAS aus: leere Datei in Originalgröße
                return self.out(bytes(4096), 206, "video/mp4", Content_Range=f"bytes 0-4095/{len(VIDEO)}")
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

    do_GET = do_POST = do_DELETE = do_HEAD = handle_any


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
    Fake.resumable, Fake.series_date, Fake.placeholder = True, "", False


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


def test_nas_placeholder_is_marked_and_skipped(client):
    from recommender.playback import Availability
    Availability.TTL = 0
    d = client.get(f"/api/v1/items/{MOVIE}", params=P).json()
    assert [(v["source"], v["available"], v["selected"]) for v in d["versions"]] == [("Stream", True, True), ("NAS", True, False)]
    Fake.placeholder = True
    d = client.get(f"/api/v1/items/{MOVIE}", params=P).json()
    assert [(v["available"], v["note"]) for v in d["versions"]] == [(True, None), (False, "NAS ist aus")]
    r = client.post("/api/v1/playback", json={"item_id": MOVIE, "profile_id": USER, "version_id": MOVIE})
    assert r.status_code == 409 and "NAS ist aus" in r.json()["detail"]
    asked = [b.get("MediaSourceId") for m, p, q, b in Fake.seen if p.endswith("/PlaybackInfo")]
    client.post("/api/v1/playback", json={"item_id": MOVIE, "profile_id": USER})  # nur noch die Streamquelle
    asked = [b.get("MediaSourceId") for m, p, q, b in Fake.seen if p.endswith("/PlaybackInfo")][len(asked):]
    assert asked == [TWIN]


def test_version_details():
    from recommender.present import version_details
    src = {"Bitrate": 78_000_000, "MediaStreams": [
        {"Type": "Video", "Codec": "hevc", "VideoRangeType": "DOVIWithEL", "DvProfile": 7, "DvBlSignalCompatibilityId": 6},
        {"Type": "Audio", "Language": "deu", "Channels": 6}, {"Type": "Audio", "Language": "eng", "Channels": 6},
        {"Type": "Audio", "Language": "deu", "Channels": 6}]}
    assert version_details(src) == ["HEVC · Dolby Vision Profil 7 (Basis HDR10) · 78 Mbit/s", "Ton: Deutsch 5.1 · Englisch 5.1"]
    assert version_details({"Name": "Stream"}) == []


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
    assert report(client, "start", 0) == {"saved": False, "played": False, "time_left_s": None, "time_message": None}
    assert report(client, "progress", 5_000)["saved"] is False  # alte Position bleibt
    assert Fake.writes == []
    assert report(client, "stop", 20_000)["saved"] is False  # kurz hineingeschaut: alte Position bleibt
    assert report(client, "stop", None)["saved"] is False  # vor dem ersten Bild abgebrochen
    assert Fake.writes == []
    assert report(client, "stop", 45_000) == {"saved": True, "played": False, "time_left_s": None, "time_message": None}  # unter 5 %, zählt trotzdem
    assert Fake.writes[-1][1]["PlaybackPositionTicks"] == 450_000_000
    report(client, "progress", 1_200_000)
    path, body = Fake.writes[-1]
    assert path == f"/UserItems/{MOVIE}/UserData" and body["PlaybackPositionTicks"] == 12_000_000_000
    assert report(client, "stop", 3_500_000)["played"] is True
    assert Fake.writes[-1][1]["Played"] is True and Fake.writes[-1][1]["PlayCount"] == 3


def test_progress_without_known_runtime(client):
    Fake.runtime = None
    assert report(client, "stop", 60_000, None) == {"saved": True, "played": False, "time_left_s": None, "time_message": None}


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


def last(path):
    return [q for _, p, q, _ in Fake.seen if p == path][-1]


def test_browse(client):
    b = client.get("/api/v1/browse/movies", params=P).json()
    assert (b["title"], b["all_label"], b["genres"]) == ("Filme", "Alle Filme", ["Drama", "Krimi"])
    assert [r["id"] for r in b["rows"]][:2] == ["weiterschauen", "neu"]
    assert all(q["parentId"] == LIB and q["userId"] == USER for _, p, q, _ in Fake.seen
               if p == "/Items" and q.get("Limit") != "0")  # größte Bibliothek, immer mit Profil
    g = client.get("/api/v1/browse/movies", params={**P, "genre": "Drama"}).json()
    assert g["genre"] == "Drama" and "weiterschauen" not in [r["id"] for r in g["rows"]] and last("/Items")["genres"] == "Drama"
    assert client.get("/api/v1/browse/movies", params={**P, "genre": "Gibt es nicht"}).status_code == 400
    assert client.get("/api/v1/browse/musik", params=P).status_code == 422


def test_next_episode_joins_continue_watching(client):
    rows = client.get("/api/v1/browse/series", params=P).json()["rows"]
    card = rows[0]["items"][0]
    assert (rows[0]["id"], card["subtitle"], card["badge"]) == ("weiterschauen", "S1 F2 · Teil 2", "Nächste Folge")


@pytest.mark.parametrize("date, order", [("2026-12-11T10:00:00Z", [EP2, MOVIE]), ("2026-12-09T10:00:00Z", [MOVIE, EP2])])
def test_continue_watching_is_live_and_latest_first(client, date, order):
    Fake.series_date = date
    client.app.state.service.library.cache._data.clear()
    first = lambda: client.get("/api/v1/home", params=P).json()["rows"][0]
    assert first()["id"] == "weiterschauen" and [i["id"] for i in first()["items"]] == order
    Fake.resumable = False  # gerade zu Ende gesehen: ohne Neuaufbau weg
    assert [i["id"] for i in first()["items"]] == [EP2]


def test_library_options(client):
    o = client.get("/api/v1/library/movies/options", params=P).json()
    f = {x["id"]: x for x in o["filters"]}
    assert [x["label"] for x in f["age"]["options"]] == ["FSK 6", "FSK 12"]
    assert f["age"]["options"][1]["id"] == "FSK-12|DE-12" and f["audio"]["options"][0] == {"id": "deu|ger", "label": "Deutsch"}
    assert [x["label"] for x in f["year"]["options"]] == ["2024", "2003", "1994", "2020er", "2000er", "90er"]
    assert [x["label"] for x in f["library"]["options"]] == ["Filme", "Klein"]
    assert "episode_added" not in [x["id"] for x in o["sorts"]]
    tags = client.get("/api/v1/library/movies/options/tag", params={**P, "q": "war"}).json()
    assert [t["id"] for t in tags] == ["war", "space war"]


def test_library_page(client):
    d = client.get("/api/v1/library/movies", params={**P, "sort": "rating", "letter": "M", "start": 60, "f": [
        "genre:Drama", "genre:Krimi", "year:1990s", "status:unplayed", "age:FSK-12|DE-12", "quality:hd", "audio:deu|ger",
        f"library:{LIB_SMALL}"]}).json()
    q = last("/Items")
    assert (d["total_text"], d["next_start"]) == ("1.234 Filme", 61)
    assert q["genres"] == "Drama|Krimi" and q["years"].startswith("1990,") and q["years"].endswith("1999")
    assert (q["filters"], q["isHd"], q["nameStartsWith"], q["parentId"]) == ("IsUnplayed", "true", "M", LIB_SMALL)
    assert (q["sortBy"], q["sortOrder"], q["officialRatings"]) == ("CommunityRating,SortName", "Descending,Ascending", "FSK-12|DE-12")


@pytest.mark.parametrize("bad", [{"f": "x:1"}, {"f": "genre"}, {"f": "year:abc"}, {"f": "library:" + "9" * 32},
                                 {"sort": "x"}, {"letter": "ab"}, {"sort": "episode_added"}])
def test_library_rejects_unknown_input(client, bad):
    assert client.get("/api/v1/library/movies", params={**P, **bad}).status_code == 400


def test_random_order_is_stable_while_paging(client):
    client.get("/api/v1/library/movies", params={**P, "sort": "random"})
    before = len(Fake.seen)
    d = client.get("/api/v1/library/movies", params={**P, "sort": "random", "start": 60}).json()
    assert d["items"] == [] and d["next_start"] is None and len(Fake.seen) == before


def test_favorites_and_flags(client):
    assert [r["title"] for r in client.get("/api/v1/favorites", params=P).json()["rows"]] == ["Filme", "Serien"]
    r = client.put(f"/api/v1/items/{MOVIE}/favorite", json={"profile_id": USER, "on": True})
    assert r.json()["favorite_label"] and ("POST", f"/UserFavoriteItems/{MOVIE}", USER) in Fake.writes
    client.put(f"/api/v1/items/{MOVIE}/played", json={"profile_id": USER, "on": False})
    assert ("DELETE", f"/UserPlayedItems/{MOVIE}", USER) in Fake.writes
    Fake.writes = []
    assert client.put(f"/api/v1/items/{TWIN}/favorite", json={"profile_id": USER, "on": True}).status_code == 404
    assert Fake.writes == []


def test_name_comes_from_one_place(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "APP_NAME", "A & B")
    assert "<title>A &amp; B</title>" in client.get("/").text
    assert client.get("/api/v1/status").json()["name"] == "A & B"


def test_started_movies(client):
    """Jellyfins Filter IsResumable bleibt bei Filmen leer, die Liste kommt von /UserItems/Resume."""
    Fake.resumable = True
    d = client.get("/api/v1/library/movies", params={"profile_id": USER, "f": "status:resumable"}).json()
    assert [i["id"] for i in d["items"]] == [MOVIE] and d["next_start"] is None and d["total"] == 1


def source(id, name="3 Stream", path="http://x/1.mkv?t=1", video="h264", audio="aac", width=1920, range_="SDR", **more):
    return {"Id": id, "Name": name, "Path": path, "Protocol": "Http", "Container": "mkv", "Bitrate": 5_000_000, "MediaStreams": [
        {"Type": "Video", "Index": 0, "Codec": video, "Width": width, "VideoRangeType": range_},
        {"Type": "Audio", "Index": 1, "Codec": audio}], **more}


def test_direct_start_without_asking_jellyfin():
    from recommender.models import PlaybackRequest
    from recommender.playback import direct_source
    tv = {"containers": ["mkv"], "audio_codecs": ["aac"], "reads_tracks": True}
    ask = lambda src, client=tv, **more: direct_source(PlaybackRequest(item_id=MOVIE, profile_id=USER, client=client, **more), [src])
    known, unknown = source(MOVIE), source(MOVIE, MediaStreams=[], Container="strm")
    assert ask(known)["DefaultAudioStreamIndex"] == 1 and ask(known, audio_index=1) and ask(known, subtitle_index=-1)
    assert not ask(known, audio_index=2) and not ask(known, subtitle_index=3) and not ask(known, version_id=TWIN)
    assert not ask(known, {}) and not ask(source(MOVIE, audio="dts")) and not ask(source(MOVIE, video="hevc"))
    assert not ask(known, {**tv, "max_bitrate": 1_000_000}) and not ask(known, {**tv, "containers": ["none"]})
    assert ask(unknown) and not ask(unknown, {**tv, "reads_tracks": False}) and not ask(unknown, audio_index=1)


def test_versions_are_distinct_and_readable():
    from recommender.present import distinct_sources, version_labels
    title = "Film (2025) [tmdbid-7] - "
    four = [source("1", title + "3 Stream", "http://x/a.mkv", width=3840, range_="HDR10"), source("2", "1", "http://x/b.mkv"),
            source("3", "2", "http://x/c.mkv"), source("4", "3", "http://x/a.mkv", width=3840)]
    left = distinct_sources(four)
    assert [s["Id"] for s in left] == ["1", "2", "3"]
    assert version_labels(left) == ["Stream · 4K · HDR", "Stream · Full HD (1)", "Stream · Full HD (2)"]
    bare = [{"Id": "1", "Name": title + "2 Stream"}, {"Id": "2", "Name": "4K"}, {"Id": "3", "Name": title + "3 TO"}, {"Id": "4", "Name": "4 NAS 2"}]
    assert version_labels([{"Id": "1", "Name": "Air - Der Film (2007) - 3 TO"}]) == ["TO"]
    fresh = {"Id": "1", "Name": title + "3 TO", "Protocol": "File", "Path": "/lotse/Film - 3 TO.strm"}
    assert version_labels([fresh, {**fresh, "Name": title + "4 NAS", "Path": "/lotse/Film - 4 NAS.mkv"}]) == ["TO", "NAS"]
    assert version_labels(bare) == ["Stream", "Stream · 4K", "TO", "NAS"]


def test_catalog_finds_hdr_and_prefers_enabled_library(tmp_path):
    from recommender.catalog import Catalog

    class Jf:
        def folders(self):
            return [{"ItemId": LIB, "CollectionType": "movies", "LibraryOptions": {"Enabled": False}},
                    {"ItemId": LIB_SMALL, "CollectionType": "movies", "LibraryOptions": {"Enabled": True}}]

        def movie_page(self, folder, start, limit):
            film = lambda i, tmdb, *s: {"Id": i, "ProviderIds": {"Tmdb": tmdb}, "MediaSources": list(s)}
            return ([film("1" * 32, "7", source("1", width=3840, range_="DOVIWithHDR10")), film("2" * 32, "8", source("1", range_="HDR10"))]
                    if folder == LIB else
                    [film("3" * 32, "7", {"Name": "2 Stream 4K", "Protocol": "Http"}), film("4" * 32, "8", {"Name": "2 Stream", "Protocol": "Http"})])

    c = Catalog(Jf(), tmp_path / "c.json", pause=0)
    c.build()
    again = Catalog(Jf(), tmp_path / "c.json")
    again.load()
    for x in (c, again):
        assert x.find(LIB_SMALL, {"hdr"}) == x.find(LIB_SMALL, {"4k", "dv"}) == ["3" * 32]  # die 1080p-Fassung bleibt draußen
        assert x.prefer("1" * 32) == "3" * 32 and x.prefer("9" * 32) == "9" * 32 and x.twins(["3" * 32]) == {"1" * 32, "3" * 32}


def test_hdr_filter(client):
    hdr = {**P, "f": ["hdr:any", "quality:4k"]}
    assert "eingelesen" in client.get("/api/v1/library/movies", params=hdr).json()["message"]
    client.app.state.service.library.catalog.folders = {LIB: {MOVIE: [{"4k", "hdr", "quelle:TO"}, {"quelle:NAS"}], TWIN: [{"4k"}]}}
    for sort in ("name", "added", "rating", "age", "runtime", "played", "plays", "random"):
        d = client.get("/api/v1/library/movies", params={**hdr, "sort": sort, "order": "desc"}).json()
        assert [i["id"] for i in d["items"]] == [MOVIE] and d["total_text"] == "1 Film"
    assert client.get("/api/v1/library/movies", params={**P, "f": "hdr:any"}).json()["total"] == 1
    total = lambda *f: client.get("/api/v1/library/movies", params={**P, "f": f}).json()["total"]
    assert total("hdr:dv") == 0 and total("source:NAS") == total("source:NAS", "source:Stream") == total("source:TO", "hdr:any") == 1
    assert total("source:NAS", "hdr:any") == total("source:Stream") == 0  # gilt für dieselbe Fassung


def test_catalog_reads_series_sources(tmp_path):
    from recommender.catalog import Catalog

    class Jf:
        def folders(self):
            return [{"ItemId": LIB_SERIES, "CollectionType": "tvshows"}]

        def series_page(self, folder, start, limit):
            ep = lambda name: {"Name": name, "Protocol": "Http", "Path": "http://x/" + name}
            return [{"Id": SERIES, "ProviderIds": {}, "MediaSources": [ep("2 Stream"), ep("3 TO")]},
                    {"Id": "9" * 32, "ProviderIds": {}, "MediaSources": [ep("2 Stream")]}, {"Id": "8" * 32, "ProviderIds": {}, "MediaSources": []}]

    c = Catalog(Jf(), tmp_path / "c.json", pause=0)
    c.build()
    again = Catalog(Jf(), tmp_path / "c.json")
    again.load()
    for x in (c, again):
        assert x.knows(LIB_SERIES) and x.built
        assert x.find(LIB_SERIES, set(), {"TO"}) == [SERIES]
        assert sorted(x.find(LIB_SERIES, set(), {"Stream"})) == sorted([SERIES, "9" * 32])


def test_series_source_filter(client):
    series = {**P, "f": "source:TO"}
    assert "eingelesen" in client.get("/api/v1/library/series", params=series).json()["message"]
    client.app.state.service.library.catalog.folders = {LIB_SERIES: {SERIES: [{"quelle:TO", "quelle:Stream"}], "9" * 32: [{"quelle:Stream"}]}}
    total = lambda *f: client.get("/api/v1/library/series", params={**P, "f": f}).json()["total"]
    assert total("source:TO") == 1 and total("source:Stream") == total("source:TO", "source:Stream") == 1


def test_ts_profile_only_lists_codecs_that_fit():
    from recommender.models import ClientCaps, PlaybackRequest
    from recommender.playback import device_profile
    caps = ClientCaps(video_codecs=["h264", "hevc", "av1"], hls_container="ts")
    target = device_profile(PlaybackRequest(item_id="a", profile_id="b", client=caps))["TranscodingProfiles"][0]
    assert (target["Container"], target["VideoCodec"]) == ("ts", "h264,hevc")


# ---- Trailer ------------------------------------------------------------------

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
    assert client.get(f"/api/v1/items/{MOVIE}/trailer", params={"profile_id": USER}).status_code == 404


def test_trailer_embed_waehlt_deutschen_trailer(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "TRAILER_MODE", "embed")
    abrufe = _tmdb_videos(monkeypatch, {"de-DE": [
        {"site": "Vimeo", "key": "vimeo", "type": "Trailer"},
        {"site": "YouTube", "key": "teaser1", "type": "Teaser", "official": True},
        {"site": "YouTube", "key": "dekey", "type": "Trailer", "official": True, "name": "Offizieller Trailer"}]})
    assert client.get("/api/v1/status").json()["trailers"] == "embed"
    r = client.get(f"/api/v1/items/{SERIES}/trailer", params={"profile_id": USER}).json()
    assert r["key"] == "dekey" and r["name"] == "Offizieller Trailer" and r["stream_url"] is None
    assert r["embed_url"].startswith("https://www.youtube-nocookie.com/embed/dekey")
    assert abrufe[0][0] == "/tv/7/videos"
    n = len(abrufe)
    client.get(f"/api/v1/items/{SERIES}/trailer", params={"profile_id": USER})
    assert len(abrufe) == n  # zweiter Abruf kommt aus dem Zwischenspeicher


def test_trailer_englisch_als_ausweg_und_stream(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "TRAILER_MODE", "stream")
    monkeypatch.setattr(config, "TRAILER_STREAM_URL", "http://127.0.0.1:3010/y/{key}")
    _tmdb_videos(monkeypatch, {"en-US": [{"site": "YouTube", "key": "enkey", "type": "Trailer"}]})
    r = client.get(f"/api/v1/items/{MOVIE}/trailer", params={"profile_id": USER}).json()
    assert (r["key"], r["language"], r["stream_url"]) == ("enkey", "en-US", "http://127.0.0.1:3010/y/enkey")


def test_trailer_ohne_treffer_ist_404(client, monkeypatch):
    from recommender import config
    monkeypatch.setattr(config, "TRAILER_MODE", "embed")
    _tmdb_videos(monkeypatch, {})
    assert client.get(f"/api/v1/items/{TWIN}/trailer", params={"profile_id": USER}).status_code == 404
