"""Week 1 retriever: category-based random pick.

Replace with embedding-based retrieval in Week 2 (see embedder.py for the plan).
The public function signatures here are stable — keep them when upgrading.
"""
from __future__ import annotations

import json
import random
from typing import Optional

from packages.shared.config import settings


def load_manifest() -> list[dict]:
    if not settings.library_manifest.exists():
        return []
    return json.loads(settings.library_manifest.read_text())


def list_categories() -> list[str]:
    return sorted({i["category"] for i in load_manifest()})


def pick_references(category: Optional[str] = None, k: int = 3) -> list[dict]:
    """Return up to k manifest items, optionally filtered by category."""
    items = load_manifest()
    if category:
        items = [i for i in items if i["category"] == category]
    if not items:
        return []
    return random.sample(items, min(k, len(items)))
