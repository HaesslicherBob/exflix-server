# Kontext (für jede Sitzung zuerst lesen)
Quellen: PC `/home/markus/Dokumente/Claude/`: `jellyfin-netflix` (= Repo exflix-server, FastAPI, API.md, SCREENS.md), `exflix-tv` (Compose-App), `xtreamfilter/src` (= Medienlotse, noch nicht in Git, siehe T00).
Läuft auf CT 106 (192.168.1.110): Exflix :8090 (Version 0.5.2), Medienlotse :8099. Jellyfin CT 103 (192.168.1.101:8096). NAS-Wächter läuft auf dem Proxmox-Host. Zugriff auf Server per `ssh pve` vom PC.
## Fakten (gelesen oder gemessen, Stand 17.12.)
- Exflix fragt Jellyfin für Katalog, Bilder, Nutzerdaten, Suche, Umwandlung; Logik nur im Backend; kein Login.
- Medienlotse hat SQLite (Tabellen titel, eintraege, ziele, infos, quellen, downloads, live) und schreibt STRM, NFO, Bilder; Streaming für STRM mit Range und Ausweichanbieter; ffmpeg nur für Live und DVD.
- Je IPTV-Konto nur eine Verbindung: Prüfen, Abspielen, Download blockieren sich.
- Gerät: Nokia Streaming Box 8010 spielt laut Markus alles außer Dolby Vision (nicht von uns gemessen). Browser am Desktop: nur Ton problematisch (Angabe Markus).
- Cross-Source-Merge-Plugin wird nicht mehr gebraucht (Markus 17.12.). Nutzer: markus, Luke, Amelie, organizer.
- Jellyfin-Quellcode ist GPL 2.0. Als Vorlage lesen, nichts kopieren; Verhalten in eigenen Worten festhalten.
- Messung (Cloud-Container, synthetisch): SQLite mit 352.500 Zeilen (24.000 Filme, 7.300 Serien, 321.200 Folgen), 33 MB: typische Abfragen 0,01 bis 3,1 ms. Echte Daten auf CT 106 noch nicht gemessen.
- Bildverkleinerung Pillow 1000x1500 auf 400 breit: 15 ms je Bild auf einem Kern (Cloud-Container; CT 106 ungemessen).
