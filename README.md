# Exflix (jellyfin-netflix)

Streaming-Oberfläche für Jellyfin: ein Backend, das Startseite, Details, Suche und Wiedergabe
fertig aufbereitet, und eine schlanke Weboberfläche, die nur anzeigt. Die Compose-App für
Android TV soll dieselbe API nutzen.

- [API.md](API.md): Endpunkte und Datenmodelle
- [SCREENS.md](SCREENS.md): Bildschirme, Fokusregeln, Tasten

## Aufbau

```
recommender/
  main.py         Server: API v1, alte Endpunkte der TV-App v0.1.x, Weboberfläche
  models.py       Pydantic-Modelle der API
  present.py      Jellyfin-Daten -> anzeigefertige Karten und Texte
  recommender.py  Welche Titel in welche Zeile kommen
  service.py      Startseiten im Speicher, Erneuerung alle 10 Minuten
  library.py      Filme und Serien: Genres, Gesamtansicht mit Filtern, Suche, Favoriten
  playback.py     Wiedergabe aushandeln, Fortschritt speichern
  media.py        Bilder, Videos, HLS und Untertitel durchreichen (ohne API-Key)
  jellyfin.py     Jellyfin-Client        tmdb.py   Trends und Empfehlungen
  index.py        Index im Speicher      db_index.py  baut ihn aus jellyfin.db (läuft in CT 103)
web/              Oberfläche ohne Build-Schritt; hls.js liegt bei
tests/            Tests gegen ein nachgebautes Jellyfin
scripts/          dev.sh (lokal starten), rebuild_index.sh (nächtlicher Index, läuft auf CT 107)
```

## Wichtig zu wissen

- **Kindersicherung:** Alle Titel werden mit dem Profil bei Jellyfin abgefragt. Was dort gesperrt ist,
  erscheint nicht. Es gibt aber keinen Login, ein Profil ist frei wählbar.
- **API-Key:** bleibt im Backend und geht nur als Header an Jellyfin. Der Medien-Proxy kennt nur feste Pfade.
- **Fortschritt:** wird in die Nutzerdaten geschrieben (`/UserItems/{id}/UserData`), weil Jellyfin
  Sitzungen mit API-Key keinem Benutzer zuordnet.
- **Versionen:** Wiedergabe fragt immer genau eine Version an. Ohne Vorgabe prüft Jellyfin alle, das dauert über eine Minute.
- **Bibliotheken:** werden immer einzeln und mit Profil abgefragt (`parentId` + `userId`). Sonst fehlen Titel aus
  Bibliotheken, die Jellyfin gerade nicht als Ansicht anbietet. Gezeigt wird die größte, andere über den Filter „Bibliothek“.
- **Teure Abfragen:** Die ganze Bibliothek zu sortieren dauert 12 bis 18 Sekunden. Deshalb gibt es eine
  solche Abfrage pro Erneuerung für alle Profile zusammen.

## Entwickeln

```bash
uv venv --python 3.12 .venv && uv pip install -p .venv -r recommender/requirements.txt pytest
.venv/bin/python -m pytest -q
PORT=8190 scripts/dev.sh     # holt die Zugangsdaten per SSH nur in den Speicher
```

Für den lokalen Start muss `data/index_raw.json` vorhanden sein (aus CT 106, `/opt/jellyfin-netflix/data/`).

## Umgebungsvariablen

`APP_NAME` (`Exflix`, einzige Stelle für den Namen), `JELLYFIN_URL`, `JELLYFIN_API_KEY` (Pflicht), `TMDB_API_KEY` (optional), `TMDB_LANGUAGE` (`de-DE`), `RATING_SOURCE` (`imdb` Standard, sonst `tmdb`; nur mit Medienlotse: Bewertung für Anzeige „IMDb 8,7“, Sortierung und Filter, fehlt die IMDb-Note, gilt TMDB), `TRAILER_MODE` (`off` Standard, `embed` = YouTube-Einbettung, `stream` = zusätzlich `TRAILER_STREAM_URL` mit `{key}`; braucht `TMDB_API_KEY`),
`REC_INDEX`, `REC_DATA`, `REC_REFRESH_INTERVAL` (600 Sekunden)
