"""Eigene Nutzerdaten (Profile, Gesehen, Position, Favoriten) in SQLite.

Stufe 1 der Ablösung von Jellyfin (T03): Solange `USERDATA_MODE=both` gilt, schreibt Exflix
jede Änderung in Jellyfin und hier. Gelesen wird noch aus Jellyfin; der Vergleich (`compare`)
zeigt, ob beide Seiten übereinstimmen. IDs sind dieselben 32 Hex-Zeichen wie bei Jellyfin.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS profil(
    id TEXT PRIMARY KEY, name TEXT NOT NULL, bild TEXT, farbe TEXT, sortierung INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS nutzerdaten(
    profil TEXT NOT NULL, titel TEXT NOT NULL, position_ms INTEGER NOT NULL DEFAULT 0,
    gesehen INTEGER NOT NULL DEFAULT 0, anzahl INTEGER NOT NULL DEFAULT 0, zuletzt TEXT,
    PRIMARY KEY(profil, titel));
CREATE INDEX IF NOT EXISTS nutzerdaten_zuletzt ON nutzerdaten(profil, zuletzt DESC);
CREATE TABLE IF NOT EXISTS favorit(
    profil TEXT NOT NULL, titel TEXT NOT NULL, seit TEXT NOT NULL, PRIMARY KEY(profil, titel));
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # ---- Schreiben ---------------------------------------------------------

    def save_profile(self, pid: str, name: str, order: int = 0, image: str | None = None, color: str | None = None) -> None:
        with self._lock:
            self.db.execute("INSERT INTO profil(id,name,bild,farbe,sortierung) VALUES(?,?,?,?,?) "
                            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, sortierung=excluded.sortierung",
                            (pid, name, image, color, order))

    def apply_progress(self, pid: str, iid: str, saved: bool, played: bool, position_ms: int | None,
                       when: str | None = None) -> None:
        """Gleiche Regeln wie `playback.save_progress`: `saved` und `played` entscheidet die Jellyfin-Antwort."""
        if not saved:
            return
        when = when or now()
        with self._lock:
            if played:
                self.db.execute(
                    "INSERT INTO nutzerdaten(profil,titel,position_ms,gesehen,anzahl,zuletzt) VALUES(?,?,0,1,1,?) "
                    "ON CONFLICT(profil,titel) DO UPDATE SET position_ms=0, gesehen=1, anzahl=anzahl+1, zuletzt=excluded.zuletzt",
                    (pid, iid, when))
            else:
                self.db.execute(
                    "INSERT INTO nutzerdaten(profil,titel,position_ms,zuletzt) VALUES(?,?,?,?) "
                    "ON CONFLICT(profil,titel) DO UPDATE SET position_ms=excluded.position_ms, zuletzt=excluded.zuletzt",
                    (pid, iid, max(0, position_ms or 0), when))

    def set_played(self, pid: str, iid: str, on: bool) -> None:
        with self._lock:
            if on:
                self.db.execute(
                    "INSERT INTO nutzerdaten(profil,titel,gesehen,anzahl,zuletzt) VALUES(?,?,1,1,?) "
                    "ON CONFLICT(profil,titel) DO UPDATE SET gesehen=1, position_ms=0, "
                    "anzahl=CASE WHEN anzahl=0 THEN 1 ELSE anzahl END", (pid, iid, now()))
            else:
                self.db.execute("UPDATE nutzerdaten SET gesehen=0, position_ms=0, anzahl=0 WHERE profil=? AND titel=?", (pid, iid))

    def set_favorite(self, pid: str, iid: str, on: bool) -> None:
        with self._lock:
            if on:
                self.db.execute("INSERT OR IGNORE INTO favorit(profil,titel,seit) VALUES(?,?,?)", (pid, iid, now()))
            else:
                self.db.execute("DELETE FROM favorit WHERE profil=? AND titel=?", (pid, iid))

    def import_state(self, pid: str, iid: str, position_ms: int, played: bool, count: int, last: str | None,
                     favorite: bool) -> None:
        """Übernimmt einen Stand aus Jellyfin (überschreibt den Eintrag)."""
        with self._lock:
            if played or position_ms or count or last:
                self.db.execute("INSERT OR REPLACE INTO nutzerdaten(profil,titel,position_ms,gesehen,anzahl,zuletzt) VALUES(?,?,?,?,?,?)",
                                (pid, iid, position_ms, int(played), count, last))
            if favorite:
                self.db.execute("INSERT OR IGNORE INTO favorit(profil,titel,seit) VALUES(?,?,?)", (pid, iid, last or now()))

    # ---- Lesen -------------------------------------------------------------

    def get(self, pid: str, iid: str) -> dict:
        row = self.db.execute("SELECT position_ms,gesehen,anzahl,zuletzt FROM nutzerdaten WHERE profil=? AND titel=?", (pid, iid)).fetchone()
        fav = self.db.execute("SELECT 1 FROM favorit WHERE profil=? AND titel=?", (pid, iid)).fetchone() is not None
        pos, played, count, last = row or (0, 0, 0, None)
        return {"position_ms": pos, "played": bool(played), "count": count, "last": last, "favorite": fav}

    def favorites(self, pid: str) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT titel FROM favorit WHERE profil=? ORDER BY seit DESC", (pid,))]

    def resumable(self, pid: str, limit: int = 30) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT titel FROM nutzerdaten WHERE profil=? AND position_ms>0 AND gesehen=0 ORDER BY zuletzt DESC LIMIT ?", (pid, limit))]

    def counts(self, pid: str) -> dict[str, int]:
        one = lambda sql: self.db.execute(sql, (pid,)).fetchone()[0]
        return {"gesehen": one("SELECT count(*) FROM nutzerdaten WHERE profil=? AND gesehen=1"),
                "angefangen": one("SELECT count(*) FROM nutzerdaten WHERE profil=? AND position_ms>0 AND gesehen=0"),
                "favoriten": one("SELECT count(*) FROM favorit WHERE profil=?")}
