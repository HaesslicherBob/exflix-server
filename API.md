# API v1

Vertrag zwischen Backend und Oberflächen (Web heute, Compose-App später). Alle Regeln
liegen im Backend, Clients zeigen nur an. Maßgeblich sind `recommender/models.py` und die
daraus erzeugte Beschreibung unter `/openapi.json` (lesbar unter `/docs`).

## Grundregeln

- Basis: `http://<server>:8090/api/v1`, JSON, UTF-8. Innerhalb von v1 kommen nur Felder dazu;
  Clients müssen unbekannte Felder ignorieren (`ignoreUnknownKeys = true`).
- IDs: 32 Hex-Zeichen, klein, ohne Bindestriche. Andere Schreibweisen werden angenommen.
- Zeiten: Millisekunden (`…_ms`). `progress` ist 0–1 oder `null`.
- Texte (`meta`, `subtitle`, `progress_text`, `play_label`, `play_hint`, `message`) sind fertig
  formatiert und werden unverändert angezeigt.
- Bildpfade sind relativ zum Server. Breite anhängen: `&w=400` (40–1920). `null` = kein Bild,
  dann den Titel als Text zeigen.
- Fehler: `{"detail": "Text"}`. `503` beim Start heißt „wird vorbereitet“: nach einigen Sekunden erneut fragen.
- Kein Login. Wer den Server erreicht, kann jedes Profil nutzen: nur im Heimnetz betreiben.

## Endpunkte

| Methode und Pfad | Parameter | Antwort |
|---|---|---|
| GET `/profiles` | | `Profile[]` |
| GET `/home` | `profile_id` | `Home` |
| GET `/items/{id}` | `profile_id` | `Detail` |
| GET `/items/{id}/similar` | `profile_id` | `ItemList` |
| GET `/series/{id}/episodes` | `season_id`, `profile_id` | `Episodes` |
| GET `/series/{id}/next` | `profile_id` | `Card` |
| GET `/search` | `q`, `profile_id` | `ItemList` |
| POST `/playback` | `PlaybackRequest` | `Playback` |
| POST `/progress` | `ProgressRequest` | `ProgressResult` |
| GET `/status` | | `Status` |
| GET `/img/{id}` | `type` = Primary, Backdrop, Logo, Thumb; `w` | Bild |
| GET `/avatar/{id}`, `/stream/{id}`, `/hls/{id}/…`, `/subtitles/…` | | Medien; URLs immer aus den Antworten übernehmen |

## Modelle in Kotlin

```kotlin
@Serializable data class Profile(val id: String, val name: String, val initial: String, val color: String, val avatar: String? = null)
@Serializable data class Images(val card: String? = null, val poster: String? = null, val backdrop: String? = null, val logo: String? = null)

@Serializable data class Card(
    val id: String, val type: String /* movie | series | episode */, val title: String,
    val subtitle: String? = null, val overview: String? = null, val year: Int? = null,
    val meta: List<String> = emptyList(), val genres: List<String> = emptyList(), val images: Images = Images(),
    val runtime_ms: Long? = null, val position_ms: Long = 0, val progress: Float? = null,
    val progress_text: String? = null, val played: Boolean = false, val play_label: String = "Abspielen")

@Serializable data class Row(val id: String, val title: String, val items: List<Card>)
@Serializable data class Home(val profile_id: String, val generated_at: String, val hero: Card? = null, val rows: List<Row>)
@Serializable data class Person(val id: String, val name: String, val role: String? = null, val image: String? = null)
@Serializable data class Season(val id: String, val title: String, val played: Boolean = false)

// Detail enthält alle Felder von Card und zusätzlich:
//   tagline: String?, facts: List<String>, cast: List<Person>, seasons: List<Season>,
//   selected_season_id: String?, play_item_id: String?, play_hint: String?

@Serializable data class Episodes(val series_id: String, val season_id: String, val items: List<Card>, val focus_index: Int = 0)
@Serializable data class ItemList(val items: List<Card>, val message: String? = null)

@Serializable data class ClientCaps(val containers: List<String>, val video_codecs: List<String>, val audio_codecs: List<String>, val max_bitrate: Int)
@Serializable data class PlaybackRequest(
    val item_id: String, val profile_id: String, val start_ms: Long? = null, val version_id: String? = null,
    val audio_index: Int? = null, val subtitle_index: Int? = null, val client: ClientCaps)
@Serializable data class Track(val index: Int, val label: String, val selected: Boolean = false, val url: String? = null /* nur Untertitel */)
@Serializable data class Version(val id: String, val label: String, val selected: Boolean = false)
@Serializable data class Playback(
    val item_id: String, val session_id: String, val title: String, val subtitle: String? = null,
    val mode: String /* direct | hls */, val url: String, val start_ms: Long, val duration_ms: Long? = null,
    val versions: List<Version>, val audio_tracks: List<Track>, val subtitle_tracks: List<Track>,
    val next: Card? = null, val report_interval_ms: Long, val seek_step_ms: Long)

@Serializable data class ProgressRequest(val item_id: String, val profile_id: String, val session_id: String?,
    val event: String /* start | progress | stop */, val position_ms: Long?, val duration_ms: Long?)
@Serializable data class ProgressResult(val saved: Boolean, val played: Boolean = false)
```

## Wiedergabe

1. `POST /playback`. `start_ms` weglassen = fortsetzen, `0` = von vorn. Eine Serien-ID startet die nächste Folge.
   Beim ersten Mal kann die Antwort lange dauern (Jellyfin prüft die Quelle): Zeitlimit mindestens 150 Sekunden.
2. `client` beschreibt das Gerät. Ohne Angabe gelten Browser-Werte (MP4, H.264, AAC). Ein Media3-Player nennt mehr,
   zum Beispiel `containers: ["mp4","mkv","ts"]`, `video_codecs: ["h264","hevc"]`, `audio_codecs: ["aac","ac3","eac3"]`.
   Dann spielt er Dateien direkt, statt dass der Server umwandelt.
3. `url` abspielen und zu `start_ms` springen. `mode` sagt, ob es eine Datei oder HLS ist.
4. `POST /progress` mit `start` beim ersten Bild, `progress` alle `report_interval_ms` und bei Pause, `stop` beim Verlassen.
   Wurde nie ein Bild gezeigt, `stop` mit `position_ms: null` senden, damit die alte Position erhalten bleibt.
5. Version, Tonspur oder Bild-Untertitel (`url` leer) wechseln: neue `/playback`-Anfrage mit aktueller Position.
   Text-Untertitel (`url` gesetzt) lädt der Player selbst dazu.

Das Backend entscheidet: unter 5 % gilt ein Titel als nicht angefangen, ab 90 % als gesehen.

## Alte Endpunkte

`/api/users`, `/api/rows`, `/api/play` und `/api/status` bleiben für die TV-App v0.1.x. Nicht mehr erweitern.
