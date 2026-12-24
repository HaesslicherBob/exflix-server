"""Filme und Serien durchstöbern: Themenseiten, Gesamtansicht mit Filtern, Suche, Favoriten.

Jede Abfrage nennt Profil und Bibliothek. Das Profil sorgt für die Kindersicherung. Die
Bibliothek ist nötig, weil sonst nur Bibliotheken durchsucht, die es dem Profil
gerade als Ansicht anbietet; nach Umbauten fehlen dort vorübergehend ganze Bibliotheken.
"""
from __future__ import annotations

import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Callable

from .catalog import Catalog
from .backend import BackendError, norm_id
from .models import Browse, Card, Filter, LibraryOptions, LibraryPage, Option, Row, Sort
from .present import age_text, card

if TYPE_CHECKING:
    from .lotse import Lotse

KINDS = {"movies": ("Movie", "movies", "Filme"), "series": ("Series", "tvshows", "Serien")}
SORTS = [  # id, Text, Feld, Standardrichtung, nur für
    ("name", "Name", "SortName", "asc", None),
    ("added", "Hinzugefügt am", "DateCreated", "desc", None),
    ("episode_added", "Neue Folgen", "DateLastContentAdded", "desc", "series"),
    ("released", "Erscheinungsdatum", "PremiereDate", "desc", None),
    ("rating", "Bewertung", "CommunityRating", "desc", None),
    ("critics", "Kritiker-Bewertung", "CriticRating", "desc", None),
    ("age", "Altersfreigabe", "OfficialRating", "asc", None),
    ("runtime", "Laufzeit", "Runtime", "asc", "movies"),
    ("played", "Zuletzt gesehen", "DatePlayed", "desc", None),
    ("plays", "Wie oft gesehen", "PlayCount", "desc", None),
    ("random", "Zufällig", "Random", "asc", None),
]
STATUS = {"unplayed": ("Ungesehen", "IsUnplayed"), "played": ("Gesehen", "IsPlayed"),
          "resumable": ("Angefangen", "IsResumable"), "favorite": ("Favoriten", "IsFavorite")}
