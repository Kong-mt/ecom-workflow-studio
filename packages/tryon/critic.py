from __future__ import annotations

import base64
import json
from io import BytesIO
from typing import Iterable

from openai import OpenAI
from PIL import Image

from packages.shared.config import settings
from packages.shared.openai_compat import chat_completion_json
from packages.tryon.base import GarmentSpec, QCAxisScore, QCReport, QualityCritic
from packages.tryon.prompts import AXES, DEFAULT_WEIGHTS, HARD_AXES


CRITIC_PROMPT = """STRICT e-commerce QA.
The attached images are ordered as: garment studio reference image(s), then target model, then generated result to grade.
SPEC is the garment ground truth.

Grade IMAGE3 from 0-100 per axis. Be harsh and deduct for any visible flaw:
- garment_fidelity: exact garment category, construction, texture, logos, pattern, fit, and details.
- color_consistency: true-to-source garment colors.
- anatomy: correct hands, fingers, limbs, joints, proportions, and body continuity. HARD.
- pose_naturalness: natural pose that follows the requested pose direction.
- realism_ai_artifacts: photorealistic commercial photo, no plastic skin, blur, smear, waxy face, AI sheen, extra text, watermark, or melted details. HARD.
- identity: preserve the target model identity, face, hair, body shape, and skin tone.

For each axis return concrete defects and imperative image-generation fixes.
Output STRICT JSON only in this shape:
{"axes":{"garment_fidelity":{"score":80,"defects":[],"fixes":[]},"color_consistency":{"score":80,"defects":[],"fixes":[]},"anatomy":{"score":80,"defects":[],"fixes":[]},"pose_naturalness":{"score":80,"defects":[],"fixes":[]},"realism_ai_artifacts":{"score":80,"defects":[],"fixes":[]},"identity":{"score":80,"defects":[],"fixes":[]}},"summary":"1-2 sentence summary"}"""


def _strip_json_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip("` \n")
    return text


def _json_from_text(text: str) -> dict:
    text = _strip_json_fences(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise


def _image_to_jpeg_b64(img: Image.Image) -> str:
    buf = BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=90)
    return base64.standard_b64encode(buf.getvalue()).decode()


def _axis_gate(axis: str, gates: dict[str, int] | None = None) -> int:
    gates = gates or default_gates()
    return gates.get(axis, 75)


def _coerce_report(
    critic: str,
    data: dict,
    *,
    accept_threshold: int | None = None,
    gates: dict[str, int] | None = None,
    weights: dict[str, float] | None = None,
) -> QCReport:
    gates = gates or default_gates()
    weights = weights or DEFAULT_WEIGHTS
    axes_obj = data.get("axes", {})
    axis_scores: list[QCAxisScore] = []
    for axis in AXES:
        item = axes_obj.get(axis, {})
        score = int(max(0, min(100, item.get("score", 0))))
        defects = [str(d).strip() for d in item.get("defects", []) if str(d).strip()]
        fixes = [str(f).strip() for f in item.get("fixes", []) if str(f).strip()]
        axis_scores.append(
            QCAxisScore(
                axis=axis,
                score=score,
                passed=score >= _axis_gate(axis, gates),
                defects=defects,
                fixes=fixes,
            )
        )
    total = weighted_total(axis_scores, weights)
    threshold = accept_threshold or settings.tryon_accept_threshold
    accepted = total >= threshold and all(
        axis.passed for axis in axis_scores if axis.axis in HARD_AXES
    )
    return QCReport(
        critic=critic,
        axes=axis_scores,
        total=total,
        accepted=accepted,
        summary=str(data.get("summary", "")).strip(),
    )


def default_gates() -> dict[str, int]:
    return {
        "garment_fidelity": settings.tryon_gate_garment_fidelity,
        "anatomy": settings.tryon_gate_anatomy,
        "realism_ai_artifacts": settings.tryon_gate_realism,
    }


def weighted_total(
    axes: Iterable[QCAxisScore],
    weights: dict[str, float] | None = None,
) -> float:
    weights = weights or DEFAULT_WEIGHTS
    axis_map = {axis.axis: axis for axis in axes}
    return round(sum(axis_map[a].score * weights.get(a, 0) for a in axis_map), 2)


def _spec_text(spec: GarmentSpec, pose_directive: str, garment_count: int) -> str:
    model_index = garment_count + 1
    candidate_index = garment_count + 2
    garment_label = (
        "IMAGE1 is the garment reference"
        if garment_count == 1
        else f"IMAGE1-IMAGE{garment_count} are garment references"
    )
    return (
        f"{CRITIC_PROMPT}\n\n"
        f"IMAGE ORDER: {garment_label}; "
        f"IMAGE{model_index} is the target model; IMAGE{candidate_index} is the generated result.\n"
        f"REQUESTED POSE: {pose_directive}\n\n"
        f"SPEC JSON:\n{json.dumps(spec.to_dict(), ensure_ascii=False, indent=2)}"
    )


