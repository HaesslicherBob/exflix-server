"""Tests ohne Netzwerk: Texte, Namen, Versionen, Katalog und Profile."""
import pytest

from recommender.backend import norm_id
from recommender.playback import safe_query
from recommender.present import age_text, clean_name, duration_text

KEY = "geheim00geheim00geheim00geheim00"
USER, MOVIE, SERIES, SEASON, EP1, EP2, TWIN = (c * 32 for c in "a1234b5")
LIB, LIB_SMALL, LIB_SERIES = (c * 32 for c in "def")


def dashed(i):
    return f"{i[:8]}-{i[8:12]}-{i[12:16]}-{i[16:20]}-{i[20:]}".upper()


def test_texts():
    assert clean_name("Matrix (2003) [tmdbid-604]", 2003) == "Matrix"
    assert [age_text(x) for x in ("FSK-16", "DE-12", "0", "TV-MA", None)] == ["FSK 16", "FSK 12", "FSK 0", "TV-MA", None]
    assert [duration_text(m * 60_000) for m in (45, 60, 138)] == ["45 Min.", "1 Std.", "2 Std. 18 Min."]


def test_norm_id():
    assert norm_id(dashed(MOVIE)) == MOVIE
    for bad in ("", "../../Users", "x" * 32, None):
        with pytest.raises(ValueError):
            norm_id(bad)


def test_query_filter():
    assert safe_query(f"ApiKey={KEY}&api_key=x&a=1&b=h264,hevc&c=%0d%0aX") == "a=1&b=h264%2Chevc"


def test_version_details():
    from recommender.present import version_details
    src = {"Bitrate": 78_000_000, "MediaStreams": [
        {"Type": "Video", "Codec": "hevc", "VideoRangeType": "DOVIWithEL", "DvProfile": 7, "DvBlSignalCompatibilityId": 6},
        {"Type": "Audio", "Language": "deu", "Channels": 6}, {"Type": "Audio", "Language": "eng", "Channels": 6},
        {"Type": "Audio", "Language": "deu", "Channels": 6}]}
    assert version_details(src) == ["HEVC · Dolby Vision Profil 7 (Basis HDR10) · 78 Mbit/s", "Ton: Deutsch 5.1 · Englisch 5.1"]
    assert version_details({"Name": "Stream"}) == []


def source(id, name="3 Stream", path="http://x/1.mkv?t=1", video="h264", audio="aac", width=1920, range_="SDR", **more):
    return {"Id": id, "Name": name, "Path": path, "Protocol": "Http", "Container": "mkv", "Bitrate": 5_000_000, "MediaStreams": [
        {"Type": "Video", "Index": 0, "Codec": video, "Width": width, "VideoRangeType": range_},
        {"Type": "Audio", "Index": 1, "Codec": audio}], **more}


def test_direct_start_without_asking_backend():
    from recommender.models import PlaybackRequest
    from recommender.playback import direct_source
    tv = {"containers": ["mkv"], "audio_codecs": ["aac"], "reads_tracks": True}
    ask = lambda src, client=tv, **more: direct_source(PlaybackRequest(item_id=MOVIE, profile_id=USER, client=client, **more), [src])
    known, unknown = source(MOVIE), source(MOVIE, MediaStreams=[], Container="strm")
    assert ask(known)["DefaultAudioStreamIndex"] == 1 and ask(known, audio_index=1) and ask(known, subtitle_index=-1)
    assert not ask(known, audio_index=2) and not ask(known, subtitle_index=3) and not ask(known, version_id=TWIN)
    assert not ask(known, {}) and not ask(source(MOVIE, audio="dts")) and not ask(source(MOVIE, video="hevc"))
    assert not ask(known, {**tv, "max_bitrate": 1_000_000}) and not ask(known, {**tv, "containers": ["none"]})
    assert ask(unknown) and not ask(unknown, {**tv, "reads_tracks": False}) and not ask(unknown, audio_index=1)


