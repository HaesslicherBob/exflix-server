# T10 Profile, Kindersicherung, Anmeldung

- Abhängig von: T03, T05
- Umfang (Schätzung, ungeprüft): M
- Funktionen/Bezug: C2, D5, D6

## Lesen (nur das)
- jellyfin-netflix/recommender/library.py (Policy), main.py
- exflix-tv/.../App.kt, ui/Screens.kt

## Schritte
1. Profilregeln: höchste Freigabe, erlaubte Bereiche, PIN für Erwachsenenprofile
2. Gerätetoken für die TV-App (einmal koppeln), Server verlangt Token
3. Regeln aus Jellyfin (T01) übernehmen; Verwaltung in einfacher Admin-Seite
4. Test: Kinderprofil sieht keinen Titel über Altersgrenze, auch nicht über Suche, Favoriten, Ähnliche, direkte ID

## Abnahme
- Tests grün; Negativtests für jeden Zugriffsweg

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
