#!/usr/bin/env python3
import sqlite3
con = sqlite3.connect("file:/var/lib/jellyfin/data/jellyfin.db?mode=ro", uri=True)

# markus
UID = "58D7E907-7C5D-4E46-A21C-FC32377EB5DC"

# Wie viele Played-UserData-Zeilen zeigen noch auf existierende BaseItems?
q = """
SELECT
  (SELECT COUNT(*) FROM UserData u WHERE u.UserId=? AND u.Played=1) AS played_total,
  (SELECT COUNT(*) FROM UserData u JOIN BaseItems b ON b.Id=u.ItemId
    WHERE u.UserId=? AND u.Played=1) AS played_joined,
  (SELECT COUNT(*) FROM UserData u LEFT JOIN BaseItems b ON b.Id=u.ItemId
    WHERE u.UserId=? AND u.Played=1 AND b.Id IS NULL) AS played_orphan
"""
print("markus played: total / (noch existierend) / (verwaist):")
for r in con.execute(q, (UID, UID, UID)):
    print("  ", r)

# Typ-Verteilung der noch existierenden played Items
print("\nTypen der noch existierenden played Items (markus):")
q2 = """
SELECT b.Type, COUNT(*)
FROM UserData u JOIN BaseItems b ON b.Id=u.ItemId
WHERE u.UserId=? AND u.Played=1
GROUP BY b.Type ORDER BY 2 DESC
"""
for r in con.execute(q2, (UID,)):
    print("  ", r)
con.close()
