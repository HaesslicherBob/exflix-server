"""Bildqualität, Quellen und Doppelgänger aller Filme.

Der Katalog kann nicht nach HDR filtern und erkennt 4K nur bei bereits geprüften Dateien.
Deshalb geht dieser Katalog einmal am Tag in Ruhe durch die Filmbibliotheken und merkt
sich die Merkmale. Ist derselbe Film in einer abgeschalteten Bibliothek schon geprüft,
gilt dessen HDR-Angabe auch für die 4K-Fassung in der neuen.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import json
import logging
import threading
import time
from collections import Counter
from pathlib import Path
from .backend import norm_id
from .present import distinct_sources, is_4k, source_names, streams_of

if TYPE_CHECKING:
    from .lotse import Lotse

PAGE = 500
SERIES_PAGE = 25  # je Serie ein Aufruf für die Folgen, daher kleine Seiten
MAX_AGE = 24 * 3600
FORMAT = 2  # Aufbau der gespeicherten Datei
SOURCE = "quelle:"

Versions = list[set[str]]  # Merkmale je Fassung
log = logging.getLogger("uvicorn.error")


def traits(item: dict) -> list[set[str]]:
    """Merkmale je Fassung, damit „4K“ und „TO“ zusammen eine 4K-Fassung von TO bedeuten."""
    out: list[set[str]] = []
    sources = distinct_sources(item.get("MediaSources") or [])
    for source, name in zip(sources, source_names(sources)):
        marks = {SOURCE + name.partition("/")[0]} if name else set()
        if is_4k(source):
            marks.add("4k")
        for s in streams_of(source, "Video"):
            kind = s.get("VideoRangeType") or ""
            if kind.startswith(("HDR", "HLG", "DOVI")):
                marks.add("hdr")
            if kind.startswith("DOVI"):
                marks.add("dv")
        out.append(marks)
    return out


def series_traits(item: dict) -> list[set[str]]:
    """Quellen einer Serie: eine Fassung mit allen Quellen ihrer Folgen („TO“, wenn eine Folge von TO kommt)."""
    return [set().union(*traits(item))] if item.get("MediaSources") else []


class Catalog:
    def __init__(self, jf: Lotse, path: Path | None = None, pause: float = 1.0):
        self.jf, self.path, self.pause = jf, path, pause
        self.built = 0.0
        self.folders: dict[str, dict[str, Versions]] = {}  # Bibliothek -> Titel -> Fassungen
        self._twin: dict[str, str] = {}
        self.series_folders: set[str] = set()
        self._stop = threading.Event()

    # ---- Aufbau ------------------------------------------------------------

    def build(self) -> None:
        """Alle Filmbibliotheken lesen, die benutzte zuerst."""
        raw: list[tuple[str, dict[str, tuple[str | None, Versions]]]] = []
        for folder in self._movie_folders():
            titles: dict[str, tuple[str | None, Versions]] = {}
            start = 0
            while True:
                items = self.jf.movie_page(folder, start, PAGE)
                for i in items:
                    titles[norm_id(i["Id"])] = ((i.get("ProviderIds") or {}).get("Tmdb"), traits(i))
                if len(items) < PAGE:
                    break
                start += PAGE
                if self._stop.wait(self.pause):
                    return
            raw.append((folder, titles))
        series = self._read_series()
        if series is None:
            return
        self._apply(raw)
        self.folders |= series
        self.series_folders = set(series)
        self.built = time.time()
        self._save()

    def _read_series(self) -> dict[str, dict[str, Versions]] | None:
        """Quellen aller Serien je Bibliothek; None, wenn dabei abgebrochen wurde."""
        out: dict[str, dict[str, Versions]] = {}
        for folder in self._movie_folders("tvshows"):
            titles: dict[str, Versions] = {}
            start = 0
            while True:
                items = self.jf.series_page(folder, start, SERIES_PAGE)
                for i in items:
                    titles[norm_id(i["Id"])] = series_traits(i)
                if len(items) < SERIES_PAGE:
                    break
                start += SERIES_PAGE
                if self._stop.wait(self.pause):
                    return None
            out[folder] = titles
        return out

    def _movie_folders(self, collection: str = "movies") -> list[str]:
        found = []
        for f in self.jf.folders():
            if f.get("ItemId") and f.get("CollectionType") == collection:
                found.append(((f.get("LibraryOptions") or {}).get("Enabled", True) is False, norm_id(f["ItemId"])))
        return [i for _, i in sorted(found)]

    def _apply(self, raw: list[tuple[str, dict[str, tuple[str | None, Versions]]]]) -> None:
        ranges: dict[str, set[str]] = {}
        home: dict[str, str] = {}
        for _, titles in raw:
            for i, (tmdb, versions) in titles.items():
                if tmdb:
                    ranges.setdefault(tmdb, set()).update(m for v in versions for m in v & {"hdr", "dv"})
                    home.setdefault(tmdb, i)
        self._twin = {i: home[tmdb] for _, titles in raw for i, (tmdb, _) in titles.items() if tmdb and home[tmdb] != i}
        self.folders = {folder: {i: [v | ranges.get(tmdb or "", set()) if "4k" in v else v for v in versions]
                                 for i, (tmdb, versions) in titles.items()} for folder, titles in raw}

    # ---- Auskunft ----------------------------------------------------------

    @property
    def ready(self) -> bool:
        return bool(self.folders)

    def knows(self, folder: str) -> bool:
        """Ist diese Bibliothek schon eingelesen (Serienbibliotheken kommen bei alten Dateien später)?"""
        return folder in self.folders

    def find(self, folder: str, wanted: set[str], sources: set[str] = frozenset()) -> list[str]:
        """Titel mit einer Fassung, die alles Gewünschte hat und aus einer der Quellen kommt."""
        origin = {SOURCE + s for s in sources}
        return [i for i, versions in self.folders.get(folder, {}).items()
                if any(wanted <= v and (not origin or origin & v) for v in versions)]

    def sources(self, folder: str) -> list[str]:
        """Vorhandene Quellen, häufigste zuerst. Einzelfälle sind Tippfehler im Dateinamen."""
        count = Counter(m for versions in self.folders.get(folder, {}).values() for m in set().union(*versions) if m.startswith(SOURCE))
        return [m.removeprefix(SOURCE) for m, n in count.most_common(12) if n >= 5]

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
        data = {"format": FORMAT, "built": self.built, "twin": self._twin, "series": sorted(self.series_folders),
                "folders": {f: {i: [sorted(v) for v in m] for i, m in t.items()} for f, t in self.folders.items()}}
        tmp = self.path.with_suffix(".neu")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.path)

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text()) if self.path else {}
            if data.get("format") != FORMAT:
                return
            self.folders = {f: {i: [set(v) for v in m] for i, m in t.items()} for f, t in data["folders"].items()}
            self._twin, self.built = data["twin"], data["built"]
            self.series_folders = set(data.get("series") or [])
            if "series" not in data:
                self.built = 0.0  # ältere Datei ohne Serien: bald neu lesen, die Filme gelten bis dahin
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
