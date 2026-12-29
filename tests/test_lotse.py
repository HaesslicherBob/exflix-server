"""Lotse: Katalog des Medienlotsen in der internen Datenform (BaseItemDto); present.py muss damit arbeiten."""
import pytest

from recommender.backend import BackendError
from recommender.lotse import Lotse, NichtUmgesetzt, kennung
from tests.lotse_fake import katalog_antwort, serien_von
from recommender.present import card, detail, distinct_sources, is_local_file, source_names, version_details, version_labels

M = "1" * 32
S = "2" * 32
F1, F2 = "a" * 32, "b" * 32
ANNA = "4" * 32
INFO = {"kennung": ANNA, "name": "Anna", "bild": True, "geburtstag": "1980-02-03", "todestag": None, "ort": "Wien, Österreich", "bio": "Leben von Anna"}


def fassung(i, label, art="strm", online=True, analyse=None, pfad=None):
    return {"id": i, "marke": "m" + i[:3], "label": label, "quelle": "A", "quelle_art": "xtream", "art": art, "pfad": pfad, "ext": "mkv",
            "groesse": 100, "online": online, "analyse": analyse}


ANALYSE = {"container": "matroska", "dauer": 7200.0, "bitrate": 8_000_000, "breite": 3840, "hoehe": 2160, "klasse": "4K", "vcodec": "hevc",
           "vprofil": "Main 10", "bittiefe": 10, "hdr": "hdr10",
           "ton": [{"nr": 1, "codec": "eac3", "kanaele": 6, "sprache": "deu", "titel": "", "standard": True},
                   {"nr": 2, "codec": "aac", "kanaele": 2, "sprache": "eng", "titel": "", "standard": False}],
           "untertitel": [{"nr": 3, "codec": "subrip", "text": True, "sprache": "deu", "erzwungen": False, "standard": False}]}

KATALOG = {"stand": "s1", "weiter": None, "titel": [
    {"id": M, "art": "film", "tmdb": 603, "imdb": "tt1", "name": "Matrix", "jahr": 1999, "poster": "/p.jpg", "hinzugefuegt": "2026-12-01T00:00:00+00:00",
     "meta": {"beschreibung": "Text", "genres": ["Action", "SciFi"], "freigabe": "FSK-16", "bewertung": 8.2, "laufzeit_min": 136, "slogan": "Wach auf",
              "besetzung": [{"name": "Anna", "rolle": "Eva", "bild": "/a.jpg", "id": 31, "kennung": ANNA}, {"name": "Ohne Kennung", "rolle": "X", "bild": None}], "regie": ["Bert"], "studios": ["Studio X"], "datum": "1999-03-31",
              "original": "The Matrix"},
     "fassungen": [fassung("c" * 32, "2 Stream", analyse=ANALYSE), fassung("d" * 32, "4 NAS", art="datei", online=False, pfad="/nas/Matrix.mkv")]},
    {"id": "3" * 32, "art": "film", "tmdb": 5, "imdb": None, "name": "Alter Film", "jahr": 1970, "poster": None, "hinzugefuegt": "2026-11-01T00:00:00+00:00",
     "meta": None, "fassungen": [fassung("e" * 32, "2 Stream")]},
    {"id": S, "art": "serie", "tmdb": 9, "imdb": None, "name": "7 vs. Wild", "jahr": 2021, "poster": "/s.jpg", "hinzugefuegt": "2026-12-10T00:00:00+00:00",
     "meta": {"beschreibung": "Serie", "genres": ["Doku", "Action"], "freigabe": "FSK-12", "status": "Ended",
              "besetzung": [{"name": "Anna", "rolle": "", "bild": "/a.jpg", "id": 31, "kennung": ANNA}]},
     "staffeln": [{"nr": 1, "name": "Staffel 1", "beschreibung": "S1", "bild": "/s1.jpg"}],
     "folgen": [{"id": F2, "staffel": 1, "folge": 2, "meta": None, "fassungen": [fassung("f" * 32, "2 Stream")]},
                {"id": F1, "staffel": 1, "folge": 1, "intro": {"von": 62.5, "bis": 82.5}, "outro": {"vor_ende": 45, "weiter_nach": 8}, "meta": {"name": "Teil 1", "beschreibung": "E1", "laufzeit_min": 45, "bild": "/e1.jpg", "datum": "2021-01-02"},
                 "fassungen": [fassung("9" * 32, "2 Stream"), fassung("8" * 32, "3 TO")]}]}]}


@pytest.fixture
def lotse():
    aufrufe = []
    nutzer = {"daten": {}, "favoriten": []}
    wiedergabe = {"weg": "direkt", "adresse": "/p/x.mkv"}

    def fetch(pfad, methode="GET", body=None):
        aufrufe.append(pfad if methode == "GET" else (methode, pfad, body))
        if pfad.endswith("/stand"):
            return {"stand": KATALOG["stand"]}
        if pfad.startswith("/intern/profile"):
            return [{"id": "0f" * 16, "name": "Markus", "max_alter": None}, {"id": "0e" * 16, "name": "Luke", "max_alter": 8}]
        if pfad.startswith("/intern/katalog/erlaubt"):
            return {"stand": "s1", "max_alter": 8, "ids": [S]}
        if pfad.startswith("/intern/nutzerdaten"):
            return {**nutzer, "serien": serien_von(KATALOG, nutzer["daten"])}
        if pfad.startswith("/intern/person/"):
            if pfad.endswith(ANNA):
                return INFO
            raise OSError("404")
        if pfad.startswith("/intern/wiedergabe"):
            return wiedergabe
        if pfad.startswith("/intern/hls"):
            return {"ok": True}
        return katalog_antwort(pfad, KATALOG, methode, body)
    t = [0.0]
    lo = Lotse("http://x", "t", fetch, now=lambda: t[0])
    lo.aufrufe, lo.zeit, lo.nutzer, lo.wiedergabe = aufrufe, t, nutzer, wiedergabe
    return lo


