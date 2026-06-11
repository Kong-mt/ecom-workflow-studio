from __future__ import annotations

from io import BytesIO

from google import genai
from PIL import Image

from packages.shared.config import settings
from packages.tryon.base import GarmentSpec, TryOnGenerator
from packages.tryon.prompts import build_generation_prompt


class GeminiTryOnGenerator(TryOnGenerator):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        key = api_key or settings.gemini_api_key
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        self.client = genai.Client(api_key=key)
        self.model = model or settings.gemini_image_model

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
        prompt = build_generation_prompt(
            spec,
            pose_directive,
            corrective_feedback=corrective_feedback,
            has_pose_ref=pose_reference is not None,
            garment_count=len(garment_images),
        )
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        refs = [*garment_images, model_image]
        if pose_reference is not None:
            refs.append(pose_reference)
        contents = [prompt, *refs]
        outputs: list[Image.Image] = []
        for _ in range(max(1, n)):
            resp = self.client.models.generate_content(
                model=self.model,
                contents=contents,
            )
            for part in resp.candidates[0].content.parts:
                inline = getattr(part, "inline_data", None)
                if inline and inline.data:
                    outputs.append(Image.open(BytesIO(inline.data)))
        return outputs
