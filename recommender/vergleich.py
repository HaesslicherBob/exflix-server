"""Schattenvergleich Jellyfin gegen Lotse (A03): gleiche Fragen an beide, Abweichungen als Bericht.

Gibt nur Zählungen und Titel-Kennungen (TMDB) aus, keine Pfade und keine Zugangsdaten.
Aufruf (gelesen wird nur, geschrieben nichts): `python -m recommender.vergleich` mit JELLYFIN_URL, JELLYFIN_API_KEY, LOTSE_URL, LOTSE_TOKEN.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any


def _tmdb(it: dict) -> str | None:
    return (it.get("ProviderIds") or {}).get("Tmdb")


def _alle(b: Any, user: str, typ: str) -> list[dict]:
    """Alle Titel dieser Art über die Bibliotheken, jeder Titel einmal (nach TMDB)."""
    out: dict[str, dict] = {}
    for f in b.folders():
        if f.get("ItemId") and f.get("CollectionType") in ("movies", "tvshows", None, "mixed"):
            items, _ = b.query(userId=user, parentId=f["ItemId"], IncludeItemTypes=typ, SortBy="SortName")
            for i in items:
                out.setdefault(_tmdb(i) or i["Id"], i)
    return list(out.values())


def _zeit(f) -> tuple[Any, float]:
    t = time.perf_counter()
    r = f()
    return r, round((time.perf_counter() - t) * 1000, 1)


def vergleiche(jf: Any, lotse: Any, user_jf: str, user_lotse: str, stichprobe: int = 25) -> dict:
    """Bericht: je Prüfung `ok` plus Zahlen. Eine Prüfung gilt als bestanden, wenn nichts abweicht."""
    bericht: dict[str, dict] = {}
    inhalt: dict[str, tuple[list[dict], list[dict]]] = {}
    for typ in ("Movie", "Series"):
        (a, ms_a), (b, ms_b) = _zeit(lambda: _alle(jf, user_jf, typ)), _zeit(lambda: _alle(lotse, user_lotse, typ))
        inhalt[typ] = (a, b)
        ta, tb = {_tmdb(x) for x in a if _tmdb(x)}, {_tmdb(x) for x in b if _tmdb(x)}
        bericht[f"titel_{typ}"] = {"ok": ta == tb, "jellyfin": len(a), "lotse": len(b), "nur_jellyfin": sorted(ta - tb)[:20],
                                   "nur_lotse": sorted(tb - ta)[:20], "ms_jellyfin": ms_a, "ms_lotse": ms_b}
        ga, gb = {}, {}
        for dst, src in ((ga, a), (gb, b)):
            for x in src:
                for g in x.get("Genres") or []:
                    dst[g] = dst.get(g, 0) + 1
        bericht[f"genres_{typ}"] = {"ok": ga == gb, "abweichend": {g: (ga.get(g, 0), gb.get(g, 0)) for g in sorted(set(ga) | set(gb)) if ga.get(g, 0) != gb.get(g, 0)}}
    # Folgen je Serie (Stichprobe der ersten Serien nach Name, die beide kennen)
    ja = {_tmdb(x): x for x in inhalt["Series"][0] if _tmdb(x)}
    lb = {_tmdb(x): x for x in inhalt["Series"][1] if _tmdb(x)}
    abw = {}
    gemeinsam = sorted(set(ja) & set(lb))[:stichprobe]
    for t in gemeinsam:
        fa = [(e.get("ParentIndexNumber"), e.get("IndexNumber")) for e in jf.episodes(user_jf, ja[t]["Id"])]
        fb = [(e.get("ParentIndexNumber"), e.get("IndexNumber")) for e in lotse.episodes(user_lotse, lb[t]["Id"])]
        if sorted(fa, key=str) != sorted(fb, key=str):
            abw[t] = (len(fa), len(fb))
    bericht["folgen"] = {"ok": not abw, "geprueft": len(gemeinsam), "abweichend_je_tmdb": abw}
    # Neueste: gleiche Titel unter den ersten 50?
    na = [_tmdb(i) for i in jf.items_by_ids(user_jf, jf.newest_ids(user_jf, 50)).values()]
    nb = [_tmdb(i) for i in lotse.items_by_ids(user_lotse, lotse.newest_ids(user_lotse, 50)).values()]
    bericht["neueste_50"] = {"ok": len(set(na) & set(nb)) >= 0.9 * max(1, min(len(na), len(nb))), "gemeinsam": len(set(na) & set(nb)), "jellyfin": len(na), "lotse": len(nb)}
    return bericht


def main() -> int:
    from .jellyfin import Jellyfin
    from .lotse import Lotse
    jf = Jellyfin(os.environ["JELLYFIN_URL"], os.environ["JELLYFIN_API_KEY"])
    lotse = Lotse(os.environ["LOTSE_URL"], os.environ["LOTSE_TOKEN"])
    u = jf.users()[0]["Id"]
    bericht = vergleiche(jf, lotse, u, (lotse.users() or [{"Id": ""}])[0]["Id"])
    for name, b in bericht.items():
        print(("OK       " if b["ok"] else "ABWEICHT ") + name, {k: v for k, v in b.items() if k != "ok"})
    return 0 if all(b["ok"] for b in bericht.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