def test_filme_serien_und_form(lotse):
    film = lotse.item("u", M)
    assert (film["Type"], film["Name"], film["OfficialRating"], film["ProviderIds"]["Tmdb"], film["RunTimeTicks"]) == ("Movie", "Matrix", "FSK-16", "603", 136 * 60 * 10_000_000)
    c = card(film)
    assert (c.title, c.year, c.genres, c.images.poster is not None) == ("Matrix", 1999, ["Action", "SciFi"], True)
    assert "FSK 16" in c.meta and "★ 8,2" in c.meta
    assert card(lotse.item("u", "3" * 32)).images.poster is None, "ohne Poster kein Bild"
    assert film["BackdropImageTags"] == [] and card(film).images.card == card(film).images.poster, "Film: Karte = Poster, kein Hintergrund"
    assert lotse.item("u", S)["BackdropImageTags"] == ["b"]
    KATALOG["titel"][0]["meta"]["hintergrund"] = "/hg.jpg"
    lotse.auffrischen(erzwingen=True)
    try:
        assert lotse.item("u", M)["BackdropImageTags"] == ["b"], "Film mit Hintergrundpfad meldet einen Hintergrund"
    finally:
        del KATALOG["titel"][0]["meta"]["hintergrund"]
    assert "Thumb" not in lotse.item("u", M)["ImageTags"] and lotse.bild_ziel(M, "Thumb") == (M, "titelbild", None)
    KATALOG["titel"][0]["meta"]["titelbild"] = "/tb.jpg"
    lotse.auffrischen(erzwingen=True)
    try:
        assert lotse.item("u", M)["ImageTags"]["Thumb"] == "t"
        assert "/Thumb" in card(lotse.item("u", M)).images.card or "type=Thumb" in card(lotse.item("u", M)).images.card, "Karte nimmt die Miniaturansicht"
    finally:
        del KATALOG["titel"][0]["meta"]["titelbild"]
    with pytest.raises(BackendError):
        lotse.item("u", "0" * 32)


def test_fassungen_getrennt_nach_quelle(lotse):
    quellen = lotse.item("u", M)["MediaSources"]
    assert source_names(quellen) == ["Stream", "NAS"] and [is_local_file(q) for q in quellen] == [False, True]
    assert version_labels(quellen) == ["Stream · 4K · HDR", "NAS"]
    assert version_details(quellen[0])[0].startswith("HEVC") and "Ton: Deutsch 5.1" in version_details(quellen[0])[1]
    assert len(distinct_sources(quellen)) == 2
    assert lotse.first_bytes(M, quellen[0]["Id"]) != bytes(4096) and lotse.first_bytes(M, quellen[1]["Id"]) == bytes(4096), "offline = Nullbytes"
    sp = quellen[0]["MediaStreams"]
    assert [s["Type"] for s in sp] == ["Video", "Audio", "Audio", "Subtitle"] and quellen[0]["DefaultAudioStreamIndex"] == 1


def test_serie_staffeln_folgen_detail(lotse):
    s = lotse.item("u", S)
    seasons = lotse.seasons("u", S)
    assert [x["Name"] for x in seasons] == ["Staffel 1"] and s["ChildCount"] == 1
    folgen = lotse.episodes("u", S, seasonId=seasons[0]["Id"])
    assert [e["IndexNumber"] for e in folgen] == [1, 2], "nach Folge sortiert"
    assert (folgen[0]["Name"], folgen[1]["Name"]) == ("Teil 1", "Folge 2")
    assert lotse.next_up("u", S)["Id"] == F1 and lotse.episode_after("u", folgen[0])["Id"] == F2 and lotse.episode_after("u", folgen[1]) is None
    assert [e["Id"] for e in lotse.episodes("u", S, startItemId=F2)] == [F2]
    d = detail(s, seasons, lotse.next_up("u", S))
    assert d.seasons[0].title == "Staffel 1" and d.play_item_id == F1 and d.selected_season_id == d.seasons[0].id
    assert card(folgen[0], in_season=True).title == "1. Teil 1" and card(folgen[0]).subtitle.startswith("S1 F1")
    assert kennung("staffel", S, 1) == seasons[0]["Id"], "Staffel-IDs sind stabil"


