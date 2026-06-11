from __future__ import annotations

import base64
import json
import sys
import time
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import httpx
from openai import BadRequestError
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.tryon.base import (
    GarmentAnalyst,
    GarmentSpec,
    QCAxisScore,
    QCReport,
    QualityCritic,
    TryOnGenerator,
)
from packages.tryon.critic import default_gates, weighted_total
from packages.tryon.openai_generator import ModerationBlockedError, OpenAITryOnGenerator
from packages.tryon.pipeline import run_tryon
from packages.tryon.prompts import AXES, DEFAULT_WEIGHTS, build_generation_prompt
from packages.tryon.service import get_job_state, start_tryon_job


class FakeAnalyst(GarmentAnalyst):
    def analyze(self, garment_images: list[Image.Image]) -> GarmentSpec:
        assert len(garment_images) >= 1
        return GarmentSpec(
            category="shirt",
            primary_colors=["navy #1f2a44"],
            fabric="cotton",
            texture="visible weave",
            pattern="solid",
            structure=["collar", "long sleeves", "button placket"],
            logos_text=[],
            must_preserve=["collar", "buttons", "cuffs"],
        )


class FakeGenerator(TryOnGenerator):
    def __init__(self):
        self.feedback_seen: list[str] = []
        self.garment_counts: list[int] = []

    def generate(
        self,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
        corrective_feedback: str = "",
        pose_reference: Image.Image | None = None,
        n: int = 1,
    ) -> list[Image.Image]:
        self.feedback_seen.append(corrective_feedback)
        self.garment_counts.append(len(garment_images))
        return [
            Image.new("RGB", (64, 96), (40 + i * 30, 70, 120))
            for i in range(max(1, n))
        ]


class FakeCritic(QualityCritic):
    name = "fake"

    def __init__(self, scores: list[dict[str, int] | int], fix: str = "Restore stitching"):
        self.scores = scores
        self.fix = fix
        self.calls = 0

    def review(
        self,
        candidate: Image.Image,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
    ) -> QCReport:
        assert len(garment_images) >= 1
        raw = self.scores[min(self.calls, len(self.scores) - 1)]
        self.calls += 1
        if isinstance(raw, int):
            score_map = {axis: raw for axis in AXES}
        else:
            score_map = {axis: raw.get(axis, 95) for axis in AXES}
        gates = default_gates()
        axes = [
            QCAxisScore(
                axis=axis,
                score=score_map[axis],
                passed=score_map[axis] >= gates.get(axis, 75),
                defects=[] if score_map[axis] >= 85 else [f"{axis} too low"],
                fixes=[] if score_map[axis] >= 85 else [self.fix],
            )
            for axis in AXES
        ]
        total = weighted_total(axes, DEFAULT_WEIGHTS)
        accepted = total >= 85 and all(
            axis.passed
            for axis in axes
            if axis.axis in {"garment_fidelity", "anatomy", "realism_ai_artifacts"}
        )
        return QCReport(
            critic=self.name,
            axes=axes,
            total=total,
            accepted=accepted,
            summary=f"fake score {total}",
        )


def test_best_of_n() -> None:
    result = run_tryon(
        image(),
        image(),
        pose_directive="front standing",
        pose_reference=None,
        analyst=FakeAnalyst(),
        generator=FakeGenerator(),
        critics=[FakeCritic([60, 92, 75])],
        n_candidates=3,
        max_rounds=1,
        accept_threshold=85,
    )
    assert result.accepted is True
    assert result.best.index == 1
    assert result.best.merged.total == 92


def test_hard_gate_blocks_acceptance() -> None:
    result = run_tryon(
        image(),
        image(),
        pose_directive="front standing",
        pose_reference=None,
        analyst=FakeAnalyst(),
        generator=FakeGenerator(),
        critics=[
            FakeCritic(
                [
                    {
                        **{axis: 100 for axis in AXES},
                        "anatomy": 40,
                    }
                ]
            )
        ],
        n_candidates=1,
        max_rounds=1,
        accept_threshold=85,
    )
    assert result.accepted is False
    assert result.best.merged.total >= 85
    assert result.best.merged.accepted is False


def test_feedback_reaches_next_round() -> None:
    generator = FakeGenerator()
    result = run_tryon(
        image(),
        image(),
        pose_directive="front standing",
        pose_reference=None,
        analyst=FakeAnalyst(),
        generator=generator,
        critics=[FakeCritic([50, 95])],
        n_candidates=1,
        max_rounds=2,
        accept_threshold=85,
    )
    assert result.accepted is True
    assert generator.feedback_seen[0] == ""
    assert "Restore stitching" in generator.feedback_seen[1]


def test_multiple_garment_refs_reach_generator() -> None:
    generator = FakeGenerator()
    result = run_tryon(
        [image(), image(), image()],
        image(),
        pose_directive="front standing",
        pose_reference=None,
        analyst=FakeAnalyst(),
        generator=generator,
        critics=[FakeCritic([95])],
        n_candidates=1,
        max_rounds=1,
        accept_threshold=85,
    )
    assert result.accepted is True
    assert generator.garment_counts == [3]


