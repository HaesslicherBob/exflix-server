"""Geschmack: lernt aus Urteilen und Sehverhalten, was ein Profil mag, und ordnet damit Vorschläge.

Die Signale kommen vom Medienlotsen (`/intern/geschmack`): ausdrückliche Urteile (Wischen, Zweiervergleich, Bewertung nach dem Film)
und Sehverhalten (Serie durchgeguckt, Film zu Ende gesehen, liegen gelassen). Hier wird daraus ein Modell gerechnet:

- Jeder Titel hat Merkmale: Genres, Jahrzehnt, Regie, die ersten drei Darsteller, Originalsprache, Film/Serie.
- Jedes Merkmal bekommt ein Gewicht: Summe der Urteile aller Titel mit dem Merkmal, durch (Anzahl + 2) geteilt.
  Wenige Belege ziehen das Gewicht zur Mitte, viele machen es deutlich.
- Der Wert eines Titels ist die Summe seiner Merkmalsgewichte (je Merkmal mal dessen Bedeutung, geteilt durch eine feste Norm) (grob -2 bis +2), dazu ein kleiner Anstoß durch die Bewertung.
- Die Unsicherheit eines Titels ist hoch, wenn seine Merkmale kaum belegt sind. Beim Wischen und im Zweiervergleich wird bevorzugt,
  was gut passen könnte oder noch unbekannt ist, damit das Modell in wenigen Antworten viel lernt.

Reine Rechnung ohne Netz: der Aufrufer liefert Signale und Titel."""
from __future__ import annotations

import random

SCHRUMPF = 2.0          # Gewicht = Summe / (Anzahl + SCHRUMPF)
BEREIT = 6              # ab so vielen Signalen mit bekanntem Titel richtet sich die Startseite nach dem Geschmack
DUELL_VERLIERER = 0.5   # wer im Zweiervergleich unterlag, zählt nur halb so negativ
NORM = 2.0              # Summe der Merkmalsgewichte eines üblichen Titels (Genres 1, Jahrzehnt, Sprache, Art): ein bekannter Regisseur oder Darsteller bringt Zusatz
GEWICHT = {"g": 1.0, "d": 0.4, "r": 0.6, "a": 0.25, "l": 0.3, "t": 0.3}


def features(it: dict) -> dict[str, float]:
    """Merkmale eines Titels als {Name: Gewicht}; Namen beginnen mit g (Genre), d (Jahrzehnt), r (Regie), a (Darsteller), l (Sprache), t (Art)."""
    out: dict[str, float] = {}
    genres = [g for g in it.get("Genres") or [] if g]
    for g in genres:
        out[f"g:{g.casefold()}"] = GEWICHT["g"] / len(genres)
    if it.get("ProductionYear"):
        out[f"d:{it['ProductionYear'] // 10 * 10}"] = GEWICHT["d"]
    leute = it.get("People") or []
    for p in [p for p in leute if p.get("Type") == "Director"][:2]:
        out[f"r:{p['Id']}"] = GEWICHT["r"]
    for p in [p for p in leute if p.get("Type") == "Actor"][:3]:
        out[f"a:{p['Id']}"] = GEWICHT["a"]
    if it.get("OriginalLanguage"):
        out[f"l:{it['OriginalLanguage']}"] = GEWICHT["l"]
    out[f"t:{it.get('Type')}"] = GEWICHT["t"]
    return out


def signal_wert(s: dict) -> float:
    """Wert eines Signals; wer im Zweiervergleich unterlag, zählt weniger."""
    w = float(s["wert"])
    return w * DUELL_VERLIERER if s.get("quelle") == "duell" and w < 0 else w


class Modell:
    def __init__(self, signale: list[dict], titel: dict[str, dict]):
        self.signale = {s["titel"]: s for s in signale}
        self.titel = titel
        self._summe: dict[str, float] = {}
        self._anzahl: dict[str, int] = {}
        self._cache: dict[str, dict[str, float]] = {}
        self.anzeige: dict[str, str] = {}      # g:komödie -> Komödie
        self.n = 0
        for s in signale:
            it = titel.get(s["titel"])
            if it is None:
                continue
            self.n += 1
            w = signal_wert(s)
            for f, fw in self.merkmale(it).items():
                self._summe[f] = self._summe.get(f, 0.0) + w * fw
                self._anzahl[f] = self._anzahl.get(f, 0) + 1

    @property
    def bereit(self) -> bool:
        return self.n >= BEREIT

    def merkmale(self, it: dict) -> dict[str, float]:
        k = it["Id"]
        if k not in self._cache:
            self._cache[k] = features(it)
            for g in it.get("Genres") or []:
                self.anzeige.setdefault(f"g:{g.casefold()}", g)
        return self._cache[k]

    def gewicht(self, f: str) -> float:
        return self._summe.get(f, 0.0) / (self._anzahl.get(f, 0) + SCHRUMPF)

    def wert(self, it: dict) -> float:
        m = self.merkmale(it)
        if not m or not self.n:
            return 0.0
        basis = sum(fw * self.gewicht(f) for f, fw in m.items()) / NORM
        note = it.get("CommunityRating")
        return basis + (max(-2.0, min(2.0, (note - 6.5))) * 0.05 if note else 0.0)

    def unsicher(self, it: dict) -> float:
        """0 (Merkmale gut belegt) bis 1 (nichts belegt)."""
        m = self.merkmale(it)
        tot = sum(m.values())
        if not tot:
            return 1.0
        return 1.0 - sum(fw * (self._anzahl.get(f, 0) / (self._anzahl.get(f, 0) + 3.0)) for f, fw in m.items()) / tot

    def top(self, art: str, anzahl: int = 5, vorzeichen: int = 1) -> list[tuple[str, float]]:
        """Merkmale einer Art (g, d, r, a) mit dem größten (+1) oder kleinsten (-1) Gewicht; nur belegte (mind. 2 Titel)."""
        fs = [(self.anzeige.get(f, f[2:]), self.gewicht(f)) for f in self._summe if f.startswith(art + ":") and self._anzahl[f] >= 2]
        fs = [x for x in fs if x[1] * vorzeichen > 0.1]
        fs.sort(key=lambda x: x[1] * vorzeichen, reverse=True)
        return fs[:anzahl]


