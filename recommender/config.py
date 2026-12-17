"""Zentrale Konfiguration – alles ueber Umgebungsvariablen ueberschreibbar."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

JELLYFIN_URL = os.environ.get("JELLYFIN_URL", "http://192.168.1.101:8096").rstrip("/")
JELLYFIN_API_KEY = os.environ.get("JELLYFIN_API_KEY", "")

DATA_DIR = Path(os.environ.get("REC_DATA", BASE_DIR / "data"))
INDEX_PATH = Path(os.environ.get("REC_INDEX", DATA_DIR / "index_raw.json"))

TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "").strip()
if not TMDB_API_KEY:
    _p = Path.home() / ".secrets" / "tmdb_api_key"
    if _p.exists():
        TMDB_API_KEY = _p.read_text().strip()
TMDB_LANGUAGE = os.environ.get("TMDB_LANGUAGE", "de-DE")

PORT = int(os.environ.get("REC_PORT", "8090"))

# Intervall (Sekunden) fuer den periodischen Refresh der Zeilen ("Zeit-Zyklus")
REFRESH_INTERVAL = int(os.environ.get("REC_REFRESH_INTERVAL", "600"))

# Zeitfenster fuer "Fuer dich" (Tage der Historie)
DAYS_FOR_YOU = int(os.environ.get("REC_DAYS_FOR_YOU", "30"))
