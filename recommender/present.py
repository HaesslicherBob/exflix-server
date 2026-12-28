"""Macht aus den Rohdaten des Unterbaus anzeigefertige Karten. Alle Texte und Regeln liegen hier."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Any
from .backend import norm_id
from .models import Card, Detail, Flags, Images, Person, PersonDetail, Profile, Season

TICKS_PER_MS = 10_000
COLORS = ["#c8322b", "#2f6fb3", "#2e8b57", "#c77d1e", "#7d4bb0", "#16859a"]
TYPES = {"Movie": "movie", "Series": "series", "Episode": "episode"}
_TAG = re.compile(r"\s*\[(?:tmdb|imdb|tvdb|zap2it)id-[0-9a-zA-Z]+\]\s*")


def clean_name(name: str | None, year: int | None = None) -> str:
    out = _TAG.sub(" ", name or "").strip()
    if year:
        out = re.sub(rf"\s*\({year}\)$", "", out)
    return out or "Ohne Titel"


def to_ms(ticks: int | None) -> int | None:
    return int(ticks // TICKS_PER_MS) if ticks else None


def duration_text(ms: int) -> str:
    minutes = max(1, round(ms / 60_000))
    h, m = divmod(minutes, 60)
    if not h:
        return f"{m} Min."
    return f"{h} Std. {m} Min." if m else f"{h} Std."


def age_text(rating: str | None) -> str | None:
    """Vereinheitlicht "FSK-16", "DE-16" und "16" zu "FSK 16"; andere Systeme bleiben."""
    if not rating:
        return None
    m = re.fullmatch(r"(?:FSK|DE|GER)?[\s:/-]*(\d{1,2})", rating.strip(), re.I)
    return f"FSK {int(m.group(1))}" if m else rating.strip()


def img(item_id: str, kind: str, tag: str | None = None) -> str:
    return f"/api/v1/img/{norm_id(item_id)}?type={kind}" + (f"&tag={tag}" if tag else "")


def images(it: dict) -> Images:
    tags, own = it.get("ImageTags") or {}, it.get("BackdropImageTags") or []
    iid, parent = it["Id"], it.get("ParentBackdropImageTags") or []
    primary = img(iid, "Primary", tags["Primary"]) if tags.get("Primary") else None
    thumb = img(iid, "Thumb", tags["Thumb"]) if tags.get("Thumb") else None
    backdrop = img(iid, "Backdrop", own[0]) if own else None
    if not backdrop and parent and it.get("ParentBackdropItemId"):
        backdrop = img(it["ParentBackdropItemId"], "Backdrop", parent[0])
    logo = img(iid, "Logo", tags["Logo"]) if tags.get("Logo") else None
    if not logo and it.get("ParentLogoItemId") and it.get("ParentLogoImageTag"):
        logo = img(it["ParentLogoItemId"], "Logo", it["ParentLogoImageTag"])
    if it.get("Type") == "Episode":
        series_tag = it.get("SeriesPrimaryImageTag")
        poster = img(it["SeriesId"], "Primary", series_tag) if series_tag and it.get("SeriesId") else None
        return Images(card=primary or thumb or backdrop, poster=poster, backdrop=backdrop or primary, logo=logo)
    return Images(card=thumb or backdrop or primary, poster=primary, backdrop=backdrop or thumb, logo=logo)


def episode_label(it: dict) -> str:
    s, e = it.get("ParentIndexNumber"), it.get("IndexNumber")
    name = clean_name(it.get("Name"))
    number = " ".join(p for p in (f"S{s}" if s is not None else "", f"F{e}" if e is not None else "") if p)
    return f"{number} · {name}" if number else name


def card(it: dict, in_season: bool = False) -> Card:
    """`in_season`: Folge innerhalb ihrer Staffel, der Folgentitel ist dann die Überschrift."""
    kind = TYPES.get(it.get("Type") or "", "movie")
    year, runtime = it.get("ProductionYear"), to_ms(it.get("RunTimeTicks"))
    ud: dict[str, Any] = it.get("UserData") or {}
    position = to_ms(ud.get("PlaybackPositionTicks")) or 0
    title, subtitle = clean_name(it.get("Name"), year), None
    if kind == "episode":
        if in_season:
            number = it.get("IndexNumber")
            title = f"{number}. {title}" if number is not None else title
        else:
            title, subtitle = clean_name(it.get("SeriesName")), episode_label(it)

    meta = [str(year)] if year and not in_season else []
    if runtime and kind != "series":
        meta.append(duration_text(runtime))
    age = age_text(it.get("OfficialRating"))
    if age:
        meta.append(age)
    if it.get("CommunityRating"):
        meta.append(("IMDb " if it.get("RatingSource") == "imdb" else "★ ") + f"{it['CommunityRating']:.1f}".replace(".", ","))

    progress = progress_text = None
    if position and kind != "series":
        progress = min(1.0, round(position / runtime, 4)) if runtime else 0.0
        progress_text = f"Noch {duration_text(runtime - position)}" if runtime and runtime > position else "Angefangen"
    return Card(
        badge="Nächste Folge" if it.get("NextUp") else None,
        series_id=norm_id(it["SeriesId"]) if kind == "episode" and it.get("SeriesId") else None,
        id=norm_id(it["Id"]), type=kind, title=title, subtitle=subtitle,
        overview=(it.get("Overview") or "").strip() or None, year=year, meta=meta,
        genres=it.get("Genres") or [], images=images(it), runtime_ms=runtime,
        position_ms=position, progress=progress, progress_text=progress_text,
        played=bool(ud.get("Played")), favorite=bool(ud.get("IsFavorite")), watchlist=bool(ud.get("IsWatchlist")), play_label="Fortsetzen" if position else "Abspielen",
    )


def flags(favorite: bool, played: bool, watchlist: bool | None = None) -> Flags:
    """Mit dem Medienlotsen (watchlist nicht None) sind Favoriten und Merkliste dieselbe Liste „Meine Liste“:
    ein Knopf (`favorite`), der zweite (`watchlist_label`) bleibt leer."""
    if watchlist is not None:
        favorite = favorite or watchlist
    return Flags(favorite=favorite, favorite_label=("Von Meiner Liste entfernen" if favorite else "Auf Meine Liste") if watchlist is not None
                 else "Aus Favoriten entfernen" if favorite else "Zu Favoriten",
                 played=played, played_label="Als ungesehen markieren" if played else "Als gesehen markieren",
                 watchlist=bool(watchlist), watchlist_label="")


def detail(it: dict, seasons: list[dict], next_episode: dict | None) -> Detail:
    base = card(it)
    people = it.get("People") or []
    cast = [Person(id=norm_id(p["Id"]), name=p["Name"], role=p.get("Role") or None,
                   image=img(p["Id"], "Primary", p["PrimaryImageTag"]) if p.get("PrimaryImageTag") else None)
            for p in people if p.get("Type") in ("Actor", "GuestStar")][:16]
    facts = []
    for label, kind in (("Regie", "Director"), ("Drehbuch", "Writer")):
        names = list(dict.fromkeys(p["Name"] for p in people if p.get("Type") == kind))[:3]
        if names:
            facts.append(f"{label}: {', '.join(names)}")
    if it.get("Collection"):
        facts.append(f"Reihe: {it['Collection']}")
    if it.get("OriginalTitle") and it["OriginalTitle"] != base.title:
        facts.append(f"Originaltitel: {it['OriginalTitle']}")

    data = base.model_dump()
    labels = flags(base.favorite, base.played, base.watchlist if "IsWatchlist" in (it.get("UserData") or {}) else None)
    out = Detail(**data, favorite_label=labels.favorite_label, played_label=labels.played_label, watchlist_label=labels.watchlist_label, tagline=(it.get("Taglines") or [None])[0], facts=facts, cast=cast,
                 available_at=list(it.get("StreamingProviders") or []))
    if it.get("NurAnbieter"):       # keine Datei mehr, nur noch beim Streaminganbieter: nichts zum Abspielen
        out.play_hint = "Nicht in deinen Quellen"
        return out
    if base.type != "series":
        out.play_item_id = base.id
        return out
    out.seasons = [Season(id=norm_id(s["Id"]), title=clean_name(s.get("Name")), number=s.get("IndexNumber"),
                          played=bool((s.get("UserData") or {}).get("Played"))) for s in seasons]
    if out.seasons:
        out.meta.insert(1 if out.year else 0, "1 Staffel" if len(seasons) == 1 else f"{len(seasons)} Staffeln")
    ids = [s.id for s in out.seasons]
    if next_episode:
        ep = card(next_episode)
        out.play_item_id, out.play_hint = ep.id, ep.subtitle
        out.position_ms, out.progress, out.progress_text = ep.position_ms, ep.progress, ep.progress_text
        out.play_label = ep.play_label
        if next_episode.get("SeasonId"):
            season = norm_id(next_episode["SeasonId"])
            out.selected_season_id = season if season in ids else None
    if not out.selected_season_id and ids:
        out.selected_season_id = ids[0]
    return out


def profile(index: int, user: dict) -> Profile:
    uid, tag = norm_id(user["Id"]), user.get("PrimaryImageTag")
    return Profile(id=uid, name=user["Name"], initial=user["Name"][:1].upper(),
                   color=COLORS[index % len(COLORS)],
                   avatar=f"/api/v1/avatar/{uid}?tag={tag}" if tag else None, pin=bool(user.get("HasPin")))


# ---- Fassungen eines Titels ----------------------------------------------------

def streams_of(source: dict, kind: str) -> list[dict]:
    return [s for s in source.get("MediaStreams") or [] if s.get("Type") == kind]


def is_4k(source: dict) -> bool:
    video = streams_of(source, "Video")
    if video:
        return (video[0].get("Width") or 0) >= 3200
    return bool(re.search(r"\b4K\b", source.get("Name") or "", re.I))


def distinct_sources(sources: list[dict]) -> list[dict]:
    """Jede Adresse nur einmal: In alten Ordnern liegt dieselbe Quelle mehrfach."""
    out: dict[str, dict] = {}
    for s in sources:
        out.setdefault(s.get("Path") or s.get("Id") or str(len(out)), s)
    return list(out.values())


def _own_name(source: dict) -> str:
    name = re.sub(r"^.*\[tmdbid-\d+\](?: - )?", "", source.get("Name") or "")
    name = re.sub(r"^.* - (?=\d+ \D)", "", name)  # Ordner ohne TMDB-Nummer: „Film (2007) - 3 TO“
    name = re.sub(r"\b4K\b", "", name, flags=re.I).strip()
    return re.sub(r"^\d+\s+(?=\D)|(?<=\D)\s+\d+$|^\d+$", "", name).strip()  # Rangnummer des Dateinamens


def source_names(sources: list[dict]) -> list[str]:
    """Woher jede Fassung kommt: „Stream“, „TO“, „NAS“ … aus dem Dateinamen.

    Gemeinsame Namensteile entfallen: Neben „2 Stream“ heißt „2 Stream 4K“ nur noch „4K“.
    Solche Fassungen gehören zur selben Quelle wie die davor.
    """
    out: list[str] = []
    for s in sources:
        name = _own_name(s)
        # Neu eingelesene .strm melden Unterbau-Daten zunächst ebenfalls als „File“. Auf dem NAS liegen nur echte Videodateien.
        if is_local_file(s):
            name = name if name.startswith("NAS") else "NAS"
        out.append(name or (out[-1] if out else ""))
    return out


def version_labels(sources: list[dict]) -> list[str]:
    """„Stream · 4K · HDR“ statt Dateiname. Gleiche Namen werden nummeriert."""
    labels: list[str] = []
    for n, (s, name) in enumerate(zip(sources, source_names(sources))):
        video = streams_of(s, "Video")
        width, kind = (video[0].get("Width") or 0, video[0].get("VideoRangeType") or "") if video else (0, "")
        size = "4K" if is_4k(s) else "Full HD" if width >= 1800 else "HD" if width >= 1200 else "SD" if width else ""
        hdr = "Dolby Vision" if kind.startswith("DOVI") else "HDR" if kind.startswith(("HDR", "HLG")) else ""
        label = " · ".join(x for x in (name, size, hdr) if x) or f"Version {n + 1}"
        labels.append(label)
    seen: dict[str, int] = {}
    out = []
    for label in labels:
        seen[label] = seen.get(label, 0) + 1
        out.append(f"{label} ({seen[label]})" if labels.count(label) > 1 else label)
    return out


def is_local_file(source: dict) -> bool:
    """Echte Videodatei (NAS), keine Streamadresse und keine .strm."""
    return source.get("Protocol") == "File" and not (source.get("Path") or "").lower().endswith(".strm")


LANGUAGES = {"deu": "Deutsch", "ger": "Deutsch", "eng": "Englisch", "fre": "Französisch", "fra": "Französisch",
             "ita": "Italienisch", "spa": "Spanisch", "jpn": "Japanisch", "tur": "Türkisch", "rus": "Russisch", "und": ""}
VIDEO_CODECS = {"hevc": "HEVC", "h264": "H.264", "av1": "AV1", "vp9": "VP9", "mpeg2video": "MPEG-2"}
CHANNELS = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}


def version_details(source: dict) -> list[str]:
    """Kurze Angaben zu Bild und Ton einer Fassung, soweit bekannt."""
    out = []
    video = streams_of(source, "Video")
    if video:
        v = video[0]
        line = [VIDEO_CODECS.get(v.get("Codec") or "", (v.get("Codec") or "").upper())]
        if (v.get("VideoRangeType") or "").startswith("DOVI"):
            profile = v.get("DvProfile")
            base = {1: "HDR10", 6: "HDR10", 2: "SDR", 4: "HLG"}.get(v.get("DvBlSignalCompatibilityId") or 0)
            line.append(" ".join(x for x in (f"Dolby Vision Profil {profile}" if profile else "Dolby Vision",
                                             f"(Basis {base})" if base else "") if x))
        if source.get("Bitrate"):
            line.append(f"{round(source['Bitrate'] / 1e6)} Mbit/s")
        out.append(" · ".join(x for x in line if x))
    audio = []
    for a in streams_of(source, "Audio"):
        code = (a.get("Language") or "").lower()
        lang = LANGUAGES.get(code, code.upper())
        text = f"{lang} {CHANNELS.get(a.get('Channels') or 0, '')}".strip()
        if text not in audio:
            audio.append(text)
    if audio:
        out.append("Ton: " + " · ".join(audio[:4]) + (" …" if len(audio) > 4 else ""))
    return out


MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]


def _date(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def date_text(d: date) -> str:
    return f"{d.day}. {MONTHS[d.month - 1]} {d.year}"


def person_facts(info: dict, today: date | None = None) -> list[str]:
    born, died = _date(info.get("geburtstag")), _date(info.get("todestag"))
    today = today or date.today()
    facts = []

    def years(a: date, b: date) -> int:
        return b.year - a.year - ((b.month, b.day) < (a.month, a.day))
    if born:
        age = years(born, died or today)
        line = f"Geboren: {date_text(born)}" + (f" in {info['ort']}" if info.get("ort") else "")
        facts.append(line + (f" ({age} Jahre)" if not died and 0 <= age < 120 else ""))
    elif info.get("ort"):
        facts.append(f"Geboren in {info['ort']}")
    if died:
        facts.append(f"Gestorben: {date_text(died)}" + (f" ({years(born, died)} Jahre)" if born else ""))
    return facts


def person_detail(p: dict, today: date | None = None) -> PersonDetail:
    """`p`: Ergebnis von `Lotse.person` (Katalogform). Rolle steht als erster Eintrag in `meta` der Karte."""
    info, roles = p.get("Info") or {}, p.get("Rollen") or {}
    cards = []
    for it in p["Items"]:
        c = card(it)
        if roles.get(it["Id"]):
            c.meta = [f"als {roles[it['Id']]}", *c.meta[:2]]
        cards.append(c)
    n = len(cards)
    return PersonDetail(id=norm_id(p["Id"]), name=p["Name"], image=img(p["Id"], "Primary", "p") if p.get("HatBild") else None,
                        biography=(info.get("bio") or "").strip() or None, facts=person_facts(info, today), items=cards,
                        message=None if n else "Keine Titel in deiner Bibliothek.")


def ago_text(iso: str | None, now: datetime | None = None) -> str | None:
    """„Heute“, „Gestern“, „Vor 3 Tagen“ … zu einer ISO-Zeit (UTC); Tage zählen nach deutscher Uhrzeit."""
    if not iso:
        return None
    try:
        zone = ZoneInfo("Europe/Berlin")
        then = datetime.fromisoformat(iso)
        then = (then if then.tzinfo else then.replace(tzinfo=timezone.utc)).astimezone(zone)
        days = ((now or datetime.now(zone)).astimezone(zone).date() - then.date()).days
    except (ValueError, ZoneInfoNotFoundError):
        return None
    if days <= 0:
        return "Heute"
    if days == 1:
        return "Gestern"
    if days < 14:
        return f"Vor {days} Tagen"
    if days < 60:
        return f"Vor {days // 7} Wochen"
    return f"Vor {days // 30} Monaten"
