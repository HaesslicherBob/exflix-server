"""Service-Schicht: haelt vorkomputierte Zeilen im Speicher, erneuert sie periodisch.

Der "Zeit-Zyklus": ein Hintergrund-Thread rechnet alle Zeilen fuer alle Profile
in festen Abstaenden neu. Die API bedient nur noch aus dem Cache -> Millisekunden.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

from .index import Index
from .jellyfin import Jellyfin
from .recommender import Recommender
from .tmdb import Tmdb


class Service:
    def __init__(self, jf: Jellyfin, index: Index, tmdb: Tmdb | None,
                 refresh_interval: int = 600):
        self.jf = jf
        self.index = index
        self.tmdb = tmdb
        self.refresh_interval = refresh_interval
        self.rec = Recommender(jf, index, tmdb)
        self.cache: dict[str, list[dict]] = {}
        self.user_ids: list[str] = []
        self.last_refresh: str | None = None
        self.last_error: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def refresh_all(self) -> None:
        users = self.jf.users()
        self.user_ids = [u["Id"] for u in users]

        # geteilte Zeilen einmal berechnen
        shared = {
            "neu": self.rec.neu(),
            "trending": self.rec.trending(),
            "beliebt": self.rec.beliebt(self.user_ids),
        }

        cache: dict[str, list[dict]] = {}
        for u in users:
            uid = u["Id"]
            recent = self.jf.recently_played(uid, 100)  # einmal pro Nutzer
            cache[uid] = self.rec.rows(uid, recent, shared)

        with self._lock:
            self.cache = cache
            self.last_refresh = datetime.now(timezone.utc).isoformat()
            self.last_error = None

    def get_rows(self, user_id: str) -> list[dict] | None:
        with self._lock:
            return self.cache.get(user_id)

    def status(self) -> dict:
        with self._lock:
            return {
                "last_refresh": self.last_refresh,
                "last_error": self.last_error,
                "users_cached": len(self.cache),
                "index_items": len(self.index.by_id),
            }

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.refresh_all()
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    self.last_error = repr(e)
            self._stop.wait(self.refresh_interval)

    def start(self) -> None:
        # Erste Fuellung laeuft im Hintergrund-Thread (nicht blockierend),
        # damit der Server sofort antwortet; /api/rows liefert 404 bis dahin.
        threading.Thread(target=self._loop, daemon=True, name="refresh").start()

    def stop(self) -> None:
        self._stop.set()
