from __future__ import annotations

from packages.tryon.base import GarmentSpec, QCReport


POSE_PRESETS = [
    {
        "id": "front_standing",
        "label": "正面站姿",
        "directive": "Head-to-toe front-facing apparel catalog stance, relaxed shoulders, arms naturally at the sides.",
    },
    {
        "id": "walking",
        "label": "行走",
        "directive": "Natural apparel catalog walking stance, one foot forward, relaxed arms, balanced movement.",
    },
    {
        "id": "side_45",
        "label": "侧身 45°",
        "directive": "Three-quarter 45-degree side apparel catalog stance, full outfit visible, natural posture.",
    },
    {
        "id": "seated",
        "label": "坐姿",
        "directive": "Natural seated apparel catalog pose, full outfit visible, realistic limb placement.",
    },
    {
        "id": "hands_in_pockets",
        "label": "手插口袋",
        "directive": "Standing apparel catalog pose with hands naturally in pockets when the garment supports pockets.",
    },
    {
        "id": "custom",
        "label": "自定义",
        "directive": "",
    },
]


AXES = [
    "garment_fidelity",
    "color_consistency",
    "anatomy",
    "pose_naturalness",
    "realism_ai_artifacts",
    "identity",
]


DEFAULT_WEIGHTS = {
    "garment_fidelity": 0.30,
    "color_consistency": 0.15,
    "anatomy": 0.20,
    "pose_naturalness": 0.10,
    "realism_ai_artifacts": 0.15,
    "identity": 0.10,
}


HARD_AXES = {"garment_fidelity", "anatomy", "realism_ai_artifacts"}


def build_pose_directive(pose_preset: str, pose_prompt: str = "") -> str:
    preset = next((p for p in POSE_PRESETS if p["id"] == pose_preset), None)
    preset_text = (preset or POSE_PRESETS[0])["directive"]
    extra = pose_prompt.strip()
    if preset_text and extra:
        return f"{preset_text} Additional user pose direction: {extra}"
    return extra or preset_text or "Natural head-to-toe apparel catalog pose."


def build_generation_prompt(
    spec: GarmentSpec,
    pose_directive: str,
    corrective_feedback: str = "",
    has_pose_ref: bool = False,
    garment_count: int = 1,
) -> str:
    garment_count = max(1, garment_count)
    model_index = garment_count + 1
    pose_index = garment_count + 2
    garment_label = (
        "IMAGE1=GARMENT studio product shot"
        if garment_count == 1
        else f"IMAGE1-IMAGE{garment_count}=GARMENT studio reference shots of the same garment"
    )
    pose_ref_line = (
        f"IMAGE{pose_index}=POSE REFERENCE. Copy only the body pose and camera framing from IMAGE{pose_index}."
        if has_pose_ref
        else ""
    )
    corrections = ""
    if corrective_feedback.strip():
        corrections = (
            "\nCORRECTIONS YOU MUST FIX FROM THE LAST ATTEMPT:\n"
            f"{corrective_feedback.strip()}\n"
        )

    return f"""E-COMMERCE VIRTUAL TRY-ON.
{garment_label}. IMAGE{model_index}=ADULT CUSTOMER MODEL. {pose_ref_line}
SAFETY CONTEXT: Family-safe commercial apparel catalog image. The person is an adult, fully clothed, neutrally framed, and styled only for retail product presentation.
TASK: Create a photorealistic apparel catalog image where the adult person in IMAGE{model_index} is wearing the EXACT garment shown across the garment reference image(s).

GARMENT FIDELITY CONTRACT - reproduce exactly, do not redesign, recolor, simplify, blur, or smooth:
- Category: {spec.category}
- Colors: {", ".join(spec.primary_colors) or "visible source colors"}
- Fabric: {spec.fabric}
- Texture: {spec.texture}
- Pattern: {spec.pattern}
- Structure: {", ".join(spec.structure) or "all visible construction details"}
- Logos and text: {", ".join(spec.logos_text) or "none visible"}
- Must preserve: {", ".join(spec.must_preserve) or "all visible garment details"}

IDENTITY: Keep IMAGE{model_index}'s face, visible complexion, hair, proportions, adult appearance, and identity unchanged.
POSE: {pose_directive}. Natural, relaxed, anatomically correct.
{corrections}
PHOTOREALISM AND ANTI-ARTIFACT REQUIREMENTS:
- Natural visible complexion and facial details, not airbrushed, plastic, waxy, over-smoothed, or beauty-filtered.
- Crisp fabric weave, stitching, seams, buttons, hems, logos, and labels. No blur, smear, melting, or texture loss.
- Correct anatomy: exactly five fingers per visible hand, natural joints, realistic proportions.
- Realistic lighting and true-to-source colors. No oversaturation, HDR glow, fake gloss, or AI sheen.
- Head-to-toe clean studio e-commerce image. No watermark and no added text beyond the garment's own visible marks.
- The garment must fit naturally on the person while preserving the original garment structure."""


def build_safety_retry_prompt(prompt: str) -> str:
    return f"""Family-safe commercial apparel catalog edit.
Use a neutral retail camera angle, conservative styling, and the same garment coverage as the source reference. Keep every person adult and fully clothed. Preserve the garment exactly and do not make it more revealing.

Original apparel editing task:
{prompt}"""


def build_corrective_feedback(report: QCReport, max_items: int = 10) -> str:
    fixes: list[str] = []
    for axis in report.axes:
        if axis.passed and axis.score >= 85:
            continue
        for fix in axis.fixes:
            clean = fix.strip()
            if clean and clean not in fixes:
                fixes.append(clean)
        if not axis.fixes and axis.defects:
            for defect in axis.defects:
                clean = defect.strip()
                if clean and clean not in fixes:
                    fixes.append(f"Fix this defect: {clean}")
    return "\n".join(f"{idx + 1}. {fix}" for idx, fix in enumerate(fixes[:max_items]))