def test_versions_are_distinct_and_readable():
    from recommender.present import distinct_sources, version_labels
    title = "Film (2025) [tmdbid-7] - "
    four = [source("1", title + "3 Stream", "http://x/a.mkv", width=3840, range_="HDR10"), source("2", "1", "http://x/b.mkv"),
            source("3", "2", "http://x/c.mkv"), source("4", "3", "http://x/a.mkv", width=3840)]
    left = distinct_sources(four)
    assert [s["Id"] for s in left] == ["1", "2", "3"]
    assert version_labels(left) == ["Stream · 4K · HDR", "Stream · Full HD (1)", "Stream · Full HD (2)"]
    bare = [{"Id": "1", "Name": title + "2 Stream"}, {"Id": "2", "Name": "4K"}, {"Id": "3", "Name": title + "3 TO"}, {"Id": "4", "Name": "4 NAS 2"}]
    assert version_labels([{"Id": "1", "Name": "Air - Der Film (2007) - 3 TO"}]) == ["TO"]
    fresh = {"Id": "1", "Name": title + "3 TO", "Protocol": "File", "Path": "/lotse/Film - 3 TO.strm"}
    assert version_labels([fresh, {**fresh, "Name": title + "4 NAS", "Path": "/lotse/Film - 4 NAS.mkv"}]) == ["TO", "NAS"]
    assert version_labels(bare) == ["Stream", "Stream · 4K", "TO", "NAS"]


def test_catalog_finds_hdr_and_prefers_enabled_library(tmp_path):
    from recommender.catalog import Catalog

    class Jf:
        def folders(self):
            return [{"ItemId": LIB, "CollectionType": "movies", "LibraryOptions": {"Enabled": False}},
                    {"ItemId": LIB_SMALL, "CollectionType": "movies", "LibraryOptions": {"Enabled": True}}]

        def movie_page(self, folder, start, limit):
            film = lambda i, tmdb, *s: {"Id": i, "ProviderIds": {"Tmdb": tmdb}, "MediaSources": list(s)}
            return ([film("1" * 32, "7", source("1", width=3840, range_="DOVIWithHDR10")), film("2" * 32, "8", source("1", range_="HDR10"))]
                    if folder == LIB else
                    [film("3" * 32, "7", {"Name": "2 Stream 4K", "Protocol": "Http"}), film("4" * 32, "8", {"Name": "2 Stream", "Protocol": "Http"})])

    c = Catalog(Jf(), tmp_path / "c.json", pause=0)
    c.build()
    again = Catalog(Jf(), tmp_path / "c.json")
    again.load()
    for x in (c, again):
        assert x.find(LIB_SMALL, {"hdr"}) == x.find(LIB_SMALL, {"4k", "dv"}) == ["3" * 32]  # die 1080p-Fassung bleibt draußen
        assert x.prefer("1" * 32) == "3" * 32 and x.prefer("9" * 32) == "9" * 32 and x.twins(["3" * 32]) == {"1" * 32, "3" * 32}


def test_catalog_reads_series_sources(tmp_path):
    from recommender.catalog import Catalog

    class Jf:
        def folders(self):
            return [{"ItemId": LIB_SERIES, "CollectionType": "tvshows"}]

        def series_page(self, folder, start, limit):
            ep = lambda name: {"Name": name, "Protocol": "Http", "Path": "http://x/" + name}
            return [{"Id": SERIES, "ProviderIds": {}, "MediaSources": [ep("2 Stream"), ep("3 TO")]},
                    {"Id": "9" * 32, "ProviderIds": {}, "MediaSources": [ep("2 Stream")]}, {"Id": "8" * 32, "ProviderIds": {}, "MediaSources": []}]

    c = Catalog(Jf(), tmp_path / "c.json", pause=0)
    c.build()
    again = Catalog(Jf(), tmp_path / "c.json")
    again.load()
    for x in (c, again):
        assert x.knows(LIB_SERIES) and x.built
        assert x.find(LIB_SERIES, set(), {"TO"}) == [SERIES]
        assert sorted(x.find(LIB_SERIES, set(), {"Stream"})) == sorted([SERIES, "9" * 32])


def test_ts_profile_only_lists_codecs_that_fit():
    from recommender.models import ClientCaps, PlaybackRequest
    from recommender.playback import device_profile
    caps = ClientCaps(video_codecs=["h264", "hevc", "av1"], hls_container="ts")
    target = device_profile(PlaybackRequest(item_id="a", profile_id="b", client=caps))["TranscodingProfiles"][0]
    assert (target["Container"], target["VideoCodec"]) == ("ts", "h264,hevc")


def test_trailerkennung_nur_youtube_zeichen():
    from recommender.tmdb import valid_youtube_key
    assert valid_youtube_key("dQw4w9WgXcQ") and valid_youtube_key("a_b-c12345")
    for bad in ("", "abc", "x" * 33, "a/../b", "a?b=c&d", "http://x", "abc def", None, 5):
        assert not valid_youtube_key(bad), bad
