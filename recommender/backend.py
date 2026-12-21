"""Gemeinsame Grundlagen für den Unterbau (Medienlotse): ID-Form und Fehlerart."""
from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException

_HEX32 = re.compile(r"^[0-9a-f]{32}$")


def norm_id(value: Any) -> str:
    """Einheitliche ID-Form: 32 Hex-Zeichen, klein, ohne Bindestriche."""
    out = str(value or "").replace("-", "").strip().lower()
    if not _HEX32.match(out):
        raise ValueError("Ungültige ID")
    return out


def item_id(value: str) -> str:
    try:
        return norm_id(value)
    except ValueError:
        raise HTTPException(400, "Ungültige ID") from None


class BackendError(Exception):
    """Fehler beim Aufruf des Unterbaus (Text enthält nie URL oder Zugangsdaten)."""

    def __init__(self, status: int):
        super().__init__(f"Backend antwortet mit Status {status}" if status else "Backend nicht erreichbar")
        self.status = status
