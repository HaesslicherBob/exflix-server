"""Reicht Bilder, Videos, HLS und Untertitel von Jellyfin durch, ohne den Key preiszugeben.

Es gibt bewusst keinen allgemeinen Proxy: Nur die hier gebauten Pfade sind erreichbar.
"""
from __future__ import annotations

import re
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask

from .jellyfin import Jellyfin, norm_id
from .playback import safe_query

PASS_HEADERS = ("content-type", "content-length", "content-range", "accept-ranges", "last-modified", "etag")
_PLAYLIST = re.compile(r"^(master|main)\.m3u8$")
_SEGMENT = re.compile(r"^hls1/[\w-]{1,64}/-?\d{1,7}\.(ts|mp4|m4s)$")
_KEY_PARAM = re.compile(r"(?i)(?:api_?key|access_token|token)=[^&\s\"]*&?")


def strip_key(text: str, token: str) -> str:
    out = re.sub(r"[?&](?=[\"\s]|$)", "", _KEY_PARAM.sub("", text))
    return out.replace(token, "") if token else out


def item_id(value: str) -> str:
    try:
        return norm_id(value)
    except ValueError:
        raise HTTPException(400, "Ungültige ID") from None


def build_router(jf: Jellyfin) -> tuple[APIRouter, httpx.AsyncClient]:
    router = APIRouter(prefix="/api/v1", tags=["Medien"])
    client = httpx.AsyncClient(
        base_url=jf.base, follow_redirects=True,
        timeout=httpx.Timeout(90, connect=10), limits=httpx.Limits(max_connections=100, max_keepalive_connections=20))

    async def relay(request: Request, path: str, query: str = "", headers: dict | None = None,
                    cache: str = "no-store", device: str = "kino-backend") -> Response:
        send = {"Authorization": jf.auth_header(device), "Accept-Encoding": "identity", **(headers or {})}
        req = client.build_request(request.method, path + (f"?{query}" if query else ""), headers=send)
        try:
            up = await client.send(req, stream=True)
        except httpx.HTTPError:
            raise HTTPException(502, "Jellyfin nicht erreichbar") from None
        if up.status_code >= 400:
            await up.aclose()
            raise HTTPException(up.status_code if up.status_code in (404, 416) else 502,
                                "Medium nicht verfügbar")
        out = {k: up.headers[k] for k in PASS_HEADERS if k in up.headers}
        out["cache-control"] = cache
        return StreamingResponse(up.aiter_raw(), up.status_code, out, background=BackgroundTask(up.aclose))

    @router.get("/img/{id}", summary="Bild eines Titels oder einer Person")
    async def image(request: Request, id: str, type: Literal["Primary", "Backdrop", "Logo", "Thumb"] = "Primary",
                    w: int = 400, tag: str | None = None) -> Response:
        w = min(1920, max(40, w))
        return await relay(request, f"/Items/{item_id(id)}/Images/{type}", f"maxWidth={w}&quality=85",
                           cache=f"public, max-age={31536000 if tag else 86400}")

    @router.get("/avatar/{id}", summary="Profilbild")
    async def avatar(request: Request, id: str, tag: str | None = None) -> Response:
        return await relay(request, "/UserImage", f"userId={item_id(id)}", cache="public, max-age=86400")

    @router.api_route("/stream/{id}", methods=["GET", "HEAD"], summary="Originaldatei (mit Range)")
    async def stream(request: Request, id: str, version: str | None = None) -> Response:
        query = "static=true" + (f"&mediaSourceId={item_id(version)}" if version else "")
        rng = request.headers.get("range")
        return await relay(request, f"/Videos/{item_id(id)}/stream", query, {"Range": rng} if rng else None)

    @router.get("/hls/{id}/{path:path}", summary="HLS-Playlist und Segmente")
    async def hls(request: Request, id: str, path: str) -> Response:
        iid, query = item_id(id), safe_query(request.url.query)
        device = request.query_params.get("DeviceId", "")
        device = device if re.fullmatch(r"kino-[0-9a-f]{12}", device) else "kino-backend"
        if _SEGMENT.match(path):
            return await relay(request, f"/videos/{iid}/{path}", query, device=device)
        if not _PLAYLIST.match(path):
            raise HTTPException(404, "Unbekannter Pfad")
        try:
            up = await client.get(f"/videos/{iid}/{path}?{query}", headers={"Authorization": jf.auth_header(device)})
        except httpx.HTTPError:
            raise HTTPException(502, "Jellyfin nicht erreichbar") from None
        if up.status_code != 200:
            raise HTTPException(502, "Playlist nicht verfügbar")
        return Response(strip_key(up.text, jf.token), media_type="application/vnd.apple.mpegurl",
                        headers={"cache-control": "no-store"})

    @router.get("/subtitles/{id}/{version}/{index}.vtt", summary="Untertitel als WebVTT")
    async def subtitles(request: Request, id: str, version: str, index: int) -> Response:
        return await relay(request, f"/Videos/{item_id(id)}/{item_id(version)}/Subtitles/{index}/0/Stream.vtt")

    return router, client
