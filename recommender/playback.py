"""Wiedergabe aushandeln und Fortschritt speichern."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode

from .jellyfin import Jellyfin, JellyfinError, norm_id
from .models import (Playback, PlaybackRequest, ProgressRequest, ProgressResult,
                     SubtitleTrack, Track, Version)
from .present import TICKS_PER_MS, card, distinct_sources, streams_of, to_ms, version_labels

MIN_RESUME_MS = 30_000  # vorher wird nichts gespeichert und nichts gelöscht
MAX_RESUME = 0.90   # darüber als gesehen
MAX_VERSION_TRIES = 3
SECRET_KEYS = {"apikey", "api_key", "token", "access_token", "x-emby-token"}
_SAFE_KEY = re.compile(r"^[\w.-]{1,60}$")
_SAFE_VALUE = re.compile(r"^[\w.,:=@+ -]{0,300}$")


def safe_query(query: str) -> str:
    """Query ohne Schlüssel und ohne unerwartete Zeichen."""
    return urlencode([(k, v) for k, v in parse_qsl(query, keep_blank_values=True)
                      if k.lower() not in SECRET_KEYS and _SAFE_KEY.match(k) and _SAFE_VALUE.match(v)])


def device_profile(req: PlaybackRequest) -> dict:
    c = req.client
    video, audio = ",".join(c.video_codecs), ",".join(c.audio_codecs)
    # In TS passen nur diese Formate; alles andere wandelt Jellyfin in das erste davon um.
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


def direct_source(req: PlaybackRequest, sources: list[dict]) -> dict | None:
    """Die Fassung, wenn das Gerät sie sicher im Original abspielen kann, sonst None.

    Jellyfin öffnet und prüft eine Streamquelle bei jeder Anfrage neu. Das dauert 2 bis 30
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


def _negotiate(jf: Jellyfin, req: PlaybackRequest, uid: str, iid: str, start_ms: int,
               device: str, version_ids: list[str]) -> tuple[dict, dict]:
    """Fragt gezielt eine Version an; ohne Vorgabe die nächste, wenn eine Quelle ausfällt.

    Ohne MediaSourceId prüft Jellyfin alle Versionen eines Titels nacheinander. Bei
    Titeln mit vielen Streamquellen dauert das über eine Minute.
    """
    subtitles_off = req.subtitle_index is None or req.subtitle_index < 0
    body = {
        "UserId": uid, "DeviceProfile": device_profile(req), "StartTimeTicks": start_ms * TICKS_PER_MS,
        "MaxStreamingBitrate": req.client.max_bitrate, "EnableDirectPlay": True,
        "EnableDirectStream": True, "EnableTranscoding": True,
        # Ohne Auswahl bleiben Untertitel aus, sonst brennt Jellyfin Standarduntertitel ein.
        "SubtitleStreamIndex": -1 if subtitles_off else req.subtitle_index,
    }
    if req.audio_index is not None:
        body["AudioStreamIndex"] = req.audio_index
    wanted = [norm_id(req.version_id)] if req.version_id else version_ids[:MAX_VERSION_TRIES] or [None]
    error = JellyfinError(404)
    for version in wanted:
        ask = {**body, "MediaSourceId": version} if version else body
        try:
            data = jf.playback_info(uid, iid, ask, device)
            if any("/live.m3u8" in (s.get("TranscodingUrl") or "") for s in data.get("MediaSources") or []):
                # Laufzeit noch unbekannt, die Prüfung eben hat sie erst ermittelt: gleich noch einmal.
                data = jf.playback_info(uid, iid, ask, device)
        except JellyfinError as e:
            error = e
            continue
        sources = data.get("MediaSources") or []
        src = next((s for s in sources if norm_id(s["Id"]) == version), sources[0] if sources else None)
        if src and (src.get("SupportsDirectPlay") or src.get("TranscodingUrl")):
            return data, src
        error = JellyfinError(415 if src else 404)
    raise error


