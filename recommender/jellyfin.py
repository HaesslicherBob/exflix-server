"""Jellyfin-API-Client.

JSON-Aufrufe laufen synchron (urllib, FastAPI-Threadpool). Medien (Bilder, Videos)
werden in media.py asynchron durchgereicht. Der API-Key geht ausschließlich als
Header an Jellyfin und taucht nie in einer URL auf.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import config

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
FIELDS = "Overview,ProviderIds,Genres"


def norm_id(value: Any) -> str:
    """Einheitliche ID-Form: 32 Hex-Zeichen, klein, ohne Bindestriche.

    jellyfin.db liefert `60AA4E84-A5D3-…`, die API `60aa4e84a5d3…`.
    """
    out = str(value or "").replace("-", "").strip().lower()
    if not _HEX32.match(out):
        raise ValueError("Ungültige ID")
    return out


class JellyfinError(Exception):
    """Fehler beim Jellyfin-Aufruf (Text enthält nie URL oder Key)."""

    def __init__(self, status: int):
        super().__init__(f"Jellyfin antwortet mit Status {status}" if status else "Jellyfin nicht erreichbar")
        self.status = status


class Jellyfin:
    def __init__(self, base_url: str, api_key: str):
        self.base = base_url.rstrip("/")
        self.token = api_key

    def auth_header(self, device_id: str = "kino-backend") -> str:
        return (f'MediaBrowser Client="{config.APP_NAME}", Device="{config.APP_NAME}", DeviceId="{device_id}", '
                f'Version="0.6.0", Token="{self.token}"')

    def call(self, method: str, path: str, body: Any = None,
             device_id: str = "kino-backend", timeout: float = 60, **params: Any) -> Any:
        url = self.base + path
        clean = {k: v for k, v in params.items() if v is not None}
        if clean:
            url += "?" + urllib.parse.urlencode(clean, doseq=True)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", self.auth_header(device_id))
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            raise JellyfinError(e.code) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            raise JellyfinError(0) from None
        return json.loads(raw) if raw.strip() else None

    def get(self, path: str, **params: Any) -> Any:
        return self.call("GET", path, **params)

    def _items(self, path: str, **params: Any) -> list[dict]:
        return (self.get(path, **params) or {}).get("Items") or []

    # ---- Profile und Titel -------------------------------------------------

    def users(self) -> list[dict]:
        return self.get("/Users") or []

    def item(self, user_id: str, item_id: str) -> dict:
        return self.get(f"/Items/{item_id}", userId=user_id)

    def items_by_ids(self, user_id: str, ids: list[str]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for i in range(0, len(ids), 50):
            for it in self._items("/Items", userId=user_id, ids=",".join(ids[i:i + 50]), Fields=FIELDS):
                out[norm_id(it["Id"])] = it
        return out

    def query(self, **params: Any) -> tuple[list[dict], int]:
        """Titelliste mit Gesamtzahl. Ohne collapseBoxSetItems kämen Sammlungen statt ihrer Filme."""
        data = self.get("/Items", Recursive="true", collapseBoxSetItems="false", Fields=FIELDS, **params) or {}
        return data.get("Items") or [], data.get("TotalRecordCount") or 0

    def resume(self, user_id: str, folder: str, limit: int = 30) -> list[dict]:
        # Mit includeItemTypes und Gesamtzahl braucht Jellyfin bei Serien fünfmal so lange.
        items = self._items("/UserItems/Resume", userId=user_id, parentId=folder, limit=limit, mediaTypes="Video",
                            enableTotalRecordCount="false", fields=FIELDS)
        return [i for i in items if i.get("Type") in ("Movie", "Episode")]

    def next_up_all(self, user_id: str, folder: str, limit: int = 20) -> list[dict]:
        """Nächste Folgen, zuletzt gesehene Serie zuerst."""
        return self._items("/Shows/NextUp", userId=user_id, parentId=folder, limit=limit, enableResumable="false", fields=FIELDS)

    def series_last_played(self, user_id: str, series_id: str) -> str:
        found = self._items("/Items", userId=user_id, parentId=series_id, Recursive="true", IncludeItemTypes="Episode",
                            Filters="IsPlayed", SortBy="DatePlayed", SortOrder="Descending", Limit=1, EnableTotalRecordCount="false")
        return ((found[0].get("UserData") or {}).get("LastPlayedDate") or "") if found else ""

    def recently_played(self, user_id: str, limit: int = 100) -> list[dict]:
        return self._items("/Items", userId=user_id, Filters="IsPlayed", SortBy="DatePlayed",
                           SortOrder="Descending", Limit=limit, Recursive="true",
                           IncludeItemTypes="Movie,Series,Episode", Fields=FIELDS)

    def newest_ids(self, user_id: str | None, limit: int, tags: list[str] | None = None) -> list[str]:
        """Neueste Filme und Serien (auf Wunsch nur mit bestimmten Tags).

        `user_id`: ein Profil ohne Einschränkungen. Ganz ohne Profil liefert Jellyfin auch
        ausgeblendete Zweitversionen, die später kein Profil sehen kann.

        Das Sortieren der ganzen Bibliothek ist teuer. Deshalb eine Abfrage für alle;
        was ein Profil sehen darf, klärt danach items_by_ids().
        """
        items = self._items("/Items", userId=user_id, Recursive="true", IncludeItemTypes="Movie,Series", SortBy="DateCreated",
                            SortOrder="Descending", Limit=limit, EnableTotalRecordCount="false",
                            EnableUserData="false", EnableImages="false", tags="|".join(tags) if tags else None)
        return [norm_id(i["Id"]) for i in items]

    def similar(self, user_id: str, item_id: str, limit: int = 24) -> list[dict]:
        return self._items(f"/Items/{item_id}/Similar", userId=user_id, limit=limit, fields=FIELDS)

    # ---- Serien ------------------------------------------------------------

    def seasons(self, user_id: str, series_id: str) -> list[dict]:
        return self._items(f"/Shows/{series_id}/Seasons", userId=user_id)

    def episodes(self, user_id: str, series_id: str, **params: Any) -> list[dict]:
        return self._items(f"/Shows/{series_id}/Episodes", userId=user_id, fields=FIELDS, **params)

    def next_up(self, user_id: str, series_id: str) -> dict | None:
        """Nächste Folge für den Nutzer, sonst die erste reguläre Folge.

        Specials und Trailer (Staffel 0 oder ohne Nummer) kommen nur, wenn es nichts anderes gibt.
        """
        found = self._items("/Shows/NextUp", userId=user_id, seriesId=series_id, limit=1, fields=FIELDS)
        if found and found[0].get("ParentIndexNumber"):
            return found[0]
        regular = self.episodes(user_id, series_id, season=1, limit=1)
        return (regular or found or self.episodes(user_id, series_id, limit=1) or [None])[0]

    def episode_after(self, user_id: str, episode: dict) -> dict | None:
        series = episode.get("SeriesId")
        if not series:
            return None
        items = self.episodes(user_id, norm_id(series), startItemId=norm_id(episode["Id"]), limit=2)
        return items[1] if len(items) > 1 else None

    # ---- Bibliotheken, Filterwerte, Sortierung -----------------------------

    def folders(self) -> list[dict]:
        """Bibliotheken (`/Library/VirtualFolders`)."""
        return self.get("/Library/VirtualFolders") or []

    def movie_page(self, folder: str, start: int, limit: int) -> list[dict]:
        """Eine Seite Filme mit Quellen und Anbieter-IDs, nach Name sortiert (für den Katalog)."""
        return self._items("/Items", parentId=folder, Recursive="true", IncludeItemTypes="Movie", collapseBoxSetItems="false",
                           Fields="MediaSources,ProviderIds", EnableImages="false", EnableTotalRecordCount="false",
                           SortBy="SortName", StartIndex=start, Limit=limit)

    def series_page(self, folder: str, start: int, limit: int) -> list[dict]:
        """Eine Seite Serien, deren `MediaSources` die Fassungen aller Folgen sind (für den Katalog)."""
        series = self._items("/Items", parentId=folder, Recursive="true", IncludeItemTypes="Series", Fields="ProviderIds",
                             EnableImages="false", EnableTotalRecordCount="false", SortBy="SortName", StartIndex=start, Limit=limit)
        return [{"Id": s["Id"], "ProviderIds": s.get("ProviderIds") or {},
                 "MediaSources": [m for e in self._items(f"/Shows/{s['Id']}/Episodes", fields="MediaSources", enableImages="false")
                                  for m in e.get("MediaSources") or []]} for s in series]

    def genre_names(self, user_id: str, folder: str, item_type: str) -> list[str]:
        return [g["Name"] for g in self._items("/Genres", userId=user_id, parentId=folder, includeItemTypes=item_type)]

    def filter_values(self, user_id: str, folder: str, item_type: str) -> dict:
        """Mögliche Filterwerte (Genres, Jahre, Tags, Freigaben, Tonsprachen) einer Bibliothek."""
        base = {"userId": user_id, "parentId": folder, "includeItemTypes": item_type}
        return {**(self.get("/Items/Filters", **base) or {}),
                "AudioLanguages": (self.get("/Items/Filters2", recursive="true", **base) or {}).get("AudioLanguages") or []}

    def studio_names(self, user_id: str, folder: str, item_type: str, text: str | None, limit: int = 40) -> list[str]:
        return [s["Name"] for s in self._items("/Studios", userId=user_id, parentId=folder, searchTerm=text or None,
                                               includeItemTypes=item_type, limit=limit)]

    def ordered_ids(self, user_id: str, folder: str, item_type: str, **params: Any) -> tuple[str, ...]:
        """IDs einer Bibliothek in der gewünschten Sortierung und Filterung (ohne Nutzerdaten und Bilder)."""
        return tuple(norm_id(i["Id"]) for i in self._items(
            "/Items", userId=user_id, parentId=folder, IncludeItemTypes=item_type, Recursive="true", collapseBoxSetItems="false",
            EnableUserData="false", EnableImages="false", EnableTotalRecordCount="false", **params))

    # ---- Wiedergabe --------------------------------------------------------

    def playback_info(self, user_id: str, item_id: str, body: dict, device_id: str) -> dict:
        return self.call("POST", f"/Items/{item_id}/PlaybackInfo", body=body,
                         device_id=device_id, timeout=45, userId=user_id) or {}

    def first_bytes(self, item_id: str, source_id: str, count: int = 4096) -> bytes:
        """Anfang der Originaldatei einer Fassung (für die Platzhalter-Erkennung)."""
        query = urllib.parse.urlencode({"static": "true", "mediaSourceId": source_id})
        req = urllib.request.Request(f"{self.base}/Videos/{item_id}/stream?{query}")
        req.add_header("Authorization", self.auth_header())
        req.add_header("Range", f"bytes=0-{count - 1}")
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                return resp.read(count)
        except urllib.error.HTTPError as e:
            raise JellyfinError(e.code) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            raise JellyfinError(0) from None

    def report_stopped(self, device_id: str, item_id: str, play_session: str) -> None:
        """Wiedergabe beendet: Jellyfin räumt die Umwandlung auf."""
        self.call("POST", "/Sessions/Playing/Stopped", device_id=device_id,
                  body={"ItemId": item_id, "PlaySessionId": play_session})

    def report_ping(self, device_id: str, play_session: str) -> None:
        """Wiedergabe läuft noch: Jellyfin hält die Umwandlung am Leben."""
        self.call("POST", "/Sessions/Playing/Ping", device_id=device_id, playSessionId=play_session)

    def user_data(self, user_id: str, item_id: str) -> dict:
        return self.get(f"/UserItems/{item_id}/UserData", userId=user_id) or {}

    def set_flag(self, user_id: str, item_id: str, flag: str, on: bool) -> None:
        path = {"favorite": "UserFavoriteItems", "played": "UserPlayedItems"}[flag]
        self.call("POST" if on else "DELETE", f"/{path}/{item_id}", userId=user_id)

    def save_user_data(self, user_id: str, item_id: str, data: dict) -> None:
        self.call("POST", f"/UserItems/{item_id}/UserData", body=data, userId=user_id)
