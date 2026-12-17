"""Zentrale Konfiguration, alles über Umgebungsvariablen."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Name der Oberfläche, überall angezeigt. Ein enthaltenes „ex“ wird im Schriftzug rot.
APP_NAME = os.environ.get("APP_NAME", "Exflix").strip()

JELLYFIN_URL = os.environ.get("JELLYFIN_URL", "http://192.168.1.101:8096").rstrip("/")
JELLYFIN_API_KEY = os.environ.get("JELLYFIN_API_KEY", "").strip()

DATA_DIR = Path(os.environ.get("REC_DATA", BASE_DIR / "data"))
INDEX_PATH = Path(os.environ.get("REC_INDEX", DATA_DIR / "index_raw.json"))

TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "").strip()
TMDB_LANGUAGE = os.environ.get("TMDB_LANGUAGE", "de-DE")

# Intervall (Sekunden), in dem alle Zeilen neu berechnet werden
REFRESH_INTERVAL = int(os.environ.get("REC_REFRESH_INTERVAL", "600"))

# Nutzerdaten: "jellyfin" (nur Jellyfin) oder "both" (Jellyfin und eigene Tabelle `exflix.db`, gelesen wird noch aus Jellyfin)
USERDATA_MODE = os.environ.get("USERDATA_MODE", "jellyfin").strip().lower()
if USERDATA_MODE not in ("jellyfin", "both"):
    raise RuntimeError("USERDATA_MODE muss jellyfin oder both sein")
