"""Übernahme und Vergleich der Nutzerdaten (T03). Nur lesend gegenüber Jellyfin.

    python -m recommender.nutzerdaten vergleich        # Zahlen je Profil, Jellyfin gegen eigene Tabelle
    python -m recommender.nutzerdaten uebernehmen      # Stand aus Jellyfin in die eigene Tabelle (überschreibt)
"""
from __future__ import annotations

import sys

from . import config
from .jellyfin import Jellyfin, norm_id
from .present import TICKS_PER_MS
from .store import Store

FILTERS = ("IsPlayed", "IsResumable", "IsFavorite")
PAGE = 500


def fetch(jf: Jellyfin, uid: str) -> dict[str, dict]:
    """Alle Titel eines Profils mit Gesehen, Position oder Favorit, nach ID."""
    found: dict[str, dict] = {}
    for flt in FILTERS:  # je Filter getrennt: so ist sicher, dass Treffer „oder“ verknüpft sind
        start = 0
        while True:
            data = jf.get("/Items", userId=uid, Recursive="true", IncludeItemTypes="Movie,Episode", Filters=flt,
                          Fields="", StartIndex=start, Limit=PAGE, EnableImages="false") or {}
            items = data.get("Items") or []
            for it in items:
                found[norm_id(it["Id"])] = it.get("UserData") or {}
            if len(items) < PAGE:
                break
            start += PAGE
    return found


def import_all(jf: Jellyfin, store: Store) -> dict[str, int]:
    done: dict[str, int] = {}
    for order, user in enumerate(jf.users()):
        uid = norm_id(user["Id"])
        store.save_profile(uid, user["Name"], order)
        states = fetch(jf, uid)
        for iid, ud in states.items():
            store.import_state(uid, iid, int((ud.get("PlaybackPositionTicks") or 0) // TICKS_PER_MS), bool(ud.get("Played")),
                               int(ud.get("PlayCount") or 0), ud.get("LastPlayedDate"), bool(ud.get("IsFavorite")))
        done[user["Name"]] = len(states)
    return done


def compare(jf: Jellyfin, store: Store) -> list[dict]:
    """Zahlen je Profil aus Jellyfin und aus der eigenen Tabelle. `gleich` ist nur bei Übereinstimmung aller drei wahr."""
    rows = []
    for user in jf.users():
        uid = norm_id(user["Id"])
        states = fetch(jf, uid).values()
        theirs = {"gesehen": sum(1 for s in states if s.get("Played")),
                  "angefangen": sum(1 for s in states if (s.get("PlaybackPositionTicks") or 0) > 0 and not s.get("Played")),
                  "favoriten": sum(1 for s in states if s.get("IsFavorite"))}
        ours = store.counts(uid)
        rows.append({"profil": user["Name"], "jellyfin": theirs, "eigen": ours, "gleich": theirs == ours})
    return rows


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ("vergleich", "uebernehmen") or not config.JELLYFIN_API_KEY:
        print(__doc__)
        return 2
    jf, store = Jellyfin(config.JELLYFIN_URL, config.JELLYFIN_API_KEY), Store(config.DATA_DIR / "exflix.db")
    if argv[1] == "uebernehmen":
        for name, n in import_all(jf, store).items():
            print(f"{name}: {n} Titel übernommen")
    for row in compare(jf, store):
        print(f"{row['profil']:15} Jellyfin {row['jellyfin']}  eigen {row['eigen']}  {'GLEICH' if row['gleich'] else 'ABWEICHUNG'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
