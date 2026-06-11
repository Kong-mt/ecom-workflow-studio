from __future__ import annotations

import copy
import threading
import uuid
from datetime import datetime, timezone

from PIL import Image

from packages.shared.config import settings
from packages.shared.storage import save_pil
from packages.tryon.base import (
    Candidate,
    GarmentAnalyst,
    ModerationBlockedError,
    ProgressEvent,
    QualityCritic,
    TryOnGenerator,
)
from packages.tryon.critic import default_gates
from packages.tryon.pipeline import run_tryon
from packages.tryon.prompts import DEFAULT_WEIGHTS


STAGE_PROGRESS = {
    "analyze": 0.08,
    "generate": 0.20,
    "candidate": 0.35,
    "critique": 0.55,
    "merge": 0.72,
    "retry": 0.80,
    "blocked": 0.80,
    "accept": 0.95,
    "done": 0.95,
    "error": 1.0,
}


class JobStore:
    def __init__(self):
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def create(self) -> str:
        job_id = uuid.uuid4().hex
        with self._lock:
            self._jobs[job_id] = {
                "id": job_id,
                "status": "running",
                "stage": "queued",
                "progress": 0.0,
                "events": [],
                "spec": None,
                "candidates": [],
                "final": None,
                "error": None,
                "blocked_reason": None,
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
        return job_id

    def add_event(self, job_id: str, event: dict) -> None:
        with self._lock:
            job = self._require(job_id)
            job["events"].append(event)
            job["stage"] = event["stage"]
            payload_progress = event.get("payload", {}).get("progress")
            if isinstance(payload_progress, (int, float)):
                event_progress = float(payload_progress)
            else:
                event_progress = STAGE_PROGRESS.get(event["stage"], 0.0)
            job["progress"] = max(job.get("progress", 0.0), event_progress)
            if "spec" in event.get("payload", {}):
                job["spec"] = event["payload"]["spec"]
            job["updated_at"] = _now_iso()

    def upsert_candidate(self, job_id: str, round_idx: int, index: int, data: dict) -> None:
        with self._lock:
            job = self._require(job_id)
            for candidate in job["candidates"]:
                if candidate["round"] == round_idx and candidate["index"] == index:
                    candidate.update(data)
                    break
            else:
                job["candidates"].append(data)
            job["updated_at"] = _now_iso()

    def finish(self, job_id: str, final: dict, accepted: bool) -> None:
        with self._lock:
            job = self._require(job_id)
            job["status"] = "done"
            job["stage"] = "done"
            job["progress"] = 1.0
            job["final"] = final
            job["accepted"] = accepted
            job["updated_at"] = _now_iso()

    def fail(self, job_id: str, error: str) -> None:
        with self._lock:
            job = self._require(job_id)
            job["status"] = "error"
            job["stage"] = "error"
            job["progress"] = 1.0
            job["error"] = error
            job["events"].append(
                {
                    "stage": "error",
                    "message": error,
                    "round": 0,
                    "index": -1,
                    "payload": {},
                    "created_at": _now_iso(),
                }
            )
            job["updated_at"] = _now_iso()

    def block(self, job_id: str, reason: str) -> None:
        """Terminal-but-recoverable state: the provider's safety system rejected
        every attempt. The job stops cleanly so the UI can offer a manual retry
        (e.g. after switching provider/model) instead of treating it as a crash."""
        with self._lock:
            job = self._require(job_id)
            job["status"] = "blocked"
            job["stage"] = "blocked"
            job["progress"] = 1.0
            job["blocked_reason"] = reason
            job["events"].append(
                {
                    "stage": "blocked",
                    "message": reason,
                    "round": 0,
                    "index": -1,
                    "payload": {"moderation_blocked": True},
                    "created_at": _now_iso(),
                }
            )
            job["updated_at"] = _now_iso()

    def snapshot(self, job_id: str) -> dict:
        with self._lock:
            return copy.deepcopy(self._require(job_id))

    def _require(self, job_id: str) -> dict:
        if job_id not in self._jobs:
            raise KeyError(job_id)
        return self._jobs[job_id]


STORE = JobStore()


def start_tryon_job(
    *,
    garment_images: list[Image.Image],
    model_image: Image.Image,
    pose_reference: Image.Image | None,
    pose_directive: str,
    analyst: GarmentAnalyst,
    generator: TryOnGenerator,
    critics: list[QualityCritic],
    n_candidates: int,
    max_rounds: int,
    accept_threshold: int,
) -> str:
    job_id = STORE.create()
    thread = threading.Thread(
        target=_run_job,
        kwargs={
            "job_id": job_id,
            "garment_images": garment_images,
            "model_image": model_image,
            "pose_reference": pose_reference,
            "pose_directive": pose_directive,
            "analyst": analyst,
            "generator": generator,
            "critics": critics,
            "n_candidates": n_candidates,
            "max_rounds": max_rounds,
            "accept_threshold": accept_threshold,
        },
        daemon=True,
    )
    thread.start()
    return job_id


def get_job_state(job_id: str) -> dict:
    return STORE.snapshot(job_id)


def _run_job(
    *,
    job_id: str,
    garment_images: list[Image.Image],
    model_image: Image.Image,
    pose_reference: Image.Image | None,
    pose_directive: str,
    analyst: GarmentAnalyst,
    generator: TryOnGenerator,
    critics: list[QualityCritic],
    n_candidates: int,
    max_rounds: int,
    accept_threshold: int,
) -> None:
    candidate_urls: dict[tuple[int, int], str] = {}

    def on_event(event: ProgressEvent) -> None:
        payload = copy.deepcopy(event.payload)
        if event.image is not None:
            path = save_pil(event.image, settings.tryon_dir)
            rel = path.relative_to(settings.data_dir).as_posix()
            url = f"/files/{rel}"
            candidate_urls[(event.round, event.index)] = url
            STORE.upsert_candidate(
                job_id,
                event.round,
                event.index,
                {
                    "url": url,
                    "round": event.round,
                    "index": event.index,
                    "status": "generated",
                },
            )
            payload["url"] = url
        if event.stage == "merge":
            url = candidate_urls.get((event.round, event.index))
            report = payload.get("report", {})
            STORE.upsert_candidate(
                job_id,
                event.round,
                event.index,
                {
                    "url": url,
                    "round": event.round,
                    "index": event.index,
                    "status": "scored",
                    "reports": payload.get("reports", []),
                    "merged": report,
                    "total": report.get("total"),
                    "accepted": report.get("accepted"),
                    "axes": report.get("axes", []),
                    "disagreement": report.get("disagreement", False),
                },
            )
        STORE.add_event(
            job_id,
            {
                "stage": event.stage,
                "message": event.message,
                "round": event.round,
                "index": event.index,
                "payload": payload,
                "created_at": _now_iso(),
            },
        )

    try:
        result = run_tryon(
            garment_images,
            model_image,
            pose_directive=pose_directive,
            pose_reference=pose_reference,
            analyst=analyst,
            generator=generator,
            critics=critics,
            n_candidates=n_candidates,
            max_rounds=max_rounds,
            accept_threshold=accept_threshold,
            weights=DEFAULT_WEIGHTS,
            gates=default_gates(),
            on_event=on_event,
        )
        final = _candidate_public(result.best, candidate_urls)
        final["rounds"] = result.rounds
        final["accepted"] = result.accepted
        STORE.finish(job_id, final, result.accepted)
    except ModerationBlockedError as exc:
        STORE.block(job_id, str(exc))
    except Exception as exc:
        STORE.fail(job_id, str(exc))


def _candidate_public(candidate: Candidate, urls: dict[tuple[int, int], str]) -> dict:
    url = urls.get((candidate.round, candidate.index))
    if not url:
        path = save_pil(candidate.image, settings.tryon_dir)
        rel = path.relative_to(settings.data_dir).as_posix()
        url = f"/files/{rel}"
    return candidate.to_public_dict(url)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
