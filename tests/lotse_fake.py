"""Nachbau der Katalog-Schnittstellen des Medienlotsen für die Tests: schlanke Liste, Folgen je Serie, Folgen einzeln, Serie je Folge."""
import copy


def schlank(k, quellen=True):
    out = copy.deepcopy(k)
    for t in out["titel"]:
        if t["art"] == "serie":
            folgen = t.pop("folgen", [])
            je = {}
            for f in folgen:
                je[str(f["staffel"])] = je.get(str(f["staffel"]), 0) + 1
            t["folgen_anzahl"], t["staffel_folgen"] = len(folgen), je
            if quellen:   # neuere Medienlotsen: Herkunft der Folgen schon in der Liste (je Bezeichnung und Art einmal)
                t["quellen"] = [{"label": l, "art": a} for l, a in sorted({(x["label"], x["art"]) for f in folgen for x in f["fassungen"]})]
    return out


def serien_von(k, daten):
    """Folge -> [Serie, Staffel] für alle Folgen mit Nutzerdaten (wie `Nutzer.alles`)."""
    return {f["id"]: [t["id"], f["staffel"]] for t in k["titel"] if t["art"] == "serie" for f in t.get("folgen", []) if f["id"] in daten}


def katalog_antwort(pfad, k, methode="GET", body=None, quellen=True):
    """Antwort für /intern/katalog (schlank), /intern/serie/<id>/folgen und /intern/folgen; sonst None."""
    if pfad.startswith("/intern/katalog") and "/stand" not in pfad:
        return schlank(k, quellen) if "folgen=false" in pfad else k
    if pfad.startswith("/intern/serie/"):
        kid = pfad.split("/")[3]
        t = next((t for t in k["titel"] if t["id"] == kid and t["art"] == "serie"), None)
        return {"folgen": copy.deepcopy(t.get("folgen", []))} if t else {"folgen": []}
    if pfad == "/intern/folgen":
        wanted = set((body or {}).get("ids") or [])
        return {"folgen": [{**copy.deepcopy(f), "serie": t["id"]} for t in k["titel"] if t["art"] == "serie" for f in t.get("folgen", []) if f["id"] in wanted]}
    return None
