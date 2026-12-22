"""TMDB-Client fuer Trends und aehnliche Titel (optional, braucht API-Key)."""
from __future__ import annotations

import re
import json
import urllib.parse
import urllib.request
from typing import Any

API = "https://api.themoviedb.org/3"
KINDS = {"movie": "Movie", "tv": "Series"}



def valid_youtube_key(key: object) -> bool:
    """Die Kennung kommt von TMDB und landet in Adressen: nur das, was eine YouTube-Kennung sein kann."""
    return isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{5,32}", key) is not None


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

    def _refs(self, path: str, media: str | None, limit: int) -> list[tuple[str, str]]:
        """Trefferliste als (Art, TMDB-ID). Fehler ergeben eine leere Liste."""
        if not self.enabled:
            return []
        try:
            results = self._get(path).get("results") or []
        except Exception:  # noqa: BLE001 - TMDB ist optional
            return []
        out = []
        for x in results:
            kind = KINDS.get(media or x.get("media_type"))
            if kind:
                out.append((kind, str(x["id"])))
        return out[:limit]

    def trending(self) -> list[tuple[str, str]]:
        return self._refs("/trending/movie/week", "movie", 20) + self._refs("/trending/tv/week", "tv", 20)

    def popular(self) -> list[tuple[str, str]]:
        return self._refs("/movie/popular", "movie", 20) + self._refs("/tv/popular", "tv", 20)

    def top_rated(self) -> list[tuple[str, str]]:
        return self._refs("/movie/top_rated", "movie", 20) + self._refs("/tv/top_rated", "tv", 20)

    def recommendations(self, kind: str, tmdb_id: str) -> list[tuple[str, str]]:
        media = "movie" if kind == "Movie" else "tv"
        return self._refs(f"/{media}/{tmdb_id}/recommendations", media, 20)

    def trailer(self, kind: str, tmdb_id: str) -> dict | None:
        """Bester YouTube-Trailer ({key, name, language}) oder None. Deutsch zuerst, sonst Englisch."""
        if not self.enabled:
            return None
        media = "movie" if kind == "Movie" else "tv"
        for lang in (self.language, "en-US"):
            try:
                results = self._get(f"/{media}/{tmdb_id}/videos", language=lang).get("results") or []
            except Exception:  # noqa: BLE001 - TMDB ist optional
                return None
            videos = [v for v in results if v.get("site") == "YouTube" and v.get("key")
                      and v.get("type") in ("Trailer", "Teaser")]
            videos.sort(key=lambda v: (v["type"] != "Trailer", not v.get("official"), -len(str(v.get("published_at") or ""))))
            if videos:
                v = videos[0]
                return {"key": v["key"], "name": v.get("name") or "Trailer", "language": lang}
        return None
