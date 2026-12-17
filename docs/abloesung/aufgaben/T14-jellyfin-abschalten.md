# T14 Jellyfin abschalten

- Abhängig von: T13
- Umfang (Schätzung, ungeprüft): S
- Funktionen/Bezug: -

## Lesen (nur das)
- T13-Ergebnis

## Schritte
1. Letzter vzdump von CT 103 als geschützt markieren, Jellyfin-Container stoppen (nicht löschen)
2. Port 8096 aus Caddy/Einträgen entfernen, HA-Integrationen prüfen
3. Nach vier Wochen ohne Bedarf: CT 103 löschen (Markus bestätigt)

## Abnahme
- Alles läuft ohne CT 103; Rückweg geprobt (CT starten, Schalter `jellyfin`)

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
