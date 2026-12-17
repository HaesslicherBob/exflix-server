#!/usr/bin/env python3
import json, urllib.request
url = "http://192.168.1.101:8096/api-docs/openapi.json"
with urllib.request.urlopen(url, timeout=30) as r:
    spec = json.load(r)
# /Items endpoint params mit "Provider" im Namen
paths = spec.get("paths", {})
for method in ("get",):
    op = (paths.get("/Items") or {}).get(method, {})
    params = op.get("parameters", [])
    hits = [p.get("name") for p in params if "rovider" in (p.get("name") or "")]
    print("Params mit 'Provider' im Namen:", hits)
    # auch alle param namen die 'Equals' oder 'Id' enthalten
    hits2 = [p.get("name") for p in params if any(k in (p.get("name") or "") for k in ("Equals", "HasQuery", "ExternalId"))]
    print("Weitere Treffer:", hits2)
    print("Gesamtparamzahl /Items:", len(params))
