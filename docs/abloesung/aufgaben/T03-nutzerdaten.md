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
2026-12-18, ohne Serverzugriff: `recommender/store.py` (Tabellen profil, nutzerdaten, favorit), `USERDATA_MODE=jellyfin|both`, Doppelschreiben in `/progress`, `/items/{id}/favorite|played` und `/profiles`, `recommender/nutzerdaten.py` (`python -m recommender.nutzerdaten vergleich|uebernehmen`). Tests: `tests/test_nutzerdaten.py`, 49 plus 4 Tests grün.
**Noch offen (braucht Jellyfin):** `uebernehmen` einmal laufen lassen und `vergleich` prüfen (muss je Profil GLEICH zeigen). Hinweis: Das Importskript fragt je Profil Gesehen, Angefangen und Favoriten getrennt ab (ungeprüft, wie schnell das bei 4 Profilen und großer Bibliothek ist). Lesen aus der eigenen Tabelle folgt in T06, weil Weiterschauen und Favoriten dort den eigenen Katalog brauchen.
