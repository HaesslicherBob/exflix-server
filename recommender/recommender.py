"""Baut Netflix-artige Zeilen (rows) aus Jellyfin-Daten + lokalem Index + TMDB.

Datenquellen:
  - Live-API (UserData): Weiterschauen, zuletzt gespielt, Favoriten.
  - Lokaler Index (periodisch aus jellyfin.db): Neu, Genre-/TMDB-Lookups (schnell).
  - TMDB (optional): "Trending diese Woche" + "Weil du X gesehen hast".

Effizienz: geteilte Zeilen (Neu, Trending, Beliebt) werden EINMAL berechnet;
`recently_played` wird EINMAL pro Nutzer geholt und mehrfach verwendet.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from .index import Index
from .jellyfin import Jellyfin
from .tmdb import Tmdb


_ID_TAG = re.compile(r"\s*\[(tmdb|imdb|tvdb|zap2it)id-[0-9a-zA-Z]+\]\s*$")


def _clean_name(name: str | None) -> str | None:
    if not name:
        return name
    return _ID_TAG.sub("", name).strip()


def _from_api(item: dict) -> dict:
    pid = item.get("ProviderIds") or {}
    genres = item.get("Genres") or []
    if isinstance(genres, str):
        genres = [g for g in genres.split("|") if g]
    return {
        "id": item.get("Id"),
        "name": _clean_name(item.get("Name")),
        "type": item.get("Type"),
        "series_name": _clean_name(item.get("SeriesName")),
        "year": item.get("ProductionYear"),
        "genres": genres,
        "tmdb": pid.get("Tmdb"),
        "imdb": pid.get("Imdb"),
    }


def _from_index(it: dict) -> dict:
    genres = it.get("genres") or ""
    if isinstance(genres, str):
        genres = [g for g in genres.split("|") if g]
    return {
        "id": it.get("id"),
        "name": _clean_name(it.get("name")),
        "type": it.get("type"),
        "series_name": _clean_name(it.get("series_name")),
        "year": it.get("year"),
        "genres": genres,
        "tmdb": it.get("tmdb"),
        "imdb": it.get("imdb"),
    }


def _row(id_: str, title: str, items: list[dict], **extra: Any) -> dict:
    return {"id": id_, "title": title, "items": items, **extra}


class Recommender:
    def __init__(self, jf: Jellyfin, index: Index, tmdb: Tmdb | None = None):
        self.jf = jf
        self.index = index
        self.tmdb = tmdb

    # ---- Geteilte Zeilen (einmal pro Refresh) -----------------------------

    def neu(self) -> dict:
        return _row("neu", "Neu hinzugefügt", [_from_index(i) for i in self.index.newest(40)])

    def trending(self) -> dict:
        if self.tmdb is None or not self.tmdb.enabled:
            return _row("trending", "Trending diese Woche", [])
        ids = self.tmdb.trending_ids("week", 40)
        return _row("trending", "Trending diese Woche",
                    [_from_index(i) for i in self.index.by_tmdb_ids(ids)])

    def beliebt(self, user_ids: list[str], limit: int = 30) -> dict:
        """Aggregierte lokale Abspielzahlen. Fallback bei duenner Historie: globale
        Beliebtheit (TMDB popular), damit die Zeile nie leer ist."""
        counter: Counter = Counter()
        by_id: dict[str, dict] = {}
        for uid in user_ids:
            for it in self.jf.recently_played(uid, 200):
                iid = it.get("Id")
                counter[iid] += (it.get("UserData") or {}).get("PlayCount") or 1
                by_id.setdefault(iid, _from_api(it))
        out = [by_id[i] for i, _ in counter.most_common(limit)]
        if len(out) >= 10 or self.tmdb is None or not self.tmdb.enabled:
            return _row("beliebt", "Beliebt bei uns", out)
        # Fallback: mit global populaeren Titeln auffuellen (ohne Duplikate)
        seen = {it["id"] for it in out}
        for i in self.index.by_tmdb_ids(self.tmdb.popular_ids(80)):
            item = _from_index(i)
            if item["id"] in seen:
                continue
            seen.add(item["id"])
            out.append(item)
            if len(out) >= limit:
                break
        return _row("beliebt", "Beliebt bei uns", out)

    # ---- Pro-Nutzer-Zeilen -------------------------------------------------

    def weiterschauen(self, user_id: str) -> dict:
        return _row("weiterschauen", "Weiterschauen",
                    [_from_api(i) for i in self.jf.resume(user_id)])

    def favoriten(self, user_id: str) -> dict:
        return _row("favoriten", "Deine Favoriten",
                    [_from_api(i) for i in self.jf.favorites(user_id)])

    def fuer_dich(self, recent: list[dict], limit: int = 30) -> dict:
        """Genres der zuletzt gesehenen Titel -> unabgespielte Titel in denselben Genres.

        Fallback bei (noch) leerer Historie: global hoch bewertete Titel (TMDB top_rated),
        damit die Zeile auch fuer neue Profile gefuellt ist.
        """
        genre_counter: Counter = Counter()
        watched: set[str] = set()
        for it in recent:
            iid = it.get("Id")
            watched.add(iid)
            src_id = iid if it.get("Type") in ("Movie", "Series") else it.get("SeriesId")
            src = self.index.by_id.get(src_id) if src_id else None
            for g in (src or {}).get("genres", "").split("|"):
                if g.strip():
                    genre_counter[g.strip()] += 1
        ranked = [g for g, _ in genre_counter.most_common(8)]
        if ranked:
            picks = self.index.by_genres(ranked, exclude_ids=watched, limit=limit)
            return _row("fuer_dich", "Für dich",
                        [_from_index(i) for i in picks], based_on=ranked)
        # Fallback: keine Historie -> global hoch bewertete Titel aus der Bibliothek
        if self.tmdb is not None and self.tmdb.enabled:
            fallback = [_from_index(i) for i in self.index.by_tmdb_ids(self.tmdb.top_rated_ids(40))][:limit]
            return _row("fuer_dich", "Für dich", fallback, based_on=["top_bewertet"])
        return _row("fuer_dich", "Für dich", [], based_on=[])

    def weil_du_gesehen(self, recent: list[dict], limit: int = 30) -> dict:
        """'Weil du X gesehen hast': TMDB-Empfehlungen zu juengst gesehenen Titeln."""
        if self.tmdb is None or not self.tmdb.enabled:
            return _row("weil_du_gesehen", "Weil du gesehen hast", [])
        seen: set[str] = set()
        out: list[dict] = []
        for it in recent:
            pid = (it.get("ProviderIds") or {}).get("Tmdb")
            kind = "movie" if it.get("Type") == "Movie" else "tv"
            if not pid:
                continue
            for rec in self.index.by_tmdb_ids(self.tmdb.recommendations(pid, kind, 8)):
                if rec["id"] in seen:
                    continue
                seen.add(rec["id"])
                out.append(_from_index(rec))
            if len(out) >= limit:
                break
        return _row("weil_du_gesehen", "Weil du gesehen hast", out)

    # ---- Gesamtbild pro Nutzer --------------------------------------------

    def rows(self, user_id: str, recent: list[dict],
             shared: dict[str, dict]) -> list[dict]:
        rows = [
            self.weiterschauen(user_id),
            shared["neu"],
            self.fuer_dich(recent),
            self.weil_du_gesehen(recent),
            shared["trending"],
            shared["beliebt"],
            self.favoriten(user_id),
        ]
        non_empty = [r for r in rows if r["items"]]
        non_empty.append({"generated_at": datetime.now(timezone.utc).isoformat()})
        return non_empty