class ClaudeCritic(QualityCritic):
    name = "claude"

    def __init__(self, api_key: str | None = None, model: str | None = None):
        from anthropic import Anthropic

        key = api_key or settings.anthropic_api_key
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        self.client = Anthropic(api_key=key)
        self.model = model or settings.tryon_claude_critic_model

    def review(
        self,
        candidate: Image.Image,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
    ) -> QCReport:
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        images = [*garment_images, model_image, candidate]
        content = []
        for img in images:
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": _image_to_jpeg_b64(img),
                    },
                }
            )
        content.append(
            {
                "type": "text",
                "text": _spec_text(spec, pose_directive, len(garment_images)),
            }
        )
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=1600,
            messages=[{"role": "user", "content": content}],
        )
        text = msg.content[0].text.strip()
        return _coerce_report(self.name, _json_from_text(text))


class OpenAICritic(QualityCritic):
    name = "openai"

    def __init__(self, api_key: str | None = None, model: str | None = None):
        key = api_key or settings.openai_api_key
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        self.client = OpenAI(api_key=key)
        self.model = model or settings.tryon_openai_critic_model

    def review(
        self,
        candidate: Image.Image,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
    ) -> QCReport:
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        content = [
            {
                "type": "text",
                "text": _spec_text(spec, pose_directive, len(garment_images)),
            }
        ]
        for img in [*garment_images, model_image, candidate]:
            b64 = _image_to_jpeg_b64(img)
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                }
            )
        resp = chat_completion_json(
            self.client,
            model=self.model,
            messages=[{"role": "user", "content": content}],
        )
        text = resp.choices[0].message.content or "{}"
        return _coerce_report(self.name, _json_from_text(text))


class ChatGPTWebCritic(QualityCritic):
    """GPT 直连 critic — grades via chatgpt.com using the account sessionToken."""

    name = "gpt_web"

    def __init__(self, client=None, model: str | None = None):
        from packages.scene_gen.chatgpt_web import ChatGPTWebClient

        self.client = client or ChatGPTWebClient(model=model or settings.chatgpt_model)

    def review(
        self,
        candidate: Image.Image,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
    ) -> QCReport:
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        prompt = _spec_text(spec, pose_directive, len(garment_images))
        images = [*garment_images, model_image, candidate]
        text = self.client.complete_text(prompt, input_images=images)
        return _coerce_report(self.name, _json_from_text(text))


class ClaudeWebCritic(QualityCritic):
    """Claude 直连 critic — grades via claude.ai using the account sessionKey."""

    name = "claude_web"

    def __init__(self, client=None, model: str | None = None):
        from packages.caption_gen.claude_web import ClaudeWebClient

        self.client = client or ClaudeWebClient(model=model or settings.claude_web_model or None)

    def review(
        self,
        candidate: Image.Image,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
    ) -> QCReport:
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        prompt = _spec_text(spec, pose_directive, len(garment_images))
        images = [*garment_images, model_image, candidate]
        text = self.client.complete(prompt, images=images)
        return _coerce_report(self.name, _json_from_text(text))


class CriticPanel:
    @staticmethod
    def merge_reports(
        reports: list[QCReport],
        weights: dict[str, float] | None = None,
        gates: dict[str, int] | None = None,
        accept_threshold: int | None = None,
        disagreement_threshold: int = 20,
    ) -> QCReport:
        if not reports:
            raise ValueError("At least one critic report is required")
        weights = weights or DEFAULT_WEIGHTS
        gates = gates or default_gates()
        threshold = accept_threshold or settings.tryon_accept_threshold
        merged_axes: list[QCAxisScore] = []
        disagreement = False

        for axis in AXES:
            per_axis = []
            for report in reports:
                match = next((score for score in report.axes if score.axis == axis), None)
                if match:
                    per_axis.append(match)
            if not per_axis:
                per_axis = [QCAxisScore(axis, 0, False, ["Missing score"], ["Regenerate with clearer fidelity."])]
            scores = [item.score for item in per_axis]
            if max(scores) - min(scores) > disagreement_threshold:
                disagreement = True
            defects = _unique(item for score in per_axis for item in score.defects)
            fixes = _unique(item for score in per_axis for item in score.fixes)
            low_score = min(scores)
            merged_axes.append(
                QCAxisScore(
                    axis=axis,
                    score=low_score,
                    passed=all(item.passed for item in per_axis)
                    and low_score >= _axis_gate(axis, gates),
                    defects=defects,
                    fixes=fixes,
                )
            )

        total = weighted_total(merged_axes, weights)
        hard_passed = all(axis.passed for axis in merged_axes if axis.axis in HARD_AXES)
        accepted = hard_passed and total >= threshold
        summary = " | ".join(report.summary for report in reports if report.summary)
        return QCReport(
            critic="panel",
            axes=merged_axes,
            total=total,
            accepted=accepted,
            summary=summary,
            disagreement=disagreement,
        )


def _unique(items: Iterable[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        clean = str(item).strip()
        if clean and clean not in out:
            out.append(clean)
    return out
