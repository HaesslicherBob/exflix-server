# Exflix

Streaming-Oberfläche für den Medienlotsen: ein Backend, das Startseite, Details, Suche und Wiedergabe
fertig aufbereitet, und eine schlanke Weboberfläche, die nur anzeigt. Die Compose-App für
Android TV soll dieselbe API nutzen.

- [API.md](API.md): Endpunkte und Datenmodelle
- [SCREENS.md](SCREENS.md): Bildschirme, Fokusregeln, Tasten

## Aufbau

```
recommender/
  main.py         Server: API v1, alte Endpunkte der TV-App v0.1.x, Weboberfläche
  models.py       Pydantic-Modelle der API
  present.py      Katalogdaten -> anzeigefertige Karten und Texte
  recommender.py  Welche Titel in welche Zeile kommen
  service.py      Startseiten im Speicher, Erneuerung alle 10 Minuten
  library.py      Filme und Serien: Genres, Gesamtansicht mit Filtern, Suche, Favoriten
  playback.py     Wiedergabe aushandeln, Fortschritt speichern
  lotse.py        Unterbau: Katalog, Nutzerdaten, Wiedergabe vom Medienlotsen (siehe BACKEND.md)
  media_lotse.py  Bilder, Videos, HLS und Untertitel durchreichen (ohne Token)
  backend.py      ID-Form und Fehlerart    tmdb.py   Trends und Empfehlungen
  index.py        Index im Speicher (aus dem Katalog)
web/              Oberfläche ohne Build-Schritt; hls.js liegt bei
tests/            Tests gegen einen nachgebauten Medienlotsen
```

## Wichtig zu wissen

- **Kindersicherung:** Alle Titel werden mit dem Profil beim Medienlotsen abgefragt. Was dort gesperrt ist,
  erscheint nicht. Es gibt aber keinen Login, ein Profil ist frei wählbar.
- **Token:** bleibt im Backend und geht nur als Header an den Medienlotsen. Der Medien-Proxy kennt nur feste Pfade.
- **Fortschritt:** wird in die Nutzerdaten des Profils geschrieben.
- **Versionen:** Wiedergabe fragt immer genau eine Version an. Ohne Vorgabe werden alle geprüft, das dauert über eine Minute.
- **Bibliotheken:** werden immer einzeln und mit Profil abgefragt (`parentId` + `userId`). Gezeigt wird die größte, andere über den Filter „Bibliothek“.

## Entwickeln

```bash
uv venv --python 3.12 .venv && uv pip install -p .venv -r recommender/requirements.txt pytest
.venv/bin/python -m pytest -q
LOTSE_URL=… LOTSE_TOKEN=… .venv/bin/uvicorn --factory recommender.main:app --port 8190
```

## Umgebungsvariablen

`APP_NAME` (`Exflix`, einzige Stelle für den Namen), `LOTSE_URL`, `LOTSE_TOKEN` (Pflicht), `TMDB_API_KEY` (optional), `TMDB_LANGUAGE` (`de-DE`), `RATING_SOURCE` (`imdb` Standard, sonst `tmdb`; Bewertung für Anzeige „IMDb 8,7“, Sortierung und Filter, fehlt die IMDb-Note, gilt TMDB), `TRAILER_MODE` (`off` Standard, `embed` = YouTube-Einbettung, `stream` = zusätzlich `TRAILER_STREAM_URL` mit `{key}`; braucht `TMDB_API_KEY`),
`REC_DATA`, `REC_REFRESH_INTERVAL` (600 Sekunden)
