"""Zweiter Unterbau neben Jellyfin: liest den Katalog des Medienlotsen (`/intern/katalog`) und liefert ihn in
Jellyfins Datenform (BaseItemDto), damit `present.py`, `library.py` und `playback.py` unverändert bleiben.

Stand A03 (nur lesender Teil): Titel, Staffeln, Folgen, Fassungen, Suche, Filter, Sortierung.
Nutzerdaten (Weiterschauen, Gesehen, Favoriten) und die Wiedergabe-Aushandlung folgen mit A04/A07 und lösen
vorerst `NichtUmgesetzt` aus.
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
import urllib.request
import uuid
from typing import Any, Callable

TICKS = 10_000_000
NS = uuid.UUID("c3b7f0aa-52c1-4a6e-9d58-6d1f0c0a7e11")
PRUEFEN = 30  # Sekunden, höchstens so oft wird der Stand beim Medienlotsen erfragt


class NichtUmgesetzt(NotImplementedError):
    """Gehört zu einer späteren Aufgabe (siehe ablosung/ARBEITSPLAN.md im Repo medienlotse)."""


def kennung(*teile: Any) -> str:
    return uuid.uuid5(NS, "|".join(str(t) for t in teile)).hex


def _ticks(minuten: float | None = None, sekunden: float | None = None) -> int | None:
    s = sekunden if sekunden else (minuten * 60 if minuten else None)
    return int(s * TICKS) if s else None


def _hdr(a: dict) -> str:
    return {"hdr10": "HDR10", "hlg": "HLG"}.get(a.get("hdr") or "", "SDR")


def _streams(a: dict | None) -> list[dict]:
    """ffprobe-Auszug des Medienlotsen -> `MediaStreams` wie bei Jellyfin."""
    if not a:
        return []
    out = []
    if a.get("vcodec"):
        out.append({"Index": 0, "Type": "Video", "Codec": a["vcodec"], "Width": a.get("breite"), "Height": a.get("hoehe"),
                    "Profile": a.get("vprofil") or None, "BitDepth": a.get("bittiefe"), "VideoRangeType": _hdr(a)})
    for t in a.get("ton") or []:
        titel = " ".join(x for x in (t.get("sprache"), t.get("codec", "").upper()) if x)
        out.append({"Index": t["nr"], "Type": "Audio", "Codec": t.get("codec"), "Language": t.get("sprache") or None,
                    "Channels": t.get("kanaele"), "IsDefault": bool(t.get("standard")),
                    "DisplayTitle": t.get("titel") or titel or "Tonspur"})
    for u in a.get("untertitel") or []:
        out.append({"Index": u["nr"], "Type": "Subtitle", "Codec": u.get("codec"), "Language": u.get("sprache") or None,
                    "IsTextSubtitleStream": bool(u.get("text")), "IsForced": bool(u.get("erzwungen")),
                    "IsDefault": bool(u.get("standard")), "DisplayTitle": u.get("titel") or u.get("sprache") or "Untertitel"})
    return out


class Lotse:
    """Gleiche Methoden wie `Jellyfin`; `token` und `base` werden nur für den Abruf gebraucht."""

    def __init__(self, base_url: str, token: str, fetch: Callable[[str], Any] | None = None, now: Callable[[], float] = time.monotonic):
        self.base, self.token, self._now = base_url.rstrip("/"), token, now
        self._fetch = fetch or self._http
        self._lock = threading.Lock()
        self._stand: str | None = None
        self._geprueft = 0.0
        self._items: dict[str, dict] = {}
        self._folder: dict[str, list[str]] = {"Movie": [], "Series": []}   # Reihenfolge wie geliefert
        self._staffeln: dict[str, list[dict]] = {}
        self._folgen: dict[str, list[dict]] = {}
        self._profile: list[dict] = []

    # ---- Abruf und Aufbau ---------------------------------------------------

    def _http(self, pfad: str) -> Any:
        req = urllib.request.Request(self.base + pfad, headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())

    def auffrischen(self, erzwingen: bool = False) -> None:
        """Liest den Katalog neu, wenn sich beim Medienlotsen der Stand geändert hat."""
        with self._lock:
            if not erzwingen and self._stand and self._now() - self._geprueft < PRUEFEN:
                return
            self._geprueft = self._now()
            stand = self._fetch("/intern/katalog/stand")["stand"]
            if stand == self._stand and not erzwingen:
                return
            titel, nach = [], 0
            while True:
                seite = self._fetch(f"/intern/katalog?limit=500&nach={nach}")
                titel += seite["titel"]
                if seite["weiter"] is None:
                    break
                nach = seite["weiter"]
            self._aufbauen(titel)
            self._profile = self._fetch("/intern/profile")
            self._stand = stand

    def _aufbauen(self, titel: list[dict]) -> None:
        items, ordner, staffeln, folgen = {}, {"Movie": [], "Series": []}, {}, {}
        for t in titel:
            dto = self._titel(t)
            items[dto["Id"]] = dto
            if t["art"] == "film":
                ordner["Movie"].append(dto["Id"])
                continue
            ordner["Series"].append(dto["Id"])
            namen = {s["nr"]: s for s in t.get("staffeln") or []}
            je_staffel: dict[int, list[dict]] = {}
            for f in t.get("folgen") or []:
                je_staffel.setdefault(f["staffel"], []).append(f)
            sl, fl = [], []
            for n in sorted(je_staffel):
                sid = kennung("staffel", dto["Id"], n)
                s = namen.get(n) or {}
                sdto = {"Id": sid, "Type": "Season", "Name": s.get("name") or (f"Staffel {n}" if n else "Extras"), "IndexNumber": n,
                        "SeriesId": dto["Id"], "SeriesName": dto["Name"], "Overview": s.get("beschreibung") or None,
                        "ImageTags": {"Primary": "p"} if s.get("bild") else {}, "UserData": {}}
                items[sid] = sdto
                sl.append(sdto)
                for f in sorted(je_staffel[n], key=lambda x: x["folge"]):
                    edto = self._folge(dto, sid, f, t)
                    items[edto["Id"]] = edto
                    fl.append(edto)
            staffeln[dto["Id"]], folgen[dto["Id"]] = sl, fl
            dto["ChildCount"] = len(sl)
        self._items, self._folder, self._staffeln, self._folgen = items, ordner, staffeln, folgen

    def _quellen(self, t: dict, fassungen: list[dict]) -> list[dict]:
        out = []
        for f in fassungen:
            a = f.get("analyse") or {}
            datei = f["art"] == "datei"
            name = f"{t['name']}" + (f" ({t['jahr']})" if t.get("jahr") else "") + f" [tmdbid-{t['tmdb']}] - {f['label']}"
            out.append({"Id": f["id"], "Name": name, "Protocol": "File" if datei else "Http",
                        "Path": f["pfad"] if datei else f"lotse:{f['id']}", "Container": (f.get("ext") or "").lstrip(".") or None,
                        "Size": f.get("groesse"), "Bitrate": a.get("bitrate"), "RunTimeTicks": _ticks(sekunden=a.get("dauer")),
                        "MediaStreams": _streams(a), "SupportsDirectPlay": True, "Lotse": {"online": bool(f["online"]), "marke": f.get("marke")}})
            ton = [s for s in out[-1]["MediaStreams"] if s["Type"] == "Audio"]
            if ton:
                out[-1]["DefaultAudioStreamIndex"] = next((s["Index"] for s in ton if s["IsDefault"]), ton[0]["Index"])
        return out

    def _titel(self, t: dict) -> dict:
        m = t.get("meta") or {}
        film = t["art"] == "film"
        leute = [{"Id": kennung("person", p["name"]), "Name": p["name"], "Role": p.get("rolle") or None, "Type": "Actor"} for p in m.get("besetzung") or []]
        leute += [{"Id": kennung("person", n), "Name": n, "Type": "Director"} for n in m.get("regie") or []]
        dto = {"Id": t["id"], "Name": t["name"], "SortName": t["name"].casefold(), "Type": "Movie" if film else "Series",
               "ProductionYear": t.get("jahr"), "Overview": m.get("beschreibung") or None, "Genres": m.get("genres") or [],
               "OfficialRating": m.get("freigabe") or None, "CommunityRating": m.get("bewertung"), "OriginalTitle": m.get("original") or None,
               "Taglines": [m["slogan"]] if m.get("slogan") else [], "People": leute, "Studios": [{"Name": s} for s in m.get("studios") or []],
               "ProviderIds": {k: str(v) for k, v in (("Tmdb", t.get("tmdb")), ("Imdb", t.get("imdb"))) if v},
               "DateCreated": t.get("hinzugefuegt"), "PremiereDate": (m.get("datum") or None),
               "RunTimeTicks": _ticks(minuten=m.get("laufzeit_min")) if film else None,
               "ImageTags": {"Primary": "p"} if t.get("poster") else {},
               "BackdropImageTags": ["b"] if t.get("poster") else [], "UserData": {}, "Tags": []}
        if film:
            dto["MediaSources"] = self._quellen(t, t.get("fassungen") or [])
        else:
            dto["Status"] = m.get("status") or None
        return dto

    def _folge(self, serie: dict, sid: str, f: dict, t: dict) -> dict:
        m = f.get("meta") or {}
        return {"Id": f["id"], "Type": "Episode", "Name": m.get("name") or f"Folge {f['folge']}", "SeriesId": serie["Id"],
                "SeriesName": serie["Name"], "SeasonId": sid, "ParentIndexNumber": f["staffel"], "IndexNumber": f["folge"],
                "Overview": m.get("beschreibung") or None, "RunTimeTicks": _ticks(minuten=m.get("laufzeit_min")),
                "PremiereDate": m.get("datum") or None, "ProductionYear": serie.get("ProductionYear"),
                "ImageTags": {"Primary": "e"} if m.get("bild") else {}, "SeriesPrimaryImageTag": "p" if serie["ImageTags"] else None,
                "MediaSources": self._quellen(t, f.get("fassungen") or []), "UserData": {}}

    # ---- Profile, Bibliotheken ------------------------------------------------

    def users(self) -> list[dict]:
        self.auffrischen()
        return [{"Id": p["id"], "Name": p["name"], "Policy": {}} for p in self._profile]

    def folders(self) -> list[dict]:
        self.auffrischen()
        return [{"ItemId": kennung("bibliothek", k), "Name": n, "CollectionType": c, "LibraryOptions": {"Enabled": True}}
                for k, n, c in (("Movie", "Filme", "movies"), ("Series", "Serien", "tvshows")) if self._folder[k]]

    def _arten(self, folder: str | None, typen: str | None) -> list[str]:
        gewuenscht = [t for t in (typen or "").split(",") if t]
        ids: list[str] = []
        for k in ("Movie", "Series"):
            if folder and folder != kennung("bibliothek", k):
                continue
            if gewuenscht and k not in gewuenscht:
                continue
            ids += self._folder[k]
        return ids

    # ---- Abfragen -------------------------------------------------------------

    @staticmethod
    def _p(params: dict) -> dict:
        return {k.lower(): v for k, v in params.items() if v is not None}

    def _treffer(self, p: dict) -> list[dict]:
        self.auffrischen()
        liste = [self._items[i] for i in self._arten(p.get("parentid"), p.get("includeitemtypes"))]
        if p.get("ids"):
            gew = {i for i in str(p["ids"]).split(",")}
            liste = [x for x in liste if x["Id"] in gew]

        def menge(name):
            w = p.get(name)
            return {s for s in ((w if isinstance(w, list) else str(w).replace("|", ",").split(",")) if w else []) if s != ""}
        genres, jahre, freigaben, studios, tags = (menge(n) for n in ("genres", "years", "officialratings", "studios", "tags"))
        if genres:
            liste = [x for x in liste if genres & set(x["Genres"])]
        if jahre:
            liste = [x for x in liste if str(x.get("ProductionYear")) in jahre]
        if freigaben:
            liste = [x for x in liste if x.get("OfficialRating") in freigaben]
        if studios:
            liste = [x for x in liste if studios & {s["Name"] for s in x["Studios"]}]
        if tags:
            liste = [x for x in liste if tags & set(x["Tags"])]
        if p.get("mincommunityrating"):
            liste = [x for x in liste if (x.get("CommunityRating") or 0) >= float(p["mincommunityrating"])]
        if p.get("maxpremieredate"):
            liste = [x for x in liste if x.get("PremiereDate") and x["PremiereDate"][:10] <= str(p["maxpremieredate"])[:10]]
        if p.get("namestartswith"):
            liste = [x for x in liste if x["SortName"].startswith(str(p["namestartswith"]).casefold())]
        if p.get("namelessthan"):
            liste = [x for x in liste if x["SortName"] < str(p["namelessthan"]).casefold()]
        if p.get("searchterm"):
            worte = [w for w in re.split(r"\W+", str(p["searchterm"]).casefold()) if w]
            liste = [x for x in liste if all(any(t.startswith(w) for t in re.split(r"\W+", x["SortName"])) for w in worte)]
        if p.get("filters") or p.get("hassubtitles") or p.get("ishd") is not None:
            raise NichtUmgesetzt("Filter nach Nutzerdaten, Untertiteln und Bildklasse folgen mit A04/A06")
        return self._sortiert(liste, p)

    def _sortiert(self, liste: list[dict], p: dict) -> list[dict]:
        felder = [f for f in str(p.get("sortby") or "").lower().split(",") if f]
        richt = [r.lower() for r in str(p.get("sortorder") or "").split(",") if r]
        if felder and felder[0] == "random":
            liste = list(liste)
            random.shuffle(liste)
            return liste
        schluessel = {"sortname": lambda x: x["SortName"], "datecreated": lambda x: x.get("DateCreated") or "",
                      "datelastcontentadded": lambda x: x.get("DateCreated") or "", "premieredate": lambda x: x.get("PremiereDate") or "",
                      "communityrating": lambda x: x.get("CommunityRating") or 0, "officialrating": lambda x: x.get("OfficialRating") or "",
                      "runtime": lambda x: x.get("RunTimeTicks") or 0}
        for i in range(len(felder) - 1, -1, -1):      # stabil von der letzten zur ersten Sortierung
            f = felder[i]
            if f not in schluessel:
                continue
            liste = sorted(liste, key=schluessel[f], reverse=(richt[i] if i < len(richt) else "ascending").startswith("desc"))
        return liste

    def query(self, **params: Any) -> tuple[list[dict], int]:
        p = self._p(params)
        liste = self._treffer(p)
        start, limit = int(p.get("startindex") or 0), p.get("limit")
        teil = liste[start:start + int(limit)] if limit is not None else liste[start:]
        return teil, len(liste)

    def newest_ids(self, user_id: str | None, limit: int, tags: list[str] | None = None) -> list[str]:
        p = {"includeitemtypes": "Movie,Series", "sortby": "DateCreated", "sortorder": "Descending", "tags": tags}
        return [x["Id"] for x in self._treffer({k: v for k, v in p.items() if v})[:limit]]

    def ordered_ids(self, user_id: str, folder: str, item_type: str, **params: Any) -> tuple[str, ...]:
        p = {**self._p(params), "parentid": folder, "includeitemtypes": item_type}
        return tuple(x["Id"] for x in self._treffer(p))

    def movie_page(self, folder: str, start: int, limit: int) -> list[dict]:
        self.auffrischen()
        ids = self._folder["Movie"] if folder == kennung("bibliothek", "Movie") else []
        return [self._items[i] for i in sorted(ids, key=lambda i: self._items[i]["SortName"])[start:start + limit]]

    def genre_names(self, user_id: str, folder: str, item_type: str) -> list[str]:
        return sorted({g for x in self._treffer({"parentid": folder, "includeitemtypes": item_type}) for g in x["Genres"]})

    def filter_values(self, user_id: str, folder: str, item_type: str) -> dict:
        liste = self._treffer({"parentid": folder, "includeitemtypes": item_type})
        return {"Genres": sorted({g for x in liste for g in x["Genres"]}),
                "Years": sorted({x["ProductionYear"] for x in liste if x.get("ProductionYear")}),
                "OfficialRatings": sorted({x["OfficialRating"] for x in liste if x.get("OfficialRating")}),
                "Tags": sorted({t for x in liste for t in x["Tags"]}), "AudioLanguages": sorted(
                    {s["Language"] for x in liste for q in x.get("MediaSources", []) for s in q["MediaStreams"] if s["Type"] == "Audio" and s.get("Language")})}

    def studio_names(self, user_id: str, folder: str, item_type: str, text: str | None, limit: int = 40) -> list[str]:
        namen = {s["Name"] for x in self._treffer({"parentid": folder, "includeitemtypes": item_type}) for s in x["Studios"]}
        low = (text or "").casefold()
        return sorted(n for n in namen if low in n.casefold())[:limit]

    # ---- Einzelne Titel, Serien -----------------------------------------------

    def item(self, user_id: str, item_id: str) -> dict:
        from .jellyfin import JellyfinError
        self.auffrischen()
        try:
            return self._items[item_id]
        except KeyError:
            raise JellyfinError(404) from None

    def items_by_ids(self, user_id: str, ids: list[str]) -> dict[str, dict]:
        self.auffrischen()
        return {i: self._items[i] for i in ids if i in self._items}

    def seasons(self, user_id: str, series_id: str) -> list[dict]:
        self.auffrischen()
        return list(self._staffeln.get(series_id, []))

    def episodes(self, user_id: str, series_id: str, **params: Any) -> list[dict]:
        self.auffrischen()
        p = self._p(params)
        liste = self._folgen.get(series_id, [])
        if p.get("seasonid"):
            liste = [e for e in liste if e["SeasonId"] == p["seasonid"]]
        if p.get("season") is not None:
            liste = [e for e in liste if e["ParentIndexNumber"] == int(p["season"])]
        if p.get("startitemid"):
            ids = [e["Id"] for e in liste]
            liste = liste[ids.index(p["startitemid"]):] if p["startitemid"] in ids else []
        return liste[:int(p["limit"])] if p.get("limit") else list(liste)

    def next_up(self, user_id: str, series_id: str) -> dict | None:
        """Ohne Nutzerdaten: die erste reguläre Folge (Staffel 1 vor Staffel 0)."""
        folgen = self.episodes(user_id, series_id)
        return next((e for e in folgen if e["ParentIndexNumber"]), folgen[0] if folgen else None)

    def episode_after(self, user_id: str, episode: dict) -> dict | None:
        folgen = self.episodes(user_id, episode["SeriesId"], startItemId=episode["Id"], limit=2)
        return folgen[1] if len(folgen) > 1 else None

    def similar(self, user_id: str, item_id: str, limit: int = 24) -> list[dict]:
        """Gleiche Art, meiste gemeinsame Genres zuerst (einfacher als Jellyfin, nicht verglichen)."""
        self.auffrischen()
        it = self._items.get(item_id)
        if not it or not it["Genres"]:
            return []
        eigene = set(it["Genres"])
        kand = [(len(eigene & set(x["Genres"])), x) for i in self._folder[it["Type"]] if i != item_id for x in [self._items[i]]]
        return [x for n, x in sorted(kand, key=lambda k: -k[0])[:limit] if n]

    def first_bytes(self, item_id: str, source_id: str, count: int = 4096) -> bytes:
        """Platzhalter-Erkennung: Der Medienlotse weiß selbst, ob eine Fassung online ist."""
        for q in self._items.get(item_id, {}).get("MediaSources", []) or [
                q for e in self._folgen.get(self._items.get(item_id, {}).get("SeriesId", ""), []) if e["Id"] == item_id for q in e["MediaSources"]]:
            if q["Id"] == source_id:
                return b"\x01" if q["Lotse"]["online"] else bytes(count)
        return b""

    # ---- Später (A04/A07) ---------------------------------------------------------

    def resume(self, *a: Any, **k: Any):
        raise NichtUmgesetzt("Weiterschauen: A04")

    next_up_all = series_last_played = recently_played = user_data = set_flag = save_user_data = resume
    playback_info = report_stopped = report_ping = resume