def open_playback(jf: Jellyfin, req: PlaybackRequest) -> Playback:
    uid, iid = norm_id(req.profile_id), norm_id(req.item_id)
    item = jf.item(uid, iid)
    if item.get("Type") == "Series":
        episode = jf.next_up(uid, iid)
        if not episode:
            raise JellyfinError(404)
        item = jf.item(uid, norm_id(episode["Id"]))
        iid = norm_id(item["Id"])
    info = card(item)
    start_ms = info.position_ms if req.start_ms is None else req.start_ms

    device = f"kino-{uuid.uuid4().hex[:12]}"
    versions = distinct_sources(item.get("MediaSources") or [])
    direct = direct_source(req, versions)
    data, src = ({}, direct) if direct else _negotiate(
        jf, req, uid, iid, start_ms, device, [norm_id(v["Id"]) for v in versions])
    sid = norm_id(src["Id"])

    if direct or src.get("SupportsDirectPlay"):
        mode, url = "direct", f"/api/v1/stream/{iid}?version={sid}"
    else:
        mode = "hls"
        url = f"/api/v1/hls/{iid}/master.m3u8?" + safe_query(src["TranscodingUrl"].partition("?")[2])

    streams = src.get("MediaStreams") or []
    audio = req.audio_index if req.audio_index is not None else src.get("DefaultAudioStreamIndex")
    unread = direct is not None and not streams
    nxt = jf.episode_after(uid, item) if item.get("Type") == "Episode" else None
    return Playback(
        item_id=iid, session_id=f"{device}.{data.get('PlaySessionId') or ''}",
        title=info.title, subtitle=info.subtitle, mode=mode, url=url, start_ms=start_ms,
        duration_ms=to_ms(src.get("RunTimeTicks")) or (None if unread else info.runtime_ms),
        versions=[Version(id=norm_id(s["Id"]), label=label, selected=norm_id(s["Id"]) == sid)
                  for s, label in zip(versions or [src], version_labels(versions or [src]))],
        audio_tracks=[Track(index=s["Index"], label=s.get("DisplayTitle") or "Tonspur",
                            selected=s["Index"] == audio) for s in streams if s["Type"] == "Audio"],
        subtitle_tracks=[SubtitleTrack(
            index=s["Index"], label=s.get("DisplayTitle") or "Untertitel",
            selected=s["Index"] == req.subtitle_index,
            url=f"/api/v1/subtitles/{iid}/{sid}/{s['Index']}.vtt" if s.get("IsTextSubtitleStream") else None,
        ) for s in streams if s["Type"] == "Subtitle"],
        next=card(nxt) if nxt else None,
    )


def save_progress(jf: Jellyfin, req: ProgressRequest) -> ProgressResult:
    """Schreibt die Position in die Nutzerdaten des Profils.

    Jellyfin ordnet API-Key-Sitzungen keinem Benutzer zu. /Sessions/Playing würde den
    Fortschritt daher nicht am Profil speichern, /UserItems/…/UserData tut es.
    """
    uid, iid = norm_id(req.profile_id), norm_id(req.item_id)
    try:  # erst speichern: Die Oberfläche lädt gleich nach dem Stopp neu
        return _save_position(jf, req, uid, iid)
    finally:
        _release(jf, req, iid)


def _release(jf: Jellyfin, req: ProgressRequest, iid: str) -> None:
    """Transkodierung am Leben halten oder beenden."""
    device, _, play_session = (req.session_id or "").partition(".")
    if not re.fullmatch(r"[0-9a-f]{32}", play_session):
        return
    try:
        if req.event == "stop":
            jf.call("POST", "/Sessions/Playing/Stopped", device_id=device, body={"ItemId": iid, "PlaySessionId": play_session})
        else:
            jf.call("POST", "/Sessions/Playing/Ping", device_id=device, playSessionId=play_session)
    except JellyfinError:
        pass  # Jellyfin räumt Transkodierungen auch selbst auf


def _save_position(jf: Jellyfin, req: ProgressRequest, uid: str, iid: str) -> ProgressResult:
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
