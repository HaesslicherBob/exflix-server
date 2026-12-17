#!/usr/bin/env python3
import sys
sys.path.insert(0, "/home/hermes/projects/jellyfin-netflix")
from recommender.jellyfin import Jellyfin
from recommender.indexer import Indexer

db = "/home/hermes/projects/jellyfin-netflix/data/index.db"
jf = Jellyfin()
idx = Indexer(jf, db)

last = [0]
def prog(n):
    if n - last[0] >= 3000:
        print(f"  ... {n} Items indexiert", flush=True)
        last[0] = n

r = idx.build(on_progress=prog)
print("Index fertig:", r)
print("Stats:", idx.stats())
