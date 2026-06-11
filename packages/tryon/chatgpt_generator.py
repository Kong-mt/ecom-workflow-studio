"""Virtual try-on through the native ChatGPT-web client (no relay)."""
from __future__ import annotations

from PIL import Image

from packages.scene_gen.chatgpt_web import ChatGPTWebClient
from packages.tryon.base import GarmentSpec, TryOnGenerator
from packages.tryon.prompts import build_generation_prompt


class ChatGPTWebTryOnGenerator(TryOnGenerator):
    """Same generate() contract as OpenAITryOnGenerator, backed by chatgpt.com."""

    def __init__(self, client: ChatGPTWebClient | None = None, model: str | None = None):
        self.client = client or ChatGPTWebClient(model=model)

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
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        prompt = build_generation_prompt(
            spec,
            pose_directive,
            corrective_feedback=corrective_feedback,
            has_pose_ref=pose_reference is not None,
            garment_count=len(garment_images),
        )
        # Order must match the IMAGE1..IMAGEn references in build_generation_prompt:
        # garment(s) first, then the model, then the optional pose reference.
        input_images: list[Image.Image] = [*garment_images, model_image]
        if pose_reference is not None:
            input_images.append(pose_reference)
        return self.client.generate(prompt, input_images=input_images, n=n)
