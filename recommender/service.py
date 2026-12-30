"""Hält die fertige Startseite je Profil im Speicher und erneuert sie regelmäßig."""
from __future__ import annotations

from typing import TYPE_CHECKING

import logging
import threading
import time
from datetime import datetime, timezone
from .backend import BackendError, norm_id
from .library import Library, distinct, mark_cards, pick_hero
from .models import Card, Home, Row
from .present import card
from .recommender import Recommender, RowPlan

if TYPE_CHECKING:
    from .lotse import Lotse

HERO_ROWS = ("trending", "fuer_dich", "neu", "entdecken")
ROW_LENGTH = 30


def unrestricted(user: dict) -> bool:
    p = user.get("Policy") or {}
    return p.get("EnableAllFolders", True) and p.get("MaxParentalRating") is None and not any(
        p.get(k) for k in ("AllowedTags", "BlockedTags", "BlockUnratedItems"))


log = logging.getLogger("uvicorn.error")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Service:
    def __init__(self, jf: Lotse, rec: Recommender, library: Library, refresh_interval: int = 600):
        self.jf, self.rec, self.library, self.refresh_interval = jf, rec, library, refresh_interval
        self.homes: dict[str, Home] = {}
        self.raw: dict[str, dict[str, dict]] = {}
        self.known_users: set[str] = set()
        self.last_refresh: str | None = None
        self.last_error: str | None = None
        self._lock = threading.Lock()
        self._neu_lock = threading.Lock()
        self._neu_zeit = -1e9
        self._stop = threading.Event()

    # ---- Aufbau ------------------------------------------------------------

    def _build(self, uid: str, plans: list[RowPlan]) -> None:
        for p in plans:  # denselben Film aus der benutzten Bibliothek nehmen
            p.ids = [i if i in p.known else self.library.catalog.prefer(i) for i in p.ids]
        raw = {i: it for p in plans for i, it in p.known.items()}
        missing = list(dict.fromkeys(i for p in plans for i in p.ids if i not in raw))
        raw |= self.jf.items_by_ids(uid, missing)
        rows = []
        for p in plans:
            items = [card(it) for it in distinct([raw[i] for i in p.ids if i in raw])]
            if p.id.startswith(("genre_", "entdecken", "weil_")):  # frei gewählt: Titel mit Bild zuerst
                items.sort(key=lambda c: c.images.card is None)
            items = items[:ROW_LENGTH]
            if len(items) >= p.min_items:
                rows.append(Row(id=p.id, title=p.title, items=items))
        with self._lock:
            self.homes[uid] = Home(profile_id=uid, generated_at=_now(), hero=pick_hero(uid, rows, HERO_ROWS), rows=rows)
            self.raw[uid] = raw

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

    def ensure_user(self, uid: str) -> bool:
        """Profil, das erst nach der letzten Erneuerung im Unterbau angelegt wurde: sofort dazunehmen statt bis zu 10 Minuten „Unbekanntes Profil“ zu zeigen.
        Höchstens alle 10 Sekunden nachfragen, damit erfundene Kennungen den Unterbau nicht belasten."""
        if uid in self.homes:
            return True
        with self._neu_lock:
            if uid in self.homes:
                return True
            if time.monotonic() - self._neu_zeit < 10:
                return uid in self.known_users
            self._neu_zeit = time.monotonic()
            try:
                users = {norm_id(u["Id"]) for u in self.jf.users()}
                if uid in users:
                    self.refresh_all()
                else:
                    self.known_users = users
            except Exception as e:  # noqa: BLE001 - dann bleibt es beim alten Stand
                log.warning("Neues Profil nicht geladen: %s", type(e).__name__)
            return uid in self.homes

    def refresh_favorites(self, uid: str) -> None:
        """Favoriten- und Merklisten-Zeile der Startseite neu lesen."""
        if getattr(self.jf, "hat_merkliste", False):
            lists = {"merkliste": ("Meine Liste", self.library.watchlist(uid, "movies") + self.library.watchlist(uid, "series"))}
        else:
            lists = {"favoriten": ("Deine Favoriten", self.library.favorites(uid, "movies") + self.library.favorites(uid, "series"))}
        with self._lock:
            home = self.homes.get(uid)
            if not home:
                return
            rows = [r for r in home.rows if r.id not in lists and r.id not in ("favoriten", "merkliste")]
            for row_id, (title, items) in lists.items():
                if items:
                    rows.append(Row(id=row_id, title=title, items=[card(i) for i in items[:ROW_LENGTH]]))
                self.raw[uid] = {**self.raw[uid], **{norm_id(i["Id"]): i for i in items}}
            self.homes[uid] = home.model_copy(update={"rows": rows})

    def refresh_taste(self, uid: str) -> None:
        """Die Zeile „Für dich“ nach einer neuen Antwort sofort aus dem Geschmack neu rechnen (ohne alles neu zu laden)."""
        plan = self.rec.geschmack_zeile(uid, set(), f"{uid}{_now()}")
        with self._lock:
            home = self.homes.get(uid)
        if not plan or not home:
            return
        raw = self.jf.items_by_ids(uid, plan.ids)
        items = [card(it) for it in distinct([raw[i] for i in plan.ids if i in raw])][:ROW_LENGTH]
        if len(items) < 6:
            return
        with self._lock:
            home = self.homes.get(uid)
            if not home:
                return
            rows = [Row(id="fuer_dich", title=plan.title, items=items) if r.id == "fuer_dich" else r for r in home.rows]
            self.raw[uid] = {**self.raw[uid], **raw}
            self.homes[uid] = home.model_copy(update={"rows": rows})

    def mark(self, uid: str, item_id: str, **flags: bool) -> None:
        """Gemerkte Karten sofort anpassen, ohne alles neu zu laden."""
        self.library.mark(uid, item_id, flags)
        with self._lock:
            if uid in self.homes:
                mark_cards(self.homes[uid].rows, item_id, flags)

    # ---- Abruf -------------------------------------------------------------

    def home(self, uid: str) -> tuple[Home, dict[str, dict]] | None:
        """Gemerkte Startseite, „Weiterschauen“ dazu jedes Mal frisch aus dem Unterbau."""
        with self._lock:
            if uid not in self.homes:
                return None
            home, raw = self.homes[uid], self.raw[uid]
        try:
            items = self.library.continue_watching(uid)[:ROW_LENGTH]
        except BackendError as e:
            log.warning("Weiterschauen nicht geladen: %s", e)
            return home, raw
        da = self.wunsch_da(uid)
        if da:
            home = home.model_copy(update={"rows": [Row(id="wunsch_da", title="Dein Wunsch ist da", items=[card(i).model_copy(update={"badge": "Jetzt verfügbar"}) for i in da]), *home.rows]})
            raw = {**raw, **{norm_id(i["Id"]): i for i in da}}
        tips = self.empfohlen(uid)
        if tips:
            home = home.model_copy(update={"rows": [Row(id="empfohlen", title="Für dich empfohlen", items=[c for c, _ in tips]), *home.rows]})
            raw = {**raw, **{norm_id(i["Id"]): i for _, i in tips}}
        if items:
            row = Row(id="weiterschauen", title="Weiterschauen", items=[card(i) for i in items])
            home = home.model_copy(update={"rows": [row, *home.rows]})
            raw = {**raw, **{norm_id(i["Id"]): i for i in items}}
        return home, raw

    def empfohlen(self, uid: str) -> list[tuple[Card, dict]]:
        """Empfehlungen anderer Profile (nur Medienlotse); Fehler lassen die Zeile einfach weg."""
        if not getattr(self.jf, "hat_verlauf", False):
            return []
        try:
            return [(card(e["item"]).model_copy(update={"badge": f"Von {e['von_name']}", "subtitle": e["notiz"] or card(e["item"]).subtitle}), e["item"])
                    for e in self.jf.empfehlungen(uid)[:ROW_LENGTH]]
        except (BackendError, OSError) as e:
            log.warning("Empfehlungen nicht geladen: %s", e)
            return []

    def wunsch_da(self, uid: str) -> list[dict]:
        """Gewünschte Titel, die inzwischen in der Bibliothek liegen (nur Medienlotse); Fehler lassen die Zeile einfach weg."""
        wuensche = getattr(self.jf, "wuensche", None)
        if not wuensche:
            return []
        out = []
        try:
            for w in wuensche(uid):
                if w["status"] == "verfuegbar" and w.get("kennung"):
                    try:
                        out.append(self.jf.item(uid, w["kennung"]))
                    except BackendError:
                        continue          # z. B. für dieses Profil gesperrt
        except BackendError as e:
            log.warning("Wünsche nicht geladen: %s", e)
        return out[:ROW_LENGTH]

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
                self.last_error = f"{type(e).__name__}: {e}" if type(e).__name__ == "BackendError" else type(e).__name__
                wait = min(60, self.refresh_interval)
            self._stop.wait(wait)

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="refresh").start()

    def stop(self) -> None:
        self._stop.set()
