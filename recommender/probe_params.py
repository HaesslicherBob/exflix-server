#!/usr/bin/env python3
import json, urllib.request
url = "http://192.168.1.101:8096/api-docs/openapi.json"
with urllib.request.urlopen(url, timeout=30) as r:
    spec = json.load(r)
op = (spec["paths"].get("/Items") or {}).get("get", {})
names = sorted(p.get("name") for p in op.get("parameters", []))
print("\n".join(names))
