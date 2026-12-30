"""Schlägt Titel für jede Zeile vor.

Der Index kennt weder Kindersicherung noch Bibliotheksrechte und kann veraltet sein.
Die Vorschläge sind deshalb länger als nötig; der Service fragt sie mit dem Profil bei
dem Unterbau ab, wirft Unsichtbares und Doppeltes weg und kürzt auf die Zeilenlänge.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import logging
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date

from . import taste
from .index import Index, split_genres
from .backend import norm_id
from .library import Library
from .present import clean_name
from .tmdb import Tmdb

if TYPE_CHECKING:
    from .lotse import Lotse

CANDIDATES = 120
log = logging.getLogger("uvicorn.error")


@dataclass
class RowPlan:
    id: str
    title: str
    ids: list[str]
    known: dict[str, dict] = field(default_factory=dict)  # schon geladene Daten
    min_items: int = 1

    @classmethod
    def of(cls, id: str, title: str, items: list[dict]) -> "RowPlan":
        known = {norm_id(i["Id"]): i for i in items}
        return cls(id, title, list(known), known)


class Recommender:
    def __init__(self, jf: Lotse, index: Index, tmdb: Tmdb, library: Library):
        self.jf, self.index, self.tmdb, self.library = jf, index, tmdb, library

    # ---- Zeilen, die für alle Profile gleich sind --------------------------

    def shared(self, recents: dict[str, list[dict]], open_user: str | None) -> dict[str, RowPlan]:
        plays: Counter = Counter()
        for items in recents.values():
            for it in items:
                tid = self._title_id(it)
                if tid:
                    plays[tid] += max(1, (it.get("UserData") or {}).get("PlayCount") or 1)
        popular = [i for i, _ in plays.most_common(30)]
        if len(popular) < 10:  # dünne Historie: mit weltweit beliebten Titeln auffüllen
            popular += self.index.by_tmdb_refs(self.tmdb.popular())
        return {
            "neu": RowPlan("neu", "Neu hinzugefügt", self.jf.newest_ids(open_user, CANDIDATES)),
            "trending": RowPlan("trending", "Trending diese Woche",
                                self.index.by_tmdb_refs(self.tmdb.trending())),
            "beliebt": RowPlan("beliebt", "Beliebt bei uns", popular),
        }

    # ---- Zeilen pro Profil -------------------------------------------------

    def _title_id(self, it: dict) -> str | None:
        """Film oder Serie zu einem gesehenen Eintrag (Folgen zählen für ihre Serie)."""
        raw = it.get("SeriesId") if it.get("Type") == "Episode" else it.get("Id")
        return norm_id(raw) if raw else None

    def geschmack_zeile(self, user_id: str, seen: set[str], seed: str) -> RowPlan | None:
        """„Für dich“ nach dem gelernten Geschmack, sobald es genug Antworten gibt (Medienlotse); sonst None."""
        if not getattr(self.jf, "hat_geschmack", False):
            return None
        try:
            modell = self.jf.geschmack_modell(user_id, frisch=True)
            if not modell.bereit:
                return None
            erlaubt = seen | self.jf.angespielte_titel(user_id)
            picks = taste.rangliste(modell, self.jf.sichtbare_titel(user_id), erlaubt, CANDIDATES, random.Random(seed))
        except Exception as e:     # Geschmack ist Zugabe: bei Fehlern bleibt die bisherige Zeile
            log.warning("Geschmack nicht berechnet: %s", type(e).__name__)
            return None
        ids = [t["Id"] for t in picks]
        return RowPlan("fuer_dich", "Nach deinem Geschmack", ids) if len(ids) >= 6 else None

    def fuer_dich(self, watched: list[str], seen: set[str], seed: str, user_id: str | None = None) -> RowPlan:
        if user_id and (gelernt := self.geschmack_zeile(user_id, seen, seed)):
            return gelernt
        genres: Counter = Counter()
        for tid in watched:
            genres.update(split_genres((self.index.by_id.get(tid) or {}).get("genres")))
        ids = self.index.picks(dict(genres.most_common(8)), seen, CANDIDATES, seed) if genres else []
        if not ids:  # noch keine Historie
            ids = self.index.by_tmdb_refs(self.tmdb.top_rated())
        return RowPlan("fuer_dich", "Für dich", ids)

    def weil_du_gesehen(self, watched: list[str], seen: set[str], max_rows: int = 2) -> list[RowPlan]:
        rows: list[RowPlan] = []
        for tid in watched[:12]:
            src = self.index.by_id.get(tid)
            if not src or not src.get("tmdb"):
                continue
            ids = self.index.by_tmdb_refs(self.tmdb.recommendations(src["type"], str(src["tmdb"])))
            ids = [i for i in ids if i not in seen]
            if len(ids) >= 4:
                suffix = f"_{len(rows) + 1}" if rows else ""
                rows.append(RowPlan("weil_du_gesehen" + suffix,
                                    f"Weil du „{clean_name(src['name'], src.get('year'))}“ gesehen hast", ids, min_items=4))
            if len(rows) == max_rows:
                break
        return rows

    def genre_rows(self, seed: str, exclude: set[str], count: int = 3) -> list[RowPlan]:
        """Täglich wechselnde Genre-Zeilen, damit die Startseite nicht immer gleich aussieht."""
        big = sorted(g for g, items in self.index.by_genre.items() if len(items) >= 200)
        chosen = random.Random(seed).sample(big, min(count, len(big)))
        return [RowPlan(f"genre_{n + 1}", g, self.index.picks({g: 1}, exclude, CANDIDATES, seed + g), min_items=6)
                for n, g in enumerate(chosen)]

    def collection_rows(self, user_id: str, seed: str) -> list[RowPlan]:
        """Eine Reihe pro Tag (täglich wechselnd), die noch nicht ganz gesehen ist: „Reihe: Matrix Filmreihe“ (nur Medienlotse)."""
        groups = getattr(self.jf, "collections", None)
        if not groups:
            return []
        found = groups(user_id)
        open_ = sorted(n for n, films in found.items() if not all((f.get("UserData") or {}).get("Played") for f in films))
        if not open_:
            return []
        name = random.Random(seed + "reihe").choice(open_)
        return [RowPlan.of("reihe", f"Reihe: {name}", found[name])]

    def listen_zeilen(self, user_id: str) -> list[RowPlan]:
        """Mit dem Medienlotsen eine Zeile „Meine Liste“ (Favoriten und Merkliste sind eine Liste), sonst wie bisher zwei."""
        if getattr(self.jf, "hat_merkliste", False):
            return [RowPlan.of("merkliste", "Meine Liste", self.library.watchlist(user_id, "movies") + self.library.watchlist(user_id, "series"))]
        return [RowPlan.of("favoriten", "Deine Favoriten", self.library.favorites(user_id, "movies") + self.library.favorites(user_id, "series"))]

    def plan(self, user_id: str, recent: list[dict], shared: dict[str, RowPlan],
             allowed_tags: list[str] | None = None) -> list[RowPlan]:
        watched = list(dict.fromkeys(t for t in map(self._title_id, recent) if t))
        seen = self.library.catalog.twins(watched)  # auch die Fassung in der anderen Bibliothek
        seed = f"{user_id}{date.today().isoformat()}"
        rows = [
            self.fuer_dich(watched, seen, seed, user_id),
            shared["trending"],
            shared["neu"],
            *self.weil_du_gesehen(watched, seen),
            shared["beliebt"],
            *self.listen_zeilen(user_id),
            *self.collection_rows(user_id, seed),
            *self.genre_rows(seed, seen),
            RowPlan("entdecken", "Zum Entdecken", random.sample(list(self.index.by_id), min(CANDIDATES, len(self.index.by_id)))),
        ]
        if allowed_tags:  # Kinderprofil mit Freigabe per Tag: sonst bliebe die Startseite fast leer
            rows.insert(0, RowPlan("freigegeben", "Für dich freigegeben",
                                   self.jf.newest_ids(None, CANDIDATES, allowed_tags)))
        return [r for r in rows if r.ids]

    def recents(self, user_ids: list[str]) -> dict[str, list[dict]]:
        with ThreadPoolExecutor(2) as pool:
            return dict(zip(user_ids, pool.map(self.jf.recently_played, user_ids)))
