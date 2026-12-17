# jellyfin-netflix

Netflix-artiges Frontend für Jellyfin – **Phase 1: Empfehlungs-Service**.

Der Empfehlungs-Service liefert Netflix-artige Zeilen („Weiterschauen", „Neu
hinzugefügt", „Für dich", „Trending diese Woche", „Beliebt bei uns") als JSON,
pro Jellyfin-Profil. Das ist der Daten-Unterbau für die Android-TV-App (Phase 3).

## Architektur

```
                    ┌─────────────────────────────────────────┐
                    │  Empfehlungs-Service (FastAPI, Docker)  │
                    │  – periodischer Refresh (Zeit-Zyklus)    │
                    │  – bedient /api/rows aus dem Cache       │
                    └───────┬──────────────────┬──────────────┘
                            │                  │
              Live-UserData │                  │ lokaler Index (SQLite→JSON)
              (Resume/Played│                  │
               /Favoriten)  ▼                  ▼
                 ┌────────────────────┐   ┌──────────────────────────┐
                 │  Jellyfin-API      │   │  index_raw.json          │
                 │  http://192.168.…  │   │  (aus jellyfin.db, Cron) │
                 └────────────────────┘   └──────────────────────────┘
                                                 ▲
                            TMDB (optional)      │  db_index.py (läuft im
                            Trending/Similar     │  Jellyfin-CT via SSH)
```

**Drei Datenquellen:**
1. **Live-API** (UserData): Weiterschauen, zuletzt gespielt, Favoriten – ändert
   sich oft, wird pro Refresh geholt.
2. **Lokaler Index** (`index_raw.json`, aus `jellyfin.db` gebaut): Neu,
   Genre-Lookups, TMDB-Matching – 55k Titel, in Sekunden gebaut.
3. **TMDB** (optional): „Trending diese Woche" + „Weil du X gesehen hast".

**Zeit-Zyklus:** ein Hintergrund-Thread rechnet alle Zeilen für alle Profile in
`REC_REFRESH_INTERVAL` (Default 600 s) neu. Die API bedient nur aus dem Cache →
Antwort in Millisekunden. Der Index wird separat per Cron neu gebaut
(`db_index.py` läuft im Jellyfin-CT, das DB-Zugriff hat).

## Warum Index statt API-Paging?

`GET /Items?Recursive=true&SortBy=…` ist auf 228k Episoden ~10 s pro Aufruf.
Für den TMDB-Match gibt es **keinen** Provider-ID-Filter auf `/Items` (geprüft
gegen die OpenAPI-Spec). Deshalb: Index einmal aus der DB lesen (Sekunden),
Lookups lokal machen.

## Aufbau

```
recommender/
  config.py        Konfig (Env-Variablen)
  jellyfin.py      Jellyfin-API-Client (stdlib, Token aus ~/.secrets)
  db_index.py      Baut index_raw.json aus jellyfin.db (läuft im CT)
  index.py         Lädt den Index in den Speicher (by_tmdb/by_genre/by_id)
  tmdb.py          TMDB-Client (Trending + Recommendations)
  recommender.py   Baut die Zeilen
  service.py       Cache + periodischer Refresh
  main.py          FastAPI-Server
  demo.py          CLI-Demo (ohne HTTP)
Dockerfile
```

## Nutzung

```bash
# Index bauen (läuft im Jellyfin-CT 103, hat DB-Zugriff):
ssh root@192.168.1.9 'pct exec 103 -- python3 -' < recommender/db_index.py \
  > data/index_raw.json

# lokal testen:
python3 recommender/demo.py

# Server:
.venv/bin/uvicorn recommender.main:app --port 8090
curl "http://127.0.0.1:8090/api/rows?userId=<USER-ID>"
```

## Endpoints

| Endpoint | Beschreibung |
|---|---|
| `GET /healthz` | Liveness |
| `GET /api/status` | Index-/Cache-Status |
| `GET /api/users` | Profile (für Profilauswahl) |
| `GET /api/rows?userId=…` | Netflix-Zeilen für ein Profil |

## Env-Variablen

| Variable | Default | Bedeutung |
|---|---|---|
| `JELLYFIN_URL` | `http://192.168.1.101:8096` | Jellyfin-Basis-URL |
| `JELLYFIN_API_KEY` | (aus `~/.secrets`) | API-Token |
| `REC_INDEX` | `data/index_raw.json` | Pfad zum Index |
| `REC_REFRESH_INTERVAL` | `600` | Refresh-Intervall (s) |
| `TMDB_API_KEY` | leer | TMDB-Key (optional, für Trending) |
| `TMDB_LANGUAGE` | `de-DE` | TMDB-Sprache |

## Bekannte Daten-Befunde (euer Setup)

- **Aktive Seh-Historie ist dünn.** markus hat 789 „gesehen"-Zeilen in der DB,
  davon aber **449 PLACEHOLDER** (vom Cross-Source-Merge verwaist). Die API
  sieht nur ~8 aktive „gesehen"-Titel. → Personalisierung wird anfangs dünn,
  wächst mit frischer Historie.
- **Doppelte tmdb-IDs** (Filme + Filme2 überlappen): 55.406 Titel haben eine
  tmdb-ID, aber nur 24.773 eindeutige. Der Index behält pro tmdb-ID einen
  Treffer (last-wins) – für den Trend-Match ok, Verfeinerung offen.

## Deployment (läuft in CT 106)

```
CT 106  /opt/jellyfin-netflix/      # Compose + .env + data/index_raw.json
        Container: jellyfin-netflix  (Image jellyfin-netflix:0.1.0)
        Port:     8090  ->  http://192.168.1.110:8090
```

- `.env` im LXC trägt `JELLYFIN_API_KEY` + `TMDB_API_KEY` (aus `~/.secrets`).
- Index liegt als Bind-Mount (`./data` → `/data`), wird per Cron erneuert.
- **Cron** (Hermes-Host, `crontab`): täglich `30 4 * * *` → `scripts/rebuild_index.sh`
  (Index aus CT 103 bauen → nach CT 106 schieben → Container neu starten).
- Nach Neustart ~85 s Warmup (erster Refresh), bis `/api/rows` Daten liefert.

## Nächste Schritte (Roadmap)

1. ~~Phase 1: Empfehlungs-Service~~ ✅
2. ~~TMDB-Key~~ ✅ (Trending + „Weil du gesehen" aktiv)
3. ~~Docker-Deploy in CT 106 + Cron~~ ✅
4. **Phase 3:** offizielle `jellyfin-androidtv`-App forken, Netflix-Home bauen.
