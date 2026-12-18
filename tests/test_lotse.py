"""Lotse: Katalog des Medienlotsen in Jellyfins Datenform; present.py muss damit arbeiten."""
import pytest

from recommender.jellyfin import JellyfinError
from recommender.lotse import Lotse, NichtUmgesetzt, kennung
from recommender.present import card, detail, distinct_sources, is_local_file, source_names, version_details, version_labels

M = "1" * 32
S = "2" * 32
F1, F2 = "a" * 32, "b" * 32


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
              "besetzung": [{"name": "Anna", "rolle": "Eva", "bild": None}], "regie": ["Bert"], "studios": ["Studio X"], "datum": "1999-03-31",
              "original": "The Matrix"},
     "fassungen": [fassung("c" * 32, "2 Stream", analyse=ANALYSE), fassung("d" * 32, "4 NAS", art="datei", online=False, pfad="/nas/Matrix.mkv")]},
    {"id": "3" * 32, "art": "film", "tmdb": 5, "imdb": None, "name": "Alter Film", "jahr": 1970, "poster": None, "hinzugefuegt": "2026-11-01T00:00:00+00:00",
     "meta": None, "fassungen": [fassung("e" * 32, "2 Stream")]},
    {"id": S, "art": "serie", "tmdb": 9, "imdb": None, "name": "7 vs. Wild", "jahr": 2021, "poster": "/s.jpg", "hinzugefuegt": "2026-12-10T00:00:00+00:00",
     "meta": {"beschreibung": "Serie", "genres": ["Doku", "Action"], "freigabe": "FSK-12", "status": "Ended"},
     "staffeln": [{"nr": 1, "name": "Staffel 1", "beschreibung": "S1", "bild": "/s1.jpg"}],
     "folgen": [{"id": F2, "staffel": 1, "folge": 2, "meta": None, "fassungen": [fassung("f" * 32, "2 Stream")]},
                {"id": F1, "staffel": 1, "folge": 1, "meta": {"name": "Teil 1", "beschreibung": "E1", "laufzeit_min": 45, "bild": "/e1.jpg", "datum": "2021-01-02"},
                 "fassungen": [fassung("9" * 32, "2 Stream"), fassung("8" * 32, "3 TO")]}]}]}


@pytest.fixture
def lotse():
    aufrufe = []

    def fetch(pfad):
        aufrufe.append(pfad)
        if pfad.endswith("/stand"):
            return {"stand": KATALOG["stand"]}
        if pfad.startswith("/intern/profile"):
            return [{"id": "p" * 32, "name": "Markus"}]
        return KATALOG
    t = [0.0]
    lo = Lotse("http://x", "t", fetch, now=lambda: t[0])
    lo.aufrufe, lo.zeit = aufrufe, t
    return lo


def test_filme_serien_und_form(lotse):
    film = lotse.item("u", M)
    assert (film["Type"], film["Name"], film["OfficialRating"], film["ProviderIds"]["Tmdb"], film["RunTimeTicks"]) == ("Movie", "Matrix", "FSK-16", "603", 136 * 60 * 10_000_000)
    c = card(film)
    assert (c.title, c.year, c.genres, c.images.poster is not None) == ("Matrix", 1999, ["Action", "SciFi"], True)
    assert "FSK 16" in c.meta and "★ 8,2" in c.meta
    assert card(lotse.item("u", "3" * 32)).images.poster is None, "ohne Poster kein Bild"
    with pytest.raises(JellyfinError):
        lotse.item("u", "0" * 32)


def test_fassungen_wie_bei_jellyfin(lotse):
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
    assert lotse.query(includeItemTypes="Movie", Limit=1, StartIndex=1, sortBy="SortName") == ([lotse.item("u", M)], 2), "Seite und Gesamtzahl"
    assert q(includeItemTypes="Movie", sortBy="CommunityRating,SortName", sortOrder="Descending,Ascending")[0] == "Matrix"
    assert sorted(q(sortBy="Random")) == sorted(["Matrix", "Alter Film", "7 vs. Wild"])
    assert lotse.newest_ids(None, 2) == [S, M]
    assert lotse.genre_names("u", kennung("bibliothek", "Movie"), "Movie") == ["Action", "SciFi"]
    assert lotse.filter_values("u", kennung("bibliothek", "Movie"), "Movie")["Years"] == [1970, 1999]
    assert lotse.studio_names("u", kennung("bibliothek", "Movie"), "Movie", "stu") == ["Studio X"]
    assert lotse.similar("u", S) == [] and lotse.similar("u", M) == [], "nur gleiche Art; die übrigen Filme teilen kein Genre"


def test_bibliotheken_und_ordnung(lotse):
    assert [(f["Name"], f["CollectionType"]) for f in lotse.folders()] == [("Filme", "movies"), ("Serien", "tvshows")]
    film_ordner = lotse.folders()[0]["ItemId"]
    assert [x["Name"] for x in lotse.movie_page(film_ordner, 0, 10)] == ["Alter Film", "Matrix"]
    assert lotse.ordered_ids("u", film_ordner, "Movie", sortBy="SortName") == ("3" * 32, M)
    assert [u["Name"] for u in lotse.users()] == ["Markus"]
    assert lotse.query(parentId=lotse.folders()[1]["ItemId"], IncludeItemTypes="Series", Limit=0)[1] == 1


def test_stand_wird_hoechstens_alle_30_sekunden_erfragt(lotse):
    lotse.item("u", M)
    lotse.item("u", M)
    assert lotse.aufrufe.count("/intern/katalog/stand") == 1
    lotse.zeit[0] = 31
    lotse.item("u", M)
    assert lotse.aufrufe.count("/intern/katalog/stand") == 2 and sum(a.startswith("/intern/katalog?") for a in lotse.aufrufe) == 1, "gleicher Stand: nicht neu lesen"


def test_spaeteres_ist_ausdruecklich_nicht_da(lotse):
    for f in (lambda: lotse.resume("u", "f"), lambda: lotse.set_flag("u", M, "played", True), lambda: lotse.playback_info("u", M, {}, "d")):
        with pytest.raises(NichtUmgesetzt):
            f()
    with pytest.raises(NichtUmgesetzt):
        lotse.query(filters="IsPlayed")


def test_vergleich_findet_unterschiede(lotse):
    import copy
    from recommender.vergleich import vergleiche

    anderer = Lotse("http://y", "t", lambda p: {"stand": "s"} if p.endswith("/stand") else [] if p.startswith("/intern/profile") else copy.deepcopy(KATALOG), now=lambda: 0.0)
    gleich = vergleiche(anderer, lotse, "u", "u")
    assert all(b["ok"] for b in gleich.values()), gleich
    k = copy.deepcopy(KATALOG)
    k["titel"][1]["meta"] = {"genres": ["Krimi"]}                 # anderes Genre
    k["titel"][2]["folgen"].pop()                               # eine Folge fehlt
    k["titel"].append({**k["titel"][0], "id": "7" * 32, "tmdb": 77, "name": "Neu"})   # Titel nur dort
    schief = Lotse("http://z", "t", lambda p: {"stand": "s"} if p.endswith("/stand") else [] if p.startswith("/intern/profile") else k, now=lambda: 0.0)
    b = vergleiche(anderer, schief, "u", "u")
    assert not b["titel_Movie"]["ok"] and b["titel_Movie"]["nur_lotse"] == ["77"]
    assert not b["genres_Movie"]["ok"] and not b["folgen"]["ok"] and b["folgen"]["abweichend_je_tmdb"] == {"9": (2, 1)}