def test_suche_filter_sortierung(lotse):
    q = lambda **p: [x["Name"] for x in lotse.query(**p)[0]]
    assert q(includeItemTypes="Movie", sortBy="SortName") == ["Alter Film", "Matrix"]
    assert q(IncludeItemTypes="Movie,Series", sortBy="DateCreated", sortOrder="Descending") == ["7 vs. Wild", "Matrix", "Alter Film"]
    assert q(searchTerm="wil") == ["7 vs. Wild"] and q(searchTerm="vs wild") == ["7 vs. Wild"] and q(searchTerm="xyz") == []
    assert q(genres="Action", sortBy="SortName") == ["7 vs. Wild", "Matrix"] and q(genres="Doku") == ["7 vs. Wild"]
    assert q(years="1970,1999", includeItemTypes="Movie", sortBy="SortName") == ["Alter Film", "Matrix"]
    assert q(minCommunityRating=7.5) == ["Matrix"] and q(nameStartsWith="M") == ["Matrix"] and q(nameLessThan="A") == ["7 vs. Wild"]  # „#“: Titel vor „A“
    seite, gesamt = lotse.query(includeItemTypes="Movie", Limit=1, StartIndex=1, sortBy="SortName")
    assert ([x["Id"] for x in seite], gesamt) == ([M], 2), "Seite und Gesamtzahl"
    assert q(includeItemTypes="Movie", sortBy="CommunityRating,SortName", sortOrder="Descending,Ascending")[0] == "Matrix"
    assert sorted(q(sortBy="Random")) == sorted(["Matrix", "Alter Film", "7 vs. Wild"])
    assert lotse.newest_ids(None, 2) == [S, M]
    assert lotse.genre_names("u", kennung("bibliothek", "Movie"), "Movie") == ["Action", "SciFi"]
    assert lotse.filter_values("u", kennung("bibliothek", "Movie"), "Movie")["Years"] == [1970, 1999]
    sprachen = lotse.filter_values("u", kennung("bibliothek", "Movie"), "Movie")["AudioLanguages"]
    assert sprachen and all(set(s) == {"Value", "Name"} for s in sprachen), "Form {Value, Name}, nicht nackte Texte"
    assert {"deu", "eng"} <= {s["Value"] for s in sprachen}
    assert lotse.studio_names("u", kennung("bibliothek", "Movie"), "Movie", "stu") == ["Studio X"]
    assert lotse.similar("u", S) == [] and lotse.similar("u", M) == [], "nur gleiche Art; die übrigen Filme teilen kein Genre"


def test_bibliotheken_und_ordnung(lotse):
    assert [(f["Name"], f["CollectionType"]) for f in lotse.folders()] == [("Filme", "movies"), ("Serien", "tvshows")]
    film_ordner = lotse.folders()[0]["ItemId"]
    assert [x["Name"] for x in lotse.movie_page(film_ordner, 0, 10)] == ["Alter Film", "Matrix"]
    assert lotse.ordered_ids("u", film_ordner, "Movie", sortBy="SortName") == ("3" * 32, M)
    assert [u["Name"] for u in lotse.users()] == ["Markus", "Luke"]
    assert lotse.query(parentId=lotse.folders()[1]["ItemId"], IncludeItemTypes="Series", Limit=0)[1] == 1


def test_stand_wird_hoechstens_alle_30_sekunden_erfragt(lotse):
    lotse.item("u", M)
    lotse.item("u", M)
    assert lotse.aufrufe.count("/intern/katalog/stand") == 1
    lotse.zeit[0] = 31
    lotse.item("u", M)
    assert lotse.aufrufe.count("/intern/katalog/stand") == 2 and sum(a.startswith("/intern/katalog?") for a in lotse.aufrufe) == 1, "gleicher Stand: nicht neu lesen"


def test_filter_bildklasse_und_untertitel(lotse):
    q = lambda **p: [x["Name"] for x in lotse.query(userId=U, includeItemTypes="Movie", **p)[0]]
    gemessen = [x["Name"] for x in lotse.query(userId=U, includeItemTypes="Movie")[0]
                if any(s.get("Type") == "Video" for m in x.get("MediaSources") or [] for s in m["MediaStreams"])]
    assert q(isHd="true") == gemessen == ["Matrix"] or set(q(isHd="true")) <= set(gemessen), "nur Gemessenes ist ein Treffer"
    assert q(isHd="false") == []
    assert set(q(hasSubtitles="true")) <= set(gemessen)


