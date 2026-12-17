"""TMDB-Client fuer Trends und aehnliche Titel (optional, braucht API-Key)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

API = "https://api.themoviedb.org/3"


class Tmdb:
    def __init__(self, api_key: str, language: str = "de-DE"):
        self.key = (api_key or "").strip()
        self.language = language

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    def _get(self, path: str, **params: Any) -> Any:
        p = {"api_key": self.key, "language": self.language}
        p.update({k: v for k, v in params.items() if v is not None})
        url = f"{API}{path}?{urllib.parse.urlencode(p)}"
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())

    def trending_ids(self, window: str = "week", limit: int = 40) -> list[str]:
        if not self.enabled:
            return []
        try:
            data = self._get(f"/trending/all/{window}")
        except Exception:
            return []
        ids = []
        for x in data.get("results") or []:
            if x.get("media_type") in ("movie", "tv"):
                ids.append(str(x["id"]))
                if len(ids) >= limit:
                    break
        return ids

    def popular_ids(self, limit: int = 60) -> list[str]:
        """Globale Beliebtheit (Filme + Serien), unabhaengig von lokaler Historie."""
        if not self.enabled:
            return []
        ids: list[str] = []
        try:
            for media in ("movie", "tv"):
                data = self._get(f"/{media}/popular")
                for x in data.get("results") or []:
                    ids.append(str(x["id"]))
                    if len(ids) >= limit:
                        return ids
        except Exception:
            pass
        return ids

    def top_rated_ids(self, limit: int = 40) -> list[str]:
        """Kritisch hoch bewertete Titel (global)."""
        if not self.enabled:
            return []
        ids: list[str] = []
        try:
            for media in ("movie", "tv"):
                data = self._get(f"/{media}/top_rated")
                for x in data.get("results") or []:
                    ids.append(str(x["id"]))
                    if len(ids) >= limit:
                        return ids
        except Exception:
            pass
        return ids

    def recommendations(self, tmdb_id: str, kind: str, limit: int = 10) -> list[str]:
        """'Weil du X gesehen hast': TMDB-Empfehlungen zu einem Titel."""
        if not self.enabled:
            return []
        media = "movie" if kind == "movie" else "tv"
        try:
            data = self._get(f"/{media}/{tmdb_id}/recommendations")
        except Exception:
            return []
        ids = [str(x["id"]) for x in (data.get("results") or [])][:limit]
        return ids
