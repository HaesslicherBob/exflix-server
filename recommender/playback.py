"""Wiedergabe aushandeln und Fortschritt speichern."""
from __future__ import annotations

from typing import TYPE_CHECKING

import re
import threading
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode
from . import config
from .backend import BackendError, norm_id
from .models import (Intro, Outro, PlayHint, Playback, Trickplay, PlaybackRequest, ProgressRequest, ProgressResult,
                     SubtitleTrack, Track, Version)
from .present import (TICKS_PER_MS, card, distinct_sources, is_local_file, source_names, streams_of, to_ms,
                      version_details, version_labels)

if TYPE_CHECKING:
    from .lotse import Lotse

MIN_RESUME_MS = 30_000  # vorher wird nichts gespeichert und nichts gelöscht
MAX_RESUME = 0.90   # darüber als gesehen
MAX_VERSION_TRIES = 3
SECRET_KEYS = {"apikey", "api_key", "token", "access_token", "x-emby-token"}
_SAFE_KEY = re.compile(r"^[\w.-]{1,60}$")
_SAFE_VALUE = re.compile(r"^[\w.,:=@+ -]{0,300}$")


OFFLINE_NOTE = "NAS ist aus"


class Unavailable(Exception):
    """Keine (oder nicht die gewünschte) Fassung ist gerade abspielbar."""


class Availability:
    """Erkennt NAS-Fassungen, die gerade nur Platzhalter sind.

    Ist das NAS aus, legt der Medienlotse leere Dateien mit Name und Größe des Originals
    an, damit der Titel erhalten bleibt. Ihr Anfang besteht nur aus Nullbytes.
    """

    TTL = 60

    def __init__(self, jf: Lotse):
        self.jf = jf
        self._seen: dict[str, tuple[float, bool]] = {}
        self._lock = threading.Lock()

    def offline(self, item_id: str, source: dict) -> bool:
        if not is_local_file(source):
            return False
        sid = norm_id(source["Id"])
        with self._lock:
            hit = self._seen.get(sid)
        if hit and time.monotonic() - hit[0] < self.TTL:
            return hit[1]
        try:
            head = self.jf.first_bytes(item_id, sid)
            empty = bool(head) and not any(head)
        except BackendError:
            return False  # unbekannt: nicht verstecken, die Wiedergabe meldet den Fehler selbst
        with self._lock:
            self._seen[sid] = (time.monotonic(), empty)
        return empty

    def offline_ids(self, item_id: str, sources: list[dict]) -> set[str]:
        return {norm_id(s["Id"]) for s in sources if self.offline(item_id, s)}


def describe_versions(sources: list[dict], offline: set[str], selected: str | None) -> list[Version]:
    names = source_names(sources)
    return [Version(id=norm_id(s["Id"]), label=label, selected=norm_id(s["Id"]) == selected, source=name,
                    details=version_details(s), available=norm_id(s["Id"]) not in offline,
                    note=OFFLINE_NOTE if norm_id(s["Id"]) in offline else None)
            for s, label, name in zip(sources, version_labels(sources), names)]


def default_version(sources: list[dict], offline: set[str]) -> str | None:
    """Was „Abspielen“ ohne Auswahl nimmt: die erste abspielbare Fassung in der Reihenfolge des Unterbaus."""
    return next((norm_id(s["Id"]) for s in sources if norm_id(s["Id"]) not in offline), None)


def safe_query(query: str) -> str:
    """Query ohne Schlüssel und ohne unerwartete Zeichen."""
    return urlencode([(k, v) for k, v in parse_qsl(query, keep_blank_values=True)
                      if k.lower() not in SECRET_KEYS and _SAFE_KEY.match(k) and _SAFE_VALUE.match(v)])


def device_profile(req: PlaybackRequest) -> dict:
    c = req.client
    video, audio = ",".join(c.video_codecs), ",".join(c.audio_codecs)
    # In TS passen nur diese Formate; alles andere wandelt der Unterbau in das erste davon um.
    target = ",".join(v for v in c.video_codecs if v in ("h264", "hevc")) or "h264" if c.hls_container == "ts" else video
    return {
        "MaxStreamingBitrate": c.max_bitrate,
        "DirectPlayProfiles": [{"Type": "Video", "Container": ",".join(c.containers),
                                "VideoCodec": video, "AudioCodec": audio}],
        "TranscodingProfiles": [{"Type": "Video", "Container": c.hls_container, "Protocol": "hls", "Context": "Streaming",
                                 "VideoCodec": target, "AudioCodec": "aac", "MaxAudioChannels": "6",
                                 "MinSegments": 1, "BreakOnNonKeyFrames": False}],
        "ContainerProfiles": [], "CodecProfiles": [],
        "SubtitleProfiles": [{"Format": "vtt", "Method": "External"}],
    }