def test_wiedergabe_direkt_und_hls(lotse):
    profil = {"DirectPlayProfiles": [{"Container": "mp4,mkv"}]}
    r = lotse.playback_info(U, M, {"DeviceProfile": profil, "MediaSourceId": "c" * 32, "StartTimeTicks": 90 * 10_000_000, "AudioStreamIndex": 2}, "d")
    q = r["MediaSources"][0]
    assert q["SupportsDirectPlay"] is True and "TranscodingUrl" not in q and len(r["PlaySessionId"]) == 32
    frage = [a for a in lotse.aufrufe if isinstance(a, str) and a.startswith("/intern/wiedergabe")][-1]
    assert "geraet=nokia" in frage and "start=90.0" in frage and "ton=2" in frage and "/intern/wiedergabe/m" + ("c" * 3) in frage
    lotse.wiedergabe.clear()
    lotse.wiedergabe.update({"weg": "umpacken", "sitzung": "ab" * 8, "adresse": "/intern/hls/x/index.m3u8"})
    r = lotse.playback_info(U, M, {"DeviceProfile": {"DirectPlayProfiles": [{"Container": "mp4"}]}}, "d")
    assert r["MediaSources"][0]["TranscodingUrl"] == "/hls?sid=" + "ab" * 8 and r["MediaSources"][0]["SupportsDirectPlay"] is False
    assert "geraet=browser" in [a for a in lotse.aufrufe if isinstance(a, str) and a.startswith("/intern/wiedergabe")][-1]
    lotse.report_stopped("d", M, r["PlaySessionId"])
    assert ("DELETE", "/intern/hls/" + "ab" * 8, None) in lotse.aufrufe
    lotse.report_stopped("d", M, r["PlaySessionId"])   # zweites Mal: nichts mehr zu beenden
    assert lotse.aufrufe.count(("DELETE", "/intern/hls/" + "ab" * 8, None)) == 1
    with pytest.raises(BackendError):
        lotse.playback_info(U, M, {"MediaSourceId": "d" * 32}, "d")   # NAS-Fassung ist offline
    assert lotse.quelle(M)["Id"] == "c" * 32 and lotse.quelle(F1)["Id"] == "9" * 32 and lotse.quelle("0" * 32) is None


U = "0f" * 16


def test_userdata_an_titeln_und_serien(lotse):
    lotse.nutzer.update({"daten": {M: {"position_ms": 600_000, "gesehen": False, "anzahl": 0, "zuletzt": "2026-12-02"},
                                   F1: {"position_ms": 0, "gesehen": True, "anzahl": 2, "zuletzt": "2026-12-03"},
                                   F2: {"position_ms": 0, "gesehen": True, "anzahl": 1, "zuletzt": "2026-12-04"}}, "favoriten": [M]})
    film = lotse.item(U, M)
    assert film["UserData"] == {"Played": False, "PlaybackPositionTicks": 600_000 * 10_000, "PlayCount": 0, "IsFavorite": True, "IsWatchlist": True, "LastPlayedDate": "2026-12-02"}
    c = card(film)
    assert (c.favorite, c.play_label, c.progress_text.startswith("Noch")) == (True, "Fortsetzen", True)
    serie = lotse.item(U, S)
    assert serie["UserData"]["Played"] is True and serie["UserData"]["LastPlayedDate"] == "2026-12-04"
    assert lotse.seasons(U, S)[0]["UserData"]["Played"] is True
    assert lotse.item("", M)["UserData"] == {}, "ohne Profil kein UserData"


def test_weiterschauen_und_naechste_folge(lotse):
    lotse.nutzer.update({"daten": {M: {"position_ms": 600_000, "gesehen": False, "anzahl": 0, "zuletzt": "2026-12-02"},
                                   F1: {"position_ms": 0, "gesehen": True, "anzahl": 1, "zuletzt": "2026-12-03"}}, "favoriten": []})
    lib_f, lib_s = (f["ItemId"] for f in lotse.folders())
    assert [x["Id"] for x in lotse.resume(U, lib_f)] == [M] and lotse.resume(U, lib_s) == []
    assert [x["Id"] for x in lotse.next_up_all(U, lib_s)] == [F2] and lotse.next_up_all(U, lib_f) == []
    assert lotse.next_up(U, S)["Id"] == F2
    assert lotse.series_last_played(U, S) == "2026-12-03"
    assert [x["Id"] for x in lotse.recently_played(U)] == [F1]
    lotse.nutzer["daten"][F2] = {"position_ms": 120_000, "gesehen": False, "anzahl": 0, "zuletzt": "2026-12-05"}
    lotse._nd.clear()
    assert [x["Id"] for x in lotse.resume(U, lib_s)] == [F2] and lotse.next_up_all(U, lib_s) == [], "laufende Folge steht bei Weiterschauen"
    assert lotse.next_up(U, S)["Id"] == F2
    lotse.nutzer["daten"] = {}
    lotse._nd.clear()
    assert lotse.next_up(U, S)["Id"] == F1, "ohne Verlauf die erste Folge"


def test_weiterschauen_zaehlt_die_zuletzt_angespielte_folge(lotse):
    lib_f, lib_s = (f["ItemId"] for f in lotse.folders())
    # F2 früher angefangen, danach F1 zu Ende gesehen: die zuletzt gesehene (F1) bestimmt, nicht die ältere offene F2
    lotse.nutzer.update({"daten": {F2: {"position_ms": 120_000, "gesehen": False, "anzahl": 0, "zuletzt": "2026-12-01"},
                                   F1: {"position_ms": 0, "gesehen": True, "anzahl": 1, "zuletzt": "2026-12-03"}}, "favoriten": []})
    assert lotse.resume(U, lib_s) == [], "die ältere offene Folge verdrängt nicht die zuletzt gesehene"
    assert [x["Id"] for x in lotse.next_up_all(U, lib_s)] == [F2]
    # umgekehrt: die offene Folge ist die jüngste -> sie steht bei Weiterschauen, kein „nächste“
    lotse.nutzer["daten"][F2]["zuletzt"] = "2026-12-05"
    lotse._nd.clear()
    assert [x["Id"] for x in lotse.resume(U, lib_s)] == [F2] and lotse.next_up_all(U, lib_s) == []


