#!/usr/bin/env python3
import sqlite3
con = sqlite3.connect("file:/var/lib/jellyfin/data/jellyfin.db?mode=ro", uri=True)

print("== Distinct Type-Werte ==")
for r in con.execute("SELECT Type, COUNT(*) FROM BaseItems GROUP BY Type ORDER BY 2 DESC LIMIT 20"):
    print("  ", r)

print("\n== IsMovie/IsSeries Zaehlung ==")
print("  IsMovie=1:", con.execute("SELECT COUNT(*) FROM BaseItems WHERE IsMovie=1").fetchone()[0])
print("  IsSeries=1:", con.execute("SELECT COUNT(*) FROM BaseItems WHERE IsSeries=1").fetchone()[0])

print("\n== Beispiel Film (IsMovie=1) mit Genres ==")
for r in con.execute("SELECT Name, ProductionYear, Genres, Id FROM BaseItems WHERE IsMovie=1 AND Genres IS NOT NULL AND Genres != '' LIMIT 3"):
    print("  ", r)

print("\n== Beispiel Genres-Format (roh) ==")
for r in con.execute("SELECT Genres FROM BaseItems WHERE IsMovie=1 AND Genres IS NOT NULL AND Genres != '' LIMIT 2"):
    print("  repr:", repr(r[0]))

print("\n== ProviderId-Werte (distinct) ==")
for r in con.execute("SELECT ProviderId, COUNT(*) FROM BaseItemProviders GROUP BY ProviderId ORDER BY 2 DESC"):
    print("  ", r)

# Image-Tags: BaseItemImageInfos
print("\n== BaseItemImageInfos Spalten ==")
try:
    print("  ", [r[1] for r in con.execute("PRAGMA table_info(BaseItemImageInfos)")])
except Exception as e:
    print("ERR", e)
con.close()