def test_job_state_is_json_serializable() -> None:
    job_id = start_tryon_job(
        garment_images=[image(), image()],
        model_image=image(),
        pose_reference=None,
        pose_directive="front standing",
        analyst=FakeAnalyst(),
        generator=FakeGenerator(),
        critics=[FakeCritic([95])],
        n_candidates=1,
        max_rounds=1,
        accept_threshold=85,
    )
    deadline = time.time() + 5
    state = get_job_state(job_id)
    while state["status"] == "running" and time.time() < deadline:
        time.sleep(0.05)
        state = get_job_state(job_id)
    assert state["status"] == "done"
    assert state["final"]["url"].startswith("/files/tryon/")
    json.dumps(state, ensure_ascii=False)


def test_api_accepts_multiple_garment_files() -> None:
    from fastapi.testclient import TestClient

    import apps.api.main as api

    captured: dict[str, int] = {}
    old_build_garment_analyst = api.build_garment_analyst
    old_build_tryon_generator = api.build_tryon_generator
    old_build_critics = api.build_critics
    old_start_tryon_job = api.start_tryon_job

    def fake_start_tryon_job(**kwargs) -> str:
        captured["garment_count"] = len(kwargs["garment_images"])
        return "fake-job"

    api.build_garment_analyst = lambda: object()
    api.build_tryon_generator = lambda **_: object()
    api.build_critics = lambda _=None: [object()]
    api.start_tryon_job = fake_start_tryon_job
    try:
        files = [
            ("garment", ("garment_front.png", png_bytes((120, 20, 20)), "image/png")),
            ("garment", ("garment_back.png", png_bytes((20, 120, 20)), "image/png")),
            ("model", ("model.png", png_bytes((20, 20, 120)), "image/png")),
        ]
        resp = TestClient(api.app).post(
            "/tryon",
            files=files,
            data={"critics": "openai"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["job_id"] == "fake-job"
        assert captured["garment_count"] == 2
    finally:
        api.build_garment_analyst = old_build_garment_analyst
        api.build_tryon_generator = old_build_tryon_generator
        api.build_critics = old_build_critics
        api.start_tryon_job = old_start_tryon_job


def test_generation_prompt_uses_catalog_safety_context() -> None:
    prompt = build_generation_prompt(
        FakeAnalyst().analyze([image()]),
        pose_directive="front standing catalog pose",
    )
    assert "Family-safe commercial apparel catalog image" in prompt
    assert "adult" in prompt.lower()
    assert "fully clothed" in prompt


def test_openai_generator_retries_moderation_with_safe_prompt() -> None:
    generator = OpenAITryOnGenerator(api_key="test")
    fake_images = FakeImages(block_count=1)
    generator.client = SimpleNamespace(images=fake_images)

    result = generator.generate(
        [image()],
        image(),
        FakeAnalyst().analyze([image()]),
        pose_directive="front standing",
    )

    assert len(result) == 1
    assert len(fake_images.calls) == 2
    assert "Family-safe commercial apparel catalog edit" in fake_images.calls[1]["prompt"]


def test_openai_generator_reports_moderation_after_safe_retry() -> None:
    generator = OpenAITryOnGenerator(api_key="test")
    fake_images = FakeImages(block_count=2)
    generator.client = SimpleNamespace(images=fake_images)

    try:
        generator.generate(
            [image()],
            image(),
            FakeAnalyst().analyze([image()]),
            pose_directive="front standing",
        )
    except ModerationBlockedError as exc:
        assert "Request ID: req_safety" in str(exc)
    else:
        raise AssertionError("Expected ModerationBlockedError")


class FakeImages:
    def __init__(self, block_count: int):
        self.block_count = block_count
        self.calls: list[dict] = []

    def edit(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) <= self.block_count:
            raise bad_request_error()
        return SimpleNamespace(
            data=[
                SimpleNamespace(
                    b64_json=base64.b64encode(png_bytes((30, 80, 130))).decode("ascii")
                )
            ]
        )


def bad_request_error() -> BadRequestError:
    body = {
        "error": {
            "message": "Your request was rejected by the safety system.",
            "code": "moderation_blocked",
        },
        "request_id": "req_safety",
    }
    request = httpx.Request("POST", "https://api.openai.com/v1/images/edits")
    response = httpx.Response(400, request=request)
    return BadRequestError(f"Error code: 400 - {body}", response=response, body=body)


def image() -> Image.Image:
    return Image.new("RGB", (64, 96), (120, 120, 120))


def png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (16, 16), color).save(buf, format="PNG")
    return buf.getvalue()


def main() -> None:
    test_best_of_n()
    test_hard_gate_blocks_acceptance()
    test_feedback_reaches_next_round()
    test_multiple_garment_refs_reach_generator()
    test_job_state_is_json_serializable()
    test_api_accepts_multiple_garment_files()
    test_generation_prompt_uses_catalog_safety_context()
    test_openai_generator_retries_moderation_with_safe_prompt()
    test_openai_generator_reports_moderation_after_safe_retry()
    print("tryon smoke ok")


if __name__ == "__main__":
    main()
