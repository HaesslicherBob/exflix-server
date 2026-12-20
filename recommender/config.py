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

# Unterbau: "jellyfin" (Standard) oder "lotse" (Katalog und Nutzerdaten aus dem Medienlotsen; Wiedergabe folgt mit A07)
BACKEND = os.environ.get("EXFLIX_BACKEND", "jellyfin").strip().lower()
LOTSE_URL = os.environ.get("LOTSE_URL", "").rstrip("/")
LOTSE_TOKEN = os.environ.get("LOTSE_TOKEN", "").strip()

# Trailer (Standard aus). "embed": YouTube-Einbettung (Web) bzw. YouTube-Link (TV); "stream": zusätzlich eine
# direkte Stream-Adresse aus TRAILER_STREAM_URL, z. B. "http://192.168.1.x:3010/y/{key}" ({key} = YouTube-Kennung)
TRAILER_MODE = os.environ.get("TRAILER_MODE", "off").strip().lower()
TRAILER_STREAM_URL = os.environ.get("TRAILER_STREAM_URL", "").strip()

# Bewertung für Anzeige und Sortierung (nur Backend "lotse"): "imdb" (Standard; fehlt sie, gilt die TMDB-Bewertung) oder "tmdb"
RATING_SOURCE = os.environ.get("RATING_SOURCE", "imdb").strip().lower()

# Ablage der APK-Dateien für die Selbstaktualisierung der TV-App (<App-ID>.apk + <App-ID>.json)
APP_UPDATE_DIR = os.environ.get("APP_UPDATE_DIR", str(DATA_DIR / "apk"))
