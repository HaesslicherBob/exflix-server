#!/usr/bin/env python3
import sys, json
sys.path.insert(0, "/home/hermes/projects/jellyfin-netflix")
from recommender.jellyfin import Jellyfin

jf = Jellyfin()
# markus
UID = "58d7e9077c5d4e46a21cfc32377eb5dc"

print("== markus recently_played (Movie,Series,Episode) ==")
for it in jf.recently_played(UID, 30):
    print(" -", it.get("Type"), "|", (it.get("Name") or it.get("SeriesName")),
          "| genres=", it.get("Genres"), "| seriesid=", (it.get("SeriesId") or "")[:8])

print("\n== markus resume ==")
for it in jf.resume(UID):
    print(" -", it.get("Type"), "|", (it.get("Name") or it.get("SeriesName")))

print("\n== markus favorites ==")
for it in jf.favorites(UID, 10):
    print(" -", it.get("Name"))

print("\n== Test Genres-Filter (Genre 'Krimi') ==")
d = jf.get(f"/Users/{UID}/Items", Genres="Krimi", Recursive="true",
           IncludeItemTypes="Movie,Series", SortBy="Random", Limit=3,
           Fields="Genres,ProviderIds")
for it in (d or {}).get("Items") or []:
    print(" -", it.get("Name"), "| genres=", it.get("Genres"))

print("\n== Test AnyProviderIdEquals (tmdb 33927) ==")
d = jf.get(f"/Users/{UID}/Items", Recursive="true", IncludeItemTypes="Movie,Series",
           AnyProviderIdEquals="tmdb.33927", Limit=3, Fields="ProviderIds")
for it in (d or {}).get("Items") or []:
    print(" -", it.get("Name"), "|", it.get("ProviderIds"))
