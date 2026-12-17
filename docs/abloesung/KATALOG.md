# Katalog und eigene Datenbank (T02, Entwurf)

Stand 2026-12-18. Entwurf, noch nicht umgesetzt. Entscheidungen sind als „Empfehlung“ markiert; Markus entscheidet im PR.

## Entscheidung 1: Wie kommt der Katalog zu Exflix?
**Empfehlung:** Der Medienlotse bietet eine schreibgeschützte HTTP-Schnittstelle `GET /intern/katalog?seit=<Zähler>` (Token im Header, nur im Heimnetz). Exflix hält eine **eigene** SQLite `exflix.db` und gleicht sie ab.

| Weg | Vorteil | Nachteil |
|---|---|---|
| HTTP-Schnittstelle (Empfehlung) | klarer Vertrag, beide Dienste einzeln testbar und aktualisierbar, keine Dateisperren | Sync-Code nötig |
| Medienlotse-DB direkt lesen | kein Sync | gemeinsame Datei zwischen zwei Containern; WAL braucht Schreibzugriff auf `-shm`; jede Schemaänderung bricht Exflix (ungeprüft, ob es hier Probleme gäbe, aber das Risiko ist unnötig) |
| Eigener Scan der Dateien in Exflix | unabhängig | doppelte Arbeit zum Medienlotse |

## Entscheidung 2: Schema
`schema-katalog.sql` (getestet: lädt, Indizes, Suche). Tabellen: `titel` (Film, Serie, Folge), `genre`, `person`/`besetzung`, `fassung`, `spur`, `bild`, `suche` (FTS5), `sync`. Nutzerdaten (`profil`, `nutzerdaten`, `favorit`) liegen schon in `recommender/store.py` (T03).
- Fassung: `art=datei` mit Pfad oder `art=strm` mit Medienlotse-Kennung. Merkmale (Auflösung, HDR, Dolby-Vision-Profil) sind nullbar, bis sie bekannt sind (lernen beim Abspielen, T07/T11).
- `online` je Fassung: der Medienlotse kennt den NAS-Zustand und meldet ihn mit.

## Entscheidung 3: IDs
Exflix-IDs bleiben 32 Hex. Der Medienlotse vergibt stabile IDs je Titel (Empfehlung: abgeleitet aus Art + TMDB-ID bzw. Serie + Staffel + Folge, damit sie nach einer Neuanlage gleich bleiben). `alt_id` speichert die frühere Jellyfin-ID, damit Stände übernommen werden können.

## Schnittstellenvertrag (Entwurf)
```
GET /intern/katalog?seit=0&limit=2000      Header: Authorization: Bearer <Token>
{ "zaehler": 18342, "weiter": true,
  "titel":  [ {"id","art","serie","staffel","folge","name","original","jahr","laufzeit_ms","beschreibung",
               "tmdb","imdb","freigabe","freigabe_alter","bewertung","hinzugefuegt","genres":[],"besetzung":[...],
               "bilder":{"poster":"...","hintergrund":"...","logo":null},
               "fassungen":[{"id","quelle","bezeichnung","art","online","spuren":[...]}]} ],
  "entfernt": ["<id>", ...] }
```
Der Zähler steigt bei jeder Änderung; Exflix merkt sich den letzten Wert in `sync`. Vollsync = `seit=0`.

## Messung (synthetisch, nicht CT 106)
`ergebnisse/sqlite-lasttest.py` mit 352.500 Zeilen: typische Abfragen 0,01–3,1 ms.
