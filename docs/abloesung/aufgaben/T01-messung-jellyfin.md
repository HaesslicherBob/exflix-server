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
2026-12-18, aus dem Thread „Jellyfin-Nutzung messen“ (nur gelesen, Hermes-Container; die Zahlen habe ich nicht selbst erhoben):
- 254 Wiedergabe-Starts seit 29.10., davon 159 auf der Nokia-Box und 55 im Chrome-Desktop. Je Wiedergabe ist die Methode nicht auswertbar, weil das Playback-Reporting-Plugin aus ist.
- ffmpeg-Logs der letzten 3 Tage: 35 DirectStream (Video kopiert, Ton nach AAC), 19 Remux, 11 Transcode, davon 2 mit h264_vaapi (Hardwarebeschleunigung wird also zumindest manchmal genutzt).
- Alle 4 Nutzer sind Administratoren, nur Amelie hat eine Altersgrenze (FSK 14). Ein echtes Kinderprofil gibt es nicht.
- Dolby Vision nicht messbar: 297 von 300 Filmen sind .strm ohne Streaminfo.
Folgerung (ungeprüft): Ton-Umwandlung mit kopiertem Video deckt die Mehrheit ab; 11 echte Transcodes in 3 Tagen zeigen, dass Video-Umwandlung nicht ganz entfällt. Ursachen der 11 sind offen. Vorschlag: DV-Messung per ffprobe im Medienlotse (braucht Markus' Okay, belegt IPTV-Verbindungen).
