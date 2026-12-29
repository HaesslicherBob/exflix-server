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
  `409` bei `/playback`: Die gewünschte Fassung (oder jede) ist gerade nicht verfügbar, z. B. weil das NAS aus ist; den Text anzeigen.
- Kein Login. Wer den Server erreicht, kann jedes Profil nutzen: nur im Heimnetz betreiben.

## Endpunkte

| Methode und Pfad | Parameter | Antwort |
|---|---|---|
| GET `/profiles` | | `Profile[]` (`pin` = geschützt) |
| GET `/time` | `profile_id` | `TimeLeft` (`rest_s` = verbleibende Fernsehzeit in Sekunden, leer = keine Grenze; `text`). Für Vorschläge mehrerer Profile (Design „Kompass“) |
| POST `/profiles/{id}/pin` | `{"pin"}` | `PinResult` (`ok`, `wait_s`, `message`): prüft die PIN beim Wechsel in ein Profil; nach 5 Fehlversuchen sperrt der Medienlotse 30 s, dann doppelt so lang. Kein Login: die PIN schützt nur den Wechsel |
| GET `/home` | `profile_id` | `Home` |
| GET `/items/{id}` | `profile_id`, `episode_id` (nur bei Serien, optional) | `Detail`; mit `episode_id` ist diese Folge samt Position vorgewählt (`play_item_id`, `selected_season_id`), sonst die nächste |
| GET `/items/{id}/similar` | `profile_id` | `ItemList` |
| GET `/series/{id}/episodes` | `season_id`, `profile_id`, `episode_id` (optional: erhält den Fokus) | `Episodes` |
| GET `/series/{id}/missing` | `profile_id` | `Missing`: Staffeln und Folgen, die bei TMDB stehen, aber nicht in der Bibliothek liegen (`seasons`, `episodes`, mit `upcoming` und dem eigenen `wish`), dazu `orders` (andere Folgenreihenfolgen). `Season.number` verbindet eine Staffel mit `episodes[].season`. Nur mit Medienlotse, sonst leer |
| POST `/series/{id}/missing/wish` | `MissingWishRequest` (`season`, `episode` leer = ganze Staffel) | `Missing`: nur ein Wunsch, kein Download und keine Suche bei Anbietern. Nummer des Wunsches negativ; zurückziehen mit DELETE `/wishes/{id}`. Der Wunsch steht auch in `/wishes` (`item_id` = die Serie) |
| GET `/series/{id}/orders/{order_id}` | `profile_id` | `EpisodeOrder`: andere Reihenfolge (z. B. DVD) mit den vorhandenen Folgen als `item`, fehlende ohne |
| GET `/series/{id}/next` | `profile_id` | `Card` |
| GET `/search` | `q`, `profile_id` | `ItemList` |
| PUT `/items/{id}/favorite`, `/items/{id}/played` | `{"profile_id", "on"}` | `Flags` |
| GET `/browse/{kind}` | `profile_id`, `genre` | `Browse` |
| GET `/library/{kind}` | `profile_id`, `sort`, `order`, `letter`, `f` (mehrfach), `start`, `limit` | `LibraryPage` |
| GET `/library/{kind}/options` | `profile_id`, `library_id` | `LibraryOptions` |
| GET `/library/{kind}/options/{filter}` | `profile_id`, `q`, `library_id` | `Option[]` |
| GET `/favorites` | `profile_id` | `RowList` |
| PUT `/items/{id}/watchlist` | `{"profile_id", "on"}` | `Flags` (mit `watchlist`, `watchlist_label`); nur mit Medienlotse, sonst 501. Mit dem Medienlotsen sind Favoriten und Merkliste dieselbe Liste „Meine Liste“: `favorite` und `watchlist` schalten dasselbe, `watchlist_label` bleibt leer (nur `favorite_label` zeigt den Knopf). Gesehene Titel bleiben auf der Liste |
| GET `/watchlist` | `profile_id` | `RowList` (Filme, Serien) |
| GET `/items/{id}/trailer` | `profile_id` | `Trailer` (YouTube-Kennung, `embed_url`, `watch_url`, optional `stream_url`); 404 ohne Trailer. `/status` meldet in `trailers`, ob das an ist (`off`, `embed`, `stream`) |
| GET `/home/layout` | `profile_id` | Zeilen der Startseite dieses Profils samt `hidden` und eigene Filter-Zeilen (`custom`, `kind`). Nur mit Medienlotse |
| PUT `/home/layout` | `{"profile_id", "hidden": [Zeilenkennungen]}` | Blendet Zeilen aus (die ganze Liste, ersetzt die alte); Antwort wie GET |
| POST `/home/filters` | `{"profile_id", "name", "kind", "filters": ["status:unplayed", …], "sort"}` | Speichert Filter der Bibliothek als Zeile `f-<id>` der Startseite (höchstens 12; 400 bei unbekanntem Filter) |
| DELETE `/home/filters/{id}` | `profile_id` | Löscht eine gespeicherte Filter-Zeile; 404 unbekannt |
| GET `/movies/{id}/collection` | `profile_id` | Teile der Filmreihe (TMDB-Sammlung) dieses Films, die nicht in der Bibliothek liegen: `name`, `available`, `parts` (`tmdb_id`, `title`, `year`, `subtitle`, `image`, `image_path`, `upcoming`, `wish`). Wünschen über `POST /wishes` mit `kind: movie`; leer ohne Reihe oder Medienlotse |
| GET `/live` | `profile_id` | Live-TV: `categories` und `channels` (`id`, `number`, `name`, `logo`, `group`, `categories`, `archive_days` (Catchup-Tage, 0 = keiner), `favorite` (Favorit dieses Profils), `now`/`next` mit `title`, `start`, `stop` in Unix-Sekunden oder `null`) und `time` (Serveruhr, Unix-Sekunden) und `slots` (belegte Anbieter-Plätze: `used`, `total`, `background`, `free`, `text`; so zählt sie der Medienlotse selbst, ohne Anfrage beim Anbieter; fehlt, wenn er sie nicht nennt). Nur mit Medienlotse; 403 bei Profilen mit Altersgrenze |
| GET `/live/{id}/epg` | `profile_id`, optional `von`, `bis` (Unix-Sekunden; Standard −3 h bis +24 h) | Programm des Senders: `time` und `programmes` (`title`, `start`, `stop`, `description`, `has_image`, `catchup`). 403 bei Altersgrenze, 404 unbekannter Sender |
| GET `/live/{id}/catchup` | `profile_id`, `start` (Beginn der Sendung, Unix-Sekunden, nur bei `catchup: true`) | Gelaufene Sendung aus dem Archiv des Anbieters als MPEG-TS, ab Sendungsbeginn (kein Spulen). Belegt wie Live-TV einen Anbieterplatz; 404 ohne Archiv, 503 ohne freien Platz |
| GET `/live/{id}/preview` | `profile_id` | Standbild (JPEG) aus einem Strom, der ohnehin läuft, sonst das zuletzt gesicherte (Header `X-Alter` in Sekunden); 404 ohne Bild. Öffnet nie selbst eine Verbindung zum Anbieter |
| GET `/live/{id}/programme-image` | `profile_id`, `start` | Bild einer Sendung (`has_image` im Programm) |
| GET `/live/{id}/streams` | `profile_id` | Alternative Streams des Senders: `current` (nur solange er läuft), `streams` (`id`, `label`, `disturbed`) und `status` (`null` oder `state` = start/laeuft/wechselt/wartet, `reason`, `since`, `switches`, `seconds_without_picture`, `source`, `alternatives`) für den Wartehinweis im Player |
| PUT `/live/{id}/favorite` | `{"profile_id", "favorite"}` | Sender als Favorit des Profils merken oder entfernen |
| POST `/live/{id}/streams` | `{"profile_id", "stream"}` | Schaltet den Strom um; gilt für alle, die den Sender gerade sehen (je Sender läuft nur ein Strom), ohne dass der Player neu startet. 409, wenn der Sender nicht läuft |
| GET `/live/{id}/stream` | `profile_id` | Strom des Senders als MPEG-TS (läuft, bis der Client trennt; das gibt den Anbieterplatz frei) |
| GET `/live/{id}/logo` | | Senderlogo (vom Backend geholt, weil die Seite nur eigene Bilder lädt) |
| GET `/history` | `profile_id`, `limit` | `ItemList`: zuletzt gesehen/angespielt, jüngste zuerst, jede Serie einmal (mit der zuletzt angespielten Folge); `badge` = „Heute“, „Gestern“, „Vor 3 Tagen“ … Nur Medienlotse, sonst 501 |
| GET `/recommendations` | `profile_id` | `ItemList`: offene Empfehlungen anderer Profile (`badge` = „Von Anna“, `subtitle` = Notiz). Dieselben stehen als Zeile `empfohlen` („Für dich empfohlen“) ganz oben auf `/home`; sie verschwinden, sobald der Titel angespielt oder ausgeblendet wurde |
| POST `/items/{id}/recommend` | `{"profile_id", "to_profile_id", "note"}` | `RecommendResult` (`message` fertig formuliert). Nur Filme und Serien (eine Folge zählt für ihre Serie); 403, wenn eines der Profile den Titel nicht sehen darf; der Empfänger braucht keine freigeschaltete PIN |
| DELETE `/items/{id}/recommendation` | `profile_id` | blendet die Empfehlung(en) dieses Titels für das Profil aus (Rechtsklick, langes Drücken, Entf auf der Karte) |
| GET `/library/{kind}/surprise` | `profile_id`, `f` (mehrfach, wie bei `/library/{kind}`) | `Card`: ein zufälliger Titel nach den Filtern, zuerst nur Ungesehenes (außer `status:` ist gewählt), dann alles; 404 mit Hinweis, wenn nichts passt. Jeder Aufruf zieht neu („Nochmal“) |
| GET `/wishes` | `profile_id` | `WishList` (eigene Wünsche mit `status`: verfuegbar, offen, erledigt, abgelehnt; `item_id` gesetzt = liegt schon in der Bibliothek) |
| GET `/wishes/search` | `profile_id`, `q` | `WishSearch` (TMDB-Treffer; `item_id` = schon da, `wished`) |
| POST `/wishes` | `WishRequest` | `WishList`: nur ein Wunsch, kein Download. Der Administrator entscheidet im Medienlotsen. Nur mit Medienlotse, sonst 501 |
| DELETE `/wishes/{id}` | `profile_id` | `WishList` |
| GET `/wishes/image` | `path`, `w` | Plakat (über den Medienlotsen von TMDB) |
| GET `/downloads` | | `DownloadList` (nur Medienlotse; sonst 501) |
| POST `/items/{id}/download` | | `DownloadStarted`: Film oder Folge auf den Server laden |
| POST `/downloads/{id}/{action}` | `action` = pause, weiter, sofort, entfernen | `{"ok": true}` |
| GET `/app/update` | `app` = App-ID | `version_code`, `version_name`, `notes`, `size`, `sha256`, `url`; 404, wenn keine APK hinterlegt ist (Ordner `APP_UPDATE_DIR`, Standard `<Daten>/apk`, Dateien `<App-ID>.apk` und `<App-ID>.json`) |
| GET `/app/apk/{App-ID}.apk` | | die APK |
| POST `/playback` | `PlaybackRequest` | `Playback`. Ohne `audio_index` und `subtitle_index` gilt die Ton-/Untertitel-Voreinstellung des Profils (Medienlotse: Profile → Bearbeiten); `subtitle_index: -1` schaltet ausdrücklich aus. Gewählt werden nur Textuntertitel, sie kommen als `selected` zurück und sind sofort anzuzeigen |
| POST `/progress` | `ProgressRequest` | `ProgressResult` (`time_left_s`/`time_message`: Tageslimit und Schlafenszeit des Profils aus dem Medienlotsen; bei 0 Wiedergabe beenden und die Meldung zeigen). `/playback` antwortet bei 0 mit 409 und dem Grund |
| GET `/status` | | `Status` (`name` = Name der Oberfläche) |
| GET `/img/{id}` | `type` = Primary, Backdrop, Logo, Thumb; `w` | Bild |
| GET `/avatar/{id}`, `/stream/{id}`, `/trickplay/…`, `/hls/{id}/…`, `/subtitles/…` | | Medien; URLs immer aus den Antworten übernehmen |
| GET `/subtitles/{id}/{version}/{index}.vtt?offset_ms=n` | | Untertitel; `offset_ms` verschiebt alle Zeiten (±10 min), für die Verzögerung im Player |

