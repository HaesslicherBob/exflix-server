# T08 Untertitel (Text) ausliefern

- Abhängig von: T07
- Umfang (Schätzung, ungeprüft): M
- Funktionen/Bezug: B7

## Lesen (nur das)
- jellyfin-netflix/recommender/media.py, playback.py (SubtitleTrack)

## Schritte
1. Eingebettete und externe SRT/ASS mit ffmpeg nach WebVTT, Zwischenspeicher
2. Einordnung: Bild-Untertitel (PGS) werden im Katalog markiert und in der App als „nicht verfügbar“ gezeigt (T16 nur bei Bedarf)
3. ASS-Stil geht verloren: Stichprobe prüfen und als Befund festhalten

## Abnahme
- Beispiele mit SRT, ASS, eingebettet: erscheinen und stimmen im Takt (auf Box und im Browser getestet)

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
