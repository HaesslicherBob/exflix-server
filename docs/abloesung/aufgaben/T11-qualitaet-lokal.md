# T11 Qualitätsmerkmale (4K, HDR, Quelle) ohne Jellyfin

- Abhängig von: T04
- Umfang (Schätzung, ungeprüft): M
- Funktionen/Bezug: A6

## Lesen (nur das)
- jellyfin-netflix/recommender/catalog.py, present.py

## Schritte
1. Lokale Dateien: ffprobe-Lauf im Hintergrund, Ergebnis in version/spur
2. STRM: aus Anbieterangaben und beim ersten Abspielen (T07) lernen
3. Filter „Quelle/HDR/4K“ aus eigener DB; `catalog.json` entfällt

## Abnahme
- Filter liefert gleiche Treffer wie bisher (Stichprobe), Hintergrundlauf stört IPTV-Verbindung nicht

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
