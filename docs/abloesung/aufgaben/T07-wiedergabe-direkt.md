# T07 Wiedergabe direkt und Spurinformationen

- Abhängig von: T04
- Umfang (Schätzung, ungeprüft): L
- Funktionen/Bezug: B1, B3, B4

## Lesen (nur das)
- jellyfin-netflix/recommender/playback.py, media.py
- exflix-tv/.../ui/PlayerScreen.kt, Caps.kt, data/Models.kt
- xtreamfilter/src/medienlotse/abspielen.py

## Schritte
1. Endpunkt für lokale Dateien mit Range (Pfad nur aus DB, keine freien Pfade)
2. `/playback` ohne Jellyfin: Fassungswahl aus Katalog und Gerätewerten (`direct_source`-Logik)
3. Spuren lernen: App meldet gelesene Audio-/Untertitelspuren und Codec beim ersten Start an den Server, Server speichert sie (kein Zusatz-Zugriff auf IPTV-Konto); lokale Dateien einmal mit ffprobe
4. Fortschritt-Endpunkt auf T03

## Abnahme
- Film lokal, Film STRM, Serienfolge: Start unter 3 s, Spulen geht, Position wird gespeichert (Zeiten messen, auf der Nokia-Box testen)

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
