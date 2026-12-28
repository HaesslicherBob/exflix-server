# Bildschirme und Bedienung

Vorlage für die Compose-App. Maße in Anteilen eines 16:9-Bildes: 1 Einheit = 1/96 der Breite
(960 dp breit: 10 dp). Im Browser gilt der kleinere Wert aus 1/96 der Breite und 1/54 der Höhe,
mindestens 8 Pixel, mal Browserzoom: So sind in jedem Querformat mindestens zwei ganze Zeilen unter dem großen Titel zu sehen.
Der Name der Oberfläche kommt vom Server (`GET /status`, `name`); „ex“ darin ist rot. Sicherer Rand: 4,8 Einheiten links und rechts, 2,4 oben und unten.

## Tasten

| Taste | Wirkung |
|---|---|
| Pfeile | Fokus bewegen |
| OK / Enter | Auslösen |
| Zurück / Escape / Rücktaste | Ein Bildschirm zurück; auf „Start“ zum Menüpunkt „Start“. In einem gefüllten Suchfeld löscht die Rücktaste Text |
| Play/Pause, Vor, Zurückspulen, Stopp, Nächster | Im Player |

## Fokusregeln

1. Ein Bildschirm besteht aus Gruppen untereinander: Menü, Knopfleiste, Kartenzeile, Raster.
2. Links/Rechts bleibt in der Gruppe und endet am Rand. Es gibt keinen Umbruch.
3. Hoch/Runter wechselt die Gruppe und landet auf dem dort zuletzt fokussierten Element, sonst auf dem ersten.
4. Die fokussierte Karte steht immer am linken sicheren Rand, die Zeile rollt darunter durch.
5. Auf „Start“ rollt die fokussierte Zeile nach oben an den Anfang des Zeilenbereichs, sonst wird sie mittig gezeigt.
6. „Zurück“ stellt den Fokus auf dasselbe Element wie vorher.
7. Bei gehaltener Taste wird ohne Animation gerollt.
8. Fokus ist immer sichtbar: Karten mit weißem Rahmen und 7 % größer, Knöpfe weiß mit dunkler Schrift.

In Compose: je Gruppe `focusGroup()` mit `focusRestorer()`, für Regel 4 eine `BringIntoViewSpec` mit festem Anfang.

Symbole: `web/icons.js`. Außerhalb des Players steht der Text daneben (im schmalen Menü nur das Symbol).

## 1. Profilwahl

`GET /profiles`. Überschrift „Wer schaut?“, eine Zeile mit Profilen (Bild oder `initial` auf `color`).
Die Wahl wird auf dem Gerät gemerkt. Beim nächsten Start geht es direkt zu „Start“.

## 2. Start

`GET /home`. Von oben: Menü (Start, Filme, Serien, Meine Liste, Suche, Profil), großer Titel, Zeilen.
Erster Fokus: „Abspielen“ im großen Titel (`hero`).

- Großer Titel: 15,4 Einheiten hoch ab 6 vom oberen Rand, danach beginnen die Zeilen. Unter 420 Pixeln Höhe ohne Beschreibung.
- Liegt der Fokus 400 ms auf einer Karte, übernimmt der große Titel deren Daten. Das Hintergrundbild blendet in 450 ms über.
- Großer Titel: Logo (sonst Text), `subtitle` + `meta` + `progress_text`, zwei Zeilen Beschreibung, Knöpfe `play_label` und „Mehr Infos“.
- Karte: Bild 16:9, Breite 13,6 Einheiten, Titel darunter. Balken bei `progress`, Marke `badge`, sonst „Gesehen“ bei `played` ohne `progress`. OK öffnet die Detailseite.
- Nach der Rückkehr wird im Hintergrund neu geladen und nur bei Änderungen neu gezeichnet.

## 3. Detail

`GET /items/{id}`, danach `/series/{id}/episodes` und `/items/{id}/similar`.
Gruppen: Zurück (oben links), Knöpfe, Staffeln, Folgen, Besetzung, Ähnliche Titel. Erster Fokus: `play_label`.

