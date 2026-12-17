"""Minimaler Jellyfin-API-Client (stdlib, kein externes Dependency).

Bewusst wie gesehen.py im jellyfin-cross-source-Projekt: urllib + Token aus
~/.secrets/jellyfin_api_key. Funktioniert direkt gegen 192.168.1.101:8096.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def _load_key() -> str:
    """Token aus ~/.secrets/jellyfin_api_key oder Env JELLYFIN_API_KEY."""
    env = os.environ.get("JELLYFIN_API_KEY", "").strip()
    if env:
        return env
    p = Path.home() / ".secrets" / "jellyfin_api_key"
    if p.exists():
        return p.read_text().strip()
    raise RuntimeError("Kein Jellyfin-API-Key gefunden (Env oder ~/.secrets/jellyfin_api_key)")


class Jellyfin:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        self.base = (base_url or os.environ.get("JELLYFIN_URL", "http://192.168.1.101:8096")).rstrip("/")
        self.token = api_key or _load_key()

    def get(self, path: str, **params: Any) -> Any:
        url = self.base + path
        clean = {k: v for k, v in params.items() if v is not None}
        if clean:
            url += "?" + urllib.parse.urlencode(clean)
        req = urllib.request.Request(url)
        req.add_header("Authorization", 'MediaBrowser Token="%s"' % self.token)
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = resp.read()
        return json.loads(body) if body.strip() else None

    # ---- Lesende Helfer ---------------------------------------------------

    def users(self) -> list[dict]:
        return self.get("/Users") or []

    def resume(self, user_id: str, limit: int = 30, fields: str = "ProviderIds,Genres,SeriesName,ProductionYear") -> list[dict]:
        d = self.get(f"/Users/{user_id}/Items/Resume", Limit=limit, Fields=fields,
                     MediaTypes="Video")
        return (d or {}).get("Items") or []

    def latest(self, limit: int = 30) -> list[dict]:
        d = self.get("/Items", IncludeItemTypes="Movie,Series", Recursive="true",
                     SortBy="DateCreated", SortOrder="Descending", Limit=limit,
                     Fields="ProviderIds,Genres,ProductionYear")
        return (d or {}).get("Items") or []

    def recently_played(self, user_id: str, limit: int = 40) -> list[dict]:
        d = self.get(f"/Users/{user_id}/Items", Filters="IsPlayed",
                     SortBy="DatePlayed", SortOrder="Descending", Limit=limit,
                     Recursive="true", IncludeItemTypes="Movie,Series,Episode",
                     Fields="ProviderIds,Genres,SeriesName,ProductionYear")
        return (d or {}).get("Items") or []

    def favorites(self, user_id: str, limit: int = 30) -> list[dict]:
        d = self.get(f"/Users/{user_id}/Items", Filters="IsFavorite",
                     Recursive="true", IncludeItemTypes="Movie,Series",
                     SortBy="DateCreated", SortOrder="Descending", Limit=limit,
                     Fields="ProviderIds,Genres,ProductionYear")
        return (d or {}).get("Items") or []

    def next_up(self, user_id: str, series_id: str, limit: int = 1) -> list[dict]:
        """Naechste Episode einer Serie fuer einen Nutzer (fuer Playback)."""
        d = self.get("/Shows/NextUp", UserId=user_id, SeriesId=series_id,
                     Limit=limit, Fields="ProviderIds")
        return (d or {}).get("Items") or []

    def episodes(self, series_id: str, limit: int = 1) -> list[dict]:
        """Erste Episode(n) einer Serie (Fallback, wenn kein NextUp existiert)."""
        d = self.get(f"/Shows/{series_id}/Episodes", Limit=limit,
                     SortBy="SortName", Fields="ProviderIds")
        return (d or {}).get("Items") or []

    def image_url(self, item_id: str, kind: str = "Primary",
                  max_width: int = 400) -> str:
        """Bild-URL fuer ein Item (fuer die App, ohne dass sie den Key kennt)."""
        return (f"{self.base}/Items/{item_id}/Images/{kind}"
                f"?api_key={self.token}&maxWidth={max_width}&quality=90")

    def stream_url(self, item_id: str) -> str:
        """Direkter Stream eines Items (Static = Direktwiedergabe)."""
        return f"{self.base}/Videos/{item_id}/stream?api_key={self.token}&Static=true"
