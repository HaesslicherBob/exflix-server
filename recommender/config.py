"""Zentrale Konfiguration, alles über Umgebungsvariablen."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Name der Oberfläche, überall angezeigt. Ein enthaltenes „ex“ wird im Schriftzug rot.
APP_NAME = os.environ.get("APP_NAME", "Exflix").strip()

DATA_DIR = Path(os.environ.get("REC_DATA", BASE_DIR / "data"))

TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "").strip()
TMDB_LANGUAGE = os.environ.get("TMDB_LANGUAGE", "de-DE")

# Intervall (Sekunden), in dem alle Zeilen neu berechnet werden
REFRESH_INTERVAL = int(os.environ.get("REC_REFRESH_INTERVAL", "600"))

# Unterbau: Katalog, Nutzerdaten und Wiedergabe kommen aus dem Medienlotsen
LOTSE_URL = os.environ.get("LOTSE_URL", "").rstrip("/")
LOTSE_TOKEN = os.environ.get("LOTSE_TOKEN", "").strip()

# Trailer (Standard aus). "embed": YouTube-Einbettung (Web) bzw. YouTube-Link (TV); "stream": zusätzlich eine
# direkte Stream-Adresse aus TRAILER_STREAM_URL, z. B. "http://192.168.1.x:3010/y/{key}" ({key} = YouTube-Kennung)
TRAILER_MODE = os.environ.get("TRAILER_MODE", "off").strip().lower()
TRAILER_STREAM_URL = os.environ.get("TRAILER_STREAM_URL", "").strip()

# Bewertung für Anzeige und Sortierung "imdb" (Standard; fehlt sie, gilt die TMDB-Bewertung) oder "tmdb"
RATING_SOURCE = os.environ.get("RATING_SOURCE", "imdb").strip().lower()

# Ablage der APK-Dateien für die Selbstaktualisierung der TV-App (<App-ID>.apk + <App-ID>.json)
APP_UPDATE_DIR = os.environ.get("APP_UPDATE_DIR", str(DATA_DIR / "apk"))

# Nur für Tests: Senderlogos auch von lokalen Adressen holen (sonst werden nur öffentliche Rechner angefragt)
LOGO_INTERN = os.environ.get("LOGO_INTERN", "").strip() == "1"

# Wie oft ein Player nach abgelaufener/abgebrochener Sitzung selbst eine neue anfragt, bevor er einen Fehler zeigt.
PLAYBACK_RETRIES = max(0, int(os.environ.get("PLAYBACK_RETRIES", "3")))