- Der Zurück-Knopf ist für Maus und Touch. In der TV-App reicht die Zurück-Taste, der Knopf kann entfallen.
- `play_label` startet `play_item_id`. „Von vorn“ erscheint nur bei `position_ms > 0`.
- `favorite_label` und `played_label` schalten um; die Antwort (`Flags`) enthält die neuen Beschriftungen. Der Fokus bleibt auf dem Knopf.
- Serien: `selected_season_id` ist vorgewählt, die Folgenzeile steht auf `focus_index`. OK auf einer Folge startet sie.
- Fassung: Zeile unter den Knöpfen, wenn `versions` mehr als eine Fassung hat oder eine nicht verfügbar ist. Je Fassung ein Knopf mit `label` (und `note`), Rahmen bei der gewählten; vorgewählt ist `selected`. Darunter `note` (rot) und `details` der Fassung im Fokus. Nicht verfügbare Fassungen sind blass und melden beim Drücken nur `note`.
- Abspielen schickt `version_id` nur mit, wenn eine andere als die vorgewählte gewählt wurde; so darf der Server bei einem Ausfall noch auf die nächste Fassung ausweichen.

## 4. Suche

`GET /search`. Textfeld, darunter Raster mit so vielen Spalten, wie passen (am Fernseher sechs). Suche 350 ms nach der letzten Eingabe oder mit Enter.
Links/Rechts bewegen im Feld den Cursor. Eingabe und Treffer bleiben erhalten, wenn man zurückkommt.

## 5. Player

`POST /playback`, `POST /progress`. Vollbild mit Zurück-Knopf und Titel oben, Leiste und Knöpfen unten; blendet nach 4 Sekunden aus, bei Pause nicht.

- Leiste ausgeblendet: OK pausiert, Links/Rechts springt um `seek_step_ms`, Hoch/Runter zeigt die Leiste.
- Auf der Zeitleiste springen Links/Rechts ebenfalls, gehalten dreimal so weit. Gesprungen wird erst 450 ms nach dem letzten Druck.
- Knöpfe nur mit Symbol: Pause, 10 s zurück, 10 s vor, Nächste Folge; rechts Ton und Untertitel, Version, Vollbild. Der Name steht bei Fokus darüber. Was es nicht gibt, wird ausgeblendet.
- Menüs schließen mit „Zurück“, nach der Auswahl und bei Klick daneben. Die schon aktive Auswahl schließt nur und lädt nicht neu.
- Nur im Browser: Klick aufs Bild pausiert, Doppelklick oder Taste F schaltet Vollbild. Beim Verlassen endet es, wenn es im Player begann.
- „Zurück“ schließt erst ein offenes Menü, sonst den Player. Am Ende startet `next`, sonst geht es zurück.
- Nach 4 Sekunden Laden erscheint ein Hinweis, dass die Quelle geprüft wird. Bei Fehlern: „Erneut versuchen“ und „Zurück“.

## 6. Filme und Serien

`GET /browse/{kind}`. Aufbau wie „Start“, dazu über den Zeilen eine Leiste: `all_label` (zur Gesamtansicht), „Alle Genres“, dann `genres`.

- OK auf einem Genre lädt dieselbe Seite mit `genre`. Die alte bleibt abgedunkelt stehen, der Fokus danach auf dem Genre.
- `all_label` übernimmt das gewählte Genre als Filter in die Gesamtansicht.
- „Weiterschauen“ steht oben: angefangene Titel und nächste Folgen (Marke „Nächste Folge“), zuletzt Gesehenes zuerst, je Serie ein Eintrag. Eine Folgenkarte öffnet die Serie wie gewohnt (Staffeln, Folgenliste), mit dieser Folge samt Wiedergabeposition vorgewählt; so lässt sich direkt zu anderen Folgen wechseln. Eine Karte lässt sich mit langem Drücken (Rechtsklick, Entf) oder über „Aus Weiterschauen entfernen“ in den Details ausblenden.

## 7. Gesamtansicht

`GET /library/{kind}/options`, dann `GET /library/{kind}`. Von oben: Menü, Titel mit `total_text`, Knöpfe
(Sortieren, Filter, Zurücksetzen), Buchstabenleiste, Raster mit sieben Postern (2:3) je Reihe. Erster Fokus: „Sortieren“.

- Nachladen, wenn der Fokus in den letzten drei Reihen steht.
- Sortieren und Filter öffnen rechts ein Menü (38 Einheiten breit). Filter wirken sofort, das Menü bleibt offen.
  „Zurück“ geht vom Wert zur Filterliste und von dort zum Raster.
- Derselbe Buchstabe noch einmal hebt ihn auf. „Zurücksetzen“ erscheint nur, wenn etwas gewählt ist.

## 8. Meine Liste (früher Favoriten und Merkliste)

`GET /favorites`. Je Zeile Überschrift und Posterraster, ohne Favoriten der Text aus `message`. Wird bei jedem Öffnen neu geladen.
