# scripts/workflow_smoke.py
"""Offline end-to-end workflow smoke — NO API keys needed.

Builds the full 8-step shape (input -> crop -> imagegen -> {amazon, scene} ->
upscale -> watermark -> archive) but injects a stub imagegen provider so it runs
without network/keys. Asserts the run completes and the archive node persisted
images. Mirrors scripts/tryon_smoke.py.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.workflow.graph import Workflow
from packages.workflow.nodes import build_node_registry
from packages.workflow.nodes.imagegen_node import ImageGenHandler
from packages.workflow.service import get_run_state, start_workflow_run


class _StubSceneGen:
    def generate(self, product_image, reference_images, prompt_hint="", n=1):
        return [Image.new("RGB", (64, 64), "purple") for _ in range(n)]


GRAPH = {
    "name": "smoke-8step",
    "nodes": [
        {"id": "input", "type": "input"},
        {"id": "crop", "type": "crop", "params": {"padding": 0.05}},
        {"id": "mannequin", "type": "imagegen",
         "params": {"prompts": ["正面人台", "反面人台", "左侧人台", "右侧人台"], "n_per_prompt": 1}},
        {"id": "amazon", "type": "imagegen",
         "params": {"prompts": ["亚马逊标准展示图"], "n_per_prompt": 5}},
        {"id": "scene", "type": "imagegen",
         "params": {"prompts": ["生活场景图"], "n_per_prompt": 5}},
        {"id": "upscale", "type": "upscale", "params": {"scale": 2}},
        {"id": "watermark", "type": "watermark"},
        {"id": "archive", "type": "archive"},
    ],
    "edges": [
        {"source": "input", "source_port": "images", "target": "crop", "target_port": "images"},
        {"source": "crop", "source_port": "images", "target": "mannequin", "target_port": "images"},
        {"source": "mannequin", "source_port": "images", "target": "amazon", "target_port": "images"},
        {"source": "mannequin", "source_port": "images", "target": "scene", "target_port": "images"},
        {"source": "amazon", "source_port": "images", "target": "upscale", "target_port": "images"},
        {"source": "scene", "source_port": "images", "target": "upscale", "target_port": "images"},
        {"source": "upscale", "source_port": "images", "target": "watermark", "target_port": "images"},
        {"source": "watermark", "source_port": "images", "target": "archive", "target_port": "images"},
    ],
}


def main() -> int:
    wf = Workflow.from_dict(GRAPH)
    registry = build_node_registry()
    registry["imagegen"] = ImageGenHandler(provider_factory=lambda p, m: _StubSceneGen())

    seed = [Image.new("RGB", (200, 200), "white")]
    run_id = start_workflow_run(wf, {"input": seed}, registry)

    end = time.time() + 15
    state = {}
    while time.time() < end:
        state = get_run_state(run_id)
        if state["status"] in ("done", "error"):
            break
        time.sleep(0.05)

    if state.get("status") != "done":
        print("FAIL:", state.get("status"), state.get("error"))
        return 1
    archived = state["nodes"]["archive"]["images"]
    # mannequin=4 -> amazon=5, scene=5 -> upscale fan-in=10 -> watermark=10 -> archive=10
    print(f"OK: run {run_id} done; archive holds {len(archived)} images")
    assert len(archived) == 10, archived
    return 0


if __name__ == "__main__":
    sys.exit(main())