`kind` ist `movies` oder `series`.

### Gesamtansicht

Sortierungen, Filter und Buchstaben liefert `/options`; Clients kennen keine Filter beim Namen.
Ein gewählter Wert wird als `f=<filter.id>:<option.id>` angehängt, z. B. `f=genre:Horror&f=year:1980s`.

- `multi`: mehrere Werte erlaubt, sonst ersetzt der neue den alten. Werte eines Filters gelten als „oder“, verschiedene Filter als „und“.
  Ausnahme „Status“: alle gewählten müssen zutreffen.
- `searchable`: Werte über `/options/{filter}?q=` suchen (Studio, Schlagwort, Reihe), es sind tausende.
- Filter „collection“ („Reihe“, nur Filme, nur mit Medienlotse): TMDB-Sammlungen wie „Matrix Filmreihe“. Die Detailansicht nennt die Reihe unter `facts`, „Ähnliche“ zeigt Titel derselben Reihe zuerst, und die Startseite bringt täglich wechselnd eine Zeile „Reihe: …“ (ab 3 Titeln, nicht ganz gesehen).
- Filter „library“: danach `/options?library_id=` neu laden, weil Genres, Jahre und Freigaben andere sind.
  Ohne Vorgabe gilt die größte eingeschaltete Bibliothek. Eine abgeschaltete bleibt wählbar.