_LANG = {"de": "de", "deu": "de", "ger": "de", "german": "de", "deutsch": "de", "en": "en", "eng": "en", "english": "en", "englisch": "en",
         "fr": "fr", "fra": "fr", "fre": "fr", "french": "fr", "es": "es", "spa": "es", "spanish": "es", "it": "it", "ita": "it", "italian": "it",
         "ja": "ja", "jpn": "ja", "japanese": "ja", "tr": "tr", "tur": "tr", "turkish": "tr"}


def _lang(code: str | None) -> str:
    c = (code or "").strip().lower()
    return _LANG.get(c) or _LANG.get(c[:2]) or c


def preferred_tracks(src: dict, prefs: dict, original: str | None = None) -> tuple[int | None, int | None]:
    """(Tonspur, Untertitel) nach der Voreinstellung des Profils; None = nichts Besonderes (Standardspur, Untertitel aus).

    Ton: Rangfolge der Wunschsprachen ("de,en,orig", `orig` = Originalsprache des Titels laut TMDB, hier `original`); die erste, die die Fassung
    hat (die Spur mit den meisten Kanälen, kein Kommentar). Hat sie keine, bleibt die Standardspur. Untertitel nur als Text (WebVTT),
    Bildformate bleiben der manuellen Wahl überlassen, weil sie eingebrannt werden müssten.
    Modi: erzwungen = nur erzwungene Spur; fremdsprachig = zusätzlich eine normale Spur, wenn der Ton nicht in dieser Sprache ist; immer.
    """
    audio, subs = streams_of(src, "Audio"), streams_of(src, "Subtitle")
    pick = None
    for token in [t for t in str(prefs.get("audio") or "").split(",") if t.strip()]:
        want = _lang(original) if token.strip().lower() in ("orig", "original") else _lang(token.strip())
        if not want:
            continue
        match = [a for a in audio if _lang(a.get("Language")) == want and "comment" not in (a.get("DisplayTitle") or "").lower()]
        pick = max(match, key=lambda a: a.get("Channels") or 0, default=None)
        if pick:
            break
    default = next((a for a in audio if a["Index"] == src.get("DefaultAudioStreamIndex")), audio[0] if audio else None)
    heard = _lang((pick or default or {}).get("Language"))
    mode, sub_lang = prefs.get("mode") or "aus", _lang(prefs.get("subtitle") or "de")
    chosen = None
    if mode != "aus":
        text = [s for s in subs if s.get("IsTextSubtitleStream") and _lang(s.get("Language")) == sub_lang]
        forced = [s for s in text if s.get("IsForced")]
        normal = [s for s in text if not s.get("IsForced")]
        if mode == "erzwungen":
            chosen = (forced or [None])[0]
        elif mode == "immer" or (mode == "fremdsprachig" and heard != sub_lang):
            chosen = (normal or forced or [None])[0]
        else:                                     # fremdsprachig, aber der Ton ist schon in der Sprache: höchstens erzwungene
            chosen = (forced or [None])[0]
    audio_index = pick["Index"] if pick and (not default or pick["Index"] != default["Index"]) else None
    return audio_index, chosen["Index"] if chosen else None


def direct_source(req: PlaybackRequest, sources: list[dict]) -> dict | None:
    """Die Fassung, wenn das Gerät sie sicher im Original abspielen kann, sonst None.

    Der Unterbau öffnet und prüft eine Streamquelle bei jeder Anfrage neu. Das dauert 2 bis 30
    Sekunden und ist unnötig, wenn die Spuren schon bekannt sind oder das Gerät sie selbst liest.
    """
    wanted = norm_id(req.version_id) if req.version_id else None
    src = next((s for s in sources if not wanted or norm_id(s["Id"]) == wanted), None)
    if not src or (req.subtitle_index is not None and req.subtitle_index >= 0):
        return None
    c, video, audio = req.client, streams_of(src, "Video"), streams_of(src, "Audio")
    if not video:
        ending = (src.get("Path") or "").partition("?")[0].rpartition(".")[2].lower()
        known = src.get("Protocol") == "Http" and ending in c.containers
        return src if known and c.reads_tracks and req.audio_index is None else None
    default = next((a for a in audio if a["Index"] == src.get("DefaultAudioStreamIndex")), audio[0] if audio else None)
    if req.audio_index is not None and (not default or req.audio_index != default["Index"]):
        return None
    fits = (set((src.get("Container") or "").lower().split(",")) & set(c.containers)
            and video[0].get("Codec") in c.video_codecs and (not default or default.get("Codec") in c.audio_codecs)
            and (src.get("Bitrate") or 0) <= c.max_bitrate)
    return {**src, "DefaultAudioStreamIndex": default["Index"] if default else None} if fits else None


