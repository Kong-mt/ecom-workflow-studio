# packages/workflow/service.py
"""In-memory background runner for workflow graphs. Mirrors
packages/tryon/service.py: a thread-safe store, a daemon thread per run, and
polling via get_run_state. This module owns all file IO (handlers stay pure)."""
from __future__ import annotations

import copy
import threading
import uuid
from datetime import datetime, timezone

from PIL import Image

from packages.shared.config import settings
from packages.shared.storage import save_pil
from packages.workflow.executor import run_graph
from packages.workflow.graph import Workflow
from packages.workflow.nodes.base import NodeHandler


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStore:
    def __init__(self):
        self._runs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def create(self, name: str) -> str:
        run_id = uuid.uuid4().hex
        with self._lock:
            self._runs[run_id] = {
                "id": run_id,
                "name": name,
                "status": "running",
                "events": [],
                "nodes": {},      # node_id -> {"images": [url, ...]}
                "error": None,
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
        return run_id

    def add_event(self, run_id: str, event: dict) -> None:
        with self._lock:
            run = self._require(run_id)
            run["events"].append({**event, "created_at": _now_iso()})
            run["updated_at"] = _now_iso()

    def set_node_result(self, run_id: str, node_id: str, image_urls: list[str]) -> None:
        with self._lock:
            run = self._require(run_id)
            run["nodes"][node_id] = {"images": image_urls}
            run["updated_at"] = _now_iso()

    def finish(self, run_id: str) -> None:
        with self._lock:
            run = self._require(run_id)
            run["status"] = "done"
            run["updated_at"] = _now_iso()

    def fail(self, run_id: str, error: str) -> None:
        with self._lock:
            run = self._require(run_id)
            run["status"] = "error"
            run["error"] = error
            run["events"].append({"stage": "error", "message": error, "created_at": _now_iso()})
            run["updated_at"] = _now_iso()

    def snapshot(self, run_id: str) -> dict:
        with self._lock:
            return copy.deepcopy(self._require(run_id))

    def _require(self, run_id: str) -> dict:
        if run_id not in self._runs:
            raise KeyError(run_id)
        return self._runs[run_id]


STORE = RunStore()


def start_workflow_run(
    wf: Workflow,
    source_images: dict[str, list[Image.Image]],
    registry: dict[str, NodeHandler],
) -> str:
    run_id = STORE.create(wf.name)
    thread = threading.Thread(
        target=_run_job,
        kwargs={"run_id": run_id, "wf": wf, "source_images": source_images, "registry": registry},
        daemon=True,
    )
    thread.start()
    return run_id


def get_run_state(run_id: str) -> dict:
    return STORE.snapshot(run_id)


def _run_job(*, run_id, wf, source_images, registry) -> None:
    run_dir = settings.workflow_runs_dir / run_id

    def on_event(event: dict) -> None:
        STORE.add_event(run_id, event)

    def on_node_done(node_id: str, result: dict[str, list[Image.Image]]) -> None:
        urls: list[str] = []
        for images in result.values():
            for img in images:
                path = save_pil(img, run_dir / node_id)
                rel = path.relative_to(settings.data_dir).as_posix()
                urls.append(f"/files/{rel}")
        STORE.set_node_result(run_id, node_id, urls)

    try:
        run_graph(wf, source_images, registry, on_event=on_event, on_node_done=on_node_done)
        STORE.finish(run_id)
    except Exception as exc:  # noqa: BLE001 — surface any node failure as run error
        STORE.fail(run_id, str(exc))