QUALITY = {"4k": ("4K", {"traits": ["4k"]}), "hd": ("HD und besser", {"isHd": "true"}), "sd": ("SD", {"isHd": "false"})}
HDR = {"any": ("HDR (alle Arten)", {"traits": ["hdr"]}), "dv": ("Nur Dolby Vision", {"traits": ["dv"]})}
EXTRAS = {"subtitles": ("Mit Untertiteln", {"hasSubtitles": "true"})}
LETTERS = ["#", *"ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
LIST_FILTERS = {"genre": "genres", "age": "officialRatings", "tag": "tags", "studio": "studios", "collection": "collections"}
RANDOM_LIMIT = 300
ROW = 30


class Cache:
    """Merkt sich teure Antworten. Abgelaufene werden sofort geliefert und im Hintergrund erneuert."""

    def __init__(self, size: int = 400) -> None:
        self.size = size
        self._data: dict[tuple, tuple[float, Any]] = {}
        self._busy: set[tuple] = set()
        self._lock = threading.Lock()

    def get(self, key: tuple, ttl: float, make: Callable[[], Any]) -> Any:
        with self._lock:
            hit = self._data.get(key)
            if hit and time.monotonic() - hit[0] > ttl and key not in self._busy:
                self._busy.add(key)
                threading.Thread(target=self._renew, args=(key, make), daemon=True).start()
        if hit:
            return hit[1]
        return self.put(key, make())

    def put(self, key: tuple, value: Any) -> Any:
        with self._lock:
            if len(self._data) >= self.size:  # älteste Hälfte verwerfen
                for old in sorted(self._data, key=lambda k: self._data[k][0])[:self.size // 2]:
                    del self._data[old]
            self._data[key] = (time.monotonic(), value)
        return value

    def peek(self, key: tuple) -> Any:
        hit = self._data.get(key)
        return hit[1] if hit else None

    def _renew(self, key: tuple, make: Callable[[], Any]) -> None:
        try:
            self.put(key, make())
        except BackendError:
            pass  # alter Stand bleibt
        finally:
            with self._lock:
                self._busy.discard(key)

    def values(self, *prefix: Any) -> list[Any]:
        with self._lock:
            return [v for k, (_, v) in self._data.items() if k[:len(prefix)] == prefix]


def distinct(items: list[dict]) -> list[dict]:
    """Jeder Titel nur einmal, auch wenn er in zwei Bibliotheken liegt."""
    out: dict[tuple, dict] = {}
    for it in items:
        tmdb = (it.get("ProviderIds") or {}).get("Tmdb")
        out.setdefault((it.get("Type"), tmdb) if tmdb else ("id", it["Id"]), it)
    return list(out.values())


def mark_cards(rows: list[Row], item_id: str, flags: dict[str, bool]) -> None:
    for c in (c for r in rows for c in r.items if c.id == item_id):
        for name, value in flags.items():
            setattr(c, name, value)


def pick_hero(seed: str, rows: list[Row], order: tuple[str, ...]) -> Card | None:
    """Titel des Tages: wechselt täglich und braucht Hintergrundbild und Beschreibung."""
    by_id = {r.id: r.items for r in rows}
    for row_id in (*order, *by_id):
        good = [c for c in by_id.get(row_id, []) if c.images.backdrop and c.overview]
        if good:
            return random.Random(f"{seed}{date.today()}").choice(good[:10])
    return rows[0].items[0] if rows else None


class BadFilter(ValueError):
    pass


class Library:
    def __init__(self, jf: Lotse, catalog: Catalog | None = None):
        self.jf, self.catalog = jf, catalog or Catalog(jf)
        self.cache = Cache()
        self.orders = Cache(12)  # ganze Titellisten, daher nur wenige
        self.pool = ThreadPoolExecutor(6, thread_name_prefix="library")

    # ---- Bibliotheken ------------------------------------------------------

    def _folders(self, uid: str, kind: str) -> list[dict]:
        """Bibliotheken dieser Art, in denen das Profil etwas sieht, die benutzte zuerst.

        Das ist die größte eingeschaltete. Eine abgeschaltete kommt nur dann vorn, wenn keine
        eingeschaltete annähernd so viel enthält, etwa solange die neue noch eingelesen wird.

        Gezählt wird mit Profil: ohne nennt der Unterbau für manche Bibliotheken falsche Zahlen.
        """
        item_type, collection, _ = KINDS[kind]

        def load() -> list[dict]:
            out = []
            for f in self.jf.folders():
                if f.get("ItemId") and f.get("CollectionType") in (collection, None, "mixed"):
                    fid = norm_id(f["ItemId"])
                    count = self.jf.query(userId=uid, parentId=fid, IncludeItemTypes=item_type, Limit=0)[1]
                    if count:
                        out.append({"id": fid, "name": f["Name"], "count": count,
                                    "on": (f.get("LibraryOptions") or {}).get("Enabled", True) is not False})
            most = max((f["count"] for f in out), default=0)
            return sorted(out, key=lambda x: (not (x["on"] and x["count"] * 2 >= most), -x["count"]))

        users = self.cache.get(("users",), 300, lambda: {norm_id(u["Id"]): u.get("Policy") or {} for u in self.jf.users()})
        policy = users.get(uid) or {}
        allowed = {norm_id(i) for i in policy.get("EnabledFolders") or []}
        blocked = {norm_id(i) for i in policy.get("BlockedMediaFolders") or []}
        return [f for f in self.cache.get((uid, "folders", kind), 600, load)
                if (policy.get("EnableAllFolders", True) or f["id"] in allowed) and f["id"] not in blocked]

    def _folder(self, uid: str, kind: str, wanted: str | None = None) -> str | None:
        ids = [f["id"] for f in self._folders(uid, kind)]
        if wanted and wanted not in ids:
            raise BadFilter("Unbekannte Bibliothek")
        return wanted or (ids[0] if ids else None)

    def _query(self, uid: str, kind: str, folder: str, **params: Any) -> tuple[list[dict], int]:
        return self.jf.query(userId=uid, parentId=folder, IncludeItemTypes=KINDS[kind][0], **params)

    def _everywhere(self, uid: str, kind: str, **params: Any) -> list[dict]:
        found = self.pool.map(lambda f: self._query(uid, kind, f["id"], **params)[0], self._folders(uid, kind))
        return distinct([i for items in found for i in items])

    # ---- Suche, Favoriten, Weiterschauen -----------------------------------

    def search(self, uid: str, text: str, limit: int = 60) -> list[dict]:
        found = [self._everywhere(uid, kind, searchTerm=text, Limit=limit) for kind in KINDS]
        ranked = [i for items in found for i in items]
        low = text.lower()
        ranked.sort(key=lambda i: not (i.get("Name") or "").lower().startswith(low))
        return ranked[:limit]

    def favorites(self, uid: str, kind: str, limit: int = 200) -> list[dict]:
        return self._everywhere(uid, kind, filters="IsFavorite", sortBy="SortName", Limit=limit)

    def watchlist(self, uid: str, kind: str, limit: int = 200) -> list[dict]:
        if not getattr(self.jf, "hat_merkliste", False):
            return []
        return self._everywhere(uid, kind, filters="IsWatchlist", sortBy="SortName", Limit=limit)

    def continue_watching(self, uid: str, kind: str | None = None) -> list[dict]:
        """Angefangene Titel und nächste Folgen, zuletzt Gesehenes zuerst, je Serie ein Eintrag.

        Immer frisch und je Bibliothek: Ohne `parentId` lässt der Unterbau Bibliotheken weg, die es
        dem Profil gerade nicht als Ansicht anbietet.
        """
        movies = [f["id"] for f in self._folders(uid, "movies")] if kind != "series" else []
        series = [f["id"] for f in self._folders(uid, "series")] if kind != "movies" else []
        calls = [self.pool.submit(self.jf.resume, uid, f) for f in dict.fromkeys(movies + series)]
        upcoming = [self.pool.submit(self.jf.next_up_all, uid, f) for f in series]
        found = [((i.get("UserData") or {}).get("LastPlayedDate") or "", i)
                 for c in calls for i in c.result() if not kind or i["Type"] == {"movies": "Movie", "series": "Episode"}[kind]]

        # Die nächste Folge selbst wurde noch nie gespielt: es zählt, wann die Serie zuletzt lief.
        following = [{**i, "NextUp": True} for c in upcoming for i in c.result()]
        dates = self.pool.map(lambda i: self.cache.get((uid, "series_played", i["SeriesId"], i["Id"]), 86400, lambda:
                              self.jf.series_last_played(uid, norm_id(i["SeriesId"]))) if i.get("SeriesId") else "", following)
        found += zip(dates, following)
        found.sort(key=lambda f: f[0], reverse=True)
        out: dict[str, dict] = {}
        for _, i in found:
            out.setdefault(i.get("SeriesId") or i["Id"], i)
        return distinct(list(out.values()))

    def mark(self, uid: str, item_id: str, flags: dict[str, bool]) -> None:
        """Gemerkte Karten anpassen, statt ganze Seiten neu zu laden."""
        for rows in self.cache.values(uid, "browse"):
            mark_cards(rows, item_id, flags)

    # ---- Themenseiten ------------------------------------------------------

    def genres(self, uid: str, kind: str) -> list[str]:
        folder = self._folder(uid, kind)
        if not folder:
            return []
        return self.cache.get((uid, "genres", kind), 600, lambda: self.jf.genre_names(uid, folder, KINDS[kind][0]))

    def browse(self, uid: str, kind: str, genre: str | None) -> Browse:
        title, genres = KINDS[kind][2], self.genres(uid, kind)
        if genre and genre not in genres:
            raise BadFilter("Unbekanntes Genre")
        rows = self.cache.get((uid, "browse", kind, genre), 600, lambda: self._rows(uid, kind, genre, genres))
        if not genre:
            watching = [card(i) for i in self.continue_watching(uid, kind)]
            if watching:
                rows = [Row(id="weiterschauen", title="Weiterschauen", items=watching), *rows]
        return Browse(profile_id=uid, generated_at=datetime.now(timezone.utc).isoformat(), kind=kind, title=title,
                      all_label=f"Alle {title}", genre=genre, genres=genres, rows=rows,
                      hero=pick_hero(f"{uid}{kind}{genre}", rows, ("gut_bewertet", "neu_erschienen", "neu")),
                      message=None if rows else f"Für dieses Profil sind keine {title} vorhanden.")

    def _rows(self, uid: str, kind: str, genre: str | None, genres: list[str]) -> list[Row]:
        folder = self._folder(uid, kind)
        if not folder:
            return []
        now = datetime.now(timezone.utc)
        plans: list[tuple[str, str, dict]] = [
            ("neu", "Neu hinzugefügt", {"sortBy": "DateCreated", "sortOrder": "Descending"}),
            ("neu_erschienen", "Neu erschienen", {"sortBy": "PremiereDate", "sortOrder": "Descending",
                                                  "maxPremiereDate": now.strftime("%Y-%m-%dT%H:%M:%SZ")}),
            ("gut_bewertet", "Gut bewertet", {"sortBy": "Random", "minCommunityRating": 7.5}),
        ]
        if genre:
            for start in range(now.year // 10 * 10, 1969, -10):
                years = ",".join(str(y) for y in range(start, start + 10))
                plans.append((f"jahre_{start}", f"{genre}: {_decade(start)}", {"sortBy": "Random", "years": years}))
        else:
            chosen = random.Random(f"{uid}{kind}{date.today()}").sample(genres, min(7, len(genres)))
            plans += [(f"genre_{n + 1}", g, {"sortBy": "Random", "genres": g}) for n, g in enumerate(chosen)]
        plans.append(("entdecken", "Zum Entdecken", {"sortBy": "Random"}))

        def load(plan: tuple[str, str, dict]) -> Row:
            params = {**plan[2], "genres": genre} if genre else plan[2]
            items = [card(i) for i in distinct(self._query(uid, kind, folder, Limit=ROW + 10, **params)[0])]
            if plan[2]["sortBy"] == "Random":  # frei gewählt: Titel mit Bild zuerst
                items.sort(key=lambda c: c.images.card is None)
            return Row(id=plan[0], title=plan[1], items=items[:ROW])

        rows = list(self.pool.map(load, plans))
        return [r for r in rows if len(r.items) >= (4 if r.id.startswith(("genre_", "jahre_")) else 1)]

    # ---- Gesamtansicht -----------------------------------------------------

    def _values(self, uid: str, kind: str, folder: str) -> dict:
        def load() -> dict:
            return self.jf.filter_values(uid, folder, KINDS[kind][0])
        return self.cache.get((uid, "values", kind, folder), 1800, load)

    def options(self, uid: str, kind: str, library: str | None) -> LibraryOptions:
        folders, title = self._folders(uid, kind), KINDS[kind][2]
        folder = self._folder(uid, kind, library)
        values = self._values(uid, kind, folder) if folder else {}
        opt = lambda pairs: [Option(id=i, label=l) for i, l in pairs]
        years = sorted(values.get("Years") or [], reverse=True)
        decades = list(dict.fromkeys(y // 10 * 10 for y in years))
        ages: dict[str, list[str]] = {}
        for raw in values.get("OfficialRatings") or []:
            ages.setdefault(age_text(raw) or raw, []).append(raw)
        audio: dict[str, list[str]] = {}
        for lang in values.get("AudioLanguages") or []:
            if lang.get("Value") and "?" not in lang["Value"] and lang["Value"] not in ("und", "zxx", "mis", "mul"):
                audio.setdefault(_language(lang["Value"], lang.get("Name")), []).append(lang["Value"])
        filters = [
            Filter(id="status", label="Status", multi=True, options=opt((k, v[0]) for k, v in STATUS.items())),
            Filter(id="genre", label="Genre", multi=True, options=opt((g, g) for g in values.get("Genres") or [])),
            Filter(id="year", label="Jahr", multi=True, options=opt(
                [(str(y), str(y)) for y in years[:5]] + [(f"{d}s", _decade(d)) for d in decades])),
            Filter(id="age", label="Altersfreigabe", multi=True,
                   options=opt(("|".join(r), l) for l, r in sorted(ages.items(), key=lambda a: _age_order(a[0])))),
            Filter(id="quality", label="Auflösung", options=opt((k, v[0]) for k, v in QUALITY.items())) if kind == "movies"
            else Filter(id="series_status", label="Serienstatus", options=opt([("Continuing", "Läuft noch"), ("Ended", "Beendet")])),
            Filter(id="hdr", label="HDR", options=opt((k, v[0]) for k, v in HDR.items()) if kind == "movies" else []),
            Filter(id="source", label="Quelle", multi=True, options=opt((s, s) for s in self.catalog.sources(folder)) if folder else []),
            Filter(id="audio", label="Sprache", multi=True, options=opt(("|".join(v), l) for l, v in sorted(
                       audio.items(), key=lambda a: (a[0] not in ("Deutsch", "Englisch"), a[0])))),
            Filter(id="extra", label="Extras", multi=True, options=opt((k, v[0]) for k, v in EXTRAS.items())),
            Filter(id="studio", label="Studio", multi=True, searchable=True),
            Filter(id="collection", label="Reihe", multi=True, searchable=True) if kind == "movies" and hasattr(self.jf, "collection_names") else None,
            Filter(id="tag", label="Schlagwort", multi=True, searchable=True),
            Filter(id="library", label="Bibliothek",
                   options=opt((f["id"], f["name"]) for f in folders) if len(folders) > 1 else []),
        ]
        return LibraryOptions(
            kind=kind, title=f"Alle {title}", letters=LETTERS,
            sorts=[Sort(id=i, label=l, default_order=o) for i, l, _, o, only in SORTS if only in (None, kind)],
            filters=[f for f in filters if f and (f.options or f.searchable)])

    def find_options(self, uid: str, kind: str, filter_id: str, text: str, library: str | None) -> list[Option]:
        """Vorschläge für Filter mit tausenden Werten (Schlagwort, Studio)."""
        folder = self._folder(uid, kind, library)
        if not folder:
            return []
        if filter_id == "studio":
            names = self.jf.studio_names(uid, folder, KINDS[kind][0], text)
        elif filter_id == "collection" and hasattr(self.jf, "collection_names"):
            names = self.jf.collection_names(uid, folder, KINDS[kind][0], text)
        elif filter_id == "tag":
            low = text.lower()
            names = [t for t in self._values(uid, kind, folder).get("Tags") or [] if low in t.lower()]
            names.sort(key=lambda t: (not t.lower().startswith(low), len(t), t))
        else:
            raise BadFilter("Dieser Filter hat keine Suche")
        return [Option(id=n, label=n) for n in names[:40]]

    def page(self, uid: str, kind: str, sort: str, order: str | None, letter: str | None,
             filters: list[str], start: int, limit: int) -> LibraryPage:
        params, library = self._params(filters)
        spec = next((s for s in SORTS if s[0] == sort and s[4] in (None, kind)), None)
        if not spec:
            raise BadFilter("Unbekannte Sortierung")
        if letter:
            if letter not in LETTERS:
                raise BadFilter("Unbekannter Buchstabe")
            params["nameLessThan" if letter == "#" else "nameStartsWith"] = "A" if letter == "#" else letter
        folder, title = self._folder(uid, kind, library), KINDS[kind][2]
        if not folder:
            return LibraryPage(items=[], total=0, total_text=f"Keine {title}", start=start, message=f"Keine {title} vorhanden.")
        wanted, sources = set(params.pop("traits", [])), set(params.pop("sources", []))
        if wanted or sources:
            return self._by_traits(uid, kind, folder, wanted, sources, params, spec, order, start, limit)
        if kind == "movies" and params == {"filters": "IsResumable"}:  # liefert der Unterbau bei Filmen immer leer
            found = [i for i in self.jf.resume(uid, folder, 200) if i["Type"] == "Movie"]
            count = f"{len(found)} {title if len(found) != 1 else title[:-1]}"
            return LibraryPage(items=[card(i) for i in found], total=len(found), start=0, total_text=count,
                               message=None if found else f"Keine {title} mit diesen Filtern.")
        if sort == "random":  # der Unterbau mischt je Abfrage neu: einmal ziehen, dann daraus blättern
            key = (uid, "random", kind, repr(sorted(params.items())), folder)
            pool = self.cache.peek(key) if start else None
            if pool is None:
                pool = self.cache.put(key, self._query(uid, kind, folder, sortBy="Random", Limit=RANDOM_LIMIT, **params))
            items, total, end = pool[0][start:start + limit], pool[1], len(pool[0])
        else:
            direction = "Ascending" if (order or spec[3]) == "asc" else "Descending"
            fields = {"sortBy": "SortName", "sortOrder": direction} if sort == "name" else {
                "sortBy": f"{spec[2]},SortName", "sortOrder": f"{direction},Ascending"}
            items, total = self._query(uid, kind, folder, StartIndex=start, Limit=limit, **fields, **params)
            end = total
        one = title if total != 1 else title[:-1]
        after = start + len(items)
        return LibraryPage(items=[card(i) for i in items], total=total, start=start,
                           total_text=f"{total:,} {one}".replace(",", "."), next_start=after if items and after < end else None,
                           message=None if total else f"Keine {title} mit diesen Filtern.")

    def surprise(self, uid: str, kind: str, filters: list[str]) -> Card | None:
        """Ein zufälliger Titel aus dem, was die Filter durchlassen. Ohne eigene Statuswahl zuerst nur Ungesehenes, dann alles."""
        tries = [filters] if any(x.startswith("status:") for x in filters) else [[*filters, "status:unplayed"], filters]
        for chosen in tries:
            found = self.page(uid, kind, "random", None, None, chosen, 0, 30).items
            if found:
                return random.choice(found)
        return None

    def _by_traits(self, uid: str, kind: str, folder: str, wanted: set[str], sources: set[str], params: dict, spec: tuple, order: str | None,
                   start: int, limit: int) -> LibraryPage:
        """4K, HDR und Quelle kennt nur der Katalog: dessen Titel mit den übrigen Filtern abfragen."""
        title = KINDS[kind][2]
        if not self.catalog.knows(folder):
            return LibraryPage(items=[], total=0, total_text=f"Keine {title}", start=0,
                               message="Bildqualität und Quellen werden gerade eingelesen. Bitte in ein paar Minuten noch einmal versuchen.")

        # Der Unterbau sortiert und filtert alle Titel (nur die IDs), daraus bleibt, was der Katalog nennt.
        if spec[0] == "random":
            fields = {"sortBy": "SortName"}
        else:
            direction = "Ascending" if (order or spec[3]) == "asc" else "Descending"
            fields = {"sortBy": "SortName", "sortOrder": direction} if spec[0] == "name" else {
                "sortBy": f"{spec[2]},SortName", "sortOrder": f"{direction},Ascending"}
        key = (uid, folder, repr(sorted({**params, **fields}.items())))
        load = lambda: self.jf.ordered_ids(uid, folder, KINDS[kind][0], **fields, **params)
        # Nach „Gesehen“ oder „Favoriten“ gefiltert zählt der Stand von jetzt, sonst reicht der gemerkte.
        ordered = self.orders.put(key, load()) if "filters" in params and not start else self.orders.get(key, 300, load)
        fitting = set(self.catalog.find(folder, wanted, sources))
        ids = [i for i in ordered if i in fitting]
        if spec[0] == "random":
            ids = random.Random(f"{uid}{int(time.time()) // 3600}").sample(ids, len(ids))
        shown, total = ids[start:start + limit], len(ids)
        raw = self.jf.items_by_ids(uid, shown) if shown else {}
        after = start + len(shown)
        return LibraryPage(items=[card(raw[i]) for i in shown if i in raw], total=total, start=start,
                           total_text=f"{total:,} {title if total != 1 else title[:-1]}".replace(",", "."),
                           next_start=after if shown and after < total else None,
                           message=None if total else f"Keine {title} mit diesen Filtern.")

    @staticmethod
    def _params(filters: list[str]) -> tuple[dict, str | None]:
        chosen: dict[str, list[str]] = {}
        for f in filters:
            name, sep, value = f.partition(":")
            if not sep or not value or len(value) > 300:
                raise BadFilter("Ungültiger Filter")
            chosen.setdefault(name, []).append(value)
        params: dict[str, Any] = {}
        library = None

        def add(more: dict) -> None:
            params.update({k: params.get(k, []) + v if k == "traits" else v for k, v in more.items()})
        try:
            for name, values in chosen.items():
                if name in LIST_FILTERS:
                    params[LIST_FILTERS[name]] = "|".join(values)
                elif name == "status":
                    params["filters"] = ",".join(STATUS[v][1] for v in values)
                elif name == "year":
                    years = [y for v in values for y in (range(int(v[:4]), int(v[:4]) + 10) if v.endswith("s") else [int(v)])]
                    params["years"] = ",".join(str(y) for y in dict.fromkeys(years))
                elif name == "quality":
                    add(QUALITY[values[-1]][1])
                elif name == "hdr":
                    add(HDR[values[-1]][1])
                elif name == "source":
                    params["sources"] = values
                elif name == "extra":
                    for v in values:
                        params |= EXTRAS[v][1]
                elif name == "series_status" and values[-1] in ("Continuing", "Ended"):
                    params["seriesStatus"] = values[-1]
                elif name == "audio":
                    params["audioLanguages"] = [c for v in values for c in v.split("|") if re.fullmatch(r"[\w-]{2,12}", c)]
                elif name == "library":
                    library = norm_id(values[-1])
                else:
                    raise BadFilter("Unbekannter Filter")
        except (KeyError, ValueError):
            raise BadFilter("Ungültiger Filter") from None
        return params, library


def _decade(start: int) -> str:
    return f"{start % 100:02d}er" if 1930 <= start < 2000 else f"{start}er"


def _age_order(label: str) -> tuple[int, int, str]:
    m = re.fullmatch(r"FSK (\d+)", label)
    return (0, int(m.group(1)), "") if m else (1, 0, label)


LANGUAGES = {"ger": "Deutsch", "deu": "Deutsch", "de": "Deutsch", "eng": "Englisch", "en": "Englisch", "fre": "Französisch",
             "fra": "Französisch", "spa": "Spanisch", "ita": "Italienisch", "jpn": "Japanisch", "kor": "Koreanisch",
             "chi": "Chinesisch", "zho": "Chinesisch", "rus": "Russisch", "tur": "Türkisch", "pol": "Polnisch", "hin": "Hindi"}


def _language(code: str, name: str | None) -> str:
    return LANGUAGES.get(code.lower()) or re.sub(r"\s*\(\w+\)$", "", name or code)
