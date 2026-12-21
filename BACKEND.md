# Backend-Schnittstelle (`recommender/lotse.py`)

Alles, was Exflix von seinem Unterbau braucht, geht durch die Methoden von `Lotse`, der Katalog, Nutzerdaten und Wiedergabe
vom Medienlotsen holt (`/intern/katalog`, `/intern/nutzerdaten`, `/intern/status`, `/intern/fortschritt`, `/intern/wiedergabe/<marke>`).
Die Rückgaben haben eine feste interne Datenform (`BaseItemDto`: `Items`, `UserData`, `MediaSources`, `RunTimeTicks` …),
die `present.py`, `library.py` und `playback.py` direkt lesen.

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
| `folders()` | `list[dict]` | Bibliotheken. |
| `movie_page(folder, start, limit)` | `list[dict]` | Eine Seite Filme mit Quellen und Anbieter-IDs, nach Name sortiert (für den Katalog). |
| `genre_names(user_id, folder, item_type)` | `list[str]` |  |
| `filter_values(user_id, folder, item_type)` | `dict` | Mögliche Filterwerte (Genres, Jahre, Tags, Freigaben, Tonsprachen) einer Bibliothek. |
| `studio_names(user_id, folder, item_type, text, limit)` | `list[str]` |  |
| `ordered_ids(user_id, folder, item_type)` | `tuple[str, ...]` | IDs einer Bibliothek in der gewünschten Sortierung und Filterung (ohne Nutzerdaten und Bilder). |
| `playback_info(user_id, item_id, body, device_id)` | `dict` |  |
| `first_bytes(item_id, source_id, count)` | `bytes` | Anfang der Originaldatei einer Fassung (für die Platzhalter-Erkennung). |
| `report_stopped(device_id, item_id, play_session)` | `None` | Wiedergabe beendet. |
| `report_ping(device_id, play_session)` | `None` | Wiedergabe läuft noch. |
| `user_data(user_id, item_id)` | `dict` |  |
| `set_flag(user_id, item_id, flag, on)` | `None` |  |
| `save_user_data(user_id, item_id, data)` | `None` |  |

## Umgesetzt und offen

Titel, Staffeln, Folgen, Fassungen mit Spuren, Suche, Filter (auch Gesehen/Ungesehen/Favoriten/Angefangen), Sortierung (auch nach zuletzt gesehen und Anzahl),
Neueste, Ähnliche, Weiterschauen, nächste Folge, Gesehen und Favoriten markieren, Fortschritt, NAS-Offline-Erkennung und Wiedergabe (Datei, HLS und Untertitel
gehen über `media_lotse.py` durch). Nicht umgesetzt (löst `NichtUmgesetzt` aus, in der API 501): Filter nach Untertiteln und Bildklasse, Tags.

Einrichten: `LOTSE_URL`, `LOTSE_TOKEN` (der Schlüssel aus dem Medienlotsen unter `/api/katalog/zugang`).
Bilder gehen über `media_lotse.py` an `/img/` des Medienlotsen. Die Titelliste für Empfehlungen (`Index`) baut `Lotse.index_daten()` aus dem Katalog.
