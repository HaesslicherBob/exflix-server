# T02 Entwurf: Katalog-Schnittstelle und eigene Datenbank

- Abhängig von: T00
- Umfang (Schätzung, ungeprüft): M
- Funktionen/Bezug: A1, A2, A5, A7

## Lesen (nur das)
- jellyfin-netflix/recommender/models.py, present.py, library.py, catalog.py
- xtreamfilter/src/medienlotse/db.py, infos.py, bibliothek.py, web.py

## Schritte
1. Entscheiden und begründen: Medienlotse stellt dem Exflix-Server einen schreibgeschützten Katalog über HTTP bereit (`/intern/katalog?seit=...`, Token), Exflix hält eine eigene SQLite `exflix.db` (Empfehlung; kein gemeinsamer Dateizugriff wegen WAL und Kopplung)
2. Schema `exflix.db`: item, genre, person, version (Fassung), spur, bild, profil, nutzerdaten, favorit; FTS5 für Suche; Indizes für Filter
3. ID-Konzept: Exflix-IDs bleiben 32 Hex; Zuordnung alte Jellyfin-ID ↔ neue ID (nötig für Gesehen-Migration, T03)
4. Schnittstellenvertrag als `docs/KATALOG.md` mit Beispielantworten
5. Testdatensatz-Generator (Skript, wie im Messskript in `ergebnisse/`), damit spätere Sitzungen mit 350.000 Zeilen testen

## Abnahme
- `docs/KATALOG.md` + `schema.sql` + Generator committed; Markus hat den Entwurf gesehen

## Ergebnis
2026-12-18: `KATALOG.md` (3 Entscheidungen mit Empfehlung, Schnittstellenvertrag), `schema-katalog.sql`, `tests/test_schema_katalog.py` (lädt, idempotent, FTS5, Indizes, Eindeutigkeit). Generator: `ergebnisse/sqlite-lasttest.py`. Offen: Markus bestätigt Entscheidung 1 (HTTP statt gemeinsamer Datei).
