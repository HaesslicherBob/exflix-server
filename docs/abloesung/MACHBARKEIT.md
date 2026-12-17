# Machbarkeitsprüfung (2026-12-18)
| Punkt | Befund | Quelle / Stand |
|---|---|---|
| Große Bibliothek in SQLite (24.000 Filme, 7.300 Serien, 321.200 Folgen) | Genre-/Jahr-Filter, Sortierung, Suche (FTS5), Weiterschauen: 0,01 bis 3,1 ms je Abfrage, DB 33 MB. Synthetische Daten, Cloud-Container, nicht CT 106. Machbar; echte Daten ungeprüft. | gemessen, `ergebnisse/sqlite-lasttest.py` |
| Jellyfin-Vergleich | Test auf PC mit 1.129 STRM: 8 s ohne Dienste bis 528 s mit TheMovieDb; Sortieren der ganzen Bibliothek 12–18 s (Angabe README) | gemessen/gelesen, ALTERNATIVEN.md |
| Bilder skalieren | Pillow 1000x1500 → 400 breit: 15,2 ms je Bild (Cloud-Container). Bei 24.800 Postern einmalig vorab etwa 6 Minuten auf einem Kern, Rechnung. Machbar. | gemessen, Hochrechnung |
| ffmpeg/ffprobe | im Cloud-Container vorhanden; auf CT 106 ungeprüft | gemessen (Container) |
| Ton umwandeln für Browser | Mit `-c:v copy` kaum CPU zu erwarten. Machbar, nicht getestet. | ungeprüft |
| Video umwandeln | Laut Markus nicht nötig (Box spielt alles außer Dolby Vision, Browser nur Ton). Wird erst gebaut, wenn T01 es anders zeigt. | Angabe Markus |
| Dolby Vision auf der Box | Fassungswahl kann ausweichen, sofern Zweitfassung existiert. Anteil und Profile ungemessen. | ungeprüft (T01) |
| Spurinformationen bei STRM | Lernen beim ersten Abspielen über die App statt Vorabprüfung, schont die einzige IPTV-Verbindung. Entwurf, nicht gebaut. | Vorschlag |
| Medienlotse als Katalogquelle | Tabellen für Titel, Fassungen, Infos vorhanden; HTTP-Schnittstelle fehlt noch. | gelesen |
| Kindersicherung | Machbar mit Freigabe je Titel plus PIN/Token; heute offen. Freigaben in TMDB-Daten ungeprüft. | gelesen / ungeprüft |
| Smartphone-App | Gleiche API, Compose und Media3 wiederverwendbar; Hochformat-UI neu. | Einschätzung |
| Jellyfin-Code übernehmen | C# vs. Python, GPL 2.0. Nur als Vorlage. | gelesen |
| Cross-Source-Merge | Entfällt laut Markus; Medienlotse führt Quellen zusammen. | Angabe Markus, gelesen |
