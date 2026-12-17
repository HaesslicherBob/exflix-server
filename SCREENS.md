# Bildschirme und Bedienung

Vorlage für die Compose-App. Maße in Anteilen eines 16:9-Bildes: 1 Einheit = 1/96 der Breite
(960 dp breit: 10 dp). Sicherer Rand: 4,8 Einheiten links und rechts, 2,4 oben und unten.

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

## 1. Profilwahl

`GET /profiles`. Überschrift „Wer schaut?“, eine Zeile mit Profilen (Bild oder `initial` auf `color`).
Die Wahl wird auf dem Gerät gemerkt. Beim nächsten Start geht es direkt zu „Start“.

## 2. Start

`GET /home`. Von oben: Menü (Start, Suche, Profil), großer Titel, Zeilen.
Erster Fokus: „Abspielen“ im großen Titel (`hero`).

- Liegt der Fokus 400 ms auf einer Karte, übernimmt der große Titel deren Daten. Das Hintergrundbild blendet in 450 ms über.
- Großer Titel: Logo (sonst Text), `subtitle` + `meta` + `progress_text`, drei Zeilen Beschreibung, Knöpfe `play_label` und „Mehr Infos“.
- Karte: Bild 16:9, Breite 15,6 Einheiten, Titel darunter. Balken bei `progress`, Marke „Gesehen“ bei `played`. OK öffnet die Detailseite.
- Nach der Rückkehr wird im Hintergrund neu geladen und nur bei Änderungen neu gezeichnet.

## 3. Detail

`GET /items/{id}`, danach `/series/{id}/episodes` und `/items/{id}/similar`.
Gruppen: Knöpfe, Staffeln, Folgen, Besetzung, Ähnliche Titel. Erster Fokus: `play_label`.

- `play_label` startet `play_item_id`. „Von vorn“ erscheint nur bei `position_ms > 0`.
- Serien: `selected_season_id` ist vorgewählt, die Folgenzeile steht auf `focus_index`. OK auf einer Folge startet sie.

## 4. Suche

`GET /search`. Textfeld, darunter Raster mit fünf Spalten. Suche 350 ms nach der letzten Eingabe oder mit Enter.
Links/Rechts bewegen im Feld den Cursor. Eingabe und Treffer bleiben erhalten, wenn man zurückkommt.

## 5. Player

`POST /playback`, `POST /progress`. Vollbild mit Titel oben, Leiste und Knöpfen unten; blendet nach 4 Sekunden aus, bei Pause nicht.

- Leiste ausgeblendet: OK pausiert, Links/Rechts springt um `seek_step_ms`, Hoch/Runter zeigt die Leiste.
- Auf der Zeitleiste springen Links/Rechts ebenfalls, gehalten dreimal so weit. Gesprungen wird erst 450 ms nach dem letzten Druck.
- Knöpfe: Pause, 10 s zurück, 10 s vor, Ton und Untertitel, Version, Nächste Folge. Was es nicht gibt, wird ausgeblendet.
- „Zurück“ schließt erst ein offenes Menü, sonst den Player. Am Ende startet `next`, sonst geht es zurück.
- Nach 4 Sekunden Laden erscheint ein Hinweis, dass die Quelle geprüft wird. Bei Fehlern: „Erneut versuchen“ und „Zurück“.
