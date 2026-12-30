"""FastAPI-Server: API v1, die alten Endpunkte der TV-App v0.1.x und die Weboberfläche."""
from __future__ import annotations

import json
import logging
import random
import threading
import time
import urllib.error
import uuid
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, config, models as m, taste
from .index import Index
from .backend import BackendError, item_id, norm_id
from .appupdate import build_router as build_update_router
from .catalog import Catalog
from .library import BadFilter, Library, distinct
from .lotse import NichtUmgesetzt
from .media_lotse import build_router as build_lotse_router
from .playback import Availability, Unavailable, default_version, play_hint, describe_versions, open_playback, save_progress
from .present import ago_text, card, detail, distinct_sources, flags, person_detail, profile
from .recommender import Recommender
from .service import Service
from .tmdb import Tmdb, valid_youtube_key
from . import zugang as z

if TYPE_CHECKING:
    from .lotse import Lotse

WEB = Path(__file__).resolve().parent.parent / "web"
def _origin(url: str) -> str:
    from urllib.parse import urlsplit
    p = urlsplit(url.replace("{key}", "x"))
    return f"{p.scheme}://{p.netloc}" if p.scheme in ("http", "https") and p.netloc else ""


CSP = ("default-src 'self'; img-src 'self' data:; media-src 'self' blob: " + _origin(config.TRAILER_STREAM_URL) + "; "
       "frame-src https://www.youtube-nocookie.com; "
       "worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'")
log = logging.getLogger("uvicorn.error")


def _abbruch_ist_kein_fehler(satz: logging.LogRecord) -> bool:
    """Bricht der Medienlotse beim Durchreichen ab (Neustart, Puffer verworfen) oder der Player mitten im Senden, meldet uvicorn das als
    „Exception in ASGI application“. Das ist kein Fehler des Servers: Der Player stellt die Anfrage neu."""
    ex = satz.exc_info[1] if satz.exc_info else None
    text = str(ex) if ex is not None else ""
    return not ("shorter than Content-Length" in text or "Too little data for declared Content-Length" in text)


log.addFilter(_abbruch_ist_kein_fehler)