- Filter „source“ (Stream, TO, NAS …) gibt es bei Filmen und Serien; bei Serien zählt jede Folge mit dieser Quelle. „hdr“ (`any`, `dv`) und `quality:4k`: gelten zusammen für dieselbe Fassung und kommen aus einem eigenen Katalog (`data/catalog.json`, täglich neu), weil der Unterbau
  nicht nach HDR filtern kann. HDR ist nur bei Titeln bekannt, die schon einmal geprüft wurden.
- Blättern: `start` = `next_start` der letzten Antwort, bis es leer ist. „Zufällig“ liefert höchstens 300 Titel;
  eine neue Anfrage mit `start=0` mischt neu.

## Modelle in Kotlin

```kotlin
@Serializable data class Profile(val id: String, val name: String, val initial: String, val color: String, val avatar: String? = null)
@Serializable data class Images(val card: String? = null, val poster: String? = null, val backdrop: String? = null, val logo: String? = null)

@Serializable data class Card(
    val id: String, val type: String /* movie | series | episode */, val title: String,
    val subtitle: String? = null, val overview: String? = null, val year: Int? = null,
    val meta: List<String> = emptyList(), val genres: List<String> = emptyList(), val images: Images = Images(),
    val runtime_ms: Long? = null, val position_ms: Long = 0, val progress: Float? = null,
    val progress_text: String? = null, val played: Boolean = false, val favorite: Boolean = false, val badge: String? = null, val play_label: String = "Abspielen",
    val series_id: String? = null /* nur Folgen: Serie, die „Weiterschauen“ öffnet */)

@Serializable data class Row(val id: String, val title: String, val items: List<Card>)
@Serializable data class Home(val profile_id: String, val generated_at: String, val hero: Card? = null, val rows: List<Row>)
@Serializable data class Person(val id: String, val name: String, val role: String? = null, val image: String? = null)
@Serializable data class Season(val id: String, val title: String, val played: Boolean = false)

// Detail enthält alle Felder von Card und zusätzlich:
//   tagline: String?, facts: List<String>, cast: List<Person>, seasons: List<Season>,
//   selected_season_id: String?, play_item_id: String?, play_hint: String?, favorite_label: String, played_label: String,
//   versions: List<Version>  (Fassungen von play_item_id; selected = was „Abspielen“ ohne version_id nimmt)

@Serializable data class Episodes(val series_id: String, val season_id: String, val items: List<Card>, val focus_index: Int = 0)
@Serializable data class ItemList(val items: List<Card>, val message: String? = null)

// Browse enthält alle Felder von Home und zusätzlich:
//   kind: String, title: String, all_label: String, genre: String?, genres: List<String>, message: String?
@Serializable data class RowList(val rows: List<Row>, val message: String? = null)
@Serializable data class Option(val id: String, val label: String)
@Serializable data class Sort(val id: String, val label: String, val default_order: String /* asc | desc */)
@Serializable data class Filter(val id: String, val label: String, val multi: Boolean = false,
    val searchable: Boolean = false, val options: List<Option> = emptyList())
@Serializable data class LibraryOptions(val kind: String, val title: String, val sorts: List<Sort>,
    val filters: List<Filter>, val letters: List<String>)
@Serializable data class LibraryPage(val items: List<Card>, val total: Int, val total_text: String,
    val start: Int, val next_start: Int? = null, val message: String? = null)
@Serializable data class Flags(val favorite: Boolean, val favorite_label: String, val played: Boolean, val played_label: String)

@Serializable data class ClientCaps(val containers: List<String>, val video_codecs: List<String>, val audio_codecs: List<String>, val max_bitrate: Int,
    val hls_container: String = "ts" /* ExoPlayer lehnt mp4-Stücke mit negativer Zeitmarke ab */,
    val reads_tracks: Boolean = true /* Spuren selbst lesen: Antwort sofort, Spurlisten evtl. leer */)
@Serializable data class PlaybackRequest(
    val item_id: String, val profile_id: String, val start_ms: Long? = null, val version_id: String? = null,
    val audio_index: Int? = null, val subtitle_index: Int? = null, val client: ClientCaps)
@Serializable data class Track(val index: Int, val label: String, val selected: Boolean = false, val url: String? = null /* nur Untertitel */)
@Serializable data class Version(val id: String, val label: String, val selected: Boolean = false,
    val source: String = "" /* Stream | TO | NAS … */, val details: List<String> = emptyList() /* Bild, Ton */,
    val available: Boolean = true, val note: String? = null /* z. B. „NAS ist aus“ */)
// Eine NAS-Fassung gilt als nicht verfügbar, wenn ihre Datei nur ein Platzhalter ist (Anfang nur Nullbytes; geprüft höchstens einmal pro Minute).
// /playback nimmt ohne version_id nur verfügbare Fassungen.
// outro: nur bei Folgen, wenn im Medienlotsen ein Abspann eingestellt ist. Ab `lead_ms` vor dem Ende „Nächste Folge“ anbieten; ohne Eingabe nach `auto_ms`
// automatisch weiter (0 = erst am Ende). Ohne outro gilt: Angebot in den letzten 25 s, Sprung am Ende.
@Serializable data class Outro(val lead_ms: Long, val auto_ms: Long)
// Vorschaubilder beim Spulen (nur mit dem Medienlotsen und eingeschalteter Einstellung): Bild n gehört zu Position n * interval_ms.
// url_template enthält {n}; GET liefert ein JPEG (width x height).
@Serializable data class Trickplay(val interval_ms: Long, val width: Int, val height: Int, val count: Int, val url_template: String)
@Serializable data class Playback(
    val item_id: String, val session_id: String, val title: String, val subtitle: String? = null,
    val mode: String /* direct | hls */, val url: String, val start_ms: Long, val duration_ms: Long? = null,
    val versions: List<Version>, val audio_tracks: List<Track>, val subtitle_tracks: List<Track>,
    val next: Card? = null, val trickplay: Trickplay? = null, val report_interval_ms: Long, val seek_step_ms: Long)

@Serializable data class ProgressRequest(val item_id: String, val profile_id: String, val session_id: String?,
    val event: String /* start | progress | stop */, val position_ms: Long?, val duration_ms: Long?)
@Serializable data class ProgressResult(val saved: Boolean, val played: Boolean = false)
```

