#!/usr/bin/env python3
"""Schneller Index-Builder: liest Movies+Series direkt aus jellyfin.db.

Laeuft im Jellyfin-CT (hat DB-Zugriff). Gibt ein kompaktes JSON auf stdout:
{"generated_at": ..., "items": [{id,name,type,year,genres,tmdb,imdb}, ...]}
"""
import json
import sqlite3
from datetime import datetime, timezone

DB = "file:/var/lib/jellyfin/data/jellyfin.db?mode=ro"
MOVIE = "MediaBrowser.Controller.Entities.Movies.Movie"
SERIES = "MediaBrowser.Controller.Entities.TV.Series"

con = sqlite3.connect(DB, uri=True)
con.row_factory = sqlite3.Row

rows = con.execute(
    f"""
    SELECT b.Id, b.Name, b.Type, b.ProductionYear, b.Genres,
           b.DateCreated, b.SeriesName,
           (SELECT ProviderValue FROM BaseItemProviders p
             WHERE p.ItemId=b.Id AND p.ProviderId='Tmdb' LIMIT 1) AS tmdb,
           (SELECT ProviderValue FROM BaseItemProviders p
             WHERE p.ItemId=b.Id AND p.ProviderId='Imdb' LIMIT 1) AS imdb
    FROM BaseItems b
    WHERE b.Type IN (?, ?)
    """,
    (MOVIE, SERIES),
).fetchall()

items = []
for r in rows:
    items.append({
        "id": r["Id"],
        "name": r["Name"],
        "type": "Movie" if r["Type"] == MOVIE else "Series",
        "year": r["ProductionYear"],
        "genres": (r["Genres"] or ""),
        "tmdb": r["tmdb"],
        "imdb": r["imdb"],
        "date_created": (r["DateCreated"] or "")[:19],
    })

out = {"generated_at": datetime.now(timezone.utc).isoformat(), "items": items}
print(json.dumps(out, ensure_ascii=False))
