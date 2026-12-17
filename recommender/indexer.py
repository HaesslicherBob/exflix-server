"""Periodischer Indexer: spiegelt die Bibliotheks-Metadaten in eine lokale SQLite.

Das ist das Rueckgrat des "Zeit-Zyklus": ein Cron-Job baut diesen Snapshot neu
(tmdb_id -> Item, Genres, Jahr), die API bedient daraus schnell, ohne die
Jellyfin-API bei jedem Request zu pagen. Nur UserData (Resume/Played/Favoriten)
bleibt live, weil sie sich haeufig aendert.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

from .jellyfin import Jellyfin

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    name TEXT,
    type TEXT,
    series_name TEXT,
    year INTEGER,
    tmdb_id TEXT,
    imdb_id TEXT,
    genres TEXT,
    image_tag TEXT,
    backdrop_tag TEXT,
    indexed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_tmdb ON items(tmdb_id);
CREATE INDEX IF NOT EXISTS idx_items_type ON items(type);
"""


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


class Indexer:
    def __init__(self, jf: Jellyfin, db_path: str | Path):
        self.jf = jf
        self.db = str(db_path)

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db)
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        return con

    def build(self, page_size: int = 300, max_items: int | None = None,
              on_progress=None) -> dict:
        """Vollstaendiger Snapshot aller Movies+Series (ProviderIds + Genres)."""
        t0 = time.time()
        con = self._conn()
        con.execute("DELETE FROM items")
        con.commit()

        total = 0
        start = 0
        fields = "ProviderIds,Genres,ProductionYear,SeriesName"
        while True:
            d = self.jf.get("/Items", IncludeItemTypes="Movie,Series", Recursive="true",
                            SortBy="SortName", SortOrder="Ascending",
                            StartIndex=start, Limit=page_size, Fields=fields)
            batch = (d or {}).get("Items") or []
            if not batch:
                break
            rows = []
            for it in batch:
                pid = it.get("ProviderIds") or {}
                tags = it.get("ImageTags") or {}
                bd = it.get("BackdropImageTags") or []
                rows.append((
                    it.get("Id"), it.get("Name"), it.get("Type"),
                    it.get("SeriesName"), it.get("ProductionYear"),
                    pid.get("Tmdb"), pid.get("Imdb"),
                    ",".join(it.get("Genres") or []),
                    tags.get("Primary") or tags.get("Thumb"),
                    bd[0] if bd else None, _now(),
                ))
            con.executemany(
                "INSERT OR REPLACE INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
            con.commit()
            total += len(batch)
            if on_progress:
                on_progress(total)
            start += page_size
            if len(batch) < page_size:
                break
            if max_items and total >= max_items:
                break
        con.close()
        return {"items": total, "seconds": round(time.time() - t0, 1)}

    def lookup_by_tmdb(self, tmdb_ids: list[str]) -> list[dict]:
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        out = []
        for tid in tmdb_ids:
            r = con.execute("SELECT * FROM items WHERE tmdb_id=?", (tid,)).fetchone()
            if r:
                out.append(dict(r))
        con.close()
        return out

    def stats(self) -> dict:
        con = sqlite3.connect(self.db)
        total = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        with_tmdb = con.execute("SELECT COUNT(*) FROM items WHERE tmdb_id IS NOT NULL AND tmdb_id != ''").fetchone()[0]
        movies = con.execute("SELECT COUNT(*) FROM items WHERE type='Movie'").fetchone()[0]
        series = con.execute("SELECT COUNT(*) FROM items WHERE type='Series'").fetchone()[0]
        con.close()
        return {"total": total, "movies": movies, "series": series, "with_tmdb": with_tmdb}