## Wiedergabe

1. `POST /playback`. `start_ms` weglassen = fortsetzen, `0` = von vorn. Eine Serien-ID startet die nächste Folge.
   Beim ersten Mal kann die Antwort lange dauern (die Quelle wird geprüft): Zeitlimit mindestens 150 Sekunden.
2. `client` beschreibt das Gerät. Ohne Angabe gelten Browser-Werte (MP4, H.264, AAC). Ein Media3-Player nennt mehr,
   zum Beispiel `containers: ["mp4","mkv","ts"]`, `video_codecs: ["h264","hevc"]`, `audio_codecs: ["aac","ac3","eac3"]`.
   Dann spielt er Dateien direkt, statt dass der Server umwandelt.
3. `url` abspielen und zu `start_ms` springen. `mode` sagt, ob es eine Datei oder HLS ist.
4. `POST /progress` mit `start` beim ersten Bild, `progress` alle `report_interval_ms` und bei Pause, `stop` beim Verlassen.
   Wurde nie ein Bild gezeigt, `stop` mit `position_ms: null` senden, damit die alte Position erhalten bleibt.
5. Version, Tonspur oder Bild-Untertitel (`url` leer) wechseln: neue `/playback`-Anfrage mit aktueller Position.
   Text-Untertitel (`url` gesetzt) lädt der Player selbst dazu.

