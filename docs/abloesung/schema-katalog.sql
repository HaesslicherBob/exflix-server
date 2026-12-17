-- Katalog von Exflix (Entwurf T02). Wird aus dem Medienlotse gefüllt, Nutzerdaten liegen in store.py (T03).
-- IDs: 32 Hex, klein, wie bisher. `alt_id` hält die frühere Jellyfin-ID für die Übernahme der Gesehen-Stände.
CREATE TABLE IF NOT EXISTS titel(
  id TEXT PRIMARY KEY, art TEXT NOT NULL CHECK(art IN ('film','serie','folge')),
  serie TEXT REFERENCES titel(id), staffel INTEGER, folge INTEGER,
  name TEXT NOT NULL, original TEXT, jahr INTEGER, laufzeit_ms INTEGER, beschreibung TEXT, slogan TEXT,
  tmdb INTEGER, imdb TEXT, freigabe TEXT, freigabe_alter INTEGER, bewertung REAL,
  hinzugefuegt TEXT, geaendert TEXT, alt_id TEXT);
CREATE INDEX IF NOT EXISTS t_art_neu ON titel(art, hinzugefuegt DESC);
CREATE INDEX IF NOT EXISTS t_art_name ON titel(art, name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS t_art_jahr ON titel(art, jahr);
CREATE INDEX IF NOT EXISTS t_folgen ON titel(serie, staffel, folge);
CREATE UNIQUE INDEX IF NOT EXISTS t_tmdb ON titel(art, tmdb) WHERE tmdb IS NOT NULL AND art<>'folge';
CREATE INDEX IF NOT EXISTS t_alt ON titel(alt_id);
CREATE TABLE IF NOT EXISTS genre(titel TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(name, titel)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS person(id INTEGER PRIMARY KEY, name TEXT NOT NULL, tmdb INTEGER);
CREATE TABLE IF NOT EXISTS besetzung(titel TEXT NOT NULL, person INTEGER NOT NULL, rolle TEXT, art TEXT, rang INTEGER, PRIMARY KEY(titel, person, art));
CREATE TABLE IF NOT EXISTS fassung(
  id TEXT PRIMARY KEY, titel TEXT NOT NULL REFERENCES titel(id), quelle TEXT NOT NULL, bezeichnung TEXT,
  art TEXT NOT NULL CHECK(art IN ('datei','strm')), pfad TEXT, lotse_id TEXT,
  container TEXT, breite INTEGER, hoehe INTEGER, hdr TEXT, dv_profil INTEGER, bitrate INTEGER, groesse INTEGER,
  online INTEGER NOT NULL DEFAULT 1, geprueft TEXT);
CREATE INDEX IF NOT EXISTS f_titel ON fassung(titel);
CREATE TABLE IF NOT EXISTS spur(
  fassung TEXT NOT NULL REFERENCES fassung(id), nr INTEGER NOT NULL, art TEXT NOT NULL CHECK(art IN ('video','ton','text','bild')),
  codec TEXT, sprache TEXT, kanaele INTEGER, titel TEXT, standard INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(fassung, nr)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS bild(titel TEXT NOT NULL, art TEXT NOT NULL, datei TEXT NOT NULL, PRIMARY KEY(titel, art)) WITHOUT ROWID;
CREATE VIRTUAL TABLE IF NOT EXISTS suche USING fts5(name, original, personen, tokenize='unicode61 remove_diacritics 2', prefix='2 3');
CREATE TABLE IF NOT EXISTS sync(schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL);
