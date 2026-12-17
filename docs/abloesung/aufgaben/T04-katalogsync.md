# T04 Katalog aus Medienlotse synchronisieren, Quellenschalter

- Abhängig von: T02
- Umfang (Schätzung, ungeprüft): L
- Funktionen/Bezug: A1, A2, A5, A7, A8

## Lesen (nur das)
- docs/KATALOG.md, schema.sql (T02)
- xtreamfilter/src/medienlotse/web.py (neue Route), db.py

## Schritte
1. Medienlotse: Route `/intern/katalog` mit Änderungsstand (Titel, Serien, Folgen, Fassungen mit Quelle und Dateipfad/STRM-Kennung, NAS-Zustand)
2. Exflix: Sync-Dienst, inkrementell, schreibt exflix.db; Voll-Sync und Prüfsumme je Titel
3. Schalter `KATALOG=jellyfin|eigen|vergleich`; Vergleichsmodus schreibt Abweichungen in `/api/v1/intern/vergleich`
4. Fassungen aus Medienlotse statt Jellyfin `MediaSources`; NAS-Zustand direkt vom Medienlotse (ersetzt Platzhalter-Prüfung)

## Abnahme
- Vollsync mit echten Daten: Dauer, Titelzahl, Abweichungsliste nach Jellyfin (Zahlen nennen)

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
