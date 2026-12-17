#!/usr/bin/env python3
import sqlite3
con = sqlite3.connect("file:/var/lib/jellyfin/data/jellyfin.db?mode=ro", uri=True)

print("== UserData Spalten ==")
print("  ", [r[1] for r in con.execute("PRAGMA table_info(UserData)")])

print("\n== UserData gesamt / mit Aktivitaet ==")
print("  gesamt:", con.execute("SELECT COUNT(*) FROM UserData").fetchone()[0])
print("  Played=1:", con.execute("SELECT COUNT(*) FROM UserData WHERE Played=1").fetchone()[0])
print("  PlayCount>0:", con.execute("SELECT COUNT(*) FROM UserData WHERE PlayCount>0").fetchone()[0])
print("  LastPlayedDate not null:", con.execute("SELECT COUNT(*) FROM UserData WHERE LastPlayedDate IS NOT NULL").fetchone()[0])
print("  PlaybackPositionTicks>0 (mittendrin):", con.execute("SELECT COUNT(*) FROM UserData WHERE PlaybackPositionTicks>0").fetchone()[0])

print("\n== Je UserId: Played / PlayCount>0 / mittendrin ==")
for r in con.execute("SELECT UserId, COUNT(*), SUM(CASE WHEN Played=1 THEN 1 ELSE 0 END), SUM(CASE WHEN PlayCount>0 THEN 1 ELSE 0 END), SUM(CASE WHEN PlaybackPositionTicks>0 THEN 1 ELSE 0 END) FROM UserData GROUP BY UserId"):
    print("  ", r)
con.close()
