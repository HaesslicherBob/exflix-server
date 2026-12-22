"""Selbstaktualisierung der TV-App: der Server hält die neueste APK bereit.

Ablage in `config.APP_UPDATE_DIR` (Standard `<Daten>/apk`): je App-ID eine `<app-id>.apk` und eine
`<app-id>.json` mit `version_code`, `version_name`, `signature` und optional `notes`.

Diese Adressen sind ohne Geräte-Anmeldung erreichbar (eine App ohne Schlüssel muss sich noch aktualisieren können). Dem Server
muss die App deshalb nicht vertrauen: `signature` ist die Unterschrift des Herausgebers (mit dem Signaturschlüssel der App, siehe
`scripts/publish-update.sh` der TV-App) über App-Kennung, Versionscode, Größe und SHA-256. Die App prüft sie mit dem Zertifikat, mit dem
sie selbst installiert ist, und prüft, dass die geladene APK vom selben Zertifikat stammt. Eine untergeschobene Datei fällt auf.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from . import config

APP_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
_hashes: dict[tuple[str, int, int], str] = {}


def _sha256(path: Path) -> str:
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _hashes:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        _hashes.clear()
        _hashes[key] = h.hexdigest()
    return _hashes[key]


def _files(app: str) -> tuple[Path, Path]:
    if not APP_ID.match(app):
        raise HTTPException(400, "Ungültige App-Kennung")
    base = Path(config.APP_UPDATE_DIR)
    return base / f"{app}.apk", base / f"{app}.json"


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api/v1/app", tags=["App-Update"])

    @r.get("/update", responses={404: {"description": "Keine APK hinterlegt"}})
    def update(app: str = Query(..., description="App-ID, z. B. com.haesslicherbob.exflix")) -> dict:
        apk, meta = _files(app)
        if not apk.is_file() or not meta.is_file():
            raise HTTPException(404, "Keine Aktualisierung hinterlegt")
        try:
            info = json.loads(meta.read_text("utf-8"))
            code, name = int(info["version_code"]), str(info["version_name"])
        except (ValueError, KeyError, TypeError):
            raise HTTPException(404, "Keine Aktualisierung hinterlegt")
        return {"version_code": code, "version_name": name, "notes": str(info.get("notes") or ""),
                "size": apk.stat().st_size, "sha256": _sha256(apk), "url": f"/api/v1/app/apk/{app}.apk",
                "signature": str(info["signature"]) if isinstance(info.get("signature"), str) else None}

    @r.get("/apk/{app}.apk")
    def download(app: str) -> FileResponse:
        apk, _ = _files(app)
        if not apk.is_file():
            raise HTTPException(404, "Keine APK hinterlegt")
        return FileResponse(apk, media_type="application/vnd.android.package-archive", filename=f"{app}.apk")

    return r
