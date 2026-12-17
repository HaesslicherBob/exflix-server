# T05 Metadaten, Altersfreigaben, Bilder

- Abhängig von: T02
- Umfang (Schätzung, ungeprüft): L
- Funktionen/Bezug: A2, A3, A4

## Lesen (nur das)
- xtreamfilter/src/medienlotse/infos.py, tmdb.py
- jellyfin-netflix/recommender/media.py

## Schritte
1. Medienlotse: Filmdaten wie bei Serien schreiben (NFO, Poster, Fanart); deutsche Altersfreigabe aus TMDB speichern (prüfen, ob schon vorhanden)
2. Logos, Personenfotos, Profilbilder ergänzen
3. Exflix: Bild-Endpunkt liest Dateien lokal, skaliert (Pillow, Zwischenspeicher auf Platte, feste Breiten 200/400/800/1280/1920)
4. Fehlende Bilder: Platzhalter, nie 5xx

## Abnahme
- Stichprobe 200 Titel visuell gegen Jellyfin gleich; Bildabruf p95 in ms gemessen (kalt und warm)

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
