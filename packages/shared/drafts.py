"""Persisted UI drafts — save a page's parameters and reload them later.

Drafts are grouped by ``kind`` (e.g. ``"tryon"``) and stored as a single JSON
file per kind under ``data/drafts/``. A draft is just a name plus an opaque
``params`` dict; this module does not know or care what the params mean, so new
pages can reuse it without changes here.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from packages.shared.config import settings


def _drafts_dir():
    path = settings.data_dir / "drafts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_kind(kind: str) -> str:
    clean = re.sub(r"[^a-z0-9_]", "", (kind or "").strip().lower())
    if not clean:
        raise ValueError("Draft kind must contain a-z / 0-9 / _")
    return clean


def _drafts_file(kind: str):
    return _drafts_dir() / f"{_safe_kind(kind)}.json"


def _read(kind: str) -> dict[str, dict]:
    path = _drafts_file(kind)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(kind: str, data: dict[str, dict]) -> None:
    _drafts_file(kind).write_text(json.dumps(data, indent=2, ensure_ascii=False))


def load_drafts(kind: str) -> list[dict]:
    """All drafts for a kind, newest first."""
    drafts = list(_read(kind).values())
    drafts.sort(key=lambda d: d.get("saved_at", ""), reverse=True)
    return drafts


def save_draft(kind: str, name: str, params: dict) -> dict:
    """Create or overwrite a draft by name. Returns the stored record."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Draft name must not be empty")
    if not isinstance(params, dict):
        raise ValueError("Draft params must be an object")
    data = _read(kind)
    record = {
        "name": clean_name,
        "params": params,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    data[clean_name] = record
    _write(kind, data)
    return record


def delete_draft(kind: str, name: str) -> bool:
    """Remove a draft by name. Returns True if something was deleted."""
    data = _read(kind)
    if name in data:
        del data[name]
        _write(kind, data)
        return True
    return False
