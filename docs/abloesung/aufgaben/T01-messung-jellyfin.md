# T01 Nutzung von Jellyfin messen (nur lesen)

- Abhängig von: -
- Umfang (Schätzung, ungeprüft): S
- Funktionen/Bezug: Entscheidet über T09, T16

## Lesen (nur das)
- Lastenheft Abschnitt „Offene Prüfungen“

## Schritte
1. Per `ssh pve`, nur lesend: Jellyfin-Aktivitätsprotokoll und Wiedergabeverlauf (API `/System/ActivityLog/Entries`, `/Sessions`, ggf. jellyfin.db mit `mode=ro`), Umwandlungsprotokolle in /var/log/jellyfin/ffmpeg*
2. Zählen: Wiedergaben gesamt, davon Video-Umwandlung, nur Ton-Umwandlung, Gerät/Client dazu, Zeitraum
3. Benutzer samt Altersgrenze, gesperrten Bibliotheken, Tags (Policy), Geräteliste, API-Schlüssel und wer sie nutzt
4. Prüfen: ist /dev/dri in CT 103, Hardwarebeschleunigung an? Welche Bibliotheken außer Filme2/Serien existieren? Wird Live-TV genutzt?
5. Mit ffprobe auf lokalen Dateien: wie viele Titel mit Dolby Vision, welches Profil (5, 7, 8)? Stichprobe, Anzahl nennen

## Abnahme
- Zahlen mit Zeitraum und Quelle in `ergebnisse/T01.md`; Lastenheft-Prüfliste abgehakt; nichts auf Server geändert

## Ergebnis
(leer, nach der Sitzung ausfüllen: Zahlen, Version, offene Punkte)
