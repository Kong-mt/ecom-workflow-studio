"""Build the seed asset library manifest.

Place reference images under:
    data/seed_scenes/<category>/*.{jpg,jpeg,png,webp}

Then run:
    python scripts/seed_library.py

Writes data/seed_scenes/manifest.json consumed by the retriever.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow `python scripts/seed_library.py` from anywhere by adding repo root to path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from packages.shared.config import settings  # noqa: E402


EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def main() -> None:
    items: list[dict] = []
    root = settings.seed_scenes_dir
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() not in EXTS or not p.is_file():
            continue
        rel = p.relative_to(root)
        if len(rel.parts) < 2:
            print(f"  skip (no category dir): {rel}")
            continue
        items.append(
            {
                "path": str(rel),
                "category": rel.parts[0],
                "tags": [],
                "description": "",
            }
        )
    settings.library_manifest.write_text(
        json.dumps(items, indent=2, ensure_ascii=False)
    )
    cats = {i["category"] for i in items}
    print(
        f"Wrote {len(items)} items across {len(cats)} categories "
        f"({', '.join(sorted(cats)) or '—'}) → {settings.library_manifest}"
    )


if __name__ == "__main__":
    main()