def test_filter_und_sortierung_nach_nutzerdaten(lotse):
    lotse.nutzer.update({"daten": {M: {"position_ms": 0, "gesehen": True, "anzahl": 3, "zuletzt": "2026-12-02"},
                                    "3" * 32: {"position_ms": 60_000, "gesehen": False, "anzahl": 0, "zuletzt": "2026-12-03"}}, "favoriten": ["3" * 32]})
    q = lambda **p: [x["Name"] for x in lotse.query(userId=U, includeItemTypes="Movie", **p)[0]]
    assert q(filters="IsPlayed") == ["Matrix"] and q(filters="IsUnplayed") == ["Alter Film"]
    assert q(filters="IsFavorite") == ["Alter Film"] and q(filters="IsResumable") == ["Alter Film"]
    assert q(sortBy="PlayCount", sortOrder="Descending")[0] == "Matrix" and q(sortBy="DatePlayed", sortOrder="Descending")[0] == "Alter Film"
    with pytest.raises(NichtUmgesetzt):
        lotse.query(includeItemTypes="Movie", filters="IsPlayed")


def test_merkliste_im_katalog(lotse):
    lotse.nutzer.update({"daten": {}, "favoriten": [], "merkliste": [M]})
    assert lotse.item(U, M)["UserData"]["IsWatchlist"] is True
    assert [x["Name"] for x in lotse.query(userId=U, includeItemTypes="Movie", filters="IsWatchlist")[0]] == ["Matrix"]
    lotse.set_flag(U, M, "watchlist", False)
    assert [a for a in lotse.aufrufe if isinstance(a, tuple)][-1] == ("PUT", "/intern/status", {"profil": U, "titel": M, "merkliste": False})


def test_schreiben_geht_an_den_medienlotsen(lotse):
    lotse.set_flag(U, M, "favorite", True)
    lotse.set_flag(U, S, "played", True)
    lotse.save_user_data(U, M, {"PlaybackPositionTicks": 900_000 * 10_000})
    lotse.save_user_data(U, M, {"Played": True, "PlayCount": 1})
    puts = [a for a in lotse.aufrufe if isinstance(a, tuple)]
    assert puts[0] == ("PUT", "/intern/status", {"profil": U, "titel": M, "merkliste": True})
    assert [a[2]["titel"] for a in puts[1:3]] == [F1, F2], "Serie als gesehen: jede Folge"
    assert puts[3][1:] == ("/intern/fortschritt", {"profil": U, "titel": M, "ereignis": "progress", "position_ms": 900_000, "dauer_ms": 136 * 60_000})
    assert puts[4][2]["ereignis"] == "stop" and puts[4][2]["position_ms"] == puts[4][2]["dauer_ms"] == 136 * 60_000


def test_folgen_nur_bei_bedarf(lotse):
    lotse.auffrischen()
    assert any("folgen=false" in a for a in lotse.aufrufe if isinstance(a, str)), "Katalog wird schlank geholt"
    assert not any("/folgen" in a for a in lotse.aufrufe if isinstance(a, str)), "beim Start keine Folgen"
    assert lotse._folgen == {} and lotse.seasons(U, S)[0]["IndexNumber"] == 1, "Staffeln gibt es schon ohne Folgenliste"
    assert [e["Id"] for e in lotse.episodes(U, S)] == [F1, F2]
    n = len([a for a in lotse.aufrufe if isinstance(a, str) and "/folgen" in a])
    lotse.episodes(U, S)
    assert len([a for a in lotse.aufrufe if isinstance(a, str) and "/folgen" in a]) == n, "zweites Mal aus dem Speicher"
    lotse._folgen.clear()
    lotse._ep.clear()
    assert lotse.item(U, F1)["Type"] == "Episode", "einzelne Folge ohne die ganze Serie"
    assert any(isinstance(a, tuple) and a[1] == "/intern/folgen" for a in lotse.aufrufe)


def test_gesehen_ohne_folgenlisten(lotse):
    lotse.nutzer.update({"daten": {F1: {"position_ms": 0, "gesehen": True, "anzahl": 1, "zuletzt": "2026-12-03"}}, "favoriten": []})
    serie, staffel = lotse.item(U, S), lotse.seasons(U, S)[0]
    assert serie["UserData"]["Played"] is False and staffel["UserData"]["Played"] is False
    lotse.nutzer["daten"][F2] = {"position_ms": 0, "gesehen": True, "anzahl": 1, "zuletzt": "2026-12-04"}
    lotse._nd.clear()
    assert lotse.item(U, S)["UserData"]["Played"] is True and lotse.seasons(U, S)[0]["UserData"]["Played"] is True
    assert lotse.item(U, S)["UserData"]["LastPlayedDate"] == "2026-12-04"
    assert lotse._folgen == {}, "„gesehen“ braucht keine Folgenliste"


def test_speicher_begrenzt(lotse, monkeypatch):
    import recommender.lotse as modul
    monkeypatch.setattr(modul, "SERIEN_MERKEN", 1)
    lotse.episodes(U, S)
    assert len(lotse._folgen) == 1


