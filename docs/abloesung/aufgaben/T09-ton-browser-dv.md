# T09 Ton für den Browser und Dolby-Vision-Fassungswahl

T01: 11 echte Transcodes in 3 Tagen, 2 davon mit VAAPI. Ursache offen; Video-Umwandlung nicht von vornherein streichen. DV-Anteil ungemessen (297 von 300 Filmen sind .strm), Messung per ffprobe braucht Markus' Okay.

- Abhängig von: T01, T07
- Umfang (Schätzung, ungeprüft): M
- Funktionen/Bezug: B5 (klein), B6

## Lesen (nur das)
- jellyfin-netflix/recommender/playback.py (device_profile, direct_source)
- web/*.js (Player)
- T01-Ergebnis

## Schritte
1. Browser: wenn Ton nicht passt, ffmpeg mit `-c:v copy -c:a aac` als HLS (fMP4) bei Bedarf starten; Aufräumen nach Ende; maximal N gleichzeitige Prozesse
2. Fassungswahl: Dolby Vision ohne HDR10-Rückfall meiden, wenn eine andere Fassung existiert; sonst Hinweis in der App
3. Entscheidung nach T01: Wird Video-Umwandlung gebraucht? Wenn nein, nicht bauen (Ergebnis festhalten)

## Abnahme
- Browser spielt Titel mit DTS/TrueHD/AC3 mit Ton; Nokia-Box wählt keine DV-Fassung, wenn Alternative da ist; CPU-Last beim Ton-Umwandeln gemessen

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
