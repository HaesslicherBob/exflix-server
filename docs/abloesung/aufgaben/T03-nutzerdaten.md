# T03 Nutzerdaten in eigene Tabelle (Profile, Gesehen, Position, Favoriten)

- Abhängig von: T02
- Umfang (Schätzung, ungeprüft): M
- Funktionen/Bezug: C1, C3, C5, B9, C4

## Lesen (nur das)
- jellyfin-netflix/recommender/playback.py, jellyfin.py (user_data, set_flag), service.py
- xtreamfilter/gesehen-status/*

## Schritte
1. Tabellen profil, nutzerdaten, favorit in exflix.db
2. `save_progress` schreibt in beide Quellen (Schalter `NUTZERDATEN=beide|eigene|jellyfin`)
3. Lesen aus der gewählten Quelle (Weiterschauen, Gesehen-Marken, Favoriten)
4. Migration der Jellyfin-Stände mit den vorhandenen Skripten, danach Vergleichsbericht je Profil
5. Regeln 30 s und 90 % unverändert, Tests dafür

## Abnahme
- Tests grün; Vergleichsbericht: gleiche Anzahl Gesehen/Positionen/Favoriten je Profil in beiden Quellen

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
