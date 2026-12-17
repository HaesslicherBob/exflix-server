"""Bildqualität und Doppelgänger aller Filme.

Jellyfin kann nicht nach HDR filtern und erkennt 4K nur bei bereits geprüften Dateien.
Deshalb geht dieser Katalog einmal am Tag in Ruhe durch die Filmbibliotheken und merkt
sich die Merkmale. Ist derselbe Film in einer abgeschalteten Bibliothek schon geprüft,
gilt dessen HDR-Angabe auch für die 4K-Fassung in der neuen.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from .jellyfin import Jellyfin, norm_id
from .present import is_4k, streams_of

PAGE = 500
MAX_AGE = 24 * 3600
log = logging.getLogger("uvicorn.error")


def traits(item: dict) -> set[str]:
    out: set[str] = set()
    for source in item.get("MediaSources") or []:
        if is_4k(source):
            out.add("4k")
        if source.get("Protocol") == "File":
            out.add("file")
        for s in streams_of(source, "Video"):
            kind = s.get("VideoRangeType") or ""
            if kind.startswith(("HDR", "HLG", "DOVI")):
                out.add("hdr")
            if kind.startswith("DOVI"):
                out.add("dv")
    return out


class Catalog:
    def __init__(self, jf: Jellyfin, path: Path | None = None, pause: float = 1.0):
        self.jf, self.path, self.pause = jf, path, pause
        self.built = 0.0
        self.folders: dict[str, dict[str, set[str]]] = {}  # Bibliothek -> Titel -> Merkmale
        self._twin: dict[str, str] = {}
        self._stop = threading.Event()

    # ---- Aufbau ------------------------------------------------------------

    def build(self) -> None:
        """Alle Filmbibliotheken lesen, die benutzte zuerst."""
        raw: list[tuple[str, dict[str, tuple[str | None, set[str]]]]] = []
        for folder in self._movie_folders():
            titles: dict[str, tuple[str | None, set[str]]] = {}
            start = 0
            while True:
                data = self.jf.get("/Items", parentId=folder, Recursive="true", IncludeItemTypes="Movie", collapseBoxSetItems="false",
                                   Fields="MediaSources,ProviderIds", EnableImages="false", EnableTotalRecordCount="false",
                                   SortBy="SortName", StartIndex=start, Limit=PAGE) or {}
                items = data.get("Items") or []
                for i in items:
                    titles[norm_id(i["Id"])] = ((i.get("ProviderIds") or {}).get("Tmdb"), traits(i))
                if len(items) < PAGE:
                    break
                start += PAGE
                if self._stop.wait(self.pause):
                    return
            raw.append((folder, titles))
        self._apply(raw)
        self.built = time.time()
        self._save()

    def _movie_folders(self) -> list[str]:
        found = []
        for f in self.jf.get("/Library/VirtualFolders") or []:
            if f.get("ItemId") and f.get("CollectionType") == "movies":
                found.append(((f.get("LibraryOptions") or {}).get("Enabled", True) is False, norm_id(f["ItemId"])))
        return [i for _, i in sorted(found)]

    def _apply(self, raw: list[tuple[str, dict[str, tuple[str | None, set[str]]]]]) -> None:
        ranges: dict[str, set[str]] = {}
        home: dict[str, str] = {}
        for _, titles in raw:
            for i, (tmdb, marks) in titles.items():
                if tmdb:
                    ranges.setdefault(tmdb, set()).update(marks & {"hdr", "dv"})
                    home.setdefault(tmdb, i)
        self._twin = {i: home[tmdb] for _, titles in raw for i, (tmdb, _) in titles.items() if tmdb and home[tmdb] != i}
        self.folders = {folder: {i: marks | ranges.get(tmdb or "", set()) if "4k" in marks else marks
                                 for i, (tmdb, marks) in titles.items()} for folder, titles in raw}

    # ---- Auskunft ----------------------------------------------------------

    @property
    def ready(self) -> bool:
        return bool(self.folders)

    def find(self, folder: str, wanted: set[str]) -> list[str]:
        return [i for i, marks in self.folders.get(folder, {}).items() if wanted <= marks]

    def prefer(self, item_id: str) -> str:
        """Derselbe Film in der benutzten Bibliothek."""
        return self._twin.get(item_id, item_id)

    def twins(self, ids: list[str]) -> set[str]:
        """Die Titel samt ihren Doppelgängern."""
        homes = {self.prefer(i) for i in ids}
        return {*ids, *homes, *(i for i, h in self._twin.items() if h in homes)}

    # ---- Speichern und Hintergrund -----------------------------------------

    def _save(self) -> None:
        if not self.path:
            return
        data = {"built": self.built, "twin": self._twin,
                "folders": {f: {i: sorted(m) for i, m in t.items()} for f, t in self.folders.items()}}
        tmp = self.path.with_suffix(".neu")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.path)

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text()) if self.path else {}
            self.folders = {f: {i: set(m) for i, m in t.items()} for f, t in data["folders"].items()}
            self._twin, self.built = data["twin"], data["built"]
        except (OSError, ValueError, KeyError):
            pass  # wird neu aufgebaut

    def _loop(self) -> None:
        self._stop.wait(30 if not self.ready else 120)  # erst die Startseiten
        while not self._stop.is_set():
            wait = MAX_AGE - (time.time() - self.built)
            if wait <= 0:
                try:
                    started = time.monotonic()
                    self.build()
                    log.info("Filmkatalog gelesen in %.0f s", time.monotonic() - started)
                    wait = MAX_AGE
                except Exception as e:  # noqa: BLE001 - alter Stand bleibt
                    log.warning("Filmkatalog nicht gelesen: %s", type(e).__name__)
                    wait = 600
            self._stop.wait(wait)

    def start(self) -> None:
        self.load()
        threading.Thread(target=self._loop, daemon=True, name="catalog").start()

    def stop(self) -> None:
        self._stop.set()