def test_unbekannte_serie_beim_medienlotsen_ist_keine_fehlerseite(lotse):
    import urllib.error
    echt = lotse._fetch

    def kaputt(pfad, *a, **k):
        if pfad.startswith("/intern/serie/"):
            raise urllib.error.HTTPError(pfad, 404, "nicht gefunden", {}, None)
        return echt(pfad, *a, **k)
    lotse._fetch = kaputt
    assert lotse.episodes(U, S) == [] and lotse.next_up(U, S) is None


def test_profile_mit_rolle_und_alter(lotse, monkeypatch):
    orig = lotse._fetch
    monkeypatch.setattr(lotse, "_fetch", lambda p, *a, **k: [{"id": "1" * 32, "name": "Luke", "admin": False, "max_alter": 8},
                                                           {"id": "2" * 32, "name": "markus", "admin": True, "max_alter": None}] if p.startswith("/intern/profile") else orig(p, *a, **k))
    lotse.auffrischen(erzwingen=True)
    u = {x["Name"]: x["Policy"] for x in lotse.users()}
    assert u["Luke"] == {"IsAdministrator": False, "MaxParentalAge": 8} and u["markus"]["IsAdministrator"] is True


def test_altersgrenze_im_lotse_modus(lotse):
    kind, gross = "0e" * 16, "0f" * 16
    film = "Movie,Series"
    assert {x["Id"] for x in lotse.query(userId=gross, includeItemTypes=film)[0]} == {M, "3" * 32, S}, "ohne Grenze alles"
    treffer, n = lotse.query(userId=kind, includeItemTypes=film)
    assert n == 1 and treffer[0]["Id"] == S, "nur erlaubte Titel"
    assert lotse.newest_ids(kind, 10) == [S] and lotse.newest_ids(gross, 10) != [S]
    assert lotse.genre_names(kind, kennung("bibliothek", "Movie"), "Movie") == []
    with pytest.raises(BackendError):
        lotse.item(kind, M)
    assert lotse.item(kind, S)["Id"] == S and lotse.items_by_ids(kind, [M, S]).keys() == {S}
    assert lotse.seasons(kind, M) == [] and lotse.episodes(kind, S) and lotse.similar(kind, S) == []
    n_vorher = sum(1 for a in lotse.aufrufe if "erlaubt" in str(a))
    lotse.query(userId=kind, includeItemTypes=film)
    assert sum(1 for a in lotse.aufrufe if "erlaubt" in str(a)) == n_vorher, "Liste wird gemerkt"


def test_streaming_hinweis_in_der_detailansicht(lotse):
    KATALOG["titel"][0]["verfuegbar_bei"] = ["Netflix"]
    try:
        lotse.auffrischen(erzwingen=True)
        assert detail(lotse.item("u", M), [], None).available_at == ["Netflix"]
        assert detail(lotse.item("u", "3" * 32), [], None).available_at == []
    finally:
        del KATALOG["titel"][0]["verfuegbar_bei"]


def test_titel_nur_beim_anbieter_ist_nicht_abspielbar(lotse):
    vorher = KATALOG["titel"][0]["fassungen"]
    KATALOG["titel"][0].update(nur_anbieter=True, verfuegbar_bei=["Netflix"], fassungen=[])
    try:
        lotse.auffrischen(erzwingen=True)
        d = detail(lotse.item("u", M), [], None)
        assert d.play_item_id is None and d.play_hint == "Nicht in deinen Quellen" and d.available_at == ["Netflix"]
        assert detail(lotse.item("u", "3" * 32), [], None).play_item_id == "3" * 32
    finally:
        KATALOG["titel"][0].pop("nur_anbieter"), KATALOG["titel"][0].pop("verfuegbar_bei")
        KATALOG["titel"][0]["fassungen"] = vorher


def test_serien_mit_fassungen_aller_folgen(lotse):
    from recommender.catalog import series_traits
    serie = lotse.series_page(kennung("bibliothek", "Series"), 0, 10)
    assert [s["Id"] for s in serie] == [S] and lotse.series_page(kennung("bibliothek", "Movie"), 0, 10) == []
    assert series_traits(serie[0]) == [{"quelle:Stream", "quelle:TO"}]
    assert not lotse._ep, "die Folgen werden nicht gemerkt"
    assert not any("/folgen" in a for a in lotse.aufrufe if isinstance(a, str)), "Herkunft kommt aus `quellen`, kein Abruf je Serie"


def test_serien_quellen_ohne_feld_fallen_auf_folgen_zurueck(lotse):
    from recommender.catalog import series_traits
    alt = Lotse("http://y", "t", lambda p, m="GET", b=None: {"stand": "s"} if p.endswith("/stand") else [] if p.startswith("/intern/profile")
                else {"daten": {}, "favoriten": [], "serien": {}} if "nutzerdaten" in p else katalog_antwort(p, KATALOG, m, b, quellen=False), now=lambda: 0.0)
    serie = alt.series_page(kennung("bibliothek", "Series"), 0, 10)
    assert series_traits(serie[0]) == series_traits(lotse.series_page(kennung("bibliothek", "Series"), 0, 10)[0]) == [{"quelle:Stream", "quelle:TO"}]