def _negotiate(jf: Lotse, req: PlaybackRequest, uid: str, iid: str, start_ms: int,
               device: str, version_ids: list[str]) -> tuple[dict, dict]:
    """Fragt gezielt eine Version an; ohne Vorgabe die nächste, wenn eine Quelle ausfällt.

    Ohne MediaSourceId prüft der Unterbau alle Versionen eines Titels nacheinander. Bei
    Titeln mit vielen Streamquellen dauert das über eine Minute.
    """
    subtitles_off = req.subtitle_index is None or req.subtitle_index < 0
    body = {
        "UserId": uid, "DeviceProfile": device_profile(req), "StartTimeTicks": start_ms * TICKS_PER_MS,
        "MaxStreamingBitrate": req.client.max_bitrate, "EnableDirectPlay": True,
        "EnableDirectStream": True, "EnableTranscoding": True,
        # Ohne Auswahl bleiben Untertitel aus, sonst brennt der Unterbau Standarduntertitel ein.
        "SubtitleStreamIndex": -1 if subtitles_off else req.subtitle_index,
    }
    if req.audio_index is not None:
        body["AudioStreamIndex"] = req.audio_index
    wanted = [norm_id(req.version_id)] if req.version_id else version_ids[:MAX_VERSION_TRIES] or [None]
    error = BackendError(404)
    for version in wanted:
        ask = {**body, "MediaSourceId": version} if version else body
        try:
            data = jf.playback_info(uid, iid, ask, device)
            if any("/live.m3u8" in (s.get("TranscodingUrl") or "") for s in data.get("MediaSources") or []):
                # Laufzeit noch unbekannt, die Prüfung eben hat sie erst ermittelt: gleich noch einmal.
                data = jf.playback_info(uid, iid, ask, device)
        except BackendError as e:
            error = e
            continue
        sources = data.get("MediaSources") or []
        src = next((s for s in sources if norm_id(s["Id"]) == version), sources[0] if sources else None)
        if src and (src.get("SupportsDirectPlay") or src.get("TranscodingUrl")):
            return data, src
        error = BackendError(415 if src else 404)
    raise error


