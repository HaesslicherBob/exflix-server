"""Unterbau: liest den Katalog des Medienlotsen (`/intern/katalog`) und liefert ihn in
der internen Datenform (BaseItemDto), damit `present.py`, `library.py` und `playback.py` unverändert bleiben.

Stand A03/A04: Titel, Staffeln, Folgen, Fassungen, Suche, Filter, Sortierung sowie Nutzerdaten (Weiterschauen, nächste
Folge, Gesehen, Favoriten, Fortschritt) über `/intern/nutzerdaten`, `/intern/status` und `/intern/fortschritt`.
Wiedergabe: `playback_info` fragt `/intern/wiedergabe/<marke>` (Entscheidung direkt/HLS liegt im Medienlotsen).
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import OrderedDict
from typing import Any, Callable

from . import config, taste

TICKS = 10_000_000
NS = uuid.UUID("c3b7f0aa-52c1-4a6e-9d58-6d1f0c0a7e11")
PROFILE_PRUEFEN = 10  # Sekunden, so alt darf die Profilliste höchstens sein (Bild, PIN, Altersgrenze ändern sich unabhängig vom Katalog-Stand)
PRUEFEN = 30  # Sekunden, höchstens so oft wird der Stand beim Medienlotsen erfragt
SEITEN_PRUEFEN = 1800  # Sekunden, der Katalog-Aufbau liest seine Seiten aus einem Stand (sonst lädt jede Seite alles neu, solange sich der Stand ständig ändert)
ERLAUBT_MERKEN = 300  # Sekunden, so lange gilt die Liste der erlaubten Titel eines Profils mit Altersgrenze
SERIEN_MERKEN = 400   # so viele Serien mit allen Folgen bleiben im Speicher (je Serie rund 100 KB), der Rest wird bei Bedarf geholt
LIVE_MERKEN = 30   # Sekunden, so lange gilt die Senderliste
FOLGEN_MERKEN = 5000  # einzeln geholte Folgen (Weiterschauen, Verlauf)


def _sendung(x: dict | None) -> dict | None:
    return {"title": x["titel"], "start": x["start"], "stop": x["stop"]} if x else None


class NichtUmgesetzt(NotImplementedError):
    """Gehört zu einer späteren Aufgabe (siehe ablosung/ARBEITSPLAN.md im Repo medienlotse)."""


def kennung(*teile: Any) -> str:
    return uuid.uuid5(NS, "|".join(str(t) for t in teile)).hex


def _ticks(minuten: float | None = None, sekunden: float | None = None) -> int | None:
    s = sekunden if sekunden else (minuten * 60 if minuten else None)
    return int(s * TICKS) if s else None


def _hdr(a: dict) -> str:
    return {"hdr10": "HDR10", "hlg": "HLG"}.get(a.get("hdr") or "", "SDR")


def _streams(a: dict | None) -> list[dict]:
    """ffprobe-Auszug des Medienlotsen -> `MediaStreams` der internen Datenform."""
    if not a:
        return []
    out = []
    if a.get("vcodec"):
        out.append({"Index": 0, "Type": "Video", "Codec": a["vcodec"], "Width": a.get("breite"), "Height": a.get("hoehe"),
                    "Profile": a.get("vprofil") or None, "BitDepth": a.get("bittiefe"), "VideoRangeType": _hdr(a)})
    for t in a.get("ton") or []:
        titel = " ".join(x for x in (t.get("sprache"), t.get("codec", "").upper()) if x)
        out.append({"Index": t["nr"], "Type": "Audio", "Codec": t.get("codec"), "Language": t.get("sprache") or None,
                    "Channels": t.get("kanaele"), "IsDefault": bool(t.get("standard")),
                    "DisplayTitle": t.get("titel") or titel or "Tonspur"})
    for u in a.get("untertitel") or []:
        out.append({"Index": u["nr"], "Type": "Subtitle", "Codec": u.get("codec"), "Language": u.get("sprache") or None,
                    "IsTextSubtitleStream": bool(u.get("text")), "IsForced": bool(u.get("erzwungen")),
                    "IsDefault": bool(u.get("standard")), "DisplayTitle": u.get("titel") or u.get("sprache") or "Untertitel"})
    return out


def _hinweis(x: dict | None) -> dict | None:
    return {"text": x["text"], "in_s": int(x["in_s"])} if x else None


class Lotse:
    """Liefert Titel, Profile und Nutzerdaten; `token` und `base` werden nur für den Abruf gebraucht."""
    hat_merkliste = True
    hat_weiter_aus = True
    hat_verlauf = True

    def __init__(self, base_url: str, token: str, fetch: Callable[..., Any] | None = None, now: Callable[[], float] = time.monotonic):
        self.base, self.token, self._now = base_url.rstrip("/"), token, now
        self._fetch = fetch or self._http
        self._lock = threading.Lock()
        self._stand: str | None = None
        self._geprueft = 0.0
        self._items: dict[str, dict] = {}
        self._folder: dict[str, list[str]] = {"Movie": [], "Series": []}   # Reihenfolge wie geliefert
        self._staffeln: dict[str, list[dict]] = {}
        self._folgen: OrderedDict[str, list[dict]] = OrderedDict()   # Serie -> Folgen, nur die zuletzt gebrauchten (lazy)
        self._ep: dict[str, dict] = {}                 # einzeln geholte Folgen
        self._n_serie: dict[str, int] = {}             # Folgen je Serie / je Staffel, damit „gesehen“ ohne Folgenlisten geht
        self._n_staffel: dict[tuple[str, int], int] = {}
        self._profile: list[dict] = []
        self._profile_zeit: float | None = None
        self._erl: dict[str, tuple[float, str | None, frozenset]] = {}   # Profil -> (Zeit, Stand, erlaubte Kennungen), nur mit Altersgrenze
        self._nd: dict[str, tuple[float, dict]] = {}   # Profil -> (Zeit, Nutzerdaten)
        self._gm: dict[str, tuple[float, taste.Modell]] = {}   # Profil -> (Zeit, Geschmacksmodell)
        self._hinweis_zeit = -1e9
        self._hinweis_wert: dict | None = None
        self._hls: dict[str, str] = {}                 # PlaySessionId -> HLS-Sitzung im Medienlotsen
        self._personen: dict[str, dict] = {}           # Personenkennung -> {name, bild, titel: {Titelkennung: Rolle}} aus den Besetzungen
        self._person_info: dict[str, tuple[float, dict]] = {}   # Personenkennung -> (Zeit, Lebenslauf vom Medienlotsen)

    # ---- Abruf und Aufbau ---------------------------------------------------

    def _http(self, pfad: str, methode: str = "GET", body: Any = None) -> Any:
        kopf = {"Authorization": f"Bearer {self.token}"}
        daten = json.dumps(body).encode() if body is not None else None
        if daten is not None:
            kopf["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + pfad, data=daten, headers=kopf, method=methode)
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
        return json.loads(raw) if raw.strip() else None

    # ---- Downloads (Medienlotse: /intern/downloads) --------------------------

    def downloads(self) -> dict:
        return self._fetch("/intern/downloads")

    def download_anbieter(self, item_id: str) -> dict:
        return self._fetch(f"/intern/downloads/anbieter?kennung={urllib.parse.quote(item_id, safe='')}")

    def download_neu(self, item_id: str, sofort: bool = False, anbieter: int | None = None) -> int:
        body = {"kennung": item_id, "sofort": sofort}
        if anbieter is not None:
            body["anbieter"] = anbieter
        return int(self._fetch("/intern/downloads", "POST", body)["anzahl"])

    def download_steuern(self, download_id: int, was: str) -> None:
        self._fetch(f"/intern/downloads/{int(download_id)}/{was}", "POST", {})

    # ---- Live-TV (Medienlotse: /intern/kanaele) -----------------------------

    def live_erlaubt(self, user_id: str) -> bool:
        """Live-TV nur für Profile ohne Altersgrenze: Das Programm der Sender ist nicht bewertet."""
        self.auffrischen()
        prof = next((p for p in self._profile if p["id"] == user_id), None)
        return prof is not None and prof.get("max_alter") is None

    def live_kanaele(self, profil: str | None = None) -> dict:
        """Senderliste mit Kategorien, kurz gemerkt (je Profil, wegen der Favoriten). Die Adresse des Stroms bleibt im Backend (nur die Marke wird gebraucht)."""
        with self._lock:
            z = getattr(self, "_live", {}).get(profil)
            if z and self._now() - z[0] < LIVE_MERKEN:
                return z[1]
        roh = self._fetch("/intern/kanaele" + (f"?profil={urllib.parse.quote(profil)}" if profil else ""))
        kanaele = [{"id": str(k["id"]), "number": k.get("nummer"), "name": k["name"], "logo": k.get("logo") or None,
                    "group": k.get("gruppe") or None, "categories": list(k.get("kategorien") or []),
                    "favorite": bool(k.get("favorit")),
                    "now": _sendung(k.get("jetzt")), "next": _sendung(k.get("danach")), "archive_days": int(k.get("archiv_tage") or 0),
                    "marke": str(k["url"]).rstrip("/").rsplit("/", 1)[-1].split(".")[0]} for k in roh.get("kanaele") or []]
        out = {"categories": list(roh.get("kategorien") or []), "channels": kanaele}
        with self._lock:
            if not hasattr(self, "_live"):
                self._live = {}
            self._live[profil] = (self._now(), out)
        return out

    def live_plaetze(self) -> dict:
        """Belegte Anbieter-Plätze, kurz gemerkt; der Medienlotse rechnet nur mit dem, was er selbst hält."""
        with self._lock:
            z = getattr(self, "_plaetze", None)
            if z and self._now() - z[0] < 3:
                return z[1]
        roh = self._fetch("/intern/plaetze")
        with self._lock:
            self._plaetze = (self._now(), roh)
        return roh

    def live_favorit(self, profil: str, kanal: str, an: bool) -> None:
        self._fetch(f"/intern/kanaele/{int(kanal)}/favorit", "PUT", {"profil": profil, "favorit": bool(an)})
        with self._lock:
            getattr(self, "_live", {}).pop(profil, None)

    def live_epg(self, kanal: str, von: float | None = None, bis: float | None = None) -> dict:
        """Programm eines Senders (Unix-Zeit) aus dem Medienlotsen."""
        q = "&".join(f"{k}={float(v)}" for k, v in (("von", von), ("bis", bis)) if v is not None)
        roh = self._fetch(f"/intern/kanaele/{int(kanal)}/epg" + (f"?{q}" if q else ""))
        return {"time": roh.get("jetzt"), "programmes": [{**_sendung(x), "description": x.get("beschreibung") or None, "has_image": bool(x.get("bild")), "catchup": bool(x.get("archiv"))}
                                                         for x in roh.get("sendungen") or []]}

    def live_streams(self, kanal: str) -> dict:
        """Alternative Streams eines Senders; `current` ist nur gesetzt, solange der Sender läuft."""
        roh = self._fetch(f"/intern/kanaele/{int(kanal)}/streams")
        cur = roh.get("aktuell")
        st = roh.get("status")
        return {"current": None if cur is None else str(cur),
                "status": None if not st else {"state": st.get("zustand"), "reason": st.get("grund") or None, "since": st.get("seit"),
                                               "switches": st.get("wechsel") or 0, "seconds_without_picture": st.get("ohne_bild_s") or 0,
                                               "source": st.get("quelle"), "alternatives": list(st.get("alternativen") or [])},
                "streams": [{"id": str(x["id"]), "label": " · ".join(t for t in (x.get("quelle"), x.get("name")) if t) or f"Stream {i}",
                             "disturbed": bool(x.get("gestoert"))} for i, x in enumerate(roh.get("streams") or [], 1)]}

    def live_stream_waehlen(self, kanal: str, stream: str) -> None:
        self._fetch(f"/intern/kanaele/{int(kanal)}/wechseln", "POST", {"stream": int(stream)})

    def auffrischen(self, erzwingen: bool = False, alter: float = PRUEFEN) -> None:
        """Liest den Katalog neu, wenn sich beim Medienlotsen der Stand geändert hat."""
        with self._lock:
            if not erzwingen and self._stand and self._now() - self._geprueft < alter:
                return
            self._geprueft = self._now()
            stand = self._fetch("/intern/katalog/stand")["stand"]
            if stand == self._stand and not erzwingen:
                return
            titel, nach = [], 0
            while True:
                seite = self._fetch(f"/intern/katalog?limit=500&nach={nach}&folgen=false")
                titel += seite["titel"]
                if seite["weiter"] is None:
                    break
                nach = seite["weiter"]
            self._aufbauen(titel)
            self._folgen.clear()
            self._ep.clear()
            self._profile = self._fetch("/intern/profile")
            self._profile_zeit = self._now()
            self._stand = stand

    def _aufbauen(self, titel: list[dict]) -> None:
        """Titel und Staffeln aus der schlanken Liste; die Folgen kommen erst bei Bedarf (`_serie_folgen`)."""
        items, ordner, staffeln = {}, {"Movie": [], "Series": []}, {}
        n_serie, n_staffel = {}, {}
        personen: dict[str, dict] = {}
        for t in titel:
            dto = self._titel(t)
            items[dto["Id"]] = dto
            for p in (t.get("meta") or {}).get("besetzung") or []:
                if p.get("kennung"):
                    e = personen.setdefault(p["kennung"], {"name": p["name"], "bild": False, "titel": {}})
                    e["bild"] = e["bild"] or bool(p.get("bild"))
                    e["titel"].setdefault(dto["Id"], p.get("rolle") or None)
            if t["art"] == "film":
                ordner["Movie"].append(dto["Id"])
                continue
            ordner["Series"].append(dto["Id"])
            namen = {s["nr"]: s for s in t.get("staffeln") or []}
            sl = []
            for n in sorted(int(k) for k in (t.get("staffel_folgen") or {})):
                sid = kennung("staffel", dto["Id"], n)
                s = namen.get(n) or {}
                sdto = {"Id": sid, "Type": "Season", "Name": s.get("name") or (f"Staffel {n}" if n else "Extras"), "IndexNumber": n,
                        "SeriesId": dto["Id"], "SeriesName": dto["Name"], "Overview": s.get("beschreibung") or None,
                        "ImageTags": {"Primary": "p"} if s.get("bild") else {}, "UserData": {}}
                items[sid] = sdto
                sl.append(sdto)
                n_staffel[(dto["Id"], n)] = int(t["staffel_folgen"][str(n)])
            staffeln[dto["Id"]] = sl
            n_serie[dto["Id"]] = int(t.get("folgen_anzahl") or sum(n_staffel[(dto["Id"], n)] for n in (x["IndexNumber"] for x in sl)))
            dto["ChildCount"] = len(sl)
        self._items, self._folder, self._staffeln, self._n_serie, self._n_staffel = items, ordner, staffeln, n_serie, n_staffel
        self._personen = personen
        self._person_info.clear()

    # ---- Folgen auf Abruf ------------------------------------------------------

    def _serie_kopf(self, serie: dict) -> dict:
        return {"name": serie["Name"], "jahr": serie.get("ProductionYear"), "tmdb": serie["ProviderIds"].get("Tmdb")}

    def _folge_dto(self, serie: dict, f: dict) -> dict:
        return self._folge(serie, kennung("staffel", serie["Id"], f["staffel"]), f, self._serie_kopf(serie))

    def _serie_folgen(self, serie_id: str) -> list[dict]:
        """Alle Folgen einer Serie (Staffel, dann Folge). Die zuletzt gebrauchten Serien bleiben im Speicher."""
        if serie_id in self._folgen:
            self._folgen.move_to_end(serie_id)
            return self._folgen[serie_id]
        serie = self._items.get(serie_id)
        if not serie or serie["Type"] != "Series":
            return []
        try:
            roh = self._fetch(f"/intern/serie/{serie_id}/folgen")["folgen"]
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return []       # beim Medienlotsen (noch) nicht bekannt: keine Folgen, kein Absturz der Seite
        liste = [self._folge_dto(serie, f) for f in sorted(roh, key=lambda x: (x["staffel"], x["folge"]))]
        self._folgen[serie_id] = liste
        while len(self._folgen) > SERIEN_MERKEN:
            self._folgen.popitem(last=False)
        for e in liste:
            self._ep[e["Id"]] = e
        return liste

    def _episoden(self, ids: list[str]) -> dict[str, dict]:
        """Einzelne Folgen nach Kennung; was fehlt, holt ein einziger Aufruf."""
        fehlt = [i for i in dict.fromkeys(ids) if i not in self._ep]
        for k in range(0, len(fehlt), 200):
            for f in self._fetch("/intern/folgen", "POST", {"ids": fehlt[k:k + 200]})["folgen"]:
                serie = self._items.get(f["serie"])
                if serie:
                    self._ep[f["id"]] = self._folge_dto(serie, f)
        if len(self._ep) > FOLGEN_MERKEN:
            self._ep = {i: self._ep[i] for i in list(self._ep)[-FOLGEN_MERKEN // 2:]}
        return {i: self._ep[i] for i in ids if i in self._ep}

    def folge_extras(self, item_id: str) -> dict:
        """Intro und Abspann der Folge, frisch beim Medienlotsen erfragt (nicht aus dem Katalog, der sich nur grob erneuert)."""
        try:
            folgen = self._fetch("/intern/folgen", "POST", {"ids": [item_id]})["folgen"]
        except Exception:  # noqa: BLE001 - ohne Angaben wird einfach normal gespielt
            return {}
        return next(({"intro": f.get("intro"), "outro": f.get("outro")} for f in folgen if f["id"] == item_id), {})

    def trickplay_info(self, item_id: str, version: str | None = None) -> dict | None:
        """Vorschaubilder zum Spulen {intervall_ms, breite, hoehe, anzahl} oder None (aus, noch nicht erzeugt oder Medienlotse ohne)."""
        q = self.quelle(item_id, version)
        if not q:
            return None
        try:
            i = self._fetch(f"/intern/trickplay/{q['Lotse']['marke']}/info")
        except Exception:  # noqa: BLE001 - ohne Vorschaubilder wird einfach normal gespielt
            return None
        return i if isinstance(i, dict) and i.get("anzahl") else None

    def intro(self, item_id: str) -> dict | None:
        return self.folge_extras(item_id).get("intro")

    def _episode(self, item_id: str) -> dict | None:
        return self._episoden([item_id]).get(item_id)

    def _quellen(self, t: dict, fassungen: list[dict]) -> list[dict]:
        out = []
        for f in fassungen:
            a = f.get("analyse") or {}
            datei = f["art"] == "datei"
            name = f"{t['name']}" + (f" ({t['jahr']})" if t.get("jahr") else "") + f" [tmdbid-{t['tmdb']}] - {f['label']}"
            out.append({"Id": f["id"], "Name": name, "Protocol": "File" if datei else "Http",
                        "Path": f["pfad"] if datei else f"lotse:{f['id']}", "Container": (f.get("ext") or "").lstrip(".") or None,
                        "Size": f.get("groesse"), "Bitrate": a.get("bitrate"), "RunTimeTicks": _ticks(sekunden=a.get("dauer")),
                        "MediaStreams": _streams(a), "SupportsDirectPlay": True, "Lotse": {"online": bool(f["online"]), "marke": f.get("marke")}})
            ton = [s for s in out[-1]["MediaStreams"] if s["Type"] == "Audio"]
            if ton:
                out[-1]["DefaultAudioStreamIndex"] = next((s["Index"] for s in ton if s["IsDefault"]), ton[0]["Index"])
        return out

    def _titel(self, t: dict) -> dict:
        m = t.get("meta") or {}
        film = t["art"] == "film"
        imdb = m.get("imdb_bewertung") if config.RATING_SOURCE != "tmdb" else None
        note, quelle = (imdb, "imdb") if imdb else (m.get("bewertung"), "tmdb" if m.get("bewertung") else None)
        # Mit Kennung vom Medienlotsen (TMDB-Person): Bild und Lebenslauf; sonst nur der Name
        leute = [{"Id": p.get("kennung") or kennung("person", p["name"]), "Name": p["name"], "Role": p.get("rolle") or None, "Type": "Actor",
                  **({"PrimaryImageTag": "p"} if p.get("kennung") and p.get("bild") else {})} for p in m.get("besetzung") or []]
        leute += [{"Id": kennung("person", n), "Name": n, "Type": "Director"} for n in m.get("regie") or []]
        # Filme melden einen Hintergrund nur, wenn die Metadaten einen Pfad haben (`hintergrund`); sonst fallen Karte und Hero aufs Poster zurück
        dto = {"Id": t["id"], "Name": t["name"], "SortName": t["name"].casefold(), "Type": "Movie" if film else "Series",
               "ProductionYear": t.get("jahr"), "Overview": m.get("beschreibung") or None, "Genres": m.get("genres") or [],
               "OfficialRating": m.get("freigabe") or None, "CommunityRating": note, "RatingSource": quelle, "OriginalTitle": m.get("original") or None,
               "Taglines": [m["slogan"]] if m.get("slogan") else [], "People": leute, "Studios": [{"Name": s} for s in m.get("studios") or []], "Collection": m.get("sammlung") or None, "OriginalLanguage": m.get("original_sprache") or None,
               "ProviderIds": {k: str(v) for k, v in (("Tmdb", t.get("tmdb")), ("Imdb", t.get("imdb"))) if v},
               "DateCreated": t.get("hinzugefuegt"), "PremiereDate": (m.get("datum") or None),
               "RunTimeTicks": _ticks(minuten=m.get("laufzeit_min")) if film else None,
               "ImageTags": ({"Primary": "p"} if t.get("poster") else {}) | ({"Thumb": "t"} if t.get("poster") and m.get("titelbild") else {}),   # Thumb = Querformat mit Titelschriftzug (TMDB)
               "BackdropImageTags": ["b"] if t.get("poster") and (not film or m.get("hintergrund")) else [], "UserData": {}, "Tags": [], "StreamingProviders": t.get("verfuegbar_bei") or [], "NurAnbieter": bool(t.get("nur_anbieter"))}
        if film:
            dto["MediaSources"] = self._quellen(t, t.get("fassungen") or [])
        else:
            dto["Status"] = m.get("status") or None
            if "quellen" in t:   # neuere Medienlotsen nennen die Herkunft der Folgen schon im Katalog
                dto["QuellenKurz"] = self._serie_quellen(t)
        return dto

    @staticmethod
    def _serie_quellen(t: dict) -> list[dict]:
        """Herkunft der Folgen als schlanke Quellen: genug, damit `source_names` sie erkennt (Bezeichnung, Datei oder Stream)."""
        return [{"Id": f"{t['id']}-{n}", "Protocol": "File" if q.get("art") == "datei" else "Http",
                 "Path": f"/x{n}.mkv" if q.get("art") == "datei" else f"lotse:{t['id']}-{n}",
                 "Name": f"{t['name']} [tmdbid-{t.get('tmdb')}] - {q.get('label') or ''}"} for n, q in enumerate(t.get("quellen") or [])]

    def _folge(self, serie: dict, sid: str, f: dict, t: dict) -> dict:
        m = f.get("meta") or {}
        return {"Id": f["id"], "Type": "Episode", "Name": m.get("name") or f"Folge {f['folge']}", "SeriesId": serie["Id"],
                "SeriesName": serie["Name"], "SeasonId": sid, "ParentIndexNumber": f["staffel"], "IndexNumber": f["folge"],
                "Overview": m.get("beschreibung") or None, "RunTimeTicks": _ticks(minuten=m.get("laufzeit_min")),
                "PremiereDate": m.get("datum") or None, "ProductionYear": serie.get("ProductionYear"),
                "ImageTags": {"Primary": "e"} if m.get("bild") else {}, "SeriesPrimaryImageTag": "p" if serie["ImageTags"] else None,
                "MediaSources": self._quellen(t, f.get("fassungen") or []), "UserData": {},
                "OriginalLanguage": (t.get("meta") or {}).get("original_sprache") or None}

    # ---- Profile, Bibliotheken ------------------------------------------------

    def _profile_lesen(self) -> list[dict]:
        """Profilliste (Bild, PIN, Altersgrenze, Voreinstellungen); höchstens `PROFILE_PRUEFEN` Sekunden alt. Der Katalog-Stand ändert sich
        bei Profiländerungen nicht, deshalb wird sie unabhängig davon neu gelesen. Ist der Medienlotse kurz weg, bleibt die letzte Liste."""
        self.auffrischen()
        with self._lock:
            if self._profile_zeit is None or self._now() - self._profile_zeit >= PROFILE_PRUEFEN:
                try:
                    self._profile = self._fetch("/intern/profile")
                    self._profile_zeit = self._now()
                except Exception:  # noqa: BLE001 - ohne Medienlotse die letzte bekannte Liste behalten
                    if not self._profile:
                        raise
            return self._profile

    def users(self) -> list[dict]:
        return [{"Id": p["id"], "Name": p["name"], "PrimaryImageTag": p.get("bild") or None, "HasPin": bool(p.get("pin")),
                 "Policy": {"IsAdministrator": bool(p.get("admin")), "MaxParentalAge": p.get("max_alter")}} for p in self._profile_lesen()]

    def wuensche(self, user_id: str) -> list[dict]:
        return self._fetch(f"/intern/wuensche?profil={user_id}")["wuensche"]

    def wunsch_neu(self, user_id: str, art: str, tmdb: int, titel: str, jahr: int | None, poster: str | None) -> list[dict]:
        return self._fetch("/intern/wuensche", "POST", {"profil": user_id, "art": art, "tmdb": tmdb, "titel": titel, "jahr": jahr, "poster": poster})["wuensche"]

    def wunsch_weg(self, user_id: str, wunsch: int) -> list[dict]:
        return self._fetch(f"/intern/wuensche/{int(wunsch)}?profil={user_id}", "DELETE")["wuensche"]

    def luecken(self, user_id: str, series_id: str) -> dict:
        """Fehlende Staffeln und Folgen einer Serie samt Wünschen des Profils (leer, wenn der Medienlotse die Serie nicht kennt)."""
        self.auffrischen()
        if series_id not in self._staffeln or ((erl := self._erlaubt(user_id)) is not None and series_id not in erl):
            return {"staffeln": [], "folgen": [], "gruppen": []}
        try:
            return self._fetch(f"/intern/serie/{series_id}/fehlend?profil={user_id}")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return {"staffeln": [], "folgen": [], "gruppen": []}

    def reihe(self, user_id: str, movie_id: str) -> dict:
        """Fehlende Teile der Filmreihe (leer, wenn der Film zu keiner gehört oder TMDB nicht antwortet)."""
        self.auffrischen()
        if (erl := self._erlaubt(user_id)) is not None and movie_id not in erl:
            return {"name": "", "teile": []}
        try:
            return self._fetch(f"/intern/film/{movie_id}/reihe?profil={user_id}")
        except urllib.error.HTTPError as e:
            if e.code not in (404, 502):
                raise
            return {"name": "", "teile": []}

    def luecken_wunsch(self, user_id: str, series_id: str, staffel: int, folge: int | None) -> dict | None:
        if series_id not in self._staffeln or ((erl := self._erlaubt(user_id)) is not None and series_id not in erl):
            return None
        return self._fetch(f"/intern/serie/{series_id}/wunsch", "POST", {"profil": user_id, "staffel": staffel, "folge": folge})

    def reihenfolge(self, user_id: str, series_id: str, gruppe: str) -> dict | None:
        """Andere Folgenreihenfolge der Serie; vorhandene Folgen tragen ihre Daten (`Item`) mit dem Stand des Profils."""
        from urllib.parse import quote
        self.auffrischen()
        if series_id not in self._staffeln or ((erl := self._erlaubt(user_id)) is not None and series_id not in erl):
            return None
        try:
            g = self._fetch(f"/intern/serie/{series_id}/gruppe/{quote(gruppe, safe='')}")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        eps = self._episoden([x["id"] for gr in g["gruppen"] for x in gr["folgen"] if x["id"]])
        mit = {e["Id"]: e for e in self._mit(user_id, list(eps.values()))}
        for gr in g["gruppen"]:
            for x in gr["folgen"]:
                x["item"] = mit.get(x["id"])
        return g

    def wunschsuche(self, user_id: str, text: str) -> list[dict]:
        from urllib.parse import quote
        return self._fetch(f"/intern/wunschsuche?profil={user_id}&q={quote(text)}")["treffer"]

    # ---- Geschmack (Medienlotse: /intern/geschmack) ----

    hat_geschmack = True

    def geschmack_roh(self, user_id: str) -> dict:
        """`urteile`, `signale` (Urteile plus Sehverhalten) und `unbewertet` (fertig gesehen, noch ohne Urteil) dieses Profils."""
        return self._fetch(f"/intern/geschmack?profil={user_id}")

    def geschmack_modell(self, user_id: str, frisch: bool = False) -> taste.Modell:
        """Das Geschmacksmodell des Profils, 20 Sekunden gemerkt (ein neues Urteil macht es sofort ungültig)."""
        self.auffrischen()
        z = self._gm.get(user_id)
        if z and not frisch and self._now() - z[0] < 20:
            return z[1]
        modell = taste.Modell(self.geschmack_roh(user_id)["signale"], self._items)
        self._gm[user_id] = (self._now(), modell)
        return modell

    def sichtbare_titel(self, user_id: str) -> list[dict]:
        """Filme und Serien, die dieses Profil sehen darf (ohne Nutzerdaten)."""
        self.auffrischen()
        erlaubt = self._erlaubt(user_id)
        return [self._items[i] for k in ("Movie", "Series") for i in self._folder[k] if erlaubt is None or i in erlaubt]

    def angespielte_titel(self, user_id: str) -> set[str]:
        """Filme und Serien, von denen das Profil schon etwas gesehen oder angespielt hat (Folgen zählen für ihre Serie)."""
        nd = self._daten(user_id)
        out = set()
        for i, d in nd["daten"].items():
            if d.get("gesehen") or d.get("position_ms"):
                out.add(nd["serien"][i][0] if i in nd["serien"] else i)
        return out

    def urteil_setzen(self, user_id: str, titel: str, urteil: int, quelle: str) -> str:
        self.item(user_id, titel)       # unbekannt oder gesperrt: Fehler
        r = self._fetch("/intern/geschmack", "PUT", {"profil": user_id, "titel": titel, "urteil": urteil, "quelle": quelle})
        self._gm.pop(user_id, None)
        return r["titel"]

    def geschmack_vergessen(self, user_id: str, titel: str | None = None) -> int:
        q = f"?profil={user_id}" + (f"&titel={urllib.parse.quote(titel, safe='')}" if titel else "")
        n = self._fetch("/intern/geschmack" + q, "DELETE")["geloescht"]
        self._gm.pop(user_id, None)
        return n

    # ---- Verlauf und Empfehlungen (Medienlotse: /intern/verlauf, /intern/empfehlungen) ----

    def verlauf(self, user_id: str, limit: int = 60) -> list[tuple[dict, str | None]]:
        """Zuletzt gesehene Titel, jüngste zuerst: (Titel, Zeit). Bei Serien die zuletzt angespielte Folge."""
        self.auffrischen()
        zeilen = self._fetch(f"/intern/verlauf?profil={user_id}&limit={int(limit)}")["verlauf"]
        folgen = self._episoden([z["folge"] for z in zeilen if z.get("folge")])
        out = []
        for z in zeilen:
            it = folgen.get(z["folge"]) if z.get("folge") else self._items.get(z["titel"])
            if it is None and z.get("folge"):
                it = self._items.get(z["titel"])       # Folge unbekannt: dann die Serie
            if it is not None:
                out.append((it, z["zuletzt"]))
        return self._paare(user_id, out)

    def _paare(self, user_id: str, paare: list[tuple[dict, str | None]]) -> list[tuple[dict, str | None]]:
        mit = self._mit(user_id, [i for i, _ in paare])
        return [(m, z) for m, (_, z) in zip(mit, paare)]

    def empfehlungen(self, user_id: str) -> list[dict]:
        """Offene Empfehlungen an dieses Profil: `id`, `von_name`, `notiz`, `seit`, `titel` (Katalog-Titel, aufgelöst)."""
        self.auffrischen()
        out = []
        for e in self._fetch(f"/intern/empfehlungen?profil={user_id}")["empfehlungen"]:
            it = self._items.get(e["titel"])
            if it is not None:
                out.append({**e, "item": self._mit(user_id, [it])[0]})
        return out

    def empfohlene_titel(self, user_id: str) -> set[str]:
        return {e["titel"] for e in self._fetch(f"/intern/empfehlungen?profil={user_id}")["empfehlungen"]}

    def empfehlung_neu(self, von: str, an: str, titel: str, notiz: str = "") -> None:
        self._fetch("/intern/empfehlungen", "POST", {"von": von, "an": an, "titel": titel, "notiz": notiz})

    def empfehlung_weg(self, user_id: str, titel: str) -> int:
        """Blendet alle offenen Empfehlungen dieses Titels aus; gibt ihre Zahl zurück."""
        n = 0
        for e in self._fetch(f"/intern/empfehlungen?profil={user_id}")["empfehlungen"]:
            if e["titel"] == titel:
                self._fetch(f"/intern/empfehlungen/{int(e['id'])}?profil={user_id}", "DELETE")
                n += 1
        return n

    def zeit_status(self, user_id: str) -> dict:
        """Tageslimit und Schlafenszeit des Profils (`rest_s` None = keine Grenze)."""
        return self._fetch(f"/intern/profil/{user_id}/zeit")

    def sehzeit(self, user_id: str, sekunden: int) -> dict:
        return self._fetch(f"/intern/profil/{user_id}/sehzeit", "POST", {"sekunden": int(sekunden)})

    def profile_prefs(self, user_id: str) -> dict:
        """Ton- und Untertitel-Voreinstellung des Profils (aus dem Medienlotsen)."""
        p = next((p for p in self._profile_lesen() if p["id"] == user_id), None) or {}
        return {"audio": p.get("audio_sprache") or "", "mode": p.get("untertitel_modus") or "aus", "subtitle": p.get("untertitel_sprache") or "de"}

    def startseite(self, user_id: str) -> dict:
        """Ausgeblendete Zeilen und gespeicherte Filter des Profils (leer, wenn der Medienlotse sie nicht liefert)."""
        try:
            return self._fetch(f"/intern/profil/{user_id}/startseite")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return {"aus": [], "filter": []}

    def startseite_setzen(self, user_id: str, aus: list[str] | None = None, filter: list[dict] | None = None) -> dict:  # noqa: A002
        body = {k: v for k, v in (("aus", aus), ("filter", filter)) if v is not None}
        return self._fetch(f"/intern/profil/{user_id}/startseite", "PUT", body)

    def pin_pruefen(self, user_id: str, pin: str, geraet: str = "") -> dict:
        """Fragt den Medienlotsen (der die PIN gespeichert hat und gegen Raten sperrt). Bei richtiger PIN gilt das Profil für `geraet` als freigeschaltet."""
        return self._fetch(f"/intern/profil/{user_id}/pin", "POST", {"pin": pin, "geraet": geraet})

    def profil_sperren(self, user_id: str, geraet: str) -> None:
        """Das Profil auf diesem Gerät wieder mit der PIN schützen."""
        self._fetch(f"/intern/profil/{user_id}/sperren", "POST", {"geraet": geraet})

    # ---- Geräte-Zugang (Medienlotse: /intern/geraete) ------------------------

    def geraet_anfrage(self, name: str, herkunft: str) -> dict:
        return self._fetch("/intern/geraete/anfrage", "POST", {"name": name, "herkunft": herkunft})

    def geraet_abfrage(self, geheim: str) -> dict:
        return self._fetch("/intern/geraete/abfrage", "POST", {"geheim": geheim})

    def geraet_pruefen(self, token: str) -> dict | None:
        """Gerät zum Schlüssel (`id`, `name`, `sichtbar`, `zugriff`) oder None, wenn der Schlüssel nicht (mehr) gilt."""
        try:
            return self._fetch("/intern/geraete/pruefen", "POST", {"token": token})
        except urllib.error.HTTPError as e:
            if e.code == 401:
                return None
            raise

    def folders(self) -> list[dict]:
        self.auffrischen()
        return [{"ItemId": kennung("bibliothek", k), "Name": n, "CollectionType": c, "LibraryOptions": {"Enabled": True}}
                for k, n, c in (("Movie", "Filme", "movies"), ("Series", "Serien", "tvshows")) if self._folder[k]]

    def _erlaubt(self, uid: str | None) -> frozenset | None:
        """Kennungen, die das Profil sehen darf; None = keine Grenze (oder kein Profil). Sonst beim Medienlotsen
        nachgefragt (`/intern/katalog/erlaubt`), 5 Minuten gemerkt, weil die Metadaten noch nachgeliefert werden.
        Scheitert die Abfrage, gibt es keinen Ersatz: lieber ein Fehler als ungefilterte Titel für ein Kind."""
        if not uid:
            return None
        prof = next((p for p in self._profile_lesen() if p["id"] == uid), None)
        if prof is None or prof.get("max_alter") is None:
            return None
        z = self._erl.get(uid)
        if z and z[1] == self._stand and self._now() - z[0] < ERLAUBT_MERKEN:
            return z[2]
        menge = frozenset(self._fetch(f"/intern/katalog/erlaubt?profil={uid}")["ids"])
        self._erl[uid] = (self._now(), self._stand, menge)
        return menge

    def _arten(self, folder: str | None, typen: str | None) -> list[str]:
        gewuenscht = [t for t in (typen or "").split(",") if t]
        ids: list[str] = []
        for k in ("Movie", "Series"):
            if folder and folder != kennung("bibliothek", k):
                continue
            if gewuenscht and k not in gewuenscht:
                continue
            ids += self._folder[k]
        return ids

    # ---- Abfragen -------------------------------------------------------------

    @staticmethod
    def _p(params: dict) -> dict:
        return {k.lower(): v for k, v in params.items() if v is not None}

    @staticmethod
    def _passt_bild_untertitel(x: dict, p: dict) -> bool:
        """Filter `isHd` (Höhe ab 720) und `hasSubtitles` aus den Messwerten der Fassungen. Ungemessenes zählt nie als Treffer."""
        videos = [s for q in x.get("MediaSources") or [] for s in q.get("MediaStreams") or [] if s.get("Type") == "Video"]
        if p.get("ishd") is not None:
            hd = [(v.get("Height") or 0) >= 720 or (v.get("Width") or 0) >= 1200 for v in videos if v.get("Height") or v.get("Width")]
            if not hd or any(hd) != (str(p["ishd"]).lower() == "true"):
                return False
        if str(p.get("hassubtitles")).lower() == "true":
            return any(s.get("Type") == "Subtitle" for q in x.get("MediaSources") or [] for s in q.get("MediaStreams") or [])
        return True

    def _treffer(self, p: dict) -> list[dict]:
        self.auffrischen()
        liste = [self._items[i] for i in self._arten(p.get("parentid"), p.get("includeitemtypes"))]
        if p.get("ids"):
            gew = {i for i in str(p["ids"]).split(",")}
            liste = [x for x in liste if x["Id"] in gew]

        def menge(name):
            w = p.get(name)
            return {s for s in ((w if isinstance(w, list) else str(w).replace("|", ",").split(",")) if w else []) if s != ""}
        genres, jahre, freigaben, studios, tags, reihen = (menge(n) for n in ("genres", "years", "officialratings", "studios", "tags", "collections"))
        if reihen:
            liste = [x for x in liste if x.get("Collection") in reihen]
        if genres:
            liste = [x for x in liste if genres & set(x["Genres"])]
        if jahre:
            liste = [x for x in liste if str(x.get("ProductionYear")) in jahre]
        if freigaben:
            liste = [x for x in liste if x.get("OfficialRating") in freigaben]
        if studios:
            liste = [x for x in liste if studios & {s["Name"] for s in x["Studios"]}]
        if tags:
            liste = [x for x in liste if tags & set(x["Tags"])]
        if p.get("mincommunityrating"):
            liste = [x for x in liste if (x.get("CommunityRating") or 0) >= float(p["mincommunityrating"])]
        if p.get("maxpremieredate"):
            liste = [x for x in liste if x.get("PremiereDate") and x["PremiereDate"][:10] <= str(p["maxpremieredate"])[:10]]
        if p.get("namestartswith"):
            liste = [x for x in liste if x["SortName"].startswith(str(p["namestartswith"]).casefold())]
        if p.get("namelessthan"):
            liste = [x for x in liste if x["SortName"] < str(p["namelessthan"]).casefold()]
        if p.get("searchterm"):
            worte = [w for w in re.split(r"\W+", str(p["searchterm"]).casefold()) if w]
            liste = [x for x in liste if all(any(t.startswith(w) for t in re.split(r"\W+", x["SortName"])) for w in worte)]
        if p.get("hassubtitles") or p.get("ishd") is not None:
            liste = [x for x in liste if self._passt_bild_untertitel(x, p)]
        erlaubt = self._erlaubt(p.get("userid") or p.get("_alter"))
        if erlaubt is not None:
            liste = [x for x in liste if x["Id"] in erlaubt]
        nd = self._daten(p.get("userid")) if p.get("userid") else None
        for f in [f for f in str(p.get("filters") or "").split(",") if f]:
            if nd is None:
                raise NichtUmgesetzt("Filter nach Nutzerdaten brauchen ein Profil (userId)")
            if f == "IsPlayed":
                liste = [x for x in liste if self._gesehen(nd, x)]
            elif f == "IsUnplayed":
                liste = [x for x in liste if not self._gesehen(nd, x)]
            elif f == "IsFavorite":
                liste = [x for x in liste if x["Id"] in nd["favoriten"]]
            elif f == "IsWatchlist":
                liste = [x for x in liste if x["Id"] in nd["merkliste"]]
            elif f == "IsResumable":
                liste = [x for x in liste if x["Type"] != "Series" and (nd["daten"].get(x["Id"], {}).get("position_ms") or 0) > 0 and not self._gesehen(nd, x)]
            else:
                raise NichtUmgesetzt(f"Filter {f}")
        return self._sortiert(liste, p, nd)

    def _sortiert(self, liste: list[dict], p: dict, nd: dict | None = None) -> list[dict]:
        felder = [f for f in str(p.get("sortby") or "").lower().split(",") if f]
        richt = [r.lower() for r in str(p.get("sortorder") or "").split(",") if r]
        if felder and felder[0] == "random":
            liste = list(liste)
            random.shuffle(liste)
            return liste
        schluessel = {"sortname": lambda x: x["SortName"], "datecreated": lambda x: x.get("DateCreated") or "",
                      "datelastcontentadded": lambda x: x.get("DateCreated") or "", "premieredate": lambda x: x.get("PremiereDate") or "",
                      "communityrating": lambda x: x.get("CommunityRating") or 0, "officialrating": lambda x: x.get("OfficialRating") or "",
                      "runtime": lambda x: x.get("RunTimeTicks") or 0}
        if nd is not None:
            schluessel |= {"dateplayed": lambda x: self._ud(nd, x)["LastPlayedDate"] or "", "playcount": lambda x: self._ud(nd, x)["PlayCount"]}
        for i in range(len(felder) - 1, -1, -1):      # stabil von der letzten zur ersten Sortierung
            f = felder[i]
            if f not in schluessel:
                continue
            liste = sorted(liste, key=schluessel[f], reverse=(richt[i] if i < len(richt) else "ascending").startswith("desc"))
        return liste

    def query(self, **params: Any) -> tuple[list[dict], int]:
        p = self._p(params)
        liste = self._treffer(p)
        start, limit = int(p.get("startindex") or 0), p.get("limit")
        teil = liste[start:start + int(limit)] if limit is not None else liste[start:]
        return self._mit(p.get("userid"), teil), len(liste)

    def newest_ids(self, user_id: str | None, limit: int, tags: list[str] | None = None) -> list[str]:
        p = {"_alter": user_id, "includeitemtypes": "Movie,Series", "sortby": "DateCreated", "sortorder": "Descending", "tags": tags}
        return [x["Id"] for x in self._treffer({k: v for k, v in p.items() if v})[:limit]]

    def ordered_ids(self, user_id: str, folder: str, item_type: str, **params: Any) -> tuple[str, ...]:
        p = {**self._p(params), "parentid": folder, "includeitemtypes": item_type, "_alter": user_id}
        return tuple(x["Id"] for x in self._treffer(p))

    def movie_page(self, folder: str, start: int, limit: int) -> list[dict]:
        self.auffrischen(alter=SEITEN_PRUEFEN)
        ids = self._folder["Movie"] if folder == kennung("bibliothek", "Movie") else []
        return [self._items[i] for i in sorted(ids, key=lambda i: self._items[i]["SortName"])[start:start + limit]]

    def series_page(self, folder: str, start: int, limit: int) -> list[dict]:
        """Serien mit den Fassungen aller Folgen. Ohne `quellen` im Katalog werden die Folgen je Serie abgerufen (nicht gemerkt)."""
        self.auffrischen(alter=SEITEN_PRUEFEN)
        ids = self._folder["Series"] if folder == kennung("bibliothek", "Series") else []
        out = []
        for i in sorted(ids, key=lambda i: self._items[i]["SortName"])[start:start + limit]:
            serie = self._items[i]
            if "QuellenKurz" in serie:   # Herkunft steht schon im Katalog: kein Abruf je Serie
                out.append({"Id": i, "ProviderIds": serie["ProviderIds"], "MediaSources": serie["QuellenKurz"]})
                continue
            try:
                roh = self._fetch(f"/intern/serie/{i}/folgen")["folgen"]
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                roh = []
            kopf = self._serie_kopf(serie)
            out.append({"Id": i, "ProviderIds": serie["ProviderIds"],
                        "MediaSources": [q for f in roh for q in self._quellen(kopf, f.get("fassungen") or [])]})
        return out

    def genre_names(self, user_id: str, folder: str, item_type: str) -> list[str]:
        return sorted({g for x in self._treffer({"parentid": folder, "includeitemtypes": item_type, "_alter": user_id}) for g in x["Genres"]})

    def filter_values(self, user_id: str, folder: str, item_type: str) -> dict:
        liste = self._treffer({"parentid": folder, "includeitemtypes": item_type, "_alter": user_id})
        return {"Genres": sorted({g for x in liste for g in x["Genres"]}),
                "Years": sorted({x["ProductionYear"] for x in liste if x.get("ProductionYear")}),
                "OfficialRatings": sorted({x["OfficialRating"] for x in liste if x.get("OfficialRating")}),
                "Tags": sorted({t for x in liste for t in x["Tags"]}), "AudioLanguages": [
                    {"Value": c, "Name": c} for c in sorted(  # interne Form; `Library.options` liest `Value` und `Name`
                        {s["Language"] for x in liste for q in x.get("MediaSources", []) for s in q["MediaStreams"] if s["Type"] == "Audio" and s.get("Language")})]}

    def studio_names(self, user_id: str, folder: str, item_type: str, text: str | None, limit: int = 40) -> list[str]:
        namen = {s["Name"] for x in self._treffer({"parentid": folder, "includeitemtypes": item_type, "_alter": user_id}) for s in x["Studios"]}
        low = (text or "").casefold()
        return sorted(n for n in namen if low in n.casefold())[:limit]

    def collection_names(self, user_id: str, folder: str, item_type: str, text: str | None, limit: int = 40) -> list[str]:
        """Reihen (TMDB-Sammlungen), von denen das Profil mindestens einen Titel sehen darf."""
        namen = {x["Collection"] for x in self._treffer({"parentid": folder, "includeitemtypes": item_type, "_alter": user_id}) if x.get("Collection")}
        low = (text or "").casefold()
        return sorted(n for n in namen if low in n.casefold())[:limit]

    def collections(self, user_id: str, minimum: int = 3) -> dict[str, list[dict]]:
        """Reihen mit mindestens `minimum` Titeln in der Bibliothek, die das Profil sehen darf: Name -> Filme (nach Jahr)."""
        self.auffrischen()
        erl = self._erlaubt(user_id)
        gruppen: dict[str, list[dict]] = {}
        for i in self._folder["Movie"]:
            x = self._items[i]
            if x.get("Collection") and (erl is None or x["Id"] in erl):
                gruppen.setdefault(x["Collection"], []).append(x)
        return {n: sorted(v, key=lambda x: (x.get("ProductionYear") or 0, x["Name"])) for n, v in gruppen.items() if len(v) >= minimum}

    def _darf(self, uid: str | None, it: dict) -> bool:
        erlaubt = self._erlaubt(uid)
        return erlaubt is None or (it.get("SeriesId") or it["Id"]) in erlaubt

    # ---- Einzelne Titel, Serien -----------------------------------------------

    def item(self, user_id: str, item_id: str) -> dict:
        from .backend import BackendError
        self.auffrischen()
        it = self._items.get(item_id) or self._episode(item_id)
        if it is None:
            raise BackendError(404)
        if not self._darf(user_id, it):
            raise BackendError(404)
        return self._mit(user_id, [it])[0]

    def items_by_ids(self, user_id: str, ids: list[str]) -> dict[str, dict]:
        self.auffrischen()
        folgen = self._episoden([i for i in ids if i not in self._items])
        gefunden = [self._items.get(i) or folgen.get(i) for i in ids]
        gefunden = [x for x in gefunden if x and self._darf(user_id, x)]
        return dict(zip((x["Id"] for x in gefunden), self._mit(user_id, gefunden)))

    def person(self, user_id: str, person_id: str) -> dict:
        """Eine Person aus den Besetzungen: Name, Lebenslauf (vom Medienlotsen, 1 Stunde gemerkt) und ihre Titel in der Bibliothek,
        soweit das Profil sie sehen darf, neueste zuerst. `Rollen`: Titelkennung -> Rolle."""
        from .backend import BackendError
        self.auffrischen()
        p = self._personen.get(person_id)
        if p is None:
            raise BackendError(404)
        erlaubt = self._erlaubt(user_id)
        ids = [i for i in p["titel"] if erlaubt is None or i in erlaubt]
        titel = sorted(self._mit(user_id, [self._items[i] for i in ids]), key=lambda x: (-(x.get("ProductionYear") or 0), x["Name"].casefold()))
        z = self._person_info.get(person_id)
        if z is None or self._now() - z[0] > 3600:
            try:
                info = self._fetch(f"/intern/person/{person_id}") or {}
            except Exception:  # noqa: BLE001 - ohne Lebenslauf zeigt Exflix trotzdem Name, Bild und Titel
                info = z[1] if z else {}
            self._person_info[person_id] = (self._now(), info)
        else:
            info = z[1]
        return {"Id": person_id, "Name": p["name"], "HatBild": p["bild"], "Info": info, "Items": titel,
                "Rollen": {i: p["titel"][i] for i in ids if p["titel"][i]}}

    def seasons(self, user_id: str, series_id: str) -> list[dict]:
        self.auffrischen()
        if (erl := self._erlaubt(user_id)) is not None and series_id not in erl:
            return []
        return self._mit(user_id, list(self._staffeln.get(series_id, [])))

    def episodes(self, user_id: str, series_id: str, **params: Any) -> list[dict]:
        self.auffrischen()
        p = self._p(params)
        if (erl := self._erlaubt(user_id)) is not None and series_id not in erl:
            return []
        liste = self._serie_folgen(series_id)
        if p.get("seasonid"):
            liste = [e for e in liste if e["SeasonId"] == p["seasonid"]]
        if p.get("season") is not None:
            liste = [e for e in liste if e["ParentIndexNumber"] == int(p["season"])]
        if p.get("startitemid"):
            ids = [e["Id"] for e in liste]
            liste = liste[ids.index(p["startitemid"]):] if p["startitemid"] in ids else []
        return self._mit(user_id, liste[:int(p["limit"])] if p.get("limit") else list(liste))

    def next_up(self, user_id: str, series_id: str) -> dict | None:
        """Die angefangene Folge, sonst die nächste ungesehene nach der zuletzt gesehenen, sonst die erste reguläre."""
        self.auffrischen()
        folgen = self._serie_folgen(series_id)
        nd = self._daten(user_id)
        beruehrt = [e for e in folgen if e["Id"] in nd["daten"] and (nd["daten"][e["Id"]].get("gesehen") or (nd["daten"][e["Id"]].get("position_ms") or 0) > 0)]
        if beruehrt:
            letzte = max(beruehrt, key=lambda e: nd["daten"][e["Id"]].get("zuletzt") or "")
            if not nd["daten"][letzte["Id"]].get("gesehen"):
                return self._mit(user_id, [letzte])[0]
            nach = next((e for e in folgen if e["ParentIndexNumber"] and (e["ParentIndexNumber"], e["IndexNumber"]) > (letzte["ParentIndexNumber"], letzte["IndexNumber"])
                         and not nd["daten"].get(e["Id"], {}).get("gesehen")), None)
            if nach:
                return self._mit(user_id, [nach])[0]
        erste = next((e for e in folgen if e["ParentIndexNumber"]), folgen[0] if folgen else None)
        return self._mit(user_id, [erste])[0] if erste else None

    def episode_after(self, user_id: str, episode: dict) -> dict | None:
        folgen = self.episodes(user_id, episode["SeriesId"], startItemId=episode["Id"], limit=2)
        return folgen[1] if len(folgen) > 1 else None

    def similar(self, user_id: str, item_id: str, limit: int = 24) -> list[dict]:
        """Gleiche Art, meiste gemeinsame Genres zuerst (einfach gehalten)."""
        self.auffrischen()
        it = self._items.get(item_id)
        if not it or not it["Genres"]:
            return []
        eigene = set(it["Genres"])
        # Dieselbe Reihe zuerst: mehr als jede Genre-Übereinstimmung
        kand = [(len(eigene & set(x["Genres"])) + (100 if it.get("Collection") and x.get("Collection") == it["Collection"] else 0), x)
                for i in self._folder[it["Type"]] if i != item_id for x in [self._items[i]]]
        erl = self._erlaubt(user_id)
        return self._mit(user_id, [x for n, x in sorted(((n, x) for n, x in kand if erl is None or x["Id"] in erl), key=lambda k: -k[0])[:limit] if n])

    def first_bytes(self, item_id: str, source_id: str, count: int = 4096) -> bytes:
        """Platzhalter-Erkennung: Der Medienlotse weiß selbst, ob eine Fassung online ist."""
        it = self._items.get(item_id) or self._episode(item_id) or {}
        for q in it.get("MediaSources") or []:
            if q["Id"] == source_id:
                return b"\x01" if q["Lotse"]["online"] else bytes(count)
        return b""

    def index_daten(self) -> dict:
        """Inhalt für `Index.load_data`: Titel mit Kennung, Art, Jahr, Genres und TMDB-Kennung."""
        self.auffrischen()
        return {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()), "items": [
            {"id": x["Id"], "name": x["Name"], "type": x["Type"], "year": x.get("ProductionYear"), "genres": "|".join(x["Genres"]),
             "tmdb": x["ProviderIds"].get("Tmdb"), "imdb": x["ProviderIds"].get("Imdb"), "date_created": (x.get("DateCreated") or "")[:19]}
            for k in ("Movie", "Series") for x in (self._items[i] for i in self._folder[k])]}

    def bild_ziel(self, item_id: str, art: str) -> tuple[str, str, int | None] | None:
        """Welches Bild des Medienlotsen zu (Titel, Primary|Backdrop|…) gehört: (Kennung, Art, Staffel) oder None."""
        self.auffrischen()
        if item_id in self._personen:
            return (item_id, "person", None) if art == "Primary" and self._personen[item_id]["bild"] else None
        it = self._items.get(item_id) or self._episode(item_id)
        if not it:
            return None
        if art == "Backdrop":
            return it.get("SeriesId") or it["Id"], "backdrop", None
        if art == "Thumb" and it["Type"] != "Episode":
            return it["Id"], "titelbild", None
        if art != "Primary":
            return None
        if it["Type"] == "Season":
            return it["SeriesId"], "poster", it["IndexNumber"]
        return it["Id"], "thumb" if it["Type"] == "Episode" else "poster", None

    # ---- Nutzerdaten ------------------------------------------------------------

    def _daten(self, uid: str | None) -> dict:
        """Nutzerdaten eines Profils, höchstens 5 Sekunden alt (Schreiben macht den Stand sofort ungültig)."""
        if not uid:
            return {"daten": {}, "favoriten": set(), "merkliste": set(), "serien": {}, "je_serie": {}, "je_staffel": {}, "weiter_aus": {}, "weiter_ab": ""}
        hit = self._nd.get(uid)
        if hit and self._now() - hit[0] < 5:
            return hit[1]
        roh = self._fetch(f"/intern/nutzerdaten?profil={uid}")
        serien = roh.get("serien") or {}                 # Folge -> [Serie, Staffel]
        je_serie: dict[str, dict] = {}
        je_staffel: dict[tuple[str, int], int] = {}
        for i, d in roh["daten"].items():
            if i not in serien:
                continue
            sid, staffel = serien[i]
            j = je_serie.setdefault(sid, {"beruehrt": 0, "gesehen": 0, "zuletzt": None, "zuletzt_gesehen": "", "zuletzt_offen": ""})
            if d.get("gesehen"):
                j["gesehen"] += 1
                j["zuletzt_gesehen"] = max(j["zuletzt_gesehen"], d.get("zuletzt") or "")
                je_staffel[(sid, staffel)] = je_staffel.get((sid, staffel), 0) + 1
            elif (d.get("position_ms") or 0) > 0:
                j["zuletzt_offen"] = max(j["zuletzt_offen"], d.get("zuletzt") or "")
            if d.get("gesehen") or (d.get("position_ms") or 0) > 0:
                j["beruehrt"] += 1
            if d.get("zuletzt"):
                j["zuletzt"] = max(j["zuletzt"] or "", d["zuletzt"])
        nd = {"daten": roh["daten"], "favoriten": set(roh["favoriten"]) | set(roh.get("merkliste") or []), "merkliste": set(roh["favoriten"]) | set(roh.get("merkliste") or []), "serien": serien, "je_serie": je_serie, "je_staffel": je_staffel,
              "weiter_aus": roh.get("weiter_aus") or {}, "weiter_ab": roh.get("weiter_ab") or ""}
        self._nd[uid] = (self._now(), nd)
        return nd

    def _gesehen(self, nd: dict, it: dict) -> bool:
        if it["Type"] == "Series":
            gesamt, gesehen = self._n_serie.get(it["Id"], 0), nd["je_serie"].get(it["Id"], {}).get("gesehen", 0)
        elif it["Type"] == "Season":
            gesamt, gesehen = self._n_staffel.get((it["SeriesId"], it["IndexNumber"]), 0), nd["je_staffel"].get((it["SeriesId"], it["IndexNumber"]), 0)
        else:
            return bool(nd["daten"].get(it["Id"], {}).get("gesehen"))
        return gesamt > 0 and gesehen >= gesamt

    def _ud(self, nd: dict, it: dict) -> dict:
        d = nd["daten"].get(it["Id"]) or {}
        zuletzt = d.get("zuletzt")
        if it["Type"] == "Series":
            zuletzt = nd["je_serie"].get(it["Id"], {}).get("zuletzt")
        return {"Played": self._gesehen(nd, it), "PlaybackPositionTicks": int(d.get("position_ms") or 0) * TICKS // 1000,
                "PlayCount": d.get("anzahl") or 0, "IsFavorite": it["Id"] in nd["merkliste"], "IsWatchlist": it["Id"] in nd["merkliste"], "LastPlayedDate": zuletzt}

    def _mit(self, uid: str | None, items: list[dict]) -> list[dict]:
        """Kopien mit `UserData` dieses Profils; ohne Profil bleibt der Katalogstand."""
        if not uid:
            return items
        nd = self._daten(uid)
        return [{**it, "UserData": self._ud(nd, it)} for it in items]

    def user_data(self, user_id: str, item_id: str) -> dict:
        return self.item(user_id, item_id)["UserData"]

    @staticmethod
    def _weiter_zeigen(nd: dict, schluessel: str, zuletzt: str | None) -> bool:
        """Nicht ausgeblendet (oder seither wieder gespielt) und nicht älter als die Frist des Medienlotsen."""
        zuletzt = zuletzt or ""
        return zuletzt >= nd["weiter_ab"] and zuletzt > nd["weiter_aus"].get(schluessel, "")

    def weiter_ausblenden(self, user_id: str, item_id: str) -> None:
        """Nimmt Film oder Serie (bei einer Folge ihre Serie) aus „Weiterschauen“; Fortschritt und Gesehen bleiben."""
        self.item(user_id, item_id)   # unbekannt oder gesperrt: Fehler
        self._schreiben(user_id, "PUT", "/intern/status", {"profil": user_id, "titel": item_id, "weiter_aus": True})

    def resume(self, user_id: str, folder: str, limit: int = 30) -> list[dict]:
        """Angefangene Filme und Folgen, zuletzt gesehen zuerst."""
        self.auffrischen()
        nd = self._daten(user_id)
        film = folder == kennung("bibliothek", "Movie")
        gibt = (lambda i: i in self._items and self._items[i]["Type"] == "Movie") if film else (lambda i: i in nd["serien"])
        # Je Serie zählt nur die zuletzt angespielte Folge: eine ältere, nie zu Ende gesehene Folge verdrängt nicht die danach gesehene
        neuer = lambda i, d: film or (d["zuletzt"] or "") >= nd["je_serie"][nd["serien"][i][0]]["zuletzt_offen"] and \
            (d["zuletzt"] or "") >= nd["je_serie"][nd["serien"][i][0]]["zuletzt_gesehen"]
        treffer = sorted(((d["zuletzt"] or "", i) for i, d in nd["daten"].items() if gibt(i) and (d.get("position_ms") or 0) > 0 and not d.get("gesehen") and neuer(i, d)
                          and self._weiter_zeigen(nd, nd["serien"][i][0] if i in nd["serien"] else i, d["zuletzt"])), reverse=True)[:limit]
        ids = [i for _, i in treffer]
        geladen = {i: self._items[i] for i in ids} if film else self._episoden(ids)
        return self._mit(user_id, [geladen[i] for i in ids if i in geladen])

    def next_up_all(self, user_id: str, folder: str, limit: int = 20) -> list[dict]:
        """Je Serie die nächste ungesehene Folge nach der zuletzt angespielten, wenn diese zu Ende gesehen ist; läuft sie noch, fehlt die Serie (die steht bei „Weiterschauen“)."""
        self.auffrischen()
        if folder != kennung("bibliothek", "Series"):
            return []
        nd = self._daten(user_id)
        out = []
        # Nur Serien, in denen etwas gesehen wurde und nichts offen ist; die jüngsten zuerst, bis genug zusammen sind
        kandidaten = sorted(((j["zuletzt"] or "", sid) for sid, j in nd["je_serie"].items()
                             if sid in self._items and j["gesehen"] and j["zuletzt_gesehen"] > j["zuletzt_offen"] and self._weiter_zeigen(nd, sid, j["zuletzt"])), reverse=True)
        for _, serie in kandidaten:
            folgen = self._serie_folgen(serie)
            beruehrt = [(nd["daten"][e["Id"]].get("zuletzt") or "", e) for e in folgen
                        if e["Id"] in nd["daten"] and (nd["daten"][e["Id"]].get("gesehen") or (nd["daten"][e["Id"]].get("position_ms") or 0) > 0)]
            if not beruehrt:
                continue
            zuletzt, letzte = max(beruehrt, key=lambda x: x[0])
            if not nd["daten"][letzte["Id"]].get("gesehen"):
                continue                      # die zuletzt angespielte Folge läuft noch: sie steht bei „Weiterschauen“
            nach = next((e for e in folgen if e["ParentIndexNumber"] and (e["ParentIndexNumber"], e["IndexNumber"]) > (letzte["ParentIndexNumber"], letzte["IndexNumber"])
                         and not nd["daten"].get(e["Id"], {}).get("gesehen")), None)
            if nach:
                out.append((zuletzt, nach))
            if len(out) >= limit:
                break
        out.sort(key=lambda x: x[0], reverse=True)
        return self._mit(user_id, [e for _, e in out[:limit]])

    def series_last_played(self, user_id: str, series_id: str) -> str:
        return self._daten(user_id)["je_serie"].get(series_id, {}).get("zuletzt_gesehen") or ""

    def recently_played(self, user_id: str, limit: int = 100) -> list[dict]:
        """Zuletzt gesehene Filme und Folgen sowie ganz gesehene Serien, jüngste zuerst."""
        self.auffrischen()
        nd = self._daten(user_id)
        treffer = [(d["zuletzt"] or "", i) for i, d in nd["daten"].items()
                   if d.get("gesehen") and (i in nd["serien"] or (i in self._items and self._items[i]["Type"] == "Movie"))]
        treffer += [(j["zuletzt_gesehen"], sid) for sid, j in nd["je_serie"].items() if sid in self._items and self._gesehen(nd, self._items[sid])]
        treffer = sorted(treffer, reverse=True)[:limit]
        geladen = self._episoden([i for _, i in treffer if i in nd["serien"]])
        quelle = {i: self._items.get(i) or geladen.get(i) for _, i in treffer}
        return self._mit(user_id, [quelle[i] for _, i in treffer if quelle[i]])

    def _schreiben(self, user_id: str, methode: str, pfad: str, body: dict) -> None:
        self._fetch(pfad, methode, body)
        self._nd.pop(user_id, None)

    def set_flag(self, user_id: str, item_id: str, flag: str, on: bool) -> None:
        it = self.item(user_id, item_id)
        if flag in ("favorite", "watchlist"):      # Favoriten und Merkliste sind eine Liste („Meine Liste“)
            self._schreiben(user_id, "PUT", "/intern/status", {"profil": user_id, "titel": item_id, "merkliste": on})
            return
        ziele = [e["Id"] for e in self._serie_folgen(item_id)] if it["Type"] == "Series" else \
            [e["Id"] for e in self._serie_folgen(it["SeriesId"]) if e["SeasonId"] == item_id] if it["Type"] == "Season" else [item_id]
        for z in ziele:
            self._schreiben(user_id, "PUT", "/intern/status", {"profil": user_id, "titel": z, "gesehen": on})

    def abspann_lernen(self, item_id: str, position_ms: int, duration_ms: int) -> None:
        """Meldet „Nächste Folge“ gedrückt; der Medienlotse merkt sich die Restlaufzeit je Serie. Fehler stören die Wiedergabe nicht."""
        try:
            self._fetch("/intern/abspann", "POST", {"titel": item_id, "position_ms": position_ms, "dauer_ms": duration_ms})
        except Exception:  # noqa: BLE001
            pass

    def save_user_data(self, user_id: str, item_id: str, data: dict) -> None:
        """Übersetzt Exflix' Schreibweise (Ticks, Played) in die Ereignisse des Medienlotsen."""
        it = self.item(user_id, item_id)
        laufzeit = int((it.get("RunTimeTicks") or (self._laufzeit(it) or 0)) // (TICKS // 1000)) or 3_600_000
        if data.get("Played"):
            self._schreiben(user_id, "POST", "/intern/fortschritt", {"profil": user_id, "titel": item_id, "ereignis": "stop",
                                                                      "position_ms": laufzeit, "dauer_ms": laufzeit})
        else:
            ms = int((data.get("PlaybackPositionTicks") or 0) * 1000 // TICKS)
            self._schreiben(user_id, "POST", "/intern/fortschritt", {"profil": user_id, "titel": item_id, "ereignis": "progress",
                                                                      "position_ms": ms, "dauer_ms": laufzeit})

    @staticmethod
    def _laufzeit(it: dict) -> int | None:
        return next((q["RunTimeTicks"] for q in it.get("MediaSources") or [] if q.get("RunTimeTicks")), None)

    # ---- Wiedergabe (A07) -------------------------------------------------------------

    def quelle(self, item_id: str, version: str | None = None) -> dict | None:
        """Fassung eines Films oder einer Folge: die gewünschte, sonst die erste, die online ist."""
        self.auffrischen()
        it = self._items.get(item_id) or self._episode(item_id)
        if not it:
            return None
        quellen = it.get("MediaSources") or []
        if version:
            return next((q for q in quellen if q["Id"] == version), None)
        return next((q for q in quellen if q["Lotse"]["online"]), None)

    def playback_info(self, user_id: str, item_id: str, body: dict, device_id: str) -> dict:
        """Fragt den Medienlotsen, ob direkt gespielt wird oder HLS nötig ist (Entscheidung und ffmpeg liegen dort)."""
        from urllib.parse import urlencode
        from .backend import BackendError
        q = self.quelle(item_id, body.get("MediaSourceId"))
        if not q or not q["Lotse"]["online"]:
            raise BackendError(404)
        container = ((body.get("DeviceProfile") or {}).get("DirectPlayProfiles") or [{}])[0].get("Container", "")
        frage = {"geraet": "nokia" if "mkv" in container else "browser", "start": (body.get("StartTimeTicks") or 0) / TICKS}
        for schluessel, name in (("AudioStreamIndex", "ton"), ("SubtitleStreamIndex", "untertitel")):
            if body.get(schluessel) is not None:
                frage[name] = body[schluessel]
        r = self._fetch(f"/intern/wiedergabe/{q['Lotse']['marke']}?{urlencode(frage)}")
        sitzung = uuid.uuid4().hex
        if r["weg"] == "direkt":
            return {"MediaSources": [{**q, "SupportsDirectPlay": True}], "PlaySessionId": sitzung}
        self._hls[sitzung] = r["sitzung"]
        return {"MediaSources": [{**q, "SupportsDirectPlay": False, "TranscodingUrl": f"/hls?sid={r['sitzung']}"}], "PlaySessionId": sitzung}

    def analyse_nachladen(self, quelle: dict) -> bool:
        """Fassung ohne Analyse im zwischengespeicherten Katalog: Dauer und Spuren frisch vom Medienlotsen holen (der Katalog-Stand
        zählt Analysen nur je 500, ein eben analysierter Titel hätte sonst im Player weder Gesamtdauer noch Tonspuren). Ändert `quelle`."""
        if quelle.get("RunTimeTicks") or quelle.get("MediaStreams") or not (quelle.get("Lotse") or {}).get("marke"):
            return False
        try:
            a = (self._fetch(f"/intern/analyse/{quelle['Lotse']['marke']}") or {}).get("analyse")
        except Exception:  # noqa: BLE001 - älterer Medienlotse oder kurz weg: dann wie bisher
            return False
        if not a:
            return False
        quelle.update({"Bitrate": a.get("bitrate"), "RunTimeTicks": _ticks(sekunden=a.get("dauer")), "MediaStreams": _streams(a)})
        ton = [s for s in quelle["MediaStreams"] if s["Type"] == "Audio"]
        if ton:
            quelle["DefaultAudioStreamIndex"] = next((s["Index"] for s in ton if s["IsDefault"]), ton[0]["Index"])
        return True

    def zustand(self, item_id: str, version: str | None = None) -> dict:
        """Was beim Laden der Fassung gerade los ist (Tempo, Anbieterwechsel, Ausfall) laut Medienlotse."""
        q = self.quelle(item_id, version)
        if not q:
            return {}
        return self._fetch(f"/intern/wiedergabe/{q['Lotse']['marke']}/zustand")

    def schaut(self, user_id: str, item_id: str, event: str, position_ms: int | None, duration_ms: int | None) -> dict | None:
        """Meldet dem Medienlotsen, wer was schaut („Wer schaut gerade?“). Antwort: der Wartungshinweis, falls einer läuft."""
        r = self._fetch("/intern/schaut", "POST", {"profil": user_id, "titel": item_id, "ereignis": event,
                                                   "position_ms": position_ms, "dauer_ms": duration_ms})
        return _hinweis(r.get("hinweis"))

    def hinweis(self) -> dict | None:
        """Der Wartungshinweis für Oberflächen ohne laufende Wiedergabe; höchstens alle 10 Sekunden gefragt."""
        jetzt = time.monotonic()
        if jetzt - self._hinweis_zeit > 10:
            self._hinweis_zeit = jetzt
            try:
                self._hinweis_wert = _hinweis(self._fetch("/intern/hinweis").get("hinweis"))
            except Exception:  # noqa: BLE001 - ein Hinweis ist nie wichtiger als die Anzeige
                self._hinweis_wert = None
        return self._hinweis_wert

    def report_stopped(self, device_id: str, item_id: str, play_session: str) -> None:
        sid = self._hls.pop(play_session, None)
        if sid:
            self._fetch(f"/intern/hls/{sid}", "DELETE")

    def report_ping(self, device_id: str, play_session: str) -> None:
        """Der Medienlotse räumt Sitzungen selbst auf; ein Lebenszeichen ist dort nicht nötig."""
