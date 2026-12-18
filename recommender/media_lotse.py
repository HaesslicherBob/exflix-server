"""Bilder (und später Videos) des Medienlotsen für die Oberfläche; Gegenstück zu media.py bei Jellyfin.

Der Schlüssel zum Medienlotsen bleibt im Backend und geht nur als Kopf dorthin. Wiedergabe-Pfade (Datei, HLS, Untertitel)
folgen mit A07 und antworten bis dahin mit 501.
"""
from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from typing import Literal

from .lotse import Lotse
from .media import item_id


def build_router(lotse: Lotse) -> tuple[APIRouter, httpx.AsyncClient]:
    router = APIRouter(prefix="/api/v1", tags=["Medien"])
    client = httpx.AsyncClient(base_url=lotse.base, timeout=httpx.Timeout(60, connect=10), headers={"Authorization": f"Bearer {lotse.token}"})

    @router.get("/img/{id}", summary="Bild eines Titels")
    async def image(id: str, type: Literal["Primary", "Backdrop", "Logo", "Thumb"] = "Primary", w: int = 400, tag: str | None = None) -> Response:
        ziel = lotse.bild_ziel(item_id(id), type)
        if not ziel:
            raise HTTPException(404, "Kein Bild")
        kennung, art, staffel = ziel
        query = {"type": art, "w": min(1920, max(40, w)), **({"season": staffel} if staffel is not None else {})}
        try:
            up = await client.get(f"/img/{kennung}", params=query)
        except httpx.HTTPError:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        if up.status_code != 200:
            raise HTTPException(404 if up.status_code == 404 else 502, "Bild nicht verfügbar")
        return Response(up.content, media_type=up.headers.get("content-type", "image/jpeg"),
                        headers={"cache-control": f"public, max-age={31536000 if tag else 86400}"})

    @router.get("/avatar/{id}", summary="Profilbild")
    async def avatar(id: str) -> Response:
        raise HTTPException(404, "Kein Profilbild")

    for pfad in ("/stream/{id}", "/hls/{id}/{path:path}", "/subtitles/{id}/{version}/{index}.vtt"):
        @router.api_route(pfad, methods=["GET", "HEAD"], include_in_schema=False)
        async def spaeter(request: Request) -> Response:
            raise HTTPException(501, "Wiedergabe über den Medienlotsen folgt (A07)")

    return router, client