def test_seiten_fuer_den_katalog_lesen_aus_einem_stand(lotse):
    """Ändert sich der Stand ständig (laufende Analyse), darf nicht jede Katalogseite den ganzen Katalog neu laden."""
    lotse.series_page(kennung("bibliothek", "Series"), 0, 10)
    lotse.zeit[0] += 100   # länger als PRUEFEN, aber kürzer als der Seitenabstand
    vorher = len(lotse.aufrufe)
    lotse.series_page(kennung("bibliothek", "Series"), 10, 10)
    lotse.movie_page(kennung("bibliothek", "Movie"), 0, 10)
    assert len(lotse.aufrufe) == vorher, "keine Rückfrage beim Medienlotsen"


def test_person_mit_titeln_bild_und_lebenslauf(lotse):
    assert [p["Id"] for p in lotse.item("0f" * 16, M)["People"]][0] == ANNA and lotse.bild_ziel(ANNA, "Primary") == (ANNA, "person", None)
    assert lotse.bild_ziel(ANNA, "Backdrop") is None
    cast = detail(lotse.item("0f" * 16, M), [], None).cast
    assert (cast[0].id, cast[0].name, cast[0].role, cast[0].image) == (ANNA, "Anna", "Eva", f"/api/v1/img/{ANNA}?type=Primary&tag=p")
    assert cast[1].image is None, "ohne Kennung kein Bild"
    p = lotse.person("0f" * 16, ANNA)
    assert (p["Name"], p["HatBild"], p["Info"]["bio"]) == ("Anna", True, "Leben von Anna")
    assert [x["Id"] for x in p["Items"]] == [S, M], "neueste zuerst (2021 vor 1999)"
    assert p["Rollen"] == {M: "Eva"}, "Rolle nur, wo es eine gibt"
    lotse.person("0f" * 16, ANNA)
    assert sum(1 for a in lotse.aufrufe if "/intern/person/" in str(a)) == 1, "Lebenslauf wird gemerkt"
    with pytest.raises(BackendError):
        lotse.person("0f" * 16, "9" * 32)


def test_person_zeigt_nur_erlaubte_titel_und_ueberlebt_fehler_beim_lebenslauf(lotse):
    p = lotse.person("0e" * 16, ANNA)           # Kind (Altersgrenze 8): nur die erlaubte Serie
    assert [x["Id"] for x in p["Items"]] == [S]
    heil = lotse._fetch

    def fetch(pfad, *a, **k):
        if pfad.startswith("/intern/person/"):
            raise OSError("weg")
        return heil(pfad, *a, **k)
    lotse._fetch = fetch
    lotse._person_info.clear()
    p = lotse.person("0f" * 16, ANNA)
    assert p["Info"] == {} and len(p["Items"]) == 2, "ohne Lebenslauf bleiben Name, Bild und Titel"


def test_personen_fakten_auf_deutsch():
    from datetime import date
    from recommender.present import person_facts
    heute = date(2026, 12, 20)
    assert person_facts({"geburtstag": "1980-12-21", "ort": "Wien"}, heute) == ["Geboren: 21. Dezember 1980 in Wien (45 Jahre)"]
    assert person_facts({"geburtstag": "1930-05-01", "todestag": "2010-04-30"}, heute) == ["Geboren: 1. Mai 1930", "Gestorben: 30. April 2010 (79 Jahre)"]
    assert person_facts({"ort": "Rom"}, heute) == ["Geboren in Rom"] and person_facts({}, heute) == []


def test_imdb_bewertung_vor_tmdb(lotse, monkeypatch):
    from recommender import config
    m = KATALOG["titel"][0]["meta"]
    m["imdb_bewertung"], m["imdb_stimmen"] = 8.7, 2_200_000
    try:
        lotse.auffrischen(erzwingen=True)
        film = lotse.item("u", M)
        assert (film["CommunityRating"], film["RatingSource"]) == (8.7, "imdb")
        assert "IMDb 8,7" in card(film).meta and "★" not in " ".join(card(film).meta)
        assert [x["Name"] for x in lotse.query(sortBy="CommunityRating", sortOrder="Descending")[0]][0] == "Matrix"
        assert [x["Name"] for x in lotse.query(minCommunityRating=8.5)[0]] == ["Matrix"], "Filter nutzt die IMDb-Note"
        monkeypatch.setattr(config, "RATING_SOURCE", "tmdb")
        lotse.auffrischen(erzwingen=True)
        f2 = lotse.item("u", M)
        assert (f2["CommunityRating"], f2["RatingSource"]) == (8.2, "tmdb") and "★ 8,2" in card(f2).meta
    finally:
        del m["imdb_bewertung"], m["imdb_stimmen"]
    monkeypatch.setattr(config, "RATING_SOURCE", "imdb")
    lotse.auffrischen(erzwingen=True)
    assert lotse.item("u", M)["RatingSource"] == "tmdb", "ohne IMDb-Note gilt die TMDB-Note"


