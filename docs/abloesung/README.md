# Arbeitsplan: Jellyfin durch Exflix + Medienlotse ablösen

Stand 2026-12-18. Grundlage: Lastenheft https://claude.ai/artifact/T7UCiQqiYzJjMDq44hAQmZ (Funktionen A1-D11).
Jede Aufgabe in `aufgaben/` ist so geschnitten, dass sie in **einer Sitzung** mit frischem Kontext lösbar ist.

## Regeln für jede Sitzung
1. Zuerst `KONTEXT.md` und nur die in der Aufgabe unter „Lesen“ genannten Dateien lesen. Nicht das ganze Repo.
2. Nur Gemessenes und Gelesenes als Fakt schreiben, alles andere als „ungeprüft“ kennzeichnen (Markus legt darauf Wert).
3. Am Ende: Tests grün, Version erhöhen, Ergebnis in `STATUS.md` (eine Zeile) und im Aufgabenblatt unter „Ergebnis“ festhalten.
4. Jellyfin wird bis T14 nur gelesen oder zusätzlich beschrieben, nie umgebaut. Jeder Schritt ist per Schalter umkehrbar.
5. Befehle für Markus: immer sagen, wo sie laufen (Desktop, Proxmox-Host, in CT 106).

## Reihenfolge und Abhängigkeiten
```
T00 Git für Medienlotse ──┐
T01 Messung (nur lesen) ──┼─► T02 Entwurf Katalog ─► T03 Nutzerdaten ─┐
                          │                         T04 Katalogsync ─┼─► T06 Suche/Filter/Start ─┐
                          │                         T05 Metadaten/Bilder ┘                          │
                          ├─► T07 Wiedergabe + Spuren ─► T08 Untertitel ─► T09 Ton/Browser/DV ──────┼─► T13 Parallelbetrieb ─► T14 Abschalten
                          └─► T10 Profile, PIN, Login ─────────────────────────────────────────────┘
T11 Qualitätsmerkmale (nach T04) · T12 Betrieb (jederzeit) · T15/T16 später
```
Parallel möglich: T00 + T01; T03 + T04 + T05 (nach T02); T07 + T10.

## Aufgaben
Siehe `STATUS.md` für den Stand. Je Aufgabe etwa eine Sitzung, `M`/`L` kann zwei brauchen.