class WebFiles(StaticFiles):
    """Immer nachfragen (ETag), damit nach einem Update keine alten Skripte laufen."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(jf: Lotse, index: Index, tmdb: Tmdb, refresh_interval: int = 600,
               catalog_path: Path | None = None, *, media_router, zugang: z.Zugang | None = None) -> FastAPI:
    catalog = Catalog(jf, catalog_path)
    library = Library(jf, catalog)
    svc = Service(jf, Recommender(jf, index, tmdb, library), library, refresh_interval)
    media, client = media_router
    availability = Availability(jf)
    auth = zugang or z.Zugang(jf)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        svc.start()
        catalog.start()
        yield
        catalog.stop()
        svc.stop()
        await client.aclose()

    # Keine Selbstbeschreibung (/docs, /openapi.json) für Unbefugte: Die API ist nur für freigegebene Geräte da.
    app = FastAPI(title=config.APP_NAME, version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = svc
    app.state.zugang = auth

    @app.exception_handler(BackendError)
    async def backend_error(_: Request, e: BackendError) -> JSONResponse:
        if e.status == 404:
            return JSONResponse({"detail": "Titel nicht gefunden"}, 404)
        if e.status == 415:
            return JSONResponse({"detail": "Dieser Titel kann nicht abgespielt werden"}, 415)
        return JSONResponse({"detail": str(e)}, 502)

    @app.exception_handler(NichtUmgesetzt)
    async def not_implemented(_: Request, e: NichtUmgesetzt) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, 501)

    @app.exception_handler(Unavailable)
    async def unavailable(_: Request, e: Unavailable) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, 409)

    @app.exception_handler(BadFilter)
    async def bad_filter(_: Request, e: BadFilter) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, 400)

    async def geraet_pflicht(request: Request) -> dict:
        """Jede Anfrage braucht ein freigegebenes Gerät (Kopf `Authorization: Bearer …` oder Cookie)."""
        token, cookie = z.schluessel_von(request)
        dev = await run_in_threadpool(auth.pruefen, token)
        if dev is None:
            raise HTTPException(401, "Dieses Gerät ist nicht freigegeben", headers={"X-Exflix-Fehler": "geraet"})
        # Cookie-Anmeldung: Änderungen nur mit eigenem Kopf, den fremde Seiten nicht mitschicken können (CSRF)
        if cookie and request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-exflix") != "1":
            raise HTTPException(403, "Ungültige Anfrage")
        z.aktuell.set(dev)
        request.state.token = token
        return dev

    geraet = Depends(geraet_pflicht)

    def user_id(value: str) -> str:
        """Profilkennung prüfen: bekannt, für dieses Gerät erlaubt und (mit PIN) auf diesem Gerät freigeschaltet."""
        uid = item_id(value)
        if svc.known_users and uid not in svc.known_users and not svc.ensure_user(uid):
            raise HTTPException(404, "Unbekanntes Profil")
        z.freies_profil(z.aktuell.get(), uid)
        return uid

    def home_of(uid: str) -> tuple[m.Home, dict[str, dict]]:
        found = svc.home(uid)
        if found:
            return found
        if svc.ready and svc.ensure_user(uid) and (found := svc.home(uid)):
            return found
        if svc.ready:
            raise HTTPException(404, "Unbekanntes Profil")
        raise HTTPException(503, "Die Startseite wird gerade vorbereitet", headers={"Retry-After": "5"})

    def recommended_cards(uid: str) -> list[m.Card]:
        out = []
        for e in jf.empfehlungen(uid):
            c = card(e["item"])
            out.append(c.model_copy(update={"badge": f"Von {e['von_name']}", "subtitle": e["notiz"] or c.subtitle}))
        return out

    def unique_cards(items: list[dict]) -> list[m.Card]:
        return [card(i) for i in distinct(items)]

    # ---- API v1 ------------------------------------------------------------

    v1 = APIRouter(prefix="/api/v1", dependencies=[geraet])
    offen = APIRouter(prefix="/api/v1")      # ohne Gerät erreichbar: Anmeldung des Geräts, Status (nur Name), App-Update

    @offen.get("/status", tags=["System"])
    async def status(request: Request) -> m.Status:
        try:
            await geraet_pflicht(request)
        except HTTPException:     # ohne Gerät nur das, was die Anmeldeseite zeigt
            return m.Status(name=config.APP_NAME, version=__version__, ready=svc.ready, last_refresh=None, last_error=None,
                            index={}, tmdb=False, trailers="off")
        notice = getattr(jf, "hinweis", lambda: None)()
        return m.Status(name=config.APP_NAME, version=__version__, ready=svc.ready, last_refresh=svc.last_refresh,
                        last_error=svc.last_error, index=index.stats(), tmdb=tmdb.enabled,
                        trailers=trailer_mode(), notice=m.Notice(**notice) if notice else None)

    @offen.post("/auth/start", tags=["Gerät"])
    def auth_start(request: Request, body: m.AuthStart) -> m.AuthStarted:
        """Ein Gerät fragt an: Es zeigt den Code, ein Administrator gibt ihn im Medienlotsen frei."""
        ip = request.client.host if request.client else "?"
        if not auth.anfrage_erlaubt(ip):
            raise HTTPException(429, "Zu viele Anfragen. Bitte in ein paar Minuten noch einmal versuchen.")
        try:
            r = jf.geraet_anfrage(body.name.strip() or "Gerät", ip)
        except urllib.error.HTTPError as e:
            raise HTTPException(429 if e.code == 429 else 502, "Zurzeit keine neue Anfrage möglich") from None
        return m.AuthStarted(code=r["code"], poll=r["geheim"], expires_in=int(r["gueltig_s"]), interval=3)

    @offen.post("/auth/poll", tags=["Gerät"])
    def auth_poll(request: Request, response: Response, body: m.AuthPoll) -> m.AuthResult:
        """Das Gerät fragt nach der Freigabe. Mit `cookie` (Browser) landet der Schlüssel im Cookie, sonst in der Antwort (TV-App)."""
        r = jf.geraet_abfrage(body.poll)
        if r.get("status") != "ok":
            return m.AuthResult(status=r.get("status") or "unbekannt")
        if body.cookie:
            response.set_cookie(z.COOKIE, r["token"], max_age=400 * 86400, httponly=True, samesite="strict",
                                secure=request.url.scheme == "https", path="/")
            return m.AuthResult(status="ok")
        return m.AuthResult(status="ok", token=r["token"])

    @offen.post("/auth/logout", tags=["Gerät"])
    def auth_logout(response: Response) -> dict:
        """Nur der Browser vergisst seinen Schlüssel; freigegeben bleibt das Gerät, bis es im Medienlotsen entfernt wird."""
        response.delete_cookie(z.COOKIE, path="/")
        return {"ok": True}

    @v1.get("/me", tags=["Gerät"])
    def me(request: Request) -> m.Me:
        dev = z.aktuell.get() or {}
        return m.Me(name=dev.get("name", ""), profile_ids=dev.get("sichtbar", []))

    def trailer_mode() -> str:
        mode = config.TRAILER_MODE
        if mode not in ("embed", "stream") or not tmdb.enabled:
            return "off"
        return "stream" if mode == "stream" and config.TRAILER_STREAM_URL else "embed"

    trailer_cache: dict[tuple[str, str], tuple[float, dict | None]] = {}

    @v1.get("/items/{id}/trailer", tags=["Titel"], responses={404: {"description": "Kein Trailer verfügbar oder abgeschaltet"}})
    def trailer(id: str, profile_id: str) -> m.Trailer:
        iid, uid = item_id(id), user_id(profile_id)
        mode = trailer_mode()
        if mode == "off":
            raise HTTPException(404, "Trailer sind abgeschaltet")
        data = jf.item(uid, iid)  # 404, wenn das Profil den Titel nicht sehen darf
        if data.get("Type") == "Episode" and data.get("SeriesId"):
            data = jf.item(uid, norm_id(data["SeriesId"]))
        tmdb_id = (data.get("ProviderIds") or {}).get("Tmdb")
        kind = "Series" if data.get("Type") == "Series" else "Movie"
        if not tmdb_id:
            raise HTTPException(404, "Kein Trailer gefunden")
        slot, now = (kind, str(tmdb_id)), time.time()
        hit = trailer_cache.get(slot)
        if not hit or now - hit[0] > 86_400:
            hit = (now, tmdb.trailer(kind, str(tmdb_id)))
            trailer_cache[slot] = hit
        found = hit[1]
        if not found:
            raise HTTPException(404, "Kein Trailer gefunden")
        key = found["key"]
        if not valid_youtube_key(key):
            raise HTTPException(404, "Kein Trailer gefunden")
        return m.Trailer(key=key, name=found["name"], language=found["language"],
                         embed_url=f"https://www.youtube-nocookie.com/embed/{key}?autoplay=1&rel=0",
                         watch_url=f"https://www.youtube.com/watch?v={key}",
                         stream_url=config.TRAILER_STREAM_URL.replace("{key}", key) if mode == "stream" else None)

    @v1.get("/profiles", tags=["Profile"])
    def profiles() -> list[m.Profile]:
        dev = z.aktuell.get() or {}
        sichtbar = set(dev.get("sichtbar", []))
        return [profile(n, u) for n, u in enumerate(jf.users()) if norm_id(u["Id"]) in sichtbar]

    @v1.post("/profiles/{id}/pin", tags=["Profile"])
    def profile_pin(id: str, body: m.PinRequest, request: Request) -> m.PinResult:
        """PIN eines Profils prüfen. Der Medienlotse sperrt nach Fehlversuchen; bei richtiger PIN gilt das Profil auf diesem Gerät als freigeschaltet."""
        uid = item_id(id)
        if svc.known_users and uid not in svc.known_users and not svc.ensure_user(uid):
            raise HTTPException(404, "Unbekanntes Profil")
        dev = z.aktuell.get() or {}
        z.sichtbares_profil(dev, uid)
        try:
            r = jf.pin_pruefen(uid, body.pin, dev.get("id", ""))
        except urllib.error.HTTPError as e:
            raise HTTPException(403 if e.code == 403 else 502, "Dieses Profil ist auf diesem Gerät nicht erlaubt" if e.code == 403 else "Medienlotse nicht erreichbar") from None
        auth.vergessen(request.state.token)      # die Freischaltung gilt ab sofort
        wait = int(r.get("warten") or 0)
        return m.PinResult(ok=bool(r.get("ok")), wait_s=wait,
                           message=None if r.get("ok") else (f"Zu viele Versuche. Bitte {wait} Sekunden warten." if wait else "Falsche PIN."))

    @v1.post("/profiles/{id}/lock", tags=["Profile"])
    def profile_lock(id: str, request: Request) -> dict:
        """Beim Wechsel zu einem anderen Profil: das verlassene Profil mit PIN wieder sperren."""
        uid = item_id(id)
        z.sichtbares_profil(z.aktuell.get(), uid)
        jf.profil_sperren(uid, (z.aktuell.get() or {}).get("id", ""))
        auth.vergessen(request.state.token)
        return {"ok": True}

    @v1.get("/home", tags=["Start"], responses={503: {"description": "Startseite wird vorbereitet"}})
    def home(profile_id: str) -> m.Home:
        uid = user_id(profile_id)
        return with_layout(home_of(uid)[0], uid)

    # ---- Startseite je Profil: Zeilen aus/ein, gespeicherte Filter als Zeilen (nur Medienlotse) ----

    KNOWN_ROWS = {"weiterschauen": "Weiterschauen", "wunsch_da": "Dein Wunsch ist da", "empfohlen": "Für dich empfohlen", "merkliste": "Meine Liste", "favoriten": "Deine Favoriten"}

    def layout_of(uid: str) -> dict:
        if not hasattr(jf, "startseite"):
            return {"aus": [], "filter": []}
        try:
            return jf.startseite(uid)
        except (urllib.error.URLError, OSError, BackendError):
            return {"aus": [], "filter": []}     # ohne Medienlotse die normale Startseite

    def filter_row(uid: str, f: dict) -> m.Row | None:
        try:
            page = library.page(uid, f["kind"], f.get("sort") or "added", None, None, list(f["filters"]), 0, 30)
        except (BadFilter, BackendError):
            return None
        return m.Row(id="f-" + f["id"], title=f["name"], items=page.items) if page.items else None

    def with_layout(home_: m.Home, uid: str) -> m.Home:
        lay = layout_of(uid)
        rows = [r for r in home_.rows if r.id not in lay["aus"]]
        rows += [r for f in lay["filter"] if "f-" + f["id"] not in lay["aus"] and (r := filter_row(uid, f))]
        return home_.model_copy(update={"rows": rows}) if rows != home_.rows else home_

    def layout_out(uid: str, lay: dict | None = None) -> m.HomeLayout:
        lay = lay or layout_of(uid)
        rows, seen = [], set()
        for r in home_of(uid)[0].rows:
            if r.id not in seen:
                seen.add(r.id)
                rows.append(m.HomeLayoutRow(id=r.id, title=r.title, hidden=r.id in lay["aus"]))
        for i in lay["aus"]:
            if i in KNOWN_ROWS and i not in seen:
                seen.add(i)
                rows.append(m.HomeLayoutRow(id=i, title=KNOWN_ROWS[i], hidden=True))
        rows += [m.HomeLayoutRow(id="f-" + f["id"], title=f["name"], hidden="f-" + f["id"] in lay["aus"], custom=True, kind=f["kind"]) for f in lay["filter"]]
        return m.HomeLayout(profile_id=uid, rows=rows)

    def layout_need() -> None:
        if not hasattr(jf, "startseite"):
            raise NichtUmgesetzt("Die Startseite je Profil anpassen gibt es nur mit dem Medienlotsen")

    @v1.get("/home/layout", tags=["Start"], summary="Zeilen der Startseite dieses Profils (auch ausgeblendete) und gespeicherte Filter")
    def home_layout(profile_id: str) -> m.HomeLayout:
        layout_need()
        return layout_out(user_id(profile_id))

    @v1.put("/home/layout", tags=["Start"], summary="Zeilen der Startseite ausblenden: `hidden` ist die ganze Liste der ausgeblendeten Kennungen")
    def home_layout_set(body: m.HomeLayoutRequest) -> m.HomeLayout:
        layout_need()
        uid = user_id(body.profile_id)
        try:
            return layout_out(uid, jf.startseite_setzen(uid, aus=body.hidden))
        except urllib.error.HTTPError as e:
            if e.code == 400:
                raise HTTPException(400, "Das lässt sich nicht speichern") from None
            raise

    @v1.post("/home/filters", tags=["Start"], summary="Filter der Bibliothek als eigene Zeile auf der Startseite speichern")
    def home_filter_add(body: m.SavedFilterRequest) -> m.HomeLayout:
        layout_need()
        uid = user_id(body.profile_id)
        try:                                    # nur Filter, die der Unterbau versteht
            library.page(uid, body.kind, body.sort, None, None, body.filters, 0, 1)
        except BadFilter as e:
            raise HTTPException(400, str(e)) from None
        lay = jf.startseite(uid)
        if len(lay["filter"]) >= 12:
            raise HTTPException(400, "Es lassen sich höchstens 12 Filter als Zeile speichern")
        neu = {"id": uuid.uuid4().hex[:8], "name": body.name.strip(), "kind": body.kind, "filters": body.filters, "sort": body.sort}
        return layout_out(uid, jf.startseite_setzen(uid, filter=[*lay["filter"], neu]))

    @v1.delete("/home/filters/{filter_id}", tags=["Start"], summary="Gespeicherte Filter-Zeile löschen")
    def home_filter_del(filter_id: str, profile_id: str) -> m.HomeLayout:
        layout_need()
        uid = user_id(profile_id)
        lay = jf.startseite(uid)
        rest = [f for f in lay["filter"] if f["id"] != filter_id]
        if len(rest) == len(lay["filter"]):
            raise HTTPException(404, "Gibt es nicht")
        return layout_out(uid, jf.startseite_setzen(uid, aus=[i for i in lay["aus"] if i != "f-" + filter_id], filter=rest))

    @v1.get("/items/{id}", tags=["Titel"])
    def item(id: str, profile_id: str, episode_id: str | None = None) -> m.Detail:
        iid, uid = item_id(id), user_id(profile_id)
        data = jf.item(uid, iid)
        if data.get("Type") != "Series":
            return with_continue(with_versions(detail(data, [], None), data), data, uid)
        chosen = None
        if episode_id:   # „Weiterschauen“: Serie wie gewohnt, aber mit dieser Folge (samt Position) vorgewählt
            try:
                ep = jf.item(uid, item_id(episode_id))
                if ep.get("Type") == "Episode" and norm_id(ep.get("SeriesId") or "") == norm_id(iid):
                    chosen = ep
            except BackendError:
                pass
        out = with_continue(detail(data, jf.seasons(uid, iid), chosen or jf.next_up(uid, iid)), data, uid)
        if out.play_item_id:
            try:
                return with_versions(out, jf.item(uid, out.play_item_id))
            except BackendError:
                pass
        return out

    def with_continue(out: m.Detail, data: dict, uid: str) -> m.Detail:
        """Knöpfe „Aus Weiterschauen entfernen“ (Titel angefangen oder Serie schon geschaut) und „Empfehlung ausblenden“ (jemand hat ihn empfohlen)."""
        ud = data.get("UserData") or {}
        if getattr(jf, "hat_weiter_aus", False) and ud.get("LastPlayedDate") and (ud.get("PlaybackPositionTicks") or data.get("Type") != "Movie"):
            out.continue_label = "Aus Weiterschauen entfernen"
        if getattr(jf, "hat_verlauf", False) and data.get("Type") in ("Movie", "Series"):
            try:
                if norm_id(data["Id"]) in jf.empfohlene_titel(uid):
                    out.recommendation_label = "Empfehlung ausblenden"
            except (BackendError, OSError):
                pass
        return out

    def with_versions(out: m.Detail, playing: dict) -> m.Detail:
        sources = distinct_sources(playing.get("MediaSources") or [])
        offline = availability.offline_ids(norm_id(playing["Id"]), sources)
        out.versions = describe_versions(sources, offline, default_version(sources, offline))
        return out

    def lotse_downloads():
        if not hasattr(jf, "downloads"):
            raise NichtUmgesetzt("Downloads gibt es nur mit dem Medienlotsen")
        return jf

    def download_text(d: dict) -> tuple[float | None, str]:
        fortschritt = d["geladen"] / d["gesamt"] if d.get("gesamt") else None
        status = d["status"]
        if status == "lädt":
            return fortschritt, f"Lädt {round(fortschritt * 100)} %" if fortschritt is not None else "Lädt"
        if status == "fertig":
            return 1.0, "Lokal gespeichert"
        if status == "fehler":
            return fortschritt, f"Fehler: {d['fehler']}" if d.get("fehler") else "Fehler"
        return fortschritt, "Pausiert" if status == "pausiert" else "Wartet" + (f" ({d['fehler']})" if d.get("fehler") else "")

    ANBIETER_STAND = {"genutzt": ("used", "genutzt"), "gewählt": ("chosen", "gewählt"), "voraussichtlich": ("expected", "voraussichtlich")}

    def download_anbieter(d: dict) -> dict:
        name, stand = d.get("anbieter"), ANBIETER_STAND.get(d.get("anbieter_stand"))
        if not name or not stand:
            return {}
        return {"provider": name, "provider_state": stand[0], "provider_text": f"Anbieter: {name} ({stand[1]})"}

    @v1.get("/downloads", tags=["Downloads"])
    def downloads() -> m.DownloadList:
        roh = lotse_downloads().downloads()
        return m.DownloadList(ready=bool(roh["bereit"]), items=[
            m.Download(id=d["id"], item_id=d["kennung"], title=d["name"], status=d["status"],
                       progress=(t := download_text(d))[0], text=t[1], **download_anbieter(d)) for d in roh["liste"]])

    @v1.get("/items/{id}/download/providers", tags=["Downloads"], summary="Anbieter vor dem Download: wer liefert den Titel, wer ist erste Wahl")
    def download_providers(id: str) -> m.DownloadProviders:
        try:
            roh = lotse_downloads().download_anbieter(item_id(id))
        except urllib.error.HTTPError as e:
            raise HTTPException(e.code if e.code in (400, 404) else 502, "Die Anbieter konnten nicht abgefragt werden") from e
        return m.DownloadProviders(total=roh["gesamt"], providers=[
            m.DownloadProvider(id=a["quelle_id"], name=a["anbieter"], version=a["fassung"], reachable=a["erreichbar"],
                               count=a["stellen"], first_choice=a["standard"] > 0) for a in roh["anbieter"]])

    @v1.post("/items/{id}/download", tags=["Downloads"])
    def download_start(id: str, body: m.DownloadStart | None = None) -> m.DownloadStarted:
        try:
            return m.DownloadStarted(count=lotse_downloads().download_neu(item_id(id), anbieter=body.provider if body else None))
        except urllib.error.HTTPError as e:
            try:
                text = json.loads(e.read()).get("detail")
            except (ValueError, AttributeError):
                text = None
            raise HTTPException(e.code if e.code in (400, 404) else 502,
                                text if isinstance(text, str) else "Der Download konnte nicht gestartet werden") from e

    @v1.post("/downloads/{download_id}/{action}", tags=["Downloads"])
    def download_control(download_id: int, action: Literal["pause", "weiter", "sofort", "entfernen"]) -> dict:
        lotse_downloads().download_steuern(download_id, action)
        return {"ok": True}

    @v1.get("/items/{id}/similar", tags=["Titel"])
    def similar(id: str, profile_id: str) -> m.ItemList:
        iid = item_id(id)
        items = [c for c in unique_cards(jf.similar(user_id(profile_id), iid)) if c.id != iid]
        return m.ItemList(items=items)

    @v1.get("/series/{id}/episodes", tags=["Titel"])
    def episodes(id: str, season_id: str, profile_id: str, episode_id: str | None = None) -> m.Episodes:
        sid, season, uid = item_id(id), item_id(season_id), user_id(profile_id)
        items = [card(e, in_season=True) for e in jf.episodes(uid, sid, seasonId=season)]
        focus = next((n for n, c in enumerate(items) if episode_id and c.id == norm_id(episode_id)), None)
        if focus is not None:
            return m.Episodes(series_id=sid, season_id=season, items=items, focus_index=focus)
        focus = next((n for n, c in enumerate(items) if c.progress is not None), None)
        if focus is None:
            focus = next((n for n, c in enumerate(items) if not c.played), 0)
        return m.Episodes(series_id=sid, season_id=season, items=items, focus_index=focus)

    def missing_of(uid: str, sid: str, daten: dict | None = None) -> m.Missing:
        """Fehlende Staffeln und Folgen, nur mit dem Medienlotsen; sonst leer."""
        if not hasattr(jf, "luecken"):
            return m.Missing(series_id=sid)
        d = daten if daten is not None else jf.luecken(uid, sid)

        def wish(w: dict | None) -> m.MissingWish | None:
            return m.MissingWish(id=w["id"], status=w["status"], status_text=WISH_TEXT[w["status"]]) if w else None

        def datum(x: str) -> str:
            return f"{x[8:10].lstrip('0')}. {x[5:7].lstrip('0')}. {x[:4]}" if len(x) == 10 and x[4] == "-" else ""

        seasons = [m.MissingSeason(season=s["staffel"], title=s["name"], count=s["anzahl"], upcoming=s["kommt"], extras=s["extras"], wish=wish(s.get("wunsch")),
                                   subtitle=(f"{s['anzahl']} Folgen" if s["anzahl"] != 1 else "1 Folge") + (f" · erscheint {datum(s['datum'])}" if s["kommt"] and datum(s["datum"]) else " · noch ohne Termin" if s["kommt"] else ""))
                   for s in d["staffeln"]]
        episodes = [m.MissingEpisode(season=e["staffel"], episode=e["folge"], title=e["name"] or f"Folge {e['folge']}", overview=e.get("beschreibung") or None, date=e["datum"] or None,
                                     upcoming=e["kommt"], wish=wish(e.get("wunsch")),
                                     subtitle=f"S{e['staffel']} F{e['folge']}" + (f" · erscheint {datum(e['datum'])}" if e["kommt"] and datum(e["datum"]) else " · noch ohne Termin" if e["kommt"] else f" · {datum(e['datum'])}" if datum(e["datum"]) else ""))
                    for e in d["folgen"]]
        orders = [m.EpisodeOrderInfo(id=g["id"], title=g["name"] or g["typ_text"], subtitle=f"{g['typ_text']} · {g['folgen']} Folgen") for g in d["gruppen"] if g["folgen"]]
        return m.Missing(series_id=sid, seasons=seasons, episodes=episodes, orders=orders)

    @v1.get("/series/{id}/missing", tags=["Titel"], summary="Was bei TMDB steht, aber nicht in der Bibliothek liegt, und andere Folgenreihenfolgen")
    def series_missing(id: str, profile_id: str) -> m.Missing:
        sid, uid = item_id(id), user_id(profile_id)
        return missing_of(uid, sid)

    @v1.post("/series/{id}/missing/wish", tags=["Wunschliste"], summary="Fehlende Folge oder Staffel wünschen (nur ein Wunsch, kein Download)")
    def series_missing_wish(id: str, body: m.MissingWishRequest) -> m.Missing:
        sid, uid = item_id(id), user_id(body.profile_id)
        if not hasattr(jf, "luecken_wunsch"):
            raise NichtUmgesetzt("Die Wunschliste gibt es nur mit dem Medienlotsen")
        try:
            antwort = jf.luecken_wunsch(uid, sid, body.season, body.episode)
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                raise HTTPException(e.code, "Dieser Wunsch ist nicht möglich") from None
            raise
        if antwort is None:
            raise HTTPException(404, "Serie nicht gefunden")
        return missing_of(uid, sid, antwort)

    @v1.get("/movies/{id}/collection", tags=["Titel"], summary="Teile der Filmreihe dieses Films, die nicht in der Bibliothek liegen (mit Wünschen des Profils)")
    def movie_collection(id: str, profile_id: str) -> m.Collection:
        mid, uid = item_id(id), user_id(profile_id)
        if not hasattr(jf, "reihe"):
            return m.Collection(movie_id=mid)
        d = jf.reihe(uid, mid)

        def datum(x: str) -> str:
            return f"{x[8:10].lstrip('0')}. {x[5:7].lstrip('0')}. {x[:4]}" if len(x) == 10 and x[4] == "-" else ""

        parts = [m.CollectionPart(
            tmdb_id=p["tmdb"], title=p["titel"], year=p["jahr"], image=wish_image(p["poster"]), image_path=p["poster"], upcoming=p["kommt"],
            wish=m.MissingWish(id=p["wunsch"]["id"], status=p["wunsch"]["status"], status_text=WISH_TEXT[p["wunsch"]["status"]]) if p.get("wunsch") else None,
            subtitle=(f"erscheint {datum(p['datum'])}" if p["kommt"] and datum(p["datum"]) else "noch ohne Termin" if p["kommt"] else str(p["jahr"] or "")))
            for p in d["teile"]]
        return m.Collection(movie_id=mid, name=d.get("name") or "", available=d.get("vorhanden") or 0, parts=parts)

    @v1.get("/series/{id}/orders/{order_id}", tags=["Titel"], summary="Andere Folgenreihenfolge (z. B. DVD) mit den vorhandenen Folgen")
    def series_order(id: str, order_id: str, profile_id: str) -> m.EpisodeOrder:
        sid, uid = item_id(id), user_id(profile_id)
        if not hasattr(jf, "reihenfolge"):
            raise NichtUmgesetzt("Folgenreihenfolgen gibt es nur mit dem Medienlotsen")
        try:
            g = jf.reihenfolge(uid, sid, order_id)
        except urllib.error.HTTPError as e:
            raise HTTPException(503 if e.code in (502, 503) else 502, "Die Reihenfolge ist gerade nicht verfügbar") from None
        if g is None:
            raise HTTPException(404, "Reihenfolge nicht gefunden")
        groups = [m.OrderGroup(title=gr["name"], available=gr["vorhanden"], items=[
            m.OrderEntry(number=x["nr"], season=x["staffel"], episode=x["folge"], title=x["name"] or f"Folge {x['folge']}", item=card(x["item"]) if x.get("item") else None)
            for x in gr["folgen"]]) for gr in g["gruppen"]]
        return m.EpisodeOrder(series_id=sid, id=order_id, title=g["name"], groups=groups)

    @v1.get("/persons/{id}", tags=["Titel"], summary="Person aus einer Besetzung mit ihren Titeln in der Bibliothek")
    def person(id: str, profile_id: str) -> m.PersonDetail:
        if not hasattr(jf, "person"):
            raise NichtUmgesetzt("Personen gibt es nur mit dem Medienlotsen")
        return person_detail(jf.person(user_id(profile_id), item_id(id)))

    @v1.get("/series/{id}/next", tags=["Titel"])
    def next_episode(id: str, profile_id: str) -> m.Card:
        episode = jf.next_up(user_id(profile_id), item_id(id))
        if not episode:
            raise HTTPException(404, "Keine Folge gefunden")
        return card(episode)

    @v1.get("/search", tags=["Suche"])
    def search(profile_id: str, q: str = Query("", max_length=100)) -> m.ItemList:
        uid, q = user_id(profile_id), q.strip()
        if len(q) < 2:
            return m.ItemList(items=[], message="Gib mindestens zwei Zeichen ein.")
        items = [card(i) for i in library.search(uid, q)]
        return m.ItemList(items=items, message=None if items else f"Keine Treffer für „{q}“.")

    def time_state(uid: str) -> dict | None:
        """Sehzeit-Stand des Profils oder None (kein Medienlotse, keine Grenze, Medienlotse nicht erreichbar)."""
        check = getattr(jf, "zeit_status", None)
        if not check:
            return None
        try:
            s = check(uid)
        except Exception as e:  # lieber weiterschauen lassen als ein Kind wegen eines Netzfehlers zu sperren
            log.warning("Sehzeit nicht abgefragt: %s", e)
            return None
        return s if s.get("rest_s") is not None else None

    @v1.get("/time", tags=["Profile"], summary="Verbleibende Fernsehzeit des Profils (leer = keine Grenze)")
    def time_left(profile_id: str = Query()) -> m.TimeLeft:
        s = time_state(user_id(profile_id))
        return m.TimeLeft(rest_s=s["rest_s"], text=s.get("text")) if s else m.TimeLeft()

    session_clock: dict[str, float] = {}

    @v1.post("/playback", tags=["Wiedergabe"])
    def playback(body: m.PlaybackRequest) -> m.Playback:
        item_id(body.item_id)
        s = time_state(user_id(body.profile_id))
        if s and s["rest_s"] <= 0:
            raise Unavailable(s.get("text") or "Die Fernsehzeit ist für jetzt aufgebraucht.")
        if body.version_id:
            item_id(body.version_id)
        return open_playback(jf, body, availability)

    @v1.get("/playback/hint", tags=["Wiedergabe"],
            summary="Warum lädt es gerade langsam oder stockt? Verständlicher Hinweis zum Anzeigen im Ladebildschirm und bei Fehlern (alle 2 bis 3 Sekunden fragen, solange geladen wird)")
    def playback_hint(raw_id: str = Query(alias="item_id"), profile_id: str = Query(), version_id: str | None = None) -> m.PlayHint:
        iid, uid = item_id(raw_id), user_id(profile_id)
        zustand = getattr(jf, "zustand", None)
        if not zustand:
            return m.PlayHint()
        jf.item(uid, iid)  # 404, wenn das Profil den Titel nicht sehen darf
        try:
            return play_hint(zustand(iid, version_id))
        except Exception as e:  # noqa: BLE001 - ein Hinweis ist nie wichtiger als die Wiedergabe
            log.warning("Ladezustand nicht abgefragt: %s", e)
            return m.PlayHint()

    @v1.post("/progress", tags=["Wiedergabe"])
    def progress(body: m.ProgressRequest) -> m.ProgressResult:
        iid, uid = item_id(body.item_id), user_id(body.profile_id)
        result = save_progress(jf, body)
        meldung = getattr(jf, "schaut", None)
        if meldung:    # „Wer schaut gerade?“ im Medienlotsen, und der Wartungshinweis kommt mit der Antwort zurück
            try:
                notice = meldung(uid, iid, body.event, body.position_ms, body.duration_ms)
                if notice:
                    result = result.model_copy(update={"notice": m.Notice(**notice)})
            except Exception as e:  # noqa: BLE001
                log.warning("Zuschauer nicht gemeldet: %s", e)
        if body.event == "stop" and body.next_pressed and body.position_ms and body.duration_ms and hasattr(jf, "abspann_lernen"):
            jf.abspann_lernen(iid, body.position_ms, body.duration_ms)
        if result.played:
            svc.mark(uid, iid, played=True)  # „Weiterschauen“ wird ohnehin frisch gelesen
        add = getattr(jf, "sehzeit", None)
        if add and body.session_id:
            now = time.monotonic()
            before = session_clock.get(body.session_id)
            session_clock[body.session_id] = now
            if body.event == "stop":
                session_clock.pop(body.session_id, None)
            if len(session_clock) > 200:
                for k in [k for k, t in session_clock.items() if now - t > 600]:
                    session_clock.pop(k, None)
            try:
                s = add(uid, min(int(now - before), 60)) if before is not None and body.event != "start" else time_state(uid)
            except Exception as e:
                log.warning("Sehzeit nicht gemeldet: %s", e)
                s = None
            if s and s.get("rest_s") is not None:
                result = result.model_copy(update={"time_left_s": s["rest_s"], "time_message": s.get("text")})
        return result

    def refresh_later(uid: str) -> None:
        def run() -> None:
            try:
                svc.refresh_favorites(uid)
            except BackendError as e:
                log.warning("Favoriten nicht erneuert: %s", e)
        threading.Thread(target=run, daemon=True).start()

    def set_flag(id: str, body: m.FlagRequest, flag: str) -> m.Flags:
        iid, uid = item_id(id), user_id(body.profile_id)
        if flag == "watchlist" and not getattr(jf, "hat_merkliste", False):
            raise HTTPException(501, "Die Merkliste gibt es nur mit dem Medienlotsen")
        jf.item(uid, iid)  # 404, wenn das Profil den Titel nicht sehen darf
        jf.set_flag(uid, iid, flag, body.on)
        now = card(jf.item(uid, iid))
        svc.mark(uid, iid, favorite=now.favorite, played=now.played, watchlist=now.watchlist)
        refresh_later(uid)
        return flags(now.favorite, now.played, now.watchlist if getattr(jf, "hat_merkliste", False) else None)

    @v1.delete("/items/{id}/continue", tags=["Titel"],
               summary="Aus „Weiterschauen“ entfernen, ohne den Titel als gesehen zu markieren (Fortschritt bleibt; erneutes Abspielen holt ihn zurück)")
    def hide_continue(id: str, profile_id: str) -> m.ContinueHidden:
        iid, uid = item_id(id), user_id(profile_id)
        if not getattr(jf, "hat_weiter_aus", False):
            raise HTTPException(501, "Das Ausblenden gibt es nur mit dem Medienlotsen")
        jf.item(uid, iid)  # 404, wenn das Profil den Titel nicht sehen darf
        jf.weiter_ausblenden(uid, iid)
        return m.ContinueHidden()

    @v1.put("/items/{id}/favorite", tags=["Titel"])
    def favorite(id: str, body: m.FlagRequest) -> m.Flags:
        return set_flag(id, body, "favorite")

    @v1.put("/items/{id}/watchlist", tags=["Titel"])
    def watchlist(id: str, body: m.FlagRequest) -> m.Flags:
        return set_flag(id, body, "watchlist")

    @v1.get("/watchlist", tags=["Filme und Serien"])
    def watchlist_rows(profile_id: str) -> m.RowList:
        uid = user_id(profile_id)
        rows = [m.Row(id=kind, title=title, items=[card(i) for i in library.watchlist(uid, kind)])
                for kind, title in (("movies", "Filme"), ("series", "Serien"))]
        rows = [r for r in rows if r.items]
        return m.RowList(rows=rows, message=None if rows else
                         "Meine Liste ist leer. Wähle bei einem Film oder einer Serie „Auf Meine Liste“.")

    @v1.put("/items/{id}/played", tags=["Titel"])
    def played(id: str, body: m.FlagRequest) -> m.Flags:
        return set_flag(id, body, "played")

    # ---- Filme und Serien --------------------------------------------------

    @v1.get("/browse/{kind}", tags=["Filme und Serien"])
    def browse(kind: m.Kind, profile_id: str, genre: str | None = None) -> m.Browse:
        return library.browse(user_id(profile_id), kind, genre or None)

    @v1.get("/library/{kind}/options", tags=["Filme und Serien"])
    def library_options(kind: m.Kind, profile_id: str, library_id: str | None = None) -> m.LibraryOptions:
        return library.options(user_id(profile_id), kind, item_id(library_id) if library_id else None)

    @v1.get("/library/{kind}/options/{filter_id}", tags=["Filme und Serien"])
    def library_find(kind: m.Kind, filter_id: str, profile_id: str, q: str = Query("", max_length=100),
                     library_id: str | None = None) -> list[m.Option]:
        return library.find_options(user_id(profile_id), kind, filter_id, q.strip(),
                                    item_id(library_id) if library_id else None)

    @v1.get("/library/{kind}", tags=["Filme und Serien"])
    def library_page(kind: m.Kind, profile_id: str, sort: str = "name", order: Literal["asc", "desc"] | None = None,
                     letter: str | None = None, f: list[str] = Query([], description='z. B. "genre:Horror", mehrfach'),
                     start: int = Query(0, ge=0), limit: int = Query(60, ge=1, le=200)) -> m.LibraryPage:
        return library.page(user_id(profile_id), kind, sort, order, letter or None, f, start, limit)

    # ---- Verlauf, Empfehlungen, Überrasch mich (nur Medienlotse) -----------------

    def need(feature: str) -> None:
        if not getattr(jf, "hat_verlauf", False):
            raise NichtUmgesetzt(f"{feature} gibt es nur mit dem Medienlotsen")

    @v1.get("/history", tags=["Verlauf"], summary="Zuletzt gesehen: Filme und Serien (Serien mit der zuletzt angespielten Folge), jüngste zuerst; `badge` sagt wann")
    def history(profile_id: str, limit: int = Query(60, ge=1, le=200)) -> m.ItemList:
        need("Der Verlauf")
        uid = user_id(profile_id)
        items = [card(i).model_copy(update={"badge": ago_text(when)}) for i, when in jf.verlauf(uid, limit)]
        return m.ItemList(items=items, message=None if items else "Noch nichts gesehen. Was du schaust, steht hier.")

    @v1.get("/recommendations", tags=["Verlauf"], summary="Empfehlungen anderer Profile an dieses (`badge` = „Von Anna“, `subtitle` = Notiz)")
    def recommendations(profile_id: str) -> m.ItemList:
        need("Empfehlungen")
        uid = user_id(profile_id)
        return m.ItemList(items=recommended_cards(uid), message=None)

    @v1.post("/items/{id}/recommend", tags=["Verlauf"], summary="Einem anderen Profil einen Film oder eine Serie empfehlen")
    def recommend(id: str, body: m.RecommendRequest) -> m.RecommendResult:
        need("Empfehlungen")
        iid, uid, to = item_id(id), user_id(body.profile_id), item_id(body.to_profile_id)
        if svc.known_users and to not in svc.known_users:
            raise HTTPException(404, "Unbekanntes Profil")
        z.sichtbares_profil(z.aktuell.get(), to)      # nur Profile, die dieses Gerät kennt; eine PIN ist zum Empfangen nicht nötig
        it = jf.item(uid, iid)  # 404, wenn das Profil den Titel nicht sehen darf
        try:
            jf.empfehlung_neu(uid, to, iid, body.note.strip())
        except urllib.error.HTTPError as e:
            texts = {400: "Eine Empfehlung geht an ein anderes Profil", 403: "Das andere Profil darf diesen Titel nicht sehen", 404: "Profil oder Titel unbekannt"}
            if e.code in texts:
                raise HTTPException(e.code, texts[e.code]) from None
            raise
        name = next((u["Name"] for u in jf.users() if u["Id"] == to), "dem anderen Profil")
        return m.RecommendResult(message=f"„{card(it).title}“ ist an {name} empfohlen.")

    @v1.delete("/items/{id}/recommendation", tags=["Verlauf"], summary="Empfehlung(en) dieses Titels an dieses Profil ausblenden")
    def hide_recommendation(id: str, profile_id: str) -> m.ContinueHidden:
        need("Empfehlungen")
        jf.empfehlung_weg(user_id(profile_id), item_id(id))
        return m.ContinueHidden()

    # ---- Geschmack: Wischen, Zweiervergleich, Bewertung (nur Medienlotse) ----

    def need_taste() -> None:
        if not getattr(jf, "hat_geschmack", False):
            raise NichtUmgesetzt("Der Geschmack lässt sich nur mit dem Medienlotsen lernen")

    def taste_state(uid: str, with_rate: bool = False) -> m.TasteState:
        modell = jf.geschmack_modell(uid)
        text = ("Noch zu wenig Antworten für gute Vorschläge." if not modell.bereit else
                "Die Startseite richtet sich nach deinem Geschmack." if modell.n >= 12 else "Die Vorschläge werden schon besser.")
        d = taste.beschreibung(modell)
        rate: list[m.Card] = []
        if with_rate:
            ids = [u["titel"] for u in jf.geschmack_roh(uid)["unbewertet"][:6]]
            got = jf.items_by_ids(uid, ids) if ids else {}
            rate = [card(got[i]) for i in ids if i in got]
        return m.TasteState(known=modell.n, ready=modell.bereit, left=max(0, taste.BEREIT - modell.n), likes=d["mag"], dislikes=d["mag_nicht"],
                            decades=d["jahrzehnte"], text=text, to_rate=rate)

    def taste_cards(uid: str, ids: list[str]) -> list[m.Card]:
        got = jf.items_by_ids(uid, ids) if ids else {}
        return [card(got[i]) for i in ids if i in got]

    def split_ids(text: str) -> set[str]:
        return {item_id(x) for x in text.split(",") if x.strip()}

    def taste_changed(uid: str) -> None:
        try:
            svc.refresh_taste(uid)
        except Exception as e:      # die Antwort ist gespeichert; die Startseite zieht beim nächsten Erneuern nach
            logging.getLogger("uvicorn.error").warning("Geschmack: Startseite nicht erneuert: %s", type(e).__name__)

    TASTE_ANSWERS = {"love": 2, "like": 1, "dislike": -1, "never": -2}

    @v1.get("/taste", tags=["Geschmack"], summary="Was das System über den Geschmack weiß (mit `to_rate`: zu Ende gesehen, noch ohne Urteil)")
    def taste_summary(profile_id: str) -> m.TasteState:
        need_taste()
        return taste_state(user_id(profile_id), with_rate=True)

    @v1.get("/taste/swipe", tags=["Geschmack"], summary="Nächste Karten zum Wischen (Interessiert mich / Kein Interesse), nach dem bisherigen Geschmack, noch Unbekanntes bevorzugt")
    def taste_swipe(profile_id: str, kind: Literal["all", "movies", "series"] = "all", count: int = Query(6, ge=1, le=20),
                    exclude: str = Query("", description="Kennungen, die gerade schon gezeigt wurden (kommagetrennt)")) -> m.TasteCards:
        need_taste()
        uid = user_id(profile_id)
        modell = jf.geschmack_modell(uid)
        schon = split_ids(exclude) | jf.angespielte_titel(uid)
        picks = taste.wische(modell, jf.sichtbare_titel(uid), kind, count, schon, random.Random())
        items = taste_cards(uid, [t["Id"] for t in picks])
        return m.TasteCards(items=items, state=taste_state(uid), message=None if items else "Das war alles: zu diesen Titeln gibt es nichts Neues zu entscheiden.")

    @v1.get("/taste/duel", tags=["Geschmack"], summary="Zwei Titel mit Beschreibung: welcher weckt mehr Interesse?")
    def taste_duel(profile_id: str, kind: Literal["all", "movies", "series"] = "all",
                   exclude: str = Query("", description="Kennungen, die gerade schon gezeigt wurden (kommagetrennt)")) -> m.TasteDuel:
        need_taste()
        uid = user_id(profile_id)
        modell = jf.geschmack_modell(uid)
        schon = split_ids(exclude) | jf.angespielte_titel(uid)
        paar = taste.duell(modell, jf.sichtbare_titel(uid), kind, schon, random.Random())
        if not paar:
            return m.TasteDuel(state=taste_state(uid), message="Das war alles: zu diesen Titeln gibt es nichts Neues zu entscheiden.")
        a, b = taste_cards(uid, [paar[0]["Id"], paar[1]["Id"]])
        return m.TasteDuel(a=a, b=b, state=taste_state(uid))

    @v1.post("/taste/answer", tags=["Geschmack"], summary="Urteil zu einem Titel speichern (Wischen, Bewertung nach dem Film, Knopf im Detail)")
    def taste_answer(body: m.TasteAnswer) -> m.TasteState:
        need_taste()
        uid, iid = user_id(body.profile_id), item_id(body.id)
        try:
            jf.urteil_setzen(uid, iid, TASTE_ANSWERS[body.answer], body.source)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise HTTPException(404, "Titel unbekannt") from None
            raise
        taste_changed(uid)
        return taste_state(uid, with_rate=body.source == "bewertung")

    @v1.post("/taste/duel", tags=["Geschmack"], summary="Zweiervergleich auswerten: der Gewählte zählt als „Interessiert mich“, der andere schwächer als „Kein Interesse“")
    def taste_duel_answer(body: m.TasteDuelAnswer) -> m.TasteState:
        need_taste()
        uid, a, b = user_id(body.profile_id), item_id(body.a), item_id(body.b)
        if a == b:
            raise HTTPException(400, "Zwei verschiedene Titel")
        urteile = {"a": (1, -1), "b": (-1, 1), "both": (1, 1), "none": (-1, -1)}[body.pick]
        try:
            for iid, u in zip((a, b), urteile):
                jf.urteil_setzen(uid, iid, u, "duell")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise HTTPException(404, "Titel unbekannt") from None
            raise
        taste_changed(uid)
        return taste_state(uid)

    @v1.post("/taste/scores", tags=["Geschmack"], summary="Wie gut passen diese Titel zum Geschmack (-1 bis +1)? Für Vorschläge, die den Geschmack mitzählen (z. B. Kompass)")
    def taste_scores(body: m.TasteScores) -> m.TasteScoreResult:
        need_taste()
        uid = user_id(body.profile_id)
        modell = jf.geschmack_modell(uid)
        if not modell.bereit:
            return m.TasteScoreResult(ready=False, scores={})
        out = {}
        for i in body.ids:
            it = jf._items.get(i)
            if it is not None:
                out[i] = round(max(-1.0, min(1.0, modell.wert(it))), 3)
        return m.TasteScoreResult(ready=True, scores=out)

    @v1.delete("/taste", tags=["Geschmack"], summary="Den gelernten Geschmack dieses Profils vergessen (alle Urteile; das Sehverhalten bleibt)")
    def taste_forget_all(profile_id: str) -> m.TasteState:
        need_taste()
        uid = user_id(profile_id)
        jf.geschmack_vergessen(uid)
        taste_changed(uid)
        return taste_state(uid)

    @v1.delete("/taste/{id}", tags=["Geschmack"], summary="Das Urteil zu einem Titel zurücknehmen")
    def taste_forget(id: str, profile_id: str) -> m.TasteState:
        need_taste()
        uid = user_id(profile_id)
        jf.geschmack_vergessen(uid, item_id(id))
        taste_changed(uid)
        return taste_state(uid)

    @v1.get("/library/{kind}/surprise", tags=["Filme und Serien"],
            summary="Überrasch mich: ein zufälliger Titel mit den gewählten Filtern, bevorzugt ungesehen (404 mit Hinweis, wenn nichts passt)")
    def surprise(kind: m.Kind, profile_id: str, f: list[str] = Query([], description="Filter wie bei /library/{kind}")) -> m.Card:
        found = library.surprise(user_id(profile_id), kind, f)
        if not found:
            raise HTTPException(404, "Mit diesen Filtern gibt es nichts zum Überraschen")
        return found

    # ---- Wunschliste (nur Medienlotse) ----------------------------------------

    WISH_TEXT = {"verfuegbar": "Jetzt verfügbar", "offen": "Wartet auf Freigabe", "erledigt": "Erledigt", "abgelehnt": "Abgelehnt"}
    KIND = {"film": "movie", "serie": "series"}

    def wish_image(path: str | None) -> str | None:
        return f"/api/v1/wishes/image?path={path}" if path else None

    def wish_list(rows: list[dict]) -> m.WishList:
        items = [m.Wish(id=w["id"], kind=KIND[w["art"]], tmdb_id=w["tmdb"], title=w["titel"], year=w["jahr"], image=wish_image(w["poster"]),
                        status=w["status"], status_text=WISH_TEXT[w["status"]], note=w.get("notiz") or "", item_id=w.get("kennung")) for w in rows]
        return m.WishList(items=items, available=sum(w.status == "verfuegbar" for w in items), message=None if items else "Noch nichts gewünscht. Suche einen Titel, den du gern hättest.")

    def wishes_of(uid: str):
        if not hasattr(jf, "wuensche"):
            raise NichtUmgesetzt("Die Wunschliste gibt es nur mit dem Medienlotsen")
        return jf

    @v1.get("/wishes", tags=["Wunschliste"])
    def wishes(profile_id: str) -> m.WishList:
        uid = user_id(profile_id)
        return wish_list(wishes_of(uid).wuensche(uid))

    @v1.get("/wishes/search", tags=["Wunschliste"])
    def wishes_search(profile_id: str, q: str = Query("", max_length=100)) -> m.WishSearch:
        uid, q = user_id(profile_id), q.strip()
        src = wishes_of(uid)
        if len(q) < 2:
            return m.WishSearch(items=[], message="Gib mindestens zwei Zeichen ein.")
        try:
            hits = src.wunschsuche(uid, q)
        except urllib.error.HTTPError as e:
            raise HTTPException(503 if e.code in (502, 503) else 502, "Die Titelsuche ist gerade nicht verfügbar") from None
        items = [m.WishHit(kind=KIND[h["art"]], tmdb_id=h["tmdb"], title=h["titel"], year=h["jahr"], image=wish_image(h["poster"]), image_path=h["poster"],
                           overview=h.get("text") or None, item_id=h.get("kennung"), wished=h["gewuenscht"]) for h in hits]
        return m.WishSearch(items=items, message=None if items else f"Keine Treffer für „{q}“.")

    @v1.post("/wishes", tags=["Wunschliste"])
    def wish_add(body: m.WishRequest) -> m.WishList:
        uid = user_id(body.profile_id)
        art = {v: k for k, v in KIND.items()}[body.kind]
        try:
            return wish_list(wishes_of(uid).wunsch_neu(uid, art, body.tmdb_id, body.title, body.year, body.image_path))
        except urllib.error.HTTPError as e:
            if e.code == 400:
                raise HTTPException(400, "Dieser Wunsch ist unvollständig") from None
            raise

    @v1.delete("/wishes/{wish_id}", tags=["Wunschliste"])
    def wish_remove(wish_id: int, profile_id: str) -> m.WishList:
        uid = user_id(profile_id)
        try:
            return wish_list(wishes_of(uid).wunsch_weg(uid, wish_id))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise HTTPException(404, "Wunsch nicht gefunden") from None
            raise

    @v1.get("/favorites", tags=["Filme und Serien"])
    def favorites(profile_id: str) -> m.RowList:
        uid = user_id(profile_id)
        rows = [m.Row(id=kind, title=title, items=[card(i) for i in library.favorites(uid, kind)])
                for kind, title in (("movies", "Filme"), ("series", "Serien"))]
        rows = [r for r in rows if r.items]
        return m.RowList(rows=rows, message=None if rows else
                         "Meine Liste ist leer. Wähle bei einem Film oder einer Serie „Auf Meine Liste“." if getattr(jf, "hat_merkliste", False)
                         else "Noch keine Favoriten. Wähle bei einem Film oder einer Serie „Zu Favoriten“.")

    app.include_router(v1)
    app.include_router(offen)
    app.include_router(media, dependencies=[geraet])
    app.include_router(build_update_router())

    # ---- System ------------------------------------------------------------

    @app.get("/healthz", tags=["System"])
    def healthz() -> dict:
        return {"ok": True}

    # ---- Weboberfläche -----------------------------------------------------

    @app.get("/", include_in_schema=False)
    def web() -> HTMLResponse:
        page = (WEB / "index.html").read_text("utf-8").replace("{{name}}", escape(config.APP_NAME))
        return HTMLResponse(page, headers={"Content-Security-Policy": CSP, "Cache-Control": "no-cache"})

    app.mount("/web", WebFiles(directory=WEB, check_dir=False), name="web")
    return app


def app() -> FastAPI:
    """Startpunkt für `uvicorn --factory recommender.main:app`."""
    from .lotse import Lotse
    if not (config.LOTSE_URL and config.LOTSE_TOKEN):
        raise RuntimeError("LOTSE_URL und LOTSE_TOKEN fehlen")
    lotse = Lotse(config.LOTSE_URL, config.LOTSE_TOKEN)
    lotse.auffrischen()
    return create_app(lotse, Index().load_data(lotse.index_daten()), Tmdb(config.TMDB_API_KEY, config.TMDB_LANGUAGE),
                      config.REFRESH_INTERVAL, config.DATA_DIR / "catalog.json", media_router=build_lotse_router(lotse))