def test_reihen_aus_tmdb_sammlungen():
    import copy
    kat = copy.deepcopy(KATALOG)
    kat["titel"][0]["meta"]["sammlung"] = "Matrix Filmreihe"
    kat["titel"][1]["meta"] = {"sammlung": "Matrix Filmreihe", "genres": ["Action"]}
    lotse = Lotse("http://y", "t", lambda p, m="GET", b=None: {"stand": "s"} if p.endswith("/stand") else [] if p.startswith("/intern/profile")
                  else {"daten": {}, "favoriten": [], "serien": {}} if "nutzerdaten" in p else katalog_antwort(p, kat, m, b), now=lambda: 0.0)
    film = kennung("bibliothek", "Movie")
    assert lotse.collection_names("u", film, "Movie", "matrix") == ["Matrix Filmreihe"]
    assert lotse.collection_names("u", film, "Movie", "xyz") == []
    assert sorted([x["Name"] for x in lotse.query(userId="u", includeItemTypes="Movie", collections="Matrix Filmreihe")[0]]) == ["Alter Film", "Matrix"]
    assert [x["Name"] for x in lotse.collections("u", minimum=2)["Matrix Filmreihe"]] == ["Alter Film", "Matrix"], "nach Jahr"
    assert lotse.collections("u", minimum=3) == {}
    assert [x["Name"] for x in lotse.similar("u", M)][:1] == ["Alter Film"], "gleiche Reihe zuerst, auch ohne gemeinsames Genre"


def test_weiterschauen_ausblenden_und_ablauf(lotse):
    lotse.nutzer.update({"daten": {M: {"position_ms": 600_000, "gesehen": False, "anzahl": 0, "zuletzt": "2026-12-02"},
                                   F1: {"position_ms": 0, "gesehen": True, "anzahl": 1, "zuletzt": "2026-12-03"}}, "favoriten": []})
    lib_f, lib_s = (f["ItemId"] for f in lotse.folders())
    shown = lambda: ([x["Id"] for x in lotse.resume(U, lib_f)], [x["Id"] for x in lotse.next_up_all(U, lib_s)])
    assert shown() == ([M], [F2])
    # Film ausgeblendet: Fortschritt bleibt, erscheint nicht mehr
    lotse.weiter_ausblenden(U, M)
    assert [a for a in lotse.aufrufe if isinstance(a, tuple)][-1] == ("PUT", "/intern/status", {"profil": U, "titel": M, "weiter_aus": True})
    lotse.nutzer["weiter_aus"] = {M: "2026-12-10", S: "2026-12-10"}
    lotse._nd.clear()
    assert shown() == ([], []) and lotse.item(U, M)["UserData"]["PlaybackPositionTicks"] == 600_000 * 10_000
    # erneut gespielt (zuletzt jünger als die Markierung): wieder da
    lotse.nutzer["daten"][M]["zuletzt"] = "2026-12-11"
    lotse._nd.clear()
    assert shown() == ([M], [])
    # Frist des Medienlotsen
    lotse.nutzer["weiter_ab"] = "2026-12-12"
    lotse._nd.clear()
    assert shown() == ([], [])

def test_profilbild_ohne_katalogaenderung_sichtbar():
    """Ein neu gesetztes Profilbild (oder PIN, Altersgrenze) erreicht Exflix, auch wenn sich der Katalog-Stand nicht ändert."""
    profile = [{"id": M, "name": "Markus", "bild": None, "pin": False, "admin": True, "max_alter": None}]
    zeit = [0.0]

    def abruf(pfad, *a, **k):
        if pfad == "/intern/katalog/stand":
            return {"stand": "s1"}
        if pfad == "/intern/profile":
            return [dict(p) for p in profile]
        if pfad.startswith("/intern/katalog"):
            return {"stand": "s1", "weiter": None, "titel": []}
        raise AssertionError(pfad)

    lotse = Lotse("http://x", "t", fetch=abruf, now=lambda: zeit[0])
    assert lotse.users()[0]["PrimaryImageTag"] is None
    profile[0]["bild"] = "u123"
    assert lotse.users()[0]["PrimaryImageTag"] is None       # innerhalb von 10 s noch die gemerkte Liste
    zeit[0] += 11
    assert lotse.users()[0]["PrimaryImageTag"] == "u123"     # Stand unverändert, Bild trotzdem da


def test_analyse_nachladen_ergaenzt_dauer_und_spuren(monkeypatch):
    """Eben erst analysierte Fassung: Der Katalog-Stand zählt Analysen nur grob, also holt das Abspielen sie frisch."""
    from recommender.lotse import Lotse
    lotse = Lotse("http://127.0.0.1:1", "t")
    gerufen = []

    def fetch(pfad, *a, **k):
        gerufen.append(pfad)
        return {"analyse": ANALYSE}
    monkeypatch.setattr(lotse, "_fetch", fetch)
    q = {"Id": "c" * 32, "RunTimeTicks": None, "MediaStreams": [], "Lotse": {"marke": "m" * 32, "online": True}}
    assert lotse.analyse_nachladen(q) is True
    assert q["RunTimeTicks"] and any(s["Type"] == "Audio" for s in q["MediaStreams"]) and "DefaultAudioStreamIndex" in q
    assert gerufen == [f"/intern/analyse/{'m' * 32}"]
    assert lotse.analyse_nachladen(q) is False and len(gerufen) == 1, "schon bekannt: keine Anfrage"
    monkeypatch.setattr(lotse, "_fetch", lambda *a, **k: (_ for _ in ()).throw(OSError("weg")))
    assert lotse.analyse_nachladen({"Lotse": {"marke": "x"}}) is False, "Medienlotse nicht erreichbar: wie bisher weiterspielen"