def open_playback(jf: Lotse, req: PlaybackRequest, availability: Availability | None = None) -> Playback:
    uid, iid = norm_id(req.profile_id), norm_id(req.item_id)
    item = jf.item(uid, iid)
    if item.get("Type") == "Series":
        episode = jf.next_up(uid, iid)
        if not episode:
            raise BackendError(404)
        item = jf.item(uid, norm_id(episode["Id"]))
        iid = norm_id(item["Id"])
    info = card(item)
    start_ms = info.position_ms if req.start_ms is None else req.start_ms

    device = f"kino-{uuid.uuid4().hex[:12]}"
    versions = distinct_sources(item.get("MediaSources") or [])
    nachladen = getattr(jf, "analyse_nachladen", None)
    if nachladen:      # eben erst analysierte Fassung: Dauer und Spuren frisch holen (nur die gewünschte bzw. erste)
        wanted = norm_id(req.version_id) if req.version_id else None
        for v in versions:
            if not wanted or norm_id(v["Id"]) == wanted:
                nachladen(v)
                break
    offline = availability.offline_ids(iid, versions) if availability else set()
    if req.version_id and norm_id(req.version_id) in offline:
        raise Unavailable(f"Diese Fassung ist gerade nicht verfügbar: {OFFLINE_NOTE}. Wähle eine andere Fassung.")
    playable = [v for v in versions if norm_id(v["Id"]) not in offline]
    if versions and not playable:
        raise Unavailable(f"Dieser Titel liegt nur auf dem NAS, und das {OFFLINE_NOTE}.")
    prefs = getattr(jf, "profile_prefs", None)
    if prefs and req.audio_index is None and req.subtitle_index is None and (playable or versions):
        # Erster Start ohne Wahl des Geräts: Voreinstellung des Profils anwenden
        wanted = norm_id(req.version_id) if req.version_id else None
        basis = next((v for v in (playable or versions) if not wanted or norm_id(v["Id"]) == wanted), None)
        if basis:
            a, s = preferred_tracks(basis, prefs(uid), item.get("OriginalLanguage"))
            req = req.model_copy(update={"audio_index": a, "subtitle_index": s})
    direct = direct_source(req, playable)
    data, src = ({}, direct) if direct else _negotiate(
        jf, req, uid, iid, start_ms, device, [norm_id(v["Id"]) for v in playable])
    sid = norm_id(src["Id"])

    if direct or src.get("SupportsDirectPlay"):
        mode, url = "direct", f"/api/v1/stream/{iid}?version={sid}"
    else:
        mode = "hls"
        url = f"/api/v1/hls/{iid}/master.m3u8?" + safe_query(src["TranscodingUrl"].partition("?")[2])

    streams = src.get("MediaStreams") or []
    audio = req.audio_index if req.audio_index is not None else src.get("DefaultAudioStreamIndex")
    nxt = jf.episode_after(uid, item) if item.get("Type") == "Episode" else None
    extras = _extras(jf, item)
    return Playback(
        rate=item.get("Type") == "Movie" and bool(getattr(jf, "hat_geschmack", False)),
        item_id=iid, session_id=f"{device}.{data.get('PlaySessionId') or ''}",
        title=info.title, subtitle=info.subtitle, mode=mode, url=url, start_ms=start_ms,
        duration_ms=to_ms(src.get("RunTimeTicks")) or info.runtime_ms,   # auch ungelesen: sonst zählt im Browser die bisher gepufferte Länge (MKV ohne Dauer im Kopf)
        duration_estimated=not to_ms(src.get("RunTimeTicks")),
        versions=describe_versions(versions or [src], offline, sid),
        audio_tracks=[Track(index=s["Index"], label=s.get("DisplayTitle") or "Tonspur",
                            selected=s["Index"] == audio) for s in streams if s["Type"] == "Audio"],
        subtitle_tracks=[SubtitleTrack(
            index=s["Index"], label=s.get("DisplayTitle") or "Untertitel",
            selected=s["Index"] == req.subtitle_index,
            url=f"/api/v1/subtitles/{iid}/{sid}/{s['Index']}.vtt" if s.get("IsTextSubtitleStream") else None,
        ) for s in streams if s["Type"] == "Subtitle"],
        next=card(nxt) if nxt else None,
        intro=intro_of(extras),
        outro=outro_of(extras),
        trickplay=_trickplay(jf, iid, sid),
        retry_max=config.PLAYBACK_RETRIES,
    )


def _trickplay(jf: Lotse, iid: str, sid: str) -> Trickplay | None:
    if not hasattr(jf, "trickplay_info"):
        return None
    i = jf.trickplay_info(iid, sid)
    if not i:
        return None
    return Trickplay(interval_ms=i["intervall_ms"], width=i["breite"], height=i["hoehe"], count=i["anzahl"],
                     url_template=f"/api/v1/trickplay/{iid}/{sid}/{{n}}.jpg")


def _extras(jf: Lotse, item: dict) -> dict:
    """Intro und Abspann in einem Aufruf (nur mit dem Medienlotsen und nur bei Folgen)."""
    if item.get("Type") != "Episode" or not hasattr(jf, "folge_extras"):
        return {}
    return jf.folge_extras(norm_id(item["Id"]))


def outro_of(extras: dict) -> Outro | None:
    o = extras.get("outro")
    if not o or not o.get("vor_ende"):
        return None
    return Outro(lead_ms=int(o["vor_ende"]) * 1000, auto_ms=int(o.get("weiter_nach") or 0) * 1000)


def intro_of(extras: dict) -> Intro | None:
    zeiten = extras.get("intro")
    if not zeiten or zeiten.get("von") is None or zeiten.get("bis") is None or zeiten["bis"] <= zeiten["von"]:
        return None
    return Intro(start_ms=int(zeiten["von"] * 1000), end_ms=int(zeiten["bis"] * 1000))


def save_progress(jf: Lotse, req: ProgressRequest) -> ProgressResult:
    """Schreibt die Position in die Nutzerdaten des Profils."""
    uid, iid = norm_id(req.profile_id), norm_id(req.item_id)
    try:  # erst speichern: Die Oberfläche lädt gleich nach dem Stopp neu
        return _save_position(jf, req, uid, iid)
    finally:
        _release(jf, req, iid)


def _release(jf: Lotse, req: ProgressRequest, iid: str) -> None:
    """Transkodierung am Leben halten oder beenden."""
    device, _, play_session = (req.session_id or "").partition(".")
    if not re.fullmatch(r"[0-9a-f]{32}", play_session):
        return
    try:
        if req.event == "stop":
            jf.report_stopped(device, iid, play_session)
        else:
            jf.report_ping(device, play_session)
    except BackendError:
        pass  # Umwandlungen räumt der Unterbau auch selbst auf


