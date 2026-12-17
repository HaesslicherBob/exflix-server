"""In-Memory-Index ueber die Bibliothek (aus index_raw.json, gebaut via db_index.py).

Schnelle Lookups fuer TMDB-Matching und Genre-basierte Empfehlungen, ohne die
Jellyfin-API zu pagen. Der Index wird periodisch (Cron) aus jellyfin.db erzeugt.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path


class Index:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.by_id: dict[str, dict] = {}
        self.by_tmdb: dict[str, dict] = {}
        self.by_genre: dict[str, list[dict]] = defaultdict(list)
        self.generated_at: str | None = None

    def load(self) -> "Index":
        data = json.loads(self.path.read_text())
        self.generated_at = data.get("generated_at")
        for it in data.get("items") or []:
            self.by_id[it["id"]] = it
            if it.get("tmdb"):
                self.by_tmdb[it["tmdb"]] = it
            for g in (it.get("genres") or "").split("|"):
                if g.strip():
                    self.by_genre[g.strip()].append(it)
        self._newest = sorted(
            data.get("items") or [],
            key=lambda x: x.get("date_created") or "",
            reverse=True,
        )
        return self

    def newest(self, limit: int = 40) -> list[dict]:
        return self._newest[:limit]

    def by_tmdb_ids(self, tmdb_ids: list[str]) -> list[dict]:
        out = []
        for tid in tmdb_ids:
            it = self.by_tmdb.get(tid)
            if it:
                out.append(it)
        return out

    def by_genres(self, genres: list[str], exclude_ids: set[str], limit: int = 30) -> list[dict]:
        out: list[dict] = []
        seen: set[str] = set()
        for g in genres:
            for it in self.by_genre.get(g, []):
                iid = it["id"]
                if iid in seen or iid in exclude_ids:
                    continue
                seen.add(iid)
                out.append(it)
                if len(out) >= limit:
                    return out
        return out

    def stats(self) -> dict:
        return {
            "items": len(self.by_id),
            "with_tmdb": len(self.by_tmdb),
            "genres": len(self.by_genre),
            "generated_at": self.generated_at,
        }