def _hauptgenre(it: dict) -> str:
    g = it.get("Genres") or []
    return g[0].casefold() if g else ""


def brauchbar(it: dict) -> bool:
    """Genug zum Entscheiden: Bild und Beschreibung."""
    return bool(it.get("Overview")) and bool((it.get("ImageTags") or {}).get("Primary"))


def kandidaten(modell: Modell, titel: list[dict], art: str, exclude: set[str]) -> list[dict]:
    """Noch nicht beurteilte, brauchbare Titel (art: movies, series oder all)."""
    erlaubt = {"movies": {"Movie"}, "series": {"Series"}}.get(art, {"Movie", "Series"})
    return [t for t in titel if t["Type"] in erlaubt and t["Id"] not in modell.signale and t["Id"] not in exclude and brauchbar(t)]


def vorschlagswert(modell: Modell, it: dict, rnd: random.Random) -> float:
    """Wert zum Auswählen: passt es, ist es noch unbekannt, ist es bekannt gut bewertet, etwas Zufall."""
    note = it.get("CommunityRating") or 6.0
    erkunden = 0.9 if modell.n < BEREIT else 0.5
    return modell.wert(it) + erkunden * modell.unsicher(it) + 0.12 * max(-2.0, min(2.5, note - 6.5)) + rnd.random() * 0.4


def wische(modell: Modell, titel: list[dict], art: str, anzahl: int, exclude: set[str], rnd: random.Random) -> list[dict]:
    """Nächste Karten zum Wischen: gut passend oder unbekannt, nicht mehrmals dasselbe Hauptgenre hintereinander."""
    pool = kandidaten(modell, titel, art, exclude)
    wertet = sorted(((vorschlagswert(modell, t, rnd), t) for t in pool), key=lambda x: -x[0])[:max(60, anzahl * 10)]
    gewaehlt: list[dict] = []
    genres: dict[str, int] = {}
    while wertet and len(gewaehlt) < anzahl:
        best = max(wertet, key=lambda x: x[0] - 0.5 * genres.get(_hauptgenre(x[1]), 0))
        wertet.remove(best)
        gewaehlt.append(best[1])
        genres[_hauptgenre(best[1])] = genres.get(_hauptgenre(best[1]), 0) + 1
    return gewaehlt


def duell(modell: Modell, titel: list[dict], art: str, exclude: set[str], rnd: random.Random) -> tuple[dict, dict] | None:
    """Zwei Titel derselben Art, die sich möglichst unterscheiden (andere Genres), beide aussichtsreich: so sagt die Wahl am meisten."""
    pool = kandidaten(modell, titel, art, exclude)
    pool = [t for _, t in sorted(((vorschlagswert(modell, t, rnd), t) for t in pool), key=lambda x: -x[0])[:14]]
    best, paar = -9.0, None
    for i, a in enumerate(pool):
        ga = {g.casefold() for g in a.get("Genres") or []}
        for b in pool[i + 1:]:
            if a["Type"] != b["Type"]:
                continue
            gb = {g.casefold() for g in b.get("Genres") or []}
            union = ga | gb
            unterschied = 1 - len(ga & gb) / len(union) if union else 0.5
            s = unterschied + 0.3 * (modell.wert(a) + modell.wert(b)) + rnd.random() * 0.2
            if s > best:
                best, paar = s, (a, b)
    return paar


def rangliste(modell: Modell, titel: list[dict], ausser: set[str], anzahl: int, rnd: random.Random) -> list[dict]:
    """Beste Vorschläge für die Startseite: nach Wert, ohne schon Bekanntes und ohne Titel mit negativem Wert. Gleich gute wechseln etwas."""
    pool = [t for t in titel if t["Id"] not in modell.signale and t["Id"] not in ausser]
    wertet = [(modell.wert(t) + rnd.random() * 0.08, t) for t in pool]
    wertet = [x for x in wertet if x[0] > 0]
    wertet.sort(key=lambda x: -x[0])
    return [t for _, t in wertet[:anzahl]]


def beschreibung(modell: Modell) -> dict:
    """Was das Modell bisher weiß, in lesbaren Stücken für die Anzeige."""
    return {"mag": [g for g, _ in modell.top("g", 5)], "mag_nicht": [g for g, _ in modell.top("g", 5, -1)],
            "jahrzehnte": [f"{d}er" for d, _ in modell.top("d", 2)]}
