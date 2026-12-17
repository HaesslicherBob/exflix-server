# T06 Suche, Filter, Startseite, Weiterschauen auf eigener DB

- Abhängig von: T03, T04
- Umfang (Schätzung, ungeprüft): L
- Funktionen/Bezug: C4, C6, C7, C8, C9

## Lesen (nur das)
- jellyfin-netflix/recommender/library.py, recommender.py, service.py, API.md (Option-/Filter-Modell)

## Schritte
1. Alle `/library`-Filter und Sortierungen als SQL; Modell `LibraryOptions` bleibt
2. Suche mit FTS5 (Umlaute, Präfix, Originaltitel, Besetzung)
3. Startseitenzeilen und Weiterschauen aus eigener DB; Empfehlungen aus TMDB + Genregewichtung
4. Antwortzeiten messen und mit Jellyfin-Weg vergleichen

## Abnahme
- API-Tests grün; Antwortzeiten (Median, p95) für 10 typische Abfragen in `ergebnisse/T06.md`

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
