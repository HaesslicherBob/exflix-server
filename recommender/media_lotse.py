"""Bilder (und später Videos) des Medienlotsen für die Oberfläche.

Der Schlüssel zum Medienlotsen bleibt im Backend und geht nur als Kopf dorthin. Datei (`/p/<marke>`), HLS und Untertitel gehen durch;
bei HLS stehen die Segmente unter `/hls/<id>/<sitzung>/<name>`, weil Player die Abfrage der Playlist nicht weitergeben.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import time
import urllib.error
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from . import config, zugang as z
from .lotse import Lotse
from .backend import item_id

PASS = ("content-type", "content-length", "content-range", "accept-ranges", "last-modified", "etag", "x-alter")
log = logging.getLogger("uvicorn.error")


def _zeit() -> str:
    return time.strftime("%d.%m. %H:%M:%S")


def _oeffentlich(url: str) -> bool:
    """Zeigt die Adresse auf einen öffentlichen Rechner? Loopback, Heimnetz und Link-Local zählen nicht (außer `LOGO_INTERN`, nur für Tests)."""
    if config.LOGO_INTERN:
        return True
    try:
        host = urlsplit(url).hostname or ""
        adressen = {ipaddress.ip_address(a[4][0]) for a in socket.getaddrinfo(host, None)}
    except (ValueError, OSError):
        return False
    return bool(adressen) and all(a.is_global for a in adressen)


_SID = re.compile(r"[0-9a-f]{16}")
_SEG = re.compile(r"[\w.-]{1,80}")


_VTT_ZEIT = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})\.(\d{3})")


def vtt_verschieben(text: str, ms: int) -> str:
    """Verschiebt alle Zeiten einer WebVTT-Datei um `ms` (negativ = früher); nichts rutscht unter 0."""
    def neu(m: re.Match) -> str:
        t = max(0, ((int(m[1] or 0) * 60 + int(m[2])) * 60 + int(m[3])) * 1000 + int(m[4]) + ms)
        return f"{t // 3_600_000:02d}:{t // 60_000 % 60:02d}:{t // 1000 % 60:02d}.{t % 1000:03d}"
    return "\n".join(_VTT_ZEIT.sub(neu, z) if "-->" in z else z for z in text.split("\n"))


def build_router(lotse: Lotse) -> tuple[APIRouter, httpx.AsyncClient]:
    router = APIRouter(prefix="/api/v1", tags=["Medien"])
    client = httpx.AsyncClient(base_url=lotse.base, timeout=httpx.Timeout(60, connect=10))
    schluessel = {"Authorization": f"Bearer {lotse.token}"}

    @router.get("/img/{id}", summary="Bild eines Titels")
    async def image(id: str, type: Literal["Primary", "Backdrop", "Logo", "Thumb"] = "Primary", w: int = 400, tag: str | None = None) -> Response:
        ziel = lotse.bild_ziel(item_id(id), type)
        if not ziel:
            raise HTTPException(404, "Kein Bild")
        kennung, art, staffel = ziel
        query = {"type": art, "w": min(1920, max(40, w)), **({"season": staffel} if staffel is not None else {})}
        try:
            up = await client.get(f"/img/{kennung}", params=query, headers=schluessel)
        except httpx.HTTPError:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        if up.status_code != 200:
            raise HTTPException(404 if up.status_code == 404 else 502, "Bild nicht verfügbar")
        return Response(up.content, media_type=up.headers.get("content-type", "image/jpeg"),
                        headers={"cache-control": f"public, max-age={31536000 if tag else 86400}"})

    @router.get("/trickplay/{id}/{version}/{n}.jpg", summary="Vorschaubild beim Spulen")
    async def trickplay(id: str, version: str, n: int) -> Response:
        q = lotse.quelle(item_id(id), item_id(version))
        if not q or n < 0:
            raise HTTPException(404, "Keine Vorschaubilder")
        try:
            up = await client.get(f"/intern/trickplay/{q['Lotse']['marke']}/{n}.jpg", headers=schluessel)
        except httpx.HTTPError:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        if up.status_code != 200:
            raise HTTPException(404 if up.status_code == 404 else 502, "Kein Bild")
        return Response(up.content, media_type="image/jpeg", headers={"cache-control": "public, max-age=86400"})

    @router.get("/wishes/image", summary="Plakat eines Wunschtitels")
    async def wish_image(path: str, w: int = 342) -> Response:
        if not re.fullmatch(r"/[A-Za-z0-9_-]{5,60}\.jpg", path):
            raise HTTPException(400, "Ungültiger Bildpfad")
        try:
            up = await client.get("/intern/wunschbild", params={"pfad": path, "w": 185 if w <= 230 else 342 if w <= 420 else 500}, headers=schluessel)
        except httpx.HTTPError:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        if up.status_code != 200:
            raise HTTPException(404 if up.status_code in (400, 404) else 502, "Kein Bild")
        return Response(up.content, media_type="image/jpeg", headers={"cache-control": "public, max-age=2592000"})

    @router.get("/avatar/{id}", summary="Profilbild")
    async def avatar(id: str, tag: str | None = None) -> Response:
        try:
            up = await client.get(f"/intern/profil/{item_id(id)}/bild", headers=schluessel)
        except httpx.HTTPError:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        if up.status_code != 200:
            raise HTTPException(404 if up.status_code == 404 else 502, "Kein Profilbild")
        return Response(up.content, media_type=up.headers.get("content-type", "image/png"),
                        headers={"cache-control": f"public, max-age={31536000 if tag else 300}"})

    async def durchreichen(request: Request, pfad: str, mit_schluessel: bool, **kopf: str) -> Response:
        send = {k: v for k, v in kopf.items() if v}
        if mit_schluessel:       # /p/<marke> ist die öffentliche Adresse und braucht den Schlüssel nicht
            send |= schluessel
        try:
            up = await client.send(client.build_request(request.method, pfad, headers={**send, "Accept-Encoding": "identity"}), stream=True)
        except httpx.HTTPError:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        if up.status_code >= 400:
            await up.aclose()
            if pfad.startswith("/intern/hls/") or up.status_code not in (404, 416):
                log.warning("%s %s: Medienlotse antwortet %s", _zeit(), "/".join(pfad.split("/")[-2:]), up.status_code)
            raise HTTPException(up.status_code if up.status_code in (404, 416, 503) else 502, "Medium nicht verfügbar")
        out = {k: up.headers[k] for k in PASS if k in up.headers} | {"cache-control": "no-store"}

        async def strom():
            # `finally` läuft auch, wenn der Player mitten im Senden abbricht (Spulen). Ein BackgroundTask liefe dann nicht und
            # die Verbindung zum Medienlotsen (und damit zum Anbieter) bliebe offen.
            try:
                async for stueck in up.aiter_raw():
                    yield stueck
            except httpx.HTTPError as e:
                # Der Medienlotse bricht mitten im Strom ab (Neustart, Puffer wird verworfen): Antwort hier beenden statt eine ASGI-Ausnahme zu werfen.
                log.warning("%s %s: Medienlotse hat die Antwort abgebrochen (%s)", _zeit(), pfad.rsplit("/", 1)[-1][:12], type(e).__name__)
            finally:
                await asyncio.shield(up.aclose())
        return StreamingResponse(strom(), up.status_code, out)

    @router.api_route("/stream/{id}", methods=["GET", "HEAD"], summary="Originaldatei (mit Range)")
    async def stream(request: Request, id: str, version: str | None = None) -> Response:
        q = lotse.quelle(item_id(id), item_id(version) if version else None)
        if not q:
            raise HTTPException(404, "Fassung nicht gefunden")
        return await durchreichen(request, f"/p/{q['Lotse']['marke']}.mkv", False, Range=request.headers.get("range", ""))

    @router.get("/hls/{id}/{path:path}", summary="HLS-Playlist und Segmente")
    async def hls(request: Request, id: str, path: str) -> Response:
        iid = item_id(id)
        if path == "master.m3u8":
            sid = request.query_params.get("sid", "")
            if not _SID.fullmatch(sid):
                raise HTTPException(404, "Unbekannte Sitzung")
            try:
                up = await client.get(f"/intern/hls/{sid}/index.m3u8", headers=schluessel)
            except httpx.HTTPError:
                raise HTTPException(502, "Medienlotse nicht erreichbar") from None
            if up.status_code != 200:
                grund = (up.text or "")[:200]
                log.warning("%s HLS-Playlist Sitzung %s: Medienlotse antwortet %s %s", _zeit(), sid[:6], up.status_code, grund)
                raise HTTPException(up.status_code if up.status_code in (404, 503) else 502, f"Playlist nicht verfügbar ({up.status_code})")
            # Segmente relativ zur Playlist-Adresse; die Sitzung gehört in den Pfad, weil die Abfrage dabei verloren geht.
            text = "\n".join(l if not l or l.startswith("#") else f"{sid}/{l}" for l in up.text.splitlines())
            return Response(text + "\n", media_type="application/vnd.apple.mpegurl", headers={"cache-control": "no-store"})
        sid, _, name = path.partition("/")
        if not (_SID.fullmatch(sid) and _SEG.fullmatch(name)):
            raise HTTPException(404, "Unbekannter Pfad")
        return await durchreichen(request, f"/intern/hls/{sid}/{name}", True)

    @router.get("/subtitles/{id}/{version}/{index}.vtt", summary="Untertitel als WebVTT")
    async def subtitles(request: Request, id: str, version: str, index: int, offset_ms: int = 0) -> Response:
        q = lotse.quelle(item_id(id), item_id(version))
        if not q:
            raise HTTPException(404, "Fassung nicht gefunden")
        if offset_ms:     # Verzögerung des Geräts (Untertitel-Feinsteuerung): Zeiten im Text verschieben
            offset_ms = max(-600_000, min(600_000, offset_ms))
            try:
                up = await client.get(f"/intern/untertitel/{q['Lotse']['marke']}/{index}.vtt", headers=schluessel)
            except httpx.HTTPError:
                raise HTTPException(502, "Medienlotse nicht erreichbar") from None
            if up.status_code != 200:
                raise HTTPException(404 if up.status_code == 404 else 502, "Untertitel nicht verfügbar")
            return Response(vtt_verschieben(up.text, offset_ms), media_type="text/vtt", headers={"cache-control": "no-store"})
        return await durchreichen(request, f"/intern/untertitel/{q['Lotse']['marke']}/{index}.vtt", True)

    def live_profil(profile_id: str) -> None:
        uid = item_id(profile_id)
        z.freies_profil(z.aktuell.get(), uid)
        if not lotse.live_erlaubt(uid):
            raise HTTPException(403, "Live-TV gibt es für dieses Profil nicht")

    def live_liste(profil: str | None = None) -> dict:
        try:
            return lotse.live_kanaele(profil)
        except Exception:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None

    def live_slots() -> dict | None:
        """Belegte Anbieter-Plätze, wie der Medienlotse sie selbst zählt (er fragt dafür keinen Anbieter). None, wenn er sie nicht nennt."""
        try:
            p = lotse.live_plaetze()
            gesamt, belegt, hinter = int(p["gesamt"]), int(p["belegt"]), int(p.get("hintergrund") or 0)
        except Exception:
            return None
        if gesamt <= 0:
            return None
        text = f"{belegt} von {gesamt} Plätzen belegt" if gesamt != 1 else ("Der Platz ist belegt" if belegt else "Der Platz ist frei")
        if belegt and hinter:
            text += f" ({hinter} davon Hintergrund, weicht der Wiedergabe)"
        return {"used": belegt, "total": gesamt, "background": hinter, "free": max(0, gesamt - belegt), "text": text}

    @router.get("/live", summary="Live-TV: Sender und Kategorien")
    def live(profile_id: str) -> dict:
        live_profil(profile_id)
        d = live_liste(item_id(profile_id))
        # Logos kommen vom Anbieter; die Seite darf nur Bilder von sich selbst laden, also holt sie das Backend.
        return {"categories": d["categories"], "time": time.time(), "slots": live_slots(),
                "channels": [{**{k: v for k, v in c.items() if k not in ("marke", "logo")}, "logo": f"/api/v1/live/{c['id']}/logo" if c["logo"] else None}
                             for c in d["channels"]]}

    @router.put("/live/{kanal}/favorite", summary="Live-TV: Sender als Favorit merken oder entfernen (je Profil)")
    def live_favorit(kanal: str, body: dict = Body(...)) -> dict:
        live_sender(kanal, str(body.get("profile_id") or ""))
        try:
            lotse.live_favorit(item_id(str(body["profile_id"])), kanal, bool(body.get("favorite")))
        except Exception:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        return {"ok": True}

    logos: dict[str, tuple[float, bytes, str]] = {}

    @router.get("/live/{kanal}/logo", summary="Live-TV: Senderlogo")
    async def live_logo(kanal: str) -> Response:
        k = next((c for c in live_liste()["channels"] if c["id"] == kanal), None)
        if not k or not k["logo"] or not re.match(r"https?://", k["logo"]):
            raise HTTPException(404, "Kein Logo")
        z = logos.get(kanal)
        if not z or z[0] < time.monotonic() - 86400:
            if not await asyncio.to_thread(_oeffentlich, k["logo"]):
                raise HTTPException(404, "Kein Logo")       # Logo-Adressen kommen vom Anbieter: nichts im eigenen Netz abrufen (SSRF)
            try:
                async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
                    up = await c.get(k["logo"], headers={"Accept": "image/*"})
            except httpx.HTTPError:
                raise HTTPException(404, "Logo nicht erreichbar") from None
            typ = up.headers.get("content-type", "")
            if up.status_code != 200 or not typ.startswith("image/") or typ.startswith("image/svg") or len(up.content) > 2_000_000:
                raise HTTPException(404, "Kein Logo")
            z = logos[kanal] = (time.monotonic(), up.content, typ)
        return Response(z[1], media_type=z[2], headers={"cache-control": "public, max-age=86400"})

    @router.get("/live/{kanal}/epg", summary="Live-TV: Programm eines Senders")
    def live_epg(kanal: str, profile_id: str, von: float | None = None, bis: float | None = None) -> dict:
        live_profil(profile_id)
        if not any(c["id"] == kanal for c in live_liste()["channels"]):
            raise HTTPException(404, "Sender nicht gefunden")
        try:
            return lotse.live_epg(kanal, von, bis)
        except Exception:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None

    def live_sender(kanal: str, profile_id: str) -> None:
        live_profil(profile_id)
        if not any(c["id"] == kanal for c in live_liste()["channels"]):
            raise HTTPException(404, "Sender nicht gefunden")

    @router.get("/live/{kanal}/preview", summary="Live-TV: Standbild des Senders (404, wenn es keines gibt; belegt nie einen Anbieterplatz)")
    async def live_preview(request: Request, kanal: str, profile_id: str) -> Response:
        live_sender(kanal, profile_id)
        return await durchreichen(request, f"/intern/kanaele/{int(kanal)}/standbild", True)

    @router.get("/live/{kanal}/programme-image", summary="Live-TV: Bild einer Sendung")
    async def live_programme_image(request: Request, kanal: str, profile_id: str, start: float) -> Response:
        live_sender(kanal, profile_id)
        return await durchreichen(request, f"/intern/kanaele/{int(kanal)}/sendungsbild?start={float(start)}", True)

    @router.api_route("/live/{kanal}/catchup", methods=["GET", "HEAD"], summary="Live-TV: gelaufene Sendung aus dem Archiv des Anbieters (MPEG-TS, ab Sendungsbeginn)")
    async def live_catchup(request: Request, kanal: str, profile_id: str, start: float) -> Response:
        live_profil(profile_id)
        k = next((c for c in live_liste()["channels"] if c["id"] == kanal), None)
        if not k or not re.fullmatch(r"[\w-]{1,80}", k["marke"]):
            raise HTTPException(404, "Sender nicht gefunden")
        return await durchreichen(request, f"/archiv/{k['marke']}/{start:.0f}.ts", False)

    @router.get("/live/{kanal}/streams", summary="Live-TV: alternative Streams eines Senders")
    def live_streams(kanal: str, profile_id: str) -> dict:
        live_sender(kanal, profile_id)
        try:
            return lotse.live_streams(kanal)
        except Exception:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None

    @router.post("/live/{kanal}/streams", summary="Live-TV: Stream wechseln (gilt für alle, die den Sender gerade sehen)")
    def live_stream_waehlen(kanal: str, body: dict = Body(...)) -> dict:
        live_sender(kanal, str(body.get("profile_id") or ""))
        stream = str(body.get("stream") or "")
        if not stream.isdigit():
            raise HTTPException(400, "Stream fehlt")
        try:
            lotse.live_stream_waehlen(kanal, stream)
        except urllib.error.HTTPError as e:
            if e.code in (404, 409):
                raise HTTPException(e.code, "Stream gehört nicht zu diesem Sender" if e.code == 404 else "Der Sender läuft gerade nicht") from None
            raise HTTPException(502, "Medienlotse meldet einen Fehler") from None
        except Exception:
            raise HTTPException(502, "Medienlotse nicht erreichbar") from None
        return {"ok": True}

    @router.api_route("/live/{kanal}/stream", methods=["GET", "HEAD"], summary="Live-TV: Strom eines Senders (MPEG-TS)")
    async def live_stream(request: Request, kanal: str, profile_id: str) -> Response:
        live_profil(profile_id)
        k = next((c for c in live_liste()["channels"] if c["id"] == kanal), None)
        if not k or not re.fullmatch(r"[\w-]{1,80}", k["marke"]):
            raise HTTPException(404, "Sender nicht gefunden")
        return await durchreichen(request, f"/live/{k['marke']}.ts", False)

    return router, client
