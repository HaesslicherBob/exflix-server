"""Antwort- und Anfragemodelle der API v1 (Vorlage für die Kotlin-Datenklassen).

Regeln: IDs sind 32 Hex-Zeichen. Zeiten sind Millisekunden. Bildpfade sind relativ
zum Server und dürfen um `&w=<Breite>` ergänzt werden. Texte sind anzeigefertig.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


Kind = Literal["movies", "series"]


class Profile(BaseModel):
    id: str
    name: str
    initial: str
    color: str = Field(description="Avatarfarbe, falls kein Bild vorhanden ist (#RRGGBB)")
    avatar: str | None = None
    pin: bool = Field(False, description="Das Profil ist durch eine PIN geschützt: vor dem Wechsel `POST /profiles/{id}/pin` aufrufen")


class PinRequest(BaseModel):
    pin: str = Field("", max_length=32)


class AuthStart(BaseModel):
    name: str = Field("Gerät", max_length=40, description="Name, unter dem das Gerät in der Verwaltung erscheint")


class AuthStarted(BaseModel):
    code: str = Field(description="Wird auf dem Gerät angezeigt; ein Administrator gibt ihn im Medienlotsen ein")
    poll: str = Field(description="Geheimnis zum Abfragen der Freigabe; nur das Gerät kennt es")
    expires_in: int
    interval: int = Field(description="Sekunden zwischen zwei Abfragen")


class AuthPoll(BaseModel):
    poll: str = Field(max_length=100)
    cookie: bool = Field(False, description="Browser: Schlüssel als HttpOnly-Cookie statt in der Antwort")


class AuthResult(BaseModel):
    status: Literal["wartet", "ok", "abgelaufen", "unbekannt"]
    token: str | None = Field(None, description="Schlüssel des Geräts (nur einmal, nur ohne `cookie`)")


class Me(BaseModel):
    name: str
    profile_ids: list[str]


class TimeLeft(BaseModel):
    rest_s: int | None = Field(None, description="Verbleibende Fernsehzeit in Sekunden (Tageslimit, Schlafenszeit); leer = keine Grenze")
    text: str | None = None


class PinResult(BaseModel):
    ok: bool
    wait_s: int = Field(0, description="Nach zu vielen Fehlversuchen: so viele Sekunden warten")
    message: str | None = None


class Images(BaseModel):
    card: str | None = Field(None, description="Querformat für Karten")
    poster: str | None = None
    backdrop: str | None = None
    logo: str | None = None


class Card(BaseModel):
    id: str
    type: Literal["movie", "series", "episode"]
    title: str
    subtitle: str | None = Field(None, description='z. B. "S1 F3 · Folgentitel"')
    overview: str | None = None
    year: int | None = None
    meta: list[str] = Field(default_factory=list, description='z. B. ["2003", "2 Std. 18 Min.", "FSK 16", "★ 7,1"]')
    genres: list[str] = Field(default_factory=list)
    images: Images = Field(default_factory=Images)
    runtime_ms: int | None = None
    position_ms: int = 0
    progress: float | None = Field(None, description="0–1, nur bei angefangenen Titeln")
    progress_text: str | None = Field(None, description='z. B. "Noch 43 Min."')
    played: bool = False
    favorite: bool = False
    watchlist: bool = False
    badge: str | None = Field(None, description='Marke auf dem Bild, z. B. "Nächste Folge"')
    play_label: str = "Abspielen"
    series_id: str | None = Field(None, description="Nur bei Folgen: die Serie. „Weiterschauen“ öffnet damit die Serie (`GET /items/{series_id}?episode_id=…`) statt der einzelnen Folge")


class Row(BaseModel):
    id: str
    title: str
    items: list[Card]


class Home(BaseModel):
    profile_id: str
    generated_at: str
    hero: Card | None = None
    rows: list[Row]


class HomeLayoutRow(BaseModel):
    id: str
    title: str
    hidden: bool = False
    custom: bool = Field(False, description="Gespeicherter Filter (lässt sich löschen)")
    kind: Kind | None = None


class HomeLayout(BaseModel):
    """Welche Zeilen der Startseite dieses Profil sieht: ausblendbar, dazu gespeicherte Filter als eigene Zeilen."""
    profile_id: str
    rows: list[HomeLayoutRow]


class HomeLayoutRequest(BaseModel):
    profile_id: str
    hidden: list[str] = Field(max_length=40)


class SavedFilterRequest(BaseModel):
    profile_id: str
    name: str = Field(min_length=1, max_length=40)
    kind: Kind
    filters: list[str] = Field(max_length=12)
    sort: str = Field("added", max_length=20)


class Browse(Home):
    """Themenseite „Filme“ oder „Serien“, auf Wunsch für ein Genre."""
    kind: Kind
    title: str
    all_label: str = Field(description='Beschriftung zur Gesamtansicht, z. B. "Alle Filme"')
    genre: str | None = None
    genres: list[str]
    message: str | None = None


class Wish(BaseModel):
    id: int
    kind: Literal["movie", "series"]
    tmdb_id: int
    title: str
    year: int | None = None
    image: str | None = Field(None, description="Plakat; wie andere Bildpfade `&w=` anhängen")
    status: Literal["verfuegbar", "offen", "erledigt", "abgelehnt"]
    status_text: str
    note: str = ""
    item_id: str | None = Field(None, description="Liegt der Titel schon in der Bibliothek: seine Kennung zum Öffnen")


class WishList(BaseModel):
    items: list[Wish]
    available: int = Field(0, description="Wie viele Wünsche inzwischen in der Bibliothek liegen („Jetzt verfügbar“)")
    message: str | None = None


class WishHit(BaseModel):
    kind: Literal["movie", "series"]
    tmdb_id: int
    title: str
    year: int | None = None
    image: str | None = None
    overview: str | None = None
    item_id: str | None = Field(None, description="Schon in der Bibliothek: öffnen statt wünschen")
    wished: bool = False
    image_path: str | None = Field(None, description="Wird beim Wünschen unverändert zurückgegeben")


class WishSearch(BaseModel):
    items: list[WishHit]
    message: str | None = None


class WishRequest(BaseModel):
    profile_id: str
    kind: Literal["movie", "series"]
    tmdb_id: int
    title: str = Field(max_length=200)
    year: int | None = None
    image_path: str | None = Field(None, max_length=80)


class RowList(BaseModel):
    rows: list[Row]
    message: str | None = Field(None, description="Hinweis, falls es keine Zeilen gibt")


class Option(BaseModel):
    id: str
    label: str


class Sort(Option):
    default_order: Literal["asc", "desc"]


class Filter(Option):
    multi: bool = Field(False, description="Mehrere Werte zugleich möglich")
    searchable: bool = Field(False, description="Werte über /library/{kind}/options/{filter} suchen")
    options: list[Option] = Field(default_factory=list)


class LibraryOptions(BaseModel):
    kind: Kind
    title: str
    sorts: list[Sort]
    filters: list[Filter]
    letters: list[str]


class LibraryPage(BaseModel):
    items: list[Card]
    total: int
    total_text: str = Field(description='z. B. "5.648 Filme"')
    start: int
    next_start: int | None = Field(None, description="Beginn der nächsten Seite; leer = Ende")
    message: str | None = None


class FlagRequest(BaseModel):
    profile_id: str
    on: bool


class ContinueHidden(BaseModel):
    ok: bool = True


class RecommendRequest(BaseModel):
    profile_id: str
    to_profile_id: str
    note: str = Field("", max_length=140, description="Kurzer Text für den Empfänger, kann leer sein")


class RecommendResult(BaseModel):
    ok: bool = True
    message: str = Field(description="Bestätigung, fertig formatiert")


class TasteState(BaseModel):
    """Was das System über den Geschmack weiß, nach einer Antwort oder auf Abruf."""
    ok: bool = True
    known: int = Field(0, description="So viele Titel kennt das System (Urteile und Sehverhalten)")
    ready: bool = Field(False, description="Ab hier richtet sich die Startseite nach dem Geschmack")
    left: int = Field(0, description="Noch so viele Antworten bis `ready`")
    likes: list[str] = Field(default_factory=list, description="Genres, die gut ankommen")
    dislikes: list[str] = Field(default_factory=list, description="Genres, die schlecht ankommen")
    decades: list[str] = Field(default_factory=list, description='bevorzugte Jahrzehnte, z. B. "1990er"')
    text: str = ""
    to_rate: list[Card] = Field(default_factory=list, description="Zu Ende gesehen, noch ohne Urteil: „Wie war …?“")


class TasteCards(BaseModel):
    items: list[Card]
    state: TasteState
    message: str | None = None


class TasteDuel(BaseModel):
    a: Card | None = None
    b: Card | None = None
    state: TasteState
    message: str | None = None


class TasteAnswer(BaseModel):
    profile_id: str
    id: str
    answer: Literal["love", "like", "dislike", "never"] = Field(description="Liebe ich (+2), interessiert mich / gut (+1), kein Interesse / nicht gut (-1), gar nicht (-2)")
    source: Literal["swipe", "bewertung", "detail"] = "swipe"


class TasteDuelAnswer(BaseModel):
    profile_id: str
    a: str
    b: str
    pick: Literal["a", "b", "both", "none"] = Field(description="Welcher Titel mehr Interesse weckt; `both` = beide, `none` = keiner")


class TasteScores(BaseModel):
    profile_id: str
    ids: list[str] = Field(max_length=300)


class TasteScoreResult(BaseModel):
    ready: bool
    scores: dict[str, float] = Field(description="Je Titel etwa -1 (passt nicht) bis +1 (passt gut); fehlt ein Titel, ist er unbekannt")


class Download(BaseModel):
    id: int
    item_id: str | None = Field(None, description="ID des Films oder der Folge, wie sie `/items/{id}` kennt")
    title: str
    status: str = Field(description="wartet | lädt | pausiert | fehler | fertig")
    progress: float | None = Field(None, description="0–1 oder null")
    text: str = Field(description="Fertiger Text, z. B. „Lädt 42 %“")
    provider: str | None = Field(None, description="Name des Anbieters; null, solange keiner feststeht")
    provider_state: str | None = Field(None, description="used (Datei kommt von dort) | chosen (gewählt) | expected (voraussichtlich, noch nicht begonnen)")
    provider_text: str | None = Field(None, description="Fertiger Text, z. B. „Anbieter: Xtream (voraussichtlich)“")


class DownloadProvider(BaseModel):
    id: int = Field(description="Wert für `provider` beim Start des Downloads")
    name: str
    version: str = Field(description="Fassung, z. B. „1080p“")
    reachable: bool
    count: int = Field(description="Wie viele der Stellen (Folgen) dieser Anbieter liefert")
    first_choice: bool = Field(description="Wird ohne Wahl genommen (erste Wahl)")


class DownloadProviders(BaseModel):
    total: int = Field(description="Zahl der Stellen (Folgen), die geladen werden könnten")
    providers: list[DownloadProvider] = Field(description="Erste Wahl zuerst")


class DownloadStart(BaseModel):
    provider: int | None = Field(None, description="Anbieter aus `/items/{id}/download/providers`; ohne Angabe gilt die erste Wahl")


class DownloadList(BaseModel):
    ready: bool = Field(description="false, solange der Medienlotse keinen Download-Ordner hat")
    items: list[Download]


class DownloadStarted(BaseModel):
    count: int = Field(description="Neu eingereihte Downloads; 0, wenn der Titel schon lokal oder eingereiht ist")


class Flags(BaseModel):
    favorite: bool
    favorite_label: str = Field(description="Beschriftung des Knopfs zum Umschalten")
    played: bool
    played_label: str
    watchlist: bool = False
    watchlist_label: str = Field("", description="Leer: dieser Unterbau kennt keine Merkliste, Knopf ausblenden")


class Person(BaseModel):
    id: str
    name: str
    role: str | None = None
    image: str | None = None


class PersonDetail(BaseModel):
    id: str
    name: str
    image: str | None = None
    biography: str | None = None
    facts: list[str] = Field(default_factory=list, description='z. B. ["Geboren: 3. Februar 1980 in Wien (45 Jahre)"]')
    items: list[Card] = Field(default_factory=list, description="Titel dieser Person in der Bibliothek, neueste zuerst; `meta` beginnt mit der Rolle")
    message: str | None = None


class Season(BaseModel):
    id: str
    title: str
    played: bool = False
    number: int | None = Field(None, description="Staffelnummer (0 = Extras); verbindet die Staffel mit `Missing.episodes`")


class Version(BaseModel):
    id: str
    label: str = Field(description='z. B. "NAS · 4K · Dolby Vision"')
    selected: bool = Field(False, description="In Details: die Fassung, die „Abspielen“ ohne Auswahl nimmt")
    source: str = Field("", description='"Stream", "TO", "NAS" …')
    details: list[str] = Field(default_factory=list, description='z. B. ["HEVC · 78 Mbit/s", "Ton: Deutsch 5.1 · Englisch 5.1"]')
    available: bool = True
    note: str | None = Field(None, description='Warum nicht verfügbar, z. B. "NAS ist aus"')


class Detail(Card):
    tagline: str | None = None
    facts: list[str] = Field(default_factory=list, description='z. B. ["Regie: …"]')
    cast: list[Person] = Field(default_factory=list)
    seasons: list[Season] = Field(default_factory=list)
    selected_season_id: str | None = None
    play_item_id: str | None = Field(None, description="Was „Abspielen“ startet (bei Serien die nächste Folge)")
    favorite_label: str = ""
    played_label: str = ""
    watchlist_label: str = Field("", description="Beschriftung des Merklisten-Knopfs; leer = Knopf ausblenden")
    continue_label: str = Field("", description="Beschriftung von „Aus Weiterschauen entfernen“; leer = Knopf ausblenden (Titel steht nicht dort oder Unterbau kennt es nicht)")
    recommendation_label: str = Field("", description="Beschriftung von „Empfehlung ausblenden“; leer = Knopf ausblenden (niemand hat den Titel diesem Profil empfohlen)")
    play_hint: str | None = Field(None, description='z. B. "S1 F3 · Folgentitel"')
    available_at: list[str] = Field(default_factory=list, description="Gewählte Streaminganbieter, bei denen der Titel auch läuft (nur Medienlotse-Betrieb)")
    versions: list[Version] = Field(default_factory=list, description="Fassungen von play_item_id, wählbar vor dem Abspielen")


class Episodes(BaseModel):
    series_id: str
    season_id: str
    items: list[Card]
    focus_index: int = Field(0, description="Folge, die zuerst den Fokus erhält")


class MissingWish(BaseModel):
    id: int = Field(description="Wunschnummer (negativ); zum Zurückziehen an DELETE `/wishes/{id}`")
    status: Literal["verfuegbar", "offen", "erledigt", "abgelehnt"]
    status_text: str


class MissingEpisode(BaseModel):
    season: int
    episode: int
    title: str
    subtitle: str | None = Field(None, description='z. B. "S1 F3 · 12. 3. 2021" oder "erscheint am 12. 3. 2021"')
    overview: str | None = None
    date: str | None = Field(None, description="Erstausstrahlung (ISO), falls bekannt")
    upcoming: bool = Field(False, description="Noch nicht erschienen: nicht wünschbar")
    wish: MissingWish | None = None


class MissingSeason(BaseModel):
    season: int
    title: str
    count: int = Field(description="Folgen laut TMDB")
    subtitle: str | None = None
    upcoming: bool = False
    extras: bool = Field(False, description="Staffel 0: Specials, Making-ofs und Ähnliches")
    wish: MissingWish | None = None


class EpisodeOrderInfo(BaseModel):
    id: str
    title: str = Field(description='z. B. "DVD" oder "Absolute Reihenfolge"')
    subtitle: str = Field("", description='z. B. "Fernsehen · 24 Folgen"')


class Missing(BaseModel):
    """Was bei TMDB steht, aber nicht in der Bibliothek liegt (nur Anzeige und Wunsch, keine Suche bei Anbietern)."""
    series_id: str
    seasons: list[MissingSeason] = Field(default_factory=list, description="Ganze Staffeln, die fehlen")
    episodes: list[MissingEpisode] = Field(default_factory=list, description="Fehlende Folgen in vorhandenen Staffeln (und Extras)")
    orders: list[EpisodeOrderInfo] = Field(default_factory=list, description="Andere Folgenreihenfolgen (TMDB-Episodengruppen)")


class CollectionPart(BaseModel):
    tmdb_id: int
    title: str
    year: int | None = None
    subtitle: str = ""
    image: str | None = Field(None, description="Plakat; wie andere Bildpfade `&w=` anhängen")
    image_path: str | None = Field(None, description="Beim Wünschen unverändert zurückgeben")
    upcoming: bool = Field(False, description="Noch nicht erschienen: nicht wünschbar")
    wish: MissingWish | None = None


class Collection(BaseModel):
    """Teile der Filmreihe eines Films, die nicht in der Bibliothek liegen (nur Anzeige und Wunsch, keine Suche bei Anbietern)."""
    movie_id: str
    name: str = ""
    available: int = Field(0, description="Wie viele Teile der Reihe in der Bibliothek liegen")
    parts: list[CollectionPart] = Field(default_factory=list)


class MissingWishRequest(BaseModel):
    profile_id: str
    season: int = Field(ge=0)
    episode: int | None = Field(None, ge=0, description="Leer = die ganze Staffel")


class OrderEntry(BaseModel):
    number: int
    season: int
    episode: int
    title: str
    item: Card | None = Field(None, description="Die Folge, wenn sie in der Bibliothek liegt; sonst fehlt sie")


class OrderGroup(BaseModel):
    title: str
    available: int
    items: list[OrderEntry]


class EpisodeOrder(BaseModel):
    series_id: str
    id: str
    title: str
    groups: list[OrderGroup]


class ItemList(BaseModel):
    items: list[Card]
    message: str | None = Field(None, description="Hinweis, falls die Liste leer ist")


class ClientCaps(BaseModel):
    """Was das Gerät direkt abspielen kann. Vorgaben passen für jeden Browser."""
    containers: list[str] = ["mp4", "m4v"]
    video_codecs: list[str] = ["h264"]
    audio_codecs: list[str] = ["aac", "mp3"]
    max_bitrate: int = Field(20_000_000, ge=500_000, le=200_000_000)
    hls_container: Literal["mp4", "ts"] = Field("mp4", description="Format umgewandelter Stücke. ExoPlayer braucht ts")
    reads_tracks: bool = Field(False, description="Das Gerät liest Ton- und Untertitelspuren selbst aus der Datei. Dann startet "
                                                  "auch ein noch nie geprüfter Titel sofort, mit leeren Spurlisten in der Antwort")


class PlaybackRequest(BaseModel):
    item_id: str
    profile_id: str
    start_ms: int | None = Field(None, ge=0, description="Leer = dort fortsetzen, wo das Profil aufgehört hat")
    version_id: str | None = None
    audio_index: int | None = None
    subtitle_index: int | None = Field(None, description="-1 = aus")
    client: ClientCaps = Field(default_factory=ClientCaps)


class Track(BaseModel):
    index: int
    label: str
    selected: bool = False


class SubtitleTrack(Track):
    url: str | None = Field(None, description="WebVTT; leer = wird ins Bild eingebrannt (neue Wiedergabe-Anfrage nötig)")


class Intro(BaseModel):
    start_ms: int
    end_ms: int


class Outro(BaseModel):
    lead_ms: int = Field(description="So lange vor dem Ende beginnt der Abspann: ab dann „Nächste Folge“ anbieten")
    auto_ms: int = Field(description="Ohne Eingabe so lange nach dem Angebot automatisch zur nächsten Folge; 0 = erst am Ende")


class Trickplay(BaseModel):
    interval_ms: int = Field(description="Abstand der Vorschaubilder")
    width: int
    height: int
    count: int
    url_template: str = Field(description="Adresse eines Vorschaubilds; {n} = Nummer ab 0 (Position / interval_ms)")


class Playback(BaseModel):
    item_id: str
    session_id: str
    title: str
    subtitle: str | None = None
    mode: Literal["direct", "hls"]
    url: str
    start_ms: int
    duration_ms: int | None = None
    duration_estimated: bool = Field(False, description="true: duration_ms ist nur die TMDB-Laufzeit in ganzen Minuten, nicht die gemessene Länge; „Nächste Folge“ nur anbieten, wenn der Player die echte Dauer kennt")
    versions: list[Version]
    audio_tracks: list[Track]
    subtitle_tracks: list[SubtitleTrack]
    next: Card | None = Field(None, description="Nächste Folge")
    rate: bool = Field(False, description="Film (mit Geschmackslernen): Nach dem Ende „Wie war der Film?“ fragen und die Antwort mit POST /taste/answer (source bewertung) schicken")
    intro: Intro | None = Field(None, description="Intro der Folge, falls erkannt: dazwischen „Intro überspringen“ anbieten, Sprung auf end_ms")
    outro: Outro | None = Field(None, description="Abspann der Folge, falls für die Serie eingestellt; sonst gilt der Standard der Oberfläche")
    trickplay: Trickplay | None = Field(None, description="Vorschaubilder beim Spulen, falls vorhanden")
    report_interval_ms: int = 10_000
    seek_step_ms: int = 10_000
    retry_max: int = Field(3, description="Fehlversuche, nach denen der Player einen Fehler zeigt. Bei abgelaufener oder abgebrochener Sitzung (z. B. 404 beim HLS-Abruf) fragt er bis dahin selbst eine neue an: gleiche Position, Ton- und Untertitelwahl wie beim Start aus dem Menü")


class ProgressRequest(BaseModel):
    item_id: str
    profile_id: str
    session_id: str | None = None
    event: Literal["start", "progress", "stop"]
    position_ms: int | None = Field(None, ge=0, description="Leer = es wurde nichts abgespielt, nur aufräumen")
    duration_ms: int | None = Field(None, ge=0)
    next_pressed: bool = Field(False, description="Nur bei `stop`: die Wiedergabe endet, weil der Zuschauer „Nächste Folge“ gewählt hat (nicht per Automatik). Der Medienlotse lernt daraus den Beginn des Abspanns der Serie")


class Notice(BaseModel):
    text: str = Field(description="Was der Administrator den Zuschauern sagen will, z. B. dass gleich gewartet wird")
    in_s: int = Field(description="Sekunden bis zur Wartung; 0 = sie läuft schon, die Wiedergabe kann stocken und geht gleich weiter")


class PlayHint(BaseModel):
    code: str | None = Field(None, description="langsam | wechsel | anbieter_aus | ersatz | abbruch | belegt | keine_quelle; leer = alles in Ordnung")
    severity: Literal["info", "warn", "error"] = "info"
    text: str | None = Field(None, description="Fertiger deutscher Hinweistext für die Anzeige (ohne Adressen und Zugangsdaten); leer = nichts anzeigen")
    rate_mbs: float | None = Field(None, description="Aktuelle Ladegeschwindigkeit des Anbieters in MB/s, falls gemessen")
    loaded_percent: int | None = Field(None, description="Wie viel der Datei schon im Puffer des Medienlotsen liegt")
    buffered: list[list[float]] = Field(default_factory=list, description="Geladene Teile des Puffers als [von, bis], Anteil 0..1 der Datei (Position ≈ Zeit), für die Fortschrittsleiste; leer = unbekannt")


class ProgressResult(BaseModel):
    saved: bool
    played: bool = False
    time_left_s: int | None = Field(None, description="Verbleibende Sehzeit des Profils (Tageslimit/Schlafenszeit); leer = keine Grenze. Bei 0: Wiedergabe beenden und `time_message` zeigen")
    time_message: str | None = None
    notice: Notice | None = Field(None, description="Wartungshinweis des Medienlotsen. Anzeigen (mit Zähler bis `in_s`), solange er kommt; er verschwindet von selbst")


class Status(BaseModel):
    name: str = Field(description="Name der Oberfläche")
    version: str
    ready: bool
    last_refresh: str | None
    last_error: str | None
    index: dict
    tmdb: bool
    trailers: str = Field("off", description="off | embed | stream: ob Trailer abrufbar sind und wie")
    notice: Notice | None = Field(None, description="Wartungshinweis (nur mit Gerät), für Oberflächen, die gerade nichts abspielen")


class Trailer(BaseModel):
    key: str = Field(description="YouTube-Kennung")
    name: str
    language: str
    embed_url: str = Field(description="Einbettbarer Player (iframe)")
    watch_url: str = Field(description="Normale Seite, z. B. für die YouTube-App")
    stream_url: str | None = Field(None, description="Direkt abspielbare Adresse, nur mit TRAILER_MODE=stream und TRAILER_STREAM_URL")
