# Backend-Schnittstelle (Stand der Methoden in `recommender/jellyfin.py`)

Alles, was Exflix von Jellyfin braucht, geht durch diese Methoden; außerhalb von `jellyfin.py` gibt es keine rohen
`get`/`call`-Aufrufe mehr. Ein anderer Unterbau (siehe `ablosung/` im Repo `medienlotse`) muss genau diese Methoden erfüllen.

Noch nicht entkoppelt (Aufgabe A01, nächster Schritt):

- Rückgaben sind rohes Jellyfin-JSON (`Items`, `UserData`, `MediaSources`, `RunTimeTicks` …); `present.py` und `playback.py` lesen diese Felder direkt.
- `media.py` leitet Bilder, Videos, HLS und Untertitel mit `jf.base`, `jf.token` und `jf.auth_header()` durch.
- `playback_info` nimmt und liefert Jellyfins `DeviceProfile`/`PlaybackInfo`-Form.
- `db_index.py` liest die Jellyfin-Datenbank direkt.

| Methode | Rückgabe | Zweck |
|---|---|---|
| `users()` | `list[dict]` |  |
| `item(user_id, item_id)` | `dict` |  |
| `items_by_ids(user_id, ids)` | `dict[str, dict]` |  |
| `query()` | `tuple[list[dict], int]` | Titelliste mit Gesamtzahl. Ohne collapseBoxSetItems kämen Sammlungen statt ihrer Filme. |
| `resume(user_id, folder, limit)` | `list[dict]` |  |
| `next_up_all(user_id, folder, limit)` | `list[dict]` | Nächste Folgen, zuletzt gesehene Serie zuerst. |
| `series_last_played(user_id, series_id)` | `str` |  |
| `recently_played(user_id, limit)` | `list[dict]` |  |
| `newest_ids(user_id, limit, tags)` | `list[str]` | Neueste Filme und Serien (auf Wunsch nur mit bestimmten Tags). |
| `similar(user_id, item_id, limit)` | `list[dict]` |  |
| `seasons(user_id, series_id)` | `list[dict]` |  |
| `episodes(user_id, series_id)` | `list[dict]` |  |
| `next_up(user_id, series_id)` | `dict | None` | Nächste Folge für den Nutzer, sonst die erste reguläre Folge. |
| `episode_after(user_id, episode)` | `dict | None` |  |
| `folders()` | `list[dict]` | Bibliotheken (`/Library/VirtualFolders`). |
| `movie_page(folder, start, limit)` | `list[dict]` | Eine Seite Filme mit Quellen und Anbieter-IDs, nach Name sortiert (für den Katalog). |
| `genre_names(user_id, folder, item_type)` | `list[str]` |  |
| `filter_values(user_id, folder, item_type)` | `dict` | Mögliche Filterwerte (Genres, Jahre, Tags, Freigaben, Tonsprachen) einer Bibliothek. |
| `studio_names(user_id, folder, item_type, text, limit)` | `list[str]` |  |
| `ordered_ids(user_id, folder, item_type)` | `tuple[str, ...]` | IDs einer Bibliothek in der gewünschten Sortierung und Filterung (ohne Nutzerdaten und Bilder). |
| `playback_info(user_id, item_id, body, device_id)` | `dict` |  |
| `first_bytes(item_id, source_id, count)` | `bytes` | Anfang der Originaldatei einer Fassung (für die Platzhalter-Erkennung). |
| `report_stopped(device_id, item_id, play_session)` | `None` | Wiedergabe beendet: Jellyfin räumt die Umwandlung auf. |
| `report_ping(device_id, play_session)` | `None` | Wiedergabe läuft noch: Jellyfin hält die Umwandlung am Leben. |
| `user_data(user_id, item_id)` | `dict` |  |
| `set_flag(user_id, item_id, flag, on)` | `None` |  |
| `save_user_data(user_id, item_id, data)` | `None` |  |

## Zweiter Unterbau: `recommender/lotse.py` (A03/A04)

`Lotse` erfüllt dieselben Methoden aus dem Medienlotsen (`/intern/katalog`, `/intern/nutzerdaten`, `/intern/status`, `/intern/fortschritt`)
und liefert Jellyfins Datenform, damit `present.py` und `library.py` unverändert bleiben. Umgesetzt: Titel, Staffeln, Folgen, Fassungen mit Spuren,
Suche, Filter (auch Gesehen/Ungesehen/Favoriten/Angefangen), Sortierung (auch nach zuletzt gesehen und Anzahl), Neueste, Ähnliche, Weiterschauen,
nächste Folge, Gesehen und Favoriten markieren, Fortschritt, NAS-Offline-Erkennung und Wiedergabe (`playback_info` fragt `/intern/wiedergabe/<marke>`; Datei,
HLS und Untertitel gehen über `media_lotse.py` durch). Nicht umgesetzt (löst `NichtUmgesetzt` aus, in der API 501): Filter nach Untertiteln und Bildklasse (A06), Tags.

Einschalten: `EXFLIX_BACKEND=lotse`, `LOTSE_URL`, `LOTSE_TOKEN` (der Schlüssel aus dem Medienlotsen unter `/api/katalog/zugang`). Standard bleibt Jellyfin.
Bilder gehen über `media_lotse.py` an `/img/` des Medienlotsen. Die Titelliste für Empfehlungen
(`Index`) baut `Lotse.index_daten()` aus dem Katalog statt aus `jellyfin.db`.
`python -m recommender.vergleich` vergleicht beide Seiten lesend (Titelmengen, Genres, Folgen, Neueste).
