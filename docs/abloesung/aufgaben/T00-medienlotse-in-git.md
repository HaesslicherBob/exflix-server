# T00 Medienlotse in Git bringen

- Abhängig von: -
- Umfang (Schätzung, ungeprüft): S
- Funktionen/Bezug: Lastenheft: Risiko Einzelentwickler

## Lesen (nur das)
- xtreamfilter/src (ohne .venv, daten, __pycache__)
- xtreamfilter/KONZEPT.md, ALTERNATIVEN.md, analyse/BERICHT.md

## Schritte
1. Privates Repo `HaesslicherBob/medienlotse` anlegen (Markus gibt Freigabe), `.gitignore` für .venv, daten, Schlüssel
2. src, Tests, KONZEPT.md, ALTERNATIVEN.md, Einrichtungs-README hineinlegen; analyse/ nur BERICHT.md, keine Zugangsdaten (vorher mit grep nach Passwörtern, Tokens, Anbieteradressen prüfen)
3. Tests laufen lassen (`pytest`)
4. KONTEXT.md und diese Pläne ins Repo `docs/ablösung/` spiegeln

## Abnahme
- Repo vorhanden, Tests grün, keine Zugangsdaten im Verlauf (Prüfbefehl im Ergebnis nennen)

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)

Repo: https://github.com/HaesslicherBob/medienlotse (privat, 44 Dateien, 52 Tests grün in 127 s). Ausgeschlossen: analyse/ct103, ct108, referenz, backup, Nutzerdaten-JSON. Lokal: /home/markus/Dokumente/Claude/medienlotse.
