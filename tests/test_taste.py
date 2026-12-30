"""Geschmacksmodell: reine Rechnung mit erfundenen Titeln."""
import random

from recommender import taste


def titel(i, typ, genres, jahr, note=7.0, **mehr):
    return {"Id": f"{i:032x}", "Name": f"T{i}", "Type": typ, "Genres": genres, "ProductionYear": jahr, "CommunityRating": note,
            "Overview": "Text", "ImageTags": {"Primary": "p"}, **mehr}


def katalog():
    out = []
    for i in range(30):
        out.append(titel(i, "Movie", ["Horror"], 1985 + i % 5))
    for i in range(30, 60):
        out.append(titel(i, "Movie", ["Komödie", "Familie"], 2010 + i % 5))
    for i in range(60, 80):
        out.append(titel(i, "Series", ["Krimi"], 2015))
    return out


def modell(signale, items=None):
    items = items or katalog()
    return taste.Modell(signale, {t["Id"]: t for t in items}), items


def sig(item, wert, quelle="swipe"):
    return {"titel": item["Id"], "wert": wert, "quelle": quelle}


def test_ohne_signale_neutral_und_unsicher():
    m, items = modell([])
    assert not m.bereit and m.wert(items[0]) == 0.0
    assert m.unsicher(items[0]) == 1.0


def test_lernt_genres_und_ordnet():
    items = katalog()
    signale = [sig(items[i], 1) for i in range(30, 35)] + [sig(items[i], -1) for i in range(0, 4)]
    m, _ = modell(signale, items)
    assert m.bereit
    assert m.wert(items[40]) > 0.15 > -0.15 > m.wert(items[10]), "Komödie vorn, Horror hinten"
    assert abs(m.wert(items[70])) < 0.15, "Krimi nie gesehen: etwa neutral"
    assert m.unsicher(items[70]) > m.unsicher(items[40])
    assert m.top("g", 3)[0][0] in ("Komödie", "Familie") and m.top("g", 3, -1)[0][0] == "Horror"
    gut = taste.rangliste(m, items, set(), 10, random.Random(1))
    assert gut and all(t["Genres"][0] != "Horror" for t in gut) and all(t["Id"] not in m.signale for t in gut)


def test_wenige_belege_ziehen_zur_mitte():
    items = katalog()
    m1, _ = modell([sig(items[40], 2)], items)
    m5, _ = modell([sig(items[i], 2) for i in range(30, 35)], items)
    assert 0 < m1.gewicht("g:komödie") < m5.gewicht("g:komödie")


def test_duellverlierer_zaehlt_halb():
    items = katalog()
    voll, _ = modell([sig(items[0], -1, "swipe")], items)
    halb, _ = modell([sig(items[0], -1, "duell")], items)
    assert abs(halb.gewicht("g:horror") * 2 - voll.gewicht("g:horror")) < 1e-9


def test_wischen_vielfalt_ohne_bekanntes():
    items = katalog()
    m, _ = modell([sig(items[0], 1)], items)
    karten = taste.wische(m, items, "all", 6, {items[1]["Id"]}, random.Random(3))
    assert len(karten) == 6 and len({t["Id"] for t in karten}) == 6
    assert items[0]["Id"] not in {t["Id"] for t in karten} and items[1]["Id"] not in {t["Id"] for t in karten}
    assert len({t["Genres"][0] for t in karten}) >= 2, "nicht nur ein Genre"
    nur = taste.wische(m, items, "series", 3, set(), random.Random(3))
    assert {t["Type"] for t in nur} == {"Series"}
    ohne_bild = [{**items[5], "ImageTags": {}}]
    assert taste.wische(m, ohne_bild, "all", 3, set(), random.Random(3)) == []


def test_duell_zwei_verschiedene_gleicher_art():
    items = katalog()
    m, _ = modell([], items)
    a, b = taste.duell(m, items, "movies", set(), random.Random(5))
    assert a["Type"] == b["Type"] == "Movie" and a["Id"] != b["Id"]
    assert not set(a["Genres"]) & set(b["Genres"]), "unterschiedliche Genres, das fragt am meisten"
    assert taste.duell(m, items[:1], "all", set(), random.Random(5)) is None


def test_personen_zaehlen_mit():
    regie = {"Id": "r1", "Type": "Director"}
    a = titel(100, "Movie", ["Drama"], 2000, People=[regie])
    b = titel(101, "Movie", ["Drama"], 2000, People=[regie])
    c = titel(102, "Movie", ["Drama"], 2000)
    m, _ = modell([sig(a, 2), sig(titel(103, "Movie", ["Drama"], 2000, People=[regie]), 2)], [a, b, c])
    assert m.wert(b) > m.wert(c)
