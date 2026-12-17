"""Hält die fertige Startseite je Profil im Speicher und erneuert sie regelmäßig."""
from __future__ import annotations

import logging
import random
import threading
import time
from datetime import date, datetime, timezone

from .jellyfin import Jellyfin, norm_id
from .models import Card, Home, Row
from .present import card
from .recommender import Recommender, RowPlan

HERO_ROWS = ("trending", "fuer_dich", "neu", "entdecken")
ROW_LENGTH = 30


def unrestricted(user: dict) -> bool:
    p = user.get("Policy") or {}
    return p.get("EnableAllFolders", True) and p.get("MaxParentalRating") is None and not any(
        p.get(k) for k in ("AllowedTags", "BlockedTags", "BlockUnratedItems"))


def distinct(items: list[dict]) -> list[dict]:
    """Jeder Titel nur einmal, auch wenn er in zwei Bibliotheken liegt."""
    out: dict[tuple, dict] = {}
    for it in items:
        tmdb = (it.get("ProviderIds") or {}).get("Tmdb")
        out.setdefault((it.get("Type"), tmdb) if tmdb else ("id", it["Id"]), it)
    return list(out.values())


log = logging.getLogger("uvicorn.error")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Service:
    def __init__(self, jf: Jellyfin, rec: Recommender, refresh_interval: int = 600):
        self.jf, self.rec, self.refresh_interval = jf, rec, refresh_interval
        self.homes: dict[str, Home] = {}
        self.raw: dict[str, dict[str, dict]] = {}
        self.known_users: set[str] = set()
        self.last_refresh: str | None = None
        self.last_error: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()

    # ---- Aufbau ------------------------------------------------------------

    def _build(self, uid: str, plans: list[RowPlan]) -> None:
        raw = {i: it for p in plans for i, it in p.known.items()}
        missing = list(dict.fromkeys(i for p in plans for i in p.ids if i not in raw))
        raw |= self.jf.items_by_ids(uid, missing)
        rows = []
        for p in plans:
            visible = [raw[i] for i in p.ids if i in raw]
            if p.id != "weiterschauen":
                visible = distinct(visible)
            items = [card(it) for it in visible]
            if p.id.startswith(("genre_", "entdecken", "weil_")):  # frei gewählt: Titel mit Bild zuerst
                items.sort(key=lambda c: c.images.card is None)
            items = items[:ROW_LENGTH]
            if len(items) >= p.min_items:
                rows.append(Row(id=p.id, title=p.title, items=items))
        with self._lock:
            self.homes[uid] = Home(profile_id=uid, generated_at=_now(), hero=self._hero(uid, rows), rows=rows)
            self.raw[uid] = raw

    @staticmethod
    def _hero(uid: str, rows: list[Row]) -> Card | None:
        """Titel des Tages: wechselt täglich und braucht Hintergrundbild und Beschreibung."""
        by_id = {r.id: r.items for r in rows}
        for row_id in HERO_ROWS:
            good = [c for c in by_id.get(row_id, []) if c.images.backdrop and c.overview]
            if good:
                return random.Random(f"{uid}{date.today()}").choice(good[:10])
        return rows[0].items[0] if rows else None

    def refresh_all(self) -> None:
        started = time.monotonic()
        accounts = self.jf.users()
        users = [norm_id(u["Id"]) for u in accounts]
        tags = {norm_id(u["Id"]): (u.get("Policy") or {}).get("AllowedTags") for u in accounts}
        self.known_users = set(users)
        recents = self.rec.recents(users)
        shared = self.rec.shared(recents, next((norm_id(u["Id"]) for u in accounts if unrestricted(u)), None))
        for uid in users:
            self._build(uid, self.rec.plan(uid, recents[uid], shared, tags[uid]))
        self.last_refresh, self.last_error = _now(), None
        log.info("Startseiten erneuert in %.1f s", time.monotonic() - started)

    def refresh_resume(self, uid: str) -> None:
        """Nur „Weiterschauen“ erneuern, direkt nach dem Ende einer Wiedergabe."""
        items = self.jf.resume(uid)
        with self._lock:
            home = self.homes.get(uid)
            if not home:
                return
            rows = [r for r in home.rows if r.id != "weiterschauen"]
            if items:
                rows.insert(0, Row(id="weiterschauen", title="Weiterschauen", items=[card(i) for i in items]))
            self.homes[uid] = home.model_copy(update={"rows": rows})
            self.raw[uid] = {**self.raw[uid], **{norm_id(i["Id"]): i for i in items}}

    # ---- Abruf -------------------------------------------------------------

    def home(self, uid: str) -> tuple[Home, dict[str, dict]] | None:
        with self._lock:
            return (self.homes[uid], self.raw[uid]) if uid in self.homes else None

    @property
    def ready(self) -> bool:
        return self.last_refresh is not None

    # ---- Hintergrund -------------------------------------------------------

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.refresh_all()
                wait = self.refresh_interval
            except Exception as e:  # noqa: BLE001 - alte Zeilen bleiben stehen
                # Nur Typ und geprüfte Texte nach außen geben, nie URLs.
                self.last_error = f"{type(e).__name__}: {e}" if type(e).__name__ == "JellyfinError" else type(e).__name__
                wait = min(60, self.refresh_interval)
            self._stop.wait(wait)

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="refresh").start()

    def stop(self) -> None:
        self._stop.set()
