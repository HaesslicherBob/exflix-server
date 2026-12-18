"""In-Memory-Index über die Bibliothek (index_raw.json, gebaut via db_index.py).

Schnelle Lookups für TMDB-Treffer und Genres, ohne die Jellyfin-API zu durchblättern.
"""
from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path

from .jellyfin import norm_id


def split_genres(value: str | None) -> list[str]:
    return [g.strip() for g in (value or "").split("|") if g.strip()]


class Index:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.by_id: dict[str, dict] = {}
        # Schlüssel (Typ, TMDB-ID): Film 1399 und Serie 1399 sind verschiedene Titel.
        # Mehrere Einträge möglich (Filme/Filme2); sichtbar ist je Profil oft nur einer.
        self.by_tmdb: dict[tuple[str, str], list[str]] = defaultdict(list)
        self.by_genre: dict[str, list[dict]] = defaultdict(list)
        self.generated_at: str | None = None

    def load(self) -> "Index":
        return self.load_data(json.loads(self.path.read_text()))

    def load_data(self, data: dict) -> "Index":
        self.generated_at = data.get("generated_at")
        for raw in data.get("items") or []:
            it = {**raw, "id": norm_id(raw["id"])}
            self.by_id[it["id"]] = it
            if it.get("tmdb"):
                self.by_tmdb[(it["type"], str(it["tmdb"]))].append(it["id"])
            for g in split_genres(it.get("genres")):
                self.by_genre[g].append(it)
        return self

    def by_tmdb_refs(self, refs: list[tuple[str, str]]) -> list[str]:
        return [i for r in refs for i in self.by_tmdb.get(r, [])]

    def picks(self, weights: dict[str, float], exclude: set[str], limit: int, seed: str) -> list[str]:
        """Titel mit der besten Genre-Übereinstimmung; gleich gute wechseln je `seed` (Tag)."""
        score: dict[str, float] = defaultdict(float)
        for genre, weight in weights.items():
            for it in self.by_genre.get(genre, []):
                if it["id"] not in exclude:
                    score[it["id"]] += weight
        rnd = random.Random(seed)
        # Viele Genres zugleich sollen nicht automatisch gewinnen -> durch Genrezahl dämpfen.
        ranked = sorted(score, key=lambda i: (
            score[i] / (1 + 0.25 * len(split_genres(self.by_id[i].get("genres")))) * (0.75 + 0.5 * rnd.random())
        ), reverse=True)
        return ranked[:limit]

    def stats(self) -> dict:
        return {"items": len(self.by_id), "with_tmdb": len(self.by_tmdb),
                "genres": len(self.by_genre), "generated_at": self.generated_at}