6. **Wartungshinweis und Unterbrechungen.** `ProgressResult.notice` (`{text, in_s}`) kommt mit jeder Fortschrittsmeldung, solange der Administrator im Medienlotsen einen Hinweis gesetzt hat (auch `Status.notice`, mit Gerät). Anzeigen und bis `in_s` herunterzählen; bei 0 läuft die Wartung.
   Stockt das Bild über 3 Sekunden, zeigen beide Player „Gleich geht's weiter“ mit dem Puffer als Balken, nach 12 Sekunden eine andere Quelle zur Wahl. Antwortet der Server nicht (Neustart, 502 bis 504), fragt der Player bis zu 90 Sekunden alle 2 Sekunden neu an, mit Fortschrittsanzeige. Sind die `retry_max` Versuche aufgebraucht, nimmt er selbst die nächste verfügbare Fassung (`versions[].available`) an derselben Stelle, bevor ein Fehler erscheint.

Das Backend entscheidet: Unter 30 Sekunden wird nichts gespeichert und eine alte Position bleibt,
beim Stopp ab 90 % gilt der Titel als gesehen. Nach `stop` erst die Antwort abwarten, dann Startseite oder Details neu laden.
„Weiterschauen“ kommt bei jeder Anfrage frisch aus dem Medienlotsen: angefangene Titel und nächste Folgen (`badge`), zuletzt Gesehenes zuerst. `DELETE /items/{id}/continue?profile_id=…` nimmt einen Titel (bei einer Folge ihre Serie) heraus, ohne ihn als gesehen zu markieren; der Fortschritt bleibt, erneutes Abspielen holt ihn zurück (nur Medienlotse, sonst 501). `Detail.continue_label` ist leer, wenn der Knopf entfällt. Der Medienlotse blendet außerdem Einträge nach `weiter_tage` Tagen aus. `Detail.recommendation_label` ist gefüllt, solange jemand den Titel diesem Profil empfohlen hat (Knopf → `DELETE /items/{id}/recommendation`).

