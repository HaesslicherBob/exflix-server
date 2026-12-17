#!/usr/bin/env python3
import sys, json
sys.path.insert(0, "/home/hermes/projects/jellyfin-netflix")
from recommender.jellyfin import Jellyfin

jf = Jellyfin()
UID = "58d7e9077c5d4e46a21cfc32377eb5dc"  # markus

def cnt(label, **kw):
    d = jf.get(f"/Users/{UID}/Items", **kw)
    items = (d or {}).get("Items") or []
    total = (d or {}).get("TotalRecordCount")
    print(f"{label}: {len(items)} Items (TotalRecordCount={total})", flush=True)
    for it in items[:4]:
        print("    -", it.get("Type"), "|", (it.get("Name") or it.get("SeriesName")))
    return items

print("A) Filters=IsPlayed, no sort, Limit 30")
cnt("A", Filters="IsPlayed", Recursive="true", Limit=30, IncludeItemTypes="Movie,Series,Episode")

print("\nB) Filters=IsPlayed, SortBy=DatePlayed desc, Limit 30")
cnt("B", Filters="IsPlayed", Recursive="true", SortBy="DatePlayed", SortOrder="Descending", Limit=30, IncludeItemTypes="Movie,Series,Episode")

print("\nC) Filters=IsPlayed, SortBy=PlayCount desc, Limit 30")
cnt("C", Filters="IsPlayed", Recursive="true", SortBy="PlayCount", SortOrder="Descending", Limit=30, IncludeItemTypes="Movie,Series,Episode")

print("\nD) nur Episodes played, no sort")
cnt("D", Filters="IsPlayed", Recursive="true", Limit=30, IncludeItemTypes="Episode")

print("\nE) EnableTotalRecordCount with IsPlayed")
d = jf.get(f"/Users/{UID}/Items", Filters="IsPlayed", Recursive="true", Limit=5, EnableTotalRecordCount="true")
print("   TotalRecordCount:", (d or {}).get("TotalRecordCount"))
