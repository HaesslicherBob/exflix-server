"""Bildqualität, Quellen und Doppelgänger aller Filme; bei Serien nur die Quellen.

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
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from .jellyfin import Jellyfin, norm_id
from .present import distinct_sources, is_4k, source_names, streams_of

PAGE = 500
MAX_AGE = 24 * 3600
FORMAT = 3  # Aufbau der gespeicherten Datei
SOURCE = "quelle:"

Versions = list[set[str]]  # Merkmale je Fassung
log = logging.getLogger("uvicorn.error")


def traits(item: dict) -> list[set[str]]:
    """Merkmale je Fassung, damit „4K“ und „TO“ zusammen eine 4K-Fassung von TO bedeuten."""
    out: list[set[str]] = []
    sources = distinct_sources(item.get("MediaSources") or item.get("QuellenKurz") or [])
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


class Catalog:
    def __init__(self, jf: Jellyfin, path: Path | None = None, pause: float = 1.0):
        self.jf, self.path, self.pause = jf, path, pause
        self.built = 0.0
        self.folders: dict[str, dict[str, Versions]] = {}  # Bibliothek -> Titel -> Fassungen
        self._twin: dict[str, str] = {}
        self._stop = threading.Event()

    # ---- Aufbau ------------------------------------------------------------

    def build(self) -> None:
        """Alle Filmbibliotheken lesen, die benutzte zuerst."""
        raw: list[tuple[str, dict[str, tuple[str | None, Versions]]]] = []
        for folder, page, tv in self._folders():
            titles: dict[str, tuple[str | None, Versions]] = {}
            start = 0
            while True:
                items = page(folder, start, PAGE)
                for i in items:
                    tmdb = (i.get("ProviderIds") or {}).get("Tmdb")
                    titles[norm_id(i["Id"])] = (f"tv{tmdb}" if tv and tmdb else tmdb, traits(i))   # Filme und Serien zählen getrennt
                if len(items) < PAGE:
                    break
                start += PAGE
                if self._stop.wait(self.pause):
                    return
            raw.append((folder, titles))
        self._apply(raw)
        self.built = time.time()
        self._save()

    def _folders(self) -> list[tuple[str, Callable[[str, int, int], list[dict]], bool]]:
        """Filmbibliotheken (die benutzte zuerst) und, wenn der Unterbau sie kennt, die Serienbibliotheken."""
        found = []
        series = getattr(self.jf, "series_page", None)
        for f in self.jf.folders():
            kind = f.get("CollectionType")
            if f.get("ItemId") and (kind == "movies" or (kind == "tvshows" and series)):
                found.append((kind == "tvshows", (f.get("LibraryOptions") or {}).get("Enabled", True) is False, norm_id(f["ItemId"])))
        return [(i, series if tv else self.jf.movie_page, tv) for tv, _, i in sorted(found, key=lambda x: (x[0], x[1], x[2]))]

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
        data = {"format": FORMAT, "built": self.built, "twin": self._twin,
                "folders": {f: {i: [sorted(v) for v in m] for i, m in t.items()} for f, t in self.folders.items()}}
        tmp = self.path.with_suffix(".neu")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.path)

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text()) if self.path else {}
            if data.get("format") not in (FORMAT, FORMAT - 1):
                return
            self.folders = {f: {i: [set(v) for v in m] for i, m in t.items()} for f, t in data["folders"].items()}
            self._twin, self.built = data["twin"], data["built"]
            if data["format"] != FORMAT:
                self.built = 0.0   # Filme stimmen weiter, die Serien fehlen noch: bald neu lesen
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