def _save_position(jf: Lotse, req: ProgressRequest, uid: str, iid: str) -> ProgressResult:
    if req.event == "start" or req.position_ms is None or req.position_ms < MIN_RESUME_MS:
        return ProgressResult(saved=False)
    duration = req.duration_ms or to_ms(jf.item(uid, iid).get("RunTimeTicks")) or 0
    now = datetime.now(timezone.utc).isoformat()
    if req.event == "stop" and duration and req.position_ms >= duration * MAX_RESUME:
        count = (jf.user_data(uid, iid).get("PlayCount") or 0) + 1
        jf.save_user_data(uid, iid, {"Played": True, "PlayCount": count,
                                     "PlaybackPositionTicks": 0, "LastPlayedDate": now})
        return ProgressResult(saved=True, played=True)
    jf.save_user_data(uid, iid, {"PlaybackPositionTicks": req.position_ms * TICKS_PER_MS, "LastPlayedDate": now})
    return ProgressResult(saved=True)


def _mbs(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + " MB/s"


def _fehler_text(h: dict) -> str:
    """Die Fehlerart aus dem Medienlotsen in Worte (ohne Adresse, ohne Zugangsdaten)."""
    if h.get("art") == "http":
        s = h.get("status")
        return f"antwortet mit Fehler {s}" if isinstance(s, int) else "antwortet mit einem Fehler"
    if h.get("art") == "zeit":
        return "antwortet nicht rechtzeitig"
    return "ist nicht erreichbar"


def _abschnitte(x) -> list[list[float]]:
    """Geladene Teile [von, bis] (Anteil 0..1) aus dem Medienlotsen; Unbrauchbares wird weggelassen."""
    out: list[list[float]] = []
    for a in x if isinstance(x, list) else []:
        try:
            v, b = float(a[0]), float(a[1])
        except (TypeError, ValueError, IndexError):
            continue
        v, b = max(0.0, v), min(1.0, b)
        if b > v:
            out.append([round(v, 4), round(b, 4)])
    return out[:200]


def play_hint(raw: dict | None) -> PlayHint:
    """Macht aus dem Zustand des Medienlotsen einen verständlichen Hinweis für Ladebildschirm und Fehlermeldung.

    Nur Art und Zahlen kommen vom Medienlotsen; Namen, Adressen und Zugangsdaten gibt es hier nicht."""
    raw = raw or {}
    rate = raw.get("rate_mbs")
    done = None
    if raw.get("gesamt_mb") and raw.get("geladen_mb") is not None:
        done = max(0, min(100, int(100 * raw["geladen_mb"] / raw["gesamt_mb"])))
    h = raw.get("hinweis") or {}
    code = h.get("code")
    teile = _abschnitte(raw.get("abschnitte"))
    if code == "langsam":
        r, grenze = h.get("rate_mbs"), raw.get("grenze_mbs")
        text = f"Der Anbieter lädt gerade nur mit {_mbs(r)}" + (f" (gewünscht: ab {_mbs(grenze)})" if grenze else "") + ". Das dauert etwas länger."
        sev = "warn"
    elif code == "wechsel":
        text = (f"Der Anbieter war zu langsam ({_mbs(h['rate_mbs'])}). Es wird ein anderer Anbieter genutzt."
                if h.get("rate_mbs") is not None else "Der Anbieter war zu langsam. Es wird ein anderer Anbieter genutzt.")
        sev = "warn"
    elif code == "anbieter_aus":
        text = f"Der Anbieter {_fehler_text(h)}. " + ("Ein anderer Anbieter springt ein." if h.get("gewechselt") else "Es wird weiter versucht.")
        sev = "warn" if h.get("gewechselt") else "error"
    elif code == "ersatz":
        text = "Die gewählte Fassung ist gerade nicht verfügbar. Eine andere Fassung springt ein."
        sev = "info"
    elif code == "abbruch":
        p = h.get("prozent")
        text = f"Das Laden wurde unterbrochen{f' (bei {p} %)' if p is not None else ''}: Der Anbieter {_fehler_text(h)}. Die Wiedergabe versucht es erneut."
        sev = "error"
    elif code == "belegt":
        text, sev = "Der Anbieter erlaubt gerade keine weitere Verbindung. Bitte einen Moment warten.", "error"
    elif code == "keine_quelle":
        text, sev = "Zurzeit ist keine Quelle erreichbar.", "error"
    else:
        return PlayHint(rate_mbs=rate, loaded_percent=done, buffered=teile)
    return PlayHint(code=code, severity=sev, text=text, rate_mbs=rate if rate is not None else h.get("rate_mbs"), loaded_percent=done, buffered=teile)
