# scripts/seed_workflow.py
"""Register the example 8-step workflow as a favorited workflow draft so the UI
shows it on first run. Validates it against the live node registry first."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.shared.drafts import save_draft  # noqa: E402 (after sys.path setup)
from packages.workflow.graph import Workflow, validate
from packages.workflow.nodes import port_specs

EXAMPLE = ROOT / "examples" / "workflows" / "amazon_8step.json"


def main() -> int:
    data = json.loads(EXAMPLE.read_text())
    wf = Workflow.from_dict(data)
    validate(wf, port_specs())  # raises if the example drifts from the registry
    save_draft("workflow", wf.name, wf.to_dict())
    print(f"OK: seeded workflow draft {wf.name!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
