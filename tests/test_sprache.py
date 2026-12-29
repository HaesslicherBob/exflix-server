"""Ton und Untertitel nach der Voreinstellung des Profils."""
from recommender.playback import preferred_tracks

QUELLE = {"DefaultAudioStreamIndex": 1, "MediaStreams": [
    {"Index": 0, "Type": "Video"},
    {"Index": 1, "Type": "Audio", "Language": "eng", "Channels": 6, "DisplayTitle": "English 5.1"},
    {"Index": 2, "Type": "Audio", "Language": "ger", "Channels": 2, "DisplayTitle": "Deutsch Stereo"},
    {"Index": 3, "Type": "Audio", "Language": "ger", "Channels": 6, "DisplayTitle": "Deutsch 5.1"},
    {"Index": 4, "Type": "Audio", "Language": "ger", "Channels": 6, "DisplayTitle": "Deutsch Kommentar"},
    {"Index": 5, "Type": "Subtitle", "Language": "ger", "IsTextSubtitleStream": True, "IsForced": False},
    {"Index": 6, "Type": "Subtitle", "Language": "ger", "IsTextSubtitleStream": True, "IsForced": True},
    {"Index": 7, "Type": "Subtitle", "Language": "eng", "IsTextSubtitleStream": True, "IsForced": False},
    {"Index": 8, "Type": "Subtitle", "Language": "fre", "IsTextSubtitleStream": False, "IsForced": False}]}


def test_ohne_wunsch_bleibt_alles_wie_es_war():
    assert preferred_tracks(QUELLE, {"audio": "", "mode": "aus", "subtitle": "de"}) == (None, None)


def test_ton_in_wunschsprache_mit_den_meisten_kanaelen_ohne_kommentar():
    assert preferred_tracks(QUELLE, {"audio": "de", "mode": "aus"}) == (3, None)
    assert preferred_tracks(QUELLE, {"audio": "en", "mode": "aus"}) == (None, None), "ist schon die Standardspur"
    assert preferred_tracks(QUELLE, {"audio": "ja", "mode": "aus"}) == (None, None), "gibt es nicht"


def test_untertitelmodi():
    p = lambda **k: preferred_tracks(QUELLE, {"audio": "", "subtitle": "de", **k})
    assert p(mode="erzwungen") == (None, 6)
    assert p(mode="immer") == (None, 5)
    assert p(mode="fremdsprachig") == (None, 5), "Ton ist englisch, Untertitel deutsch"
    assert p(mode="fremdsprachig", audio="de") == (3, 6), "Ton deutsch: nur erzwungene"
    assert p(mode="immer", subtitle="fr") == (None, None), "Bildformat wird nicht von selbst gewählt"
    assert p(mode="immer", subtitle="en") == (None, 7)


def test_rangfolge_der_tonsprachen():
    # 1. Wahl fehlt (ja), 2. Wahl Deutsch ist da
    assert preferred_tracks(QUELLE, {"audio": "ja,de", "mode": "aus"}) == (3, None)
    # Original = Englisch laut TMDB: ist die Standardspur, also nichts zu ändern
    assert preferred_tracks(QUELLE, {"audio": "orig,de", "mode": "aus"}, "en") == (None, None)
    # Original unbekannt: wird übersprungen, danach Deutsch
    assert preferred_tracks(QUELLE, {"audio": "orig,de", "mode": "aus"}, None) == (3, None)
    # Original = Japanisch gibt es nicht, dann Deutsch
    assert preferred_tracks(QUELLE, {"audio": "orig,de", "mode": "aus"}, "ja") == (3, None)
    # nichts passt: Standardspur
    assert preferred_tracks(QUELLE, {"audio": "ja,fr", "mode": "aus"}) == (None, None)
