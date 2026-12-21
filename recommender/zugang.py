"""Geräte-Zugang: Ohne freigegebenes Gerät liefert die API nichts.

Ein Gerät (TV-App, Browser) fragt an und zeigt einen Code. Ein Administrator gibt ihn im Medienlotsen frei (Seite „Geräte“),
danach holt das Gerät einmalig seinen Schlüssel ab. Der Schlüssel gilt, bis der Administrator das Gerät entfernt. Der Medienlotse
speichert nur einen Hash; hier wird jeder Schlüssel dort geprüft (kurz zwischengespeichert, ein entferntes Gerät ist nach
spätestens `TTL` Sekunden gesperrt, bei einer PIN-Eingabe sofort).

Browser bekommen den Schlüssel als HttpOnly-Cookie (SameSite=Strict, Änderungen nur mit Kopf `X-Exflix`), die TV-App als `Authorization: Bearer`.
"""
from __future__ import annotations

import hashlib
import threading
import time
from collections import deque
from contextvars import ContextVar

from fastapi import HTTPException, Request

COOKIE = "exflix_geraet"
TTL = 15.0
TTL_UNGUELTIG = 5.0
ERLAUBT_JE_IP = 6        # neue Anfragen je IP und Zeitfenster
FENSTER_S = 600

aktuell: ContextVar[dict | None] = ContextVar("exflix_geraet", default=None)


def schluessel_von(request: Request) -> tuple[str, bool]:
    """(Schlüssel, aus_cookie). Der Kopf hat Vorrang."""
    kopf = request.headers.get("authorization", "")
    if kopf[:7].lower() == "bearer ":
        return kopf[7:].strip(), False
    return request.cookies.get(COOKIE, ""), True


class Zugang:
    def __init__(self, lotse, now=time.monotonic):
        self.lotse, self._now = lotse, now
        self._cache: dict[str, tuple[float, dict | None]] = {}
        self._anfragen: dict[str, deque] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _k(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def pruefen(self, token: str) -> dict | None:
        """Gerät zum Schlüssel oder None. Ist der Medienlotse nicht erreichbar, gilt der Zwischenspeicher nicht: lieber 503 als offen."""
        if not token or len(token) > 200:
            return None
        k, jetzt = self._k(token), self._now()
        with self._lock:
            z = self._cache.get(k)
        if z and z[0] > jetzt:
            return z[1]
        try:
            dev = self.lotse.geraet_pruefen(token)
        except Exception:
            raise HTTPException(503, "Der Medienlotse ist nicht erreichbar", headers={"Retry-After": "5"}) from None
        with self._lock:
            if len(self._cache) > 500:
                self._cache = {a: b for a, b in self._cache.items() if b[0] > jetzt}
                if len(self._cache) > 500:
                    self._cache.clear()
            self._cache[k] = (jetzt + (TTL if dev else TTL_UNGUELTIG), dev)
        return dev

    def vergessen(self, token: str) -> None:
        with self._lock:
            self._cache.pop(self._k(token), None)

    def anfrage_erlaubt(self, ip: str) -> bool:
        """Begrenzt neue Anfragen je IP, damit niemand den Medienlotsen mit Codes zumüllt."""
        jetzt = self._now()
        with self._lock:
            d = self._anfragen.setdefault(ip, deque())
            while d and d[0] < jetzt - FENSTER_S:
                d.popleft()
            if len(d) >= ERLAUBT_JE_IP:
                return False
            d.append(jetzt)
            if len(self._anfragen) > 1000:
                self._anfragen = {a: b for a, b in self._anfragen.items() if b and b[-1] > jetzt - FENSTER_S}
            return True


def sichtbares_profil(dev: dict | None, uid: str) -> None:
    """404 für Profile, die dieses Gerät nicht kennen darf (Geräte mit Profilliste)."""
    if dev is not None and uid not in dev["sichtbar"]:
        raise HTTPException(404, "Unbekanntes Profil")


def freies_profil(dev: dict | None, uid: str) -> None:
    """Das Profil darf benutzt werden: sichtbar und, wenn es eine PIN hat, auf diesem Gerät freigeschaltet (423 = PIN fehlt)."""
    sichtbares_profil(dev, uid)
    if dev is not None and uid not in dev["zugriff"]:
        raise HTTPException(423, "Für dieses Profil ist die PIN nötig")
