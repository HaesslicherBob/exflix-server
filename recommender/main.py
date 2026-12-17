"""FastAPI-Server: bedient die Netflix-Zeilen aus dem Cache.

Endpoints:
  GET /healthz                 -> Liveness
  GET /api/status              -> Cache-/Index-Status
  GET /api/rows?userId=...     -> Netflix-Zeilen fuer ein Profil
  GET /api/users               -> Profile (fuer Profilauswahl der App)
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse

from . import config
from .index import Index
from .jellyfin import Jellyfin
from .service import Service
from .tmdb import Tmdb

app = FastAPI(title="jellyfin-netflix recommender", version="0.1.0")


@app.get("/", include_in_schema=False)
def index() -> HTMLResponse:
    return HTMLResponse("""<!doctype html><html lang="de"><head><meta charset="utf-8">
<title>Jellyfin-Netflix Empfehlungs-Service</title>
<style>
body{font-family:system-ui,sans-serif;background:#141414;color:#e5e5e5;
     max-width:640px;margin:3rem auto;padding:0 1rem;line-height:1.6}
h1{color:#e50914}code{background:#222;padding:2px 6px;border-radius:4px}
a{color:#4da3ff}table{border-collapse:collapse;width:100%}
td,th{border:1px solid #333;padding:8px 12px;text-align:left}
th{color:#fff}
</style></head><body>
<h1>Jellyfin-Netflix</h1>
<p>Empfehlungs-Service (Phase 1). Dies ist eine JSON-API für die TV-App —
keine Web-Oberfläche.</p>
<table>
<tr><th>Endpunkt</th><th>Beschreibung</th></tr>
<tr><td><code>GET /healthz</code></td><td>Liveness</td></tr>
<tr><td><code>GET /api/status</code></td><td>Index-/Cache-Status</td></tr>
<tr><td><code>GET /api/users</code></td><td>Profile</td></tr>
<tr><td><code>GET /api/rows?userId=…</code></td><td>Netflix-Zeilen</td></tr>
</table>
<p>Interaktive API-Doku: <a href="/docs">/docs</a></p>
</body></html>""")

jf = Jellyfin(config.JELLYFIN_URL, config.JELLYFIN_API_KEY or None)
index = Index(config.INDEX_PATH).load()
tmdb = Tmdb(config.TMDB_API_KEY, config.TMDB_LANGUAGE)
svc = Service(jf, index, tmdb, refresh_interval=config.REFRESH_INTERVAL)


@app.on_event("startup")
def _startup() -> None:
    svc.start()


@app.on_event("shutdown")
def _shutdown() -> None:
    svc.stop()


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/api/status")
def status() -> dict:
    return {"index": index.stats(), "service": svc.status(), "tmdb": tmdb.enabled}


@app.get("/api/users")
def users() -> list[dict]:
    return [{"id": u["Id"], "name": u["Name"]} for u in jf.users()]


@app.get("/api/rows")
def rows(userId: str = Query(..., description="Jellyfin-Benutzer-ID (Profil)")) -> JSONResponse:
    data = svc.get_rows(userId)
    if data is None:
        raise HTTPException(status_code=404, detail="Unbekanntes Profil (userId)")
    for row in data:
        if "items" in row:
            row["items"] = [_with_images(i) for i in row["items"]]
    return JSONResponse(data)


@app.get("/api/play")
def play(id: str = Query(..., description="Jellyfin-Item-ID"),
         userId: str = Query(..., description="Jellyfin-Benutzer-ID")) -> JSONResponse:
    """Direkter Stream-URL fuer ein Item (Movie direkt, Serie -> naechste Episode)."""
    item = index.by_id.get(id)
    if not item:
        raise HTTPException(status_code=404, detail="Unbekanntes Item")
    if item.get("type") == "Movie":
        stream_id, name = id, item.get("name")
    else:  # Series -> naechste/erste Episode
        ep = jf.next_up(userId, id) or jf.episodes(id, 1)
        if not ep:
            raise HTTPException(status_code=404, detail="Keine Episode gefunden")
        stream_id = ep[0]["Id"]
        name = (ep[0].get("SeriesName") or item.get("name")) + \
               " – " + (ep[0].get("Name") or "Episode")
    return JSONResponse({
        "item_id": stream_id,
        "name": name,
        "stream_url": jf.stream_url(stream_id),
    })


def _with_images(item: dict) -> dict:
    iid = item.get("id")
    out = dict(item)
    if iid:
        out["image_url"] = jf.image_url(iid, "Primary", 400)
        out["backdrop_url"] = jf.image_url(iid, "Backdrop", 1280)
    return out