## Zugang (Geräte und Profile)

Ohne freigegebenes Gerät liefert die API nichts (401, Kopf `X-Exflix-Fehler: geraet`). Offen sind nur `GET /status` (ohne Gerät nur Name und Version), `/auth/*`, `/app/*` und `/healthz`.

1. `POST /auth/start {name}` liefert `code` (zum Anzeigen), `poll` (Geheimnis des Geräts), `expires_in`, `interval`. Je IP höchstens 6 Anfragen in 10 Minuten.
2. Ein Administrator gibt den Code im Medienlotsen unter „Geräte“ frei, optional nur für bestimmte Profile (Kindergerät).
3. `POST /auth/poll {poll, cookie}` liefert `wartet`, `ok`, `abgelaufen` oder `unbekannt`. Bei `ok` kommt der Schlüssel einmalig im Feld `token` (TV-App) oder, mit `cookie: true`, als HttpOnly-Cookie (Browser).
4. Danach `Authorization: Bearer <token>` bzw. das Cookie bei jeder Anfrage. Mit Cookie brauchen schreibende Anfragen den Kopf `X-Exflix: 1`.
5. Der Administrator kann das Gerät jederzeit entfernen; es ist nach spätestens 15 Sekunden gesperrt.

Profile mit PIN sind auf dem Server gesperrt (423), bis auf diesem Gerät `POST /profiles/{id}/pin` gelingt (12 Stunden). `POST /profiles/{id}/lock` sperrt sofort wieder. Ein Gerät mit Profilliste sieht und öffnet nur diese Profile (andere: 404).

`/api/users`, `/api/rows`, `/api/play` und der alte `/api/status` der TV-App v0.1.x sind entfernt.
