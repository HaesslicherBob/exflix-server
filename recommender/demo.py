#!/usr/bin/env python3
"""Demo/Test: baut den Service, fuellt den Cache, gibt die Zeilen je Profil aus."""
import sys, time
sys.path.insert(0, "/home/hermes/projects/jellyfin-netflix")

from recommender.jellyfin import Jellyfin
from recommender.index import Index
from recommender.tmdb import Tmdb
from recommender.service import Service
from recommender import config

jf = Jellyfin()
idx = Index(config.INDEX_PATH).load()
tmdb = Tmdb(config.TMDB_API_KEY, config.TMDB_LANGUAGE)
print("Index:", idx.stats(), "| TMDB aktiv:", tmdb.enabled, flush=True)

svc = Service(jf, idx, tmdb, refresh_interval=3600)

t = time.time()
svc.refresh_all()
print(f"Refresh fertig in {time.time()-t:.1f}s", flush=True)
print("Status:", svc.status(), flush=True)

for name, uid in [(u["Name"], u["Id"]) for u in jf.users()]:
    rows = svc.get_rows(uid)
    print("\n" + "=" * 60)
    print(f"PROFIL: {name}")
    print("=" * 60)
    for r in rows:
        if "generated_at" in r:
            print(f"\n[generiert um {r['generated_at']}]")
            continue
        extra = f"  (basierend auf: {', '.join(r['based_on'][:4])})" if "based_on" in r else ""
        print(f"\n== {r['title']}  ({len(r['items'])} Titel){extra} ==")
        for it in r["items"][:5]:
            g = ",".join(it.get("genres") or [])[:30]
            print(f"   - {it.get('name') or it.get('series_name')}  [tmdb={it.get('tmdb')}, {g}]")
