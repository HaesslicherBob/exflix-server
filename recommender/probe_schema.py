#!/usr/bin/env python3
import sqlite3
con = sqlite3.connect("file:/var/lib/jellyfin/data/jellyfin.db?mode=ro", uri=True)

# Tabellen auflisten
tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
print("Tabellen:", len(tabs))
for t in tabs:
    if any(k in t.lower() for k in ("item", "provider", "genre", "image", "mediastream", "userdata")):
        print("  ", t)

print("\n== BaseItems Spalten ==")
try:
    cols = [r[1] for r in con.execute("PRAGMA table_info(BaseItems)")]
    print(cols)
except Exception as e:
    print("ERR", e)

print("\n== BaseItemProviders Spalten ==")
try:
    cols = [r[1] for r in con.execute("PRAGMA table_info(BaseItemProviders)")]
    print(cols)
except Exception as e:
    print("ERR", e)

# Genre-Tabelle?
for t in tabs:
    if "genre" in t.lower() or "value" in t.lower():
        try:
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
            print(f"\n== {t} Spalten ==", cols)
        except Exception:
            pass

# Beispiel: ein Film mit ProviderIds + Genres
print("\n== Beispiel Film ==")
r = con.execute("SELECT Id, Name, Type, ProductionYear, Genres FROM BaseItems WHERE Type='Movie' AND Genres IS NOT NULL AND Genres != '' LIMIT 3").fetchall()
for x in r:
    print("  ", x)

print("\n== BaseItemProviders Beispiel (Tmdb) ==")
r = con.execute("SELECT ItemId, ProviderId, ProviderValue FROM BaseItemProviders WHERE ProviderId='Tmdb' LIMIT 3").fetchall()
for x in r:
    print("  ", x)

print("\n== Zaehlung Movies/Series ==")
for t in ("Movie", "Series"):
    print("  ", t, con.execute("SELECT COUNT(*) FROM BaseItems WHERE Type=?", (t,)).fetchone()[0])
con.close()
