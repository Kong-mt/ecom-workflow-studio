from __future__ import annotations

from io import BytesIO

from PIL import Image
from google import genai

from packages.scene_gen.base import SceneGenProvider
from packages.shared.config import settings


DEFAULT_PROMPT = (
    "Compose a high-quality lifestyle photograph that places the product (first image) "
    "naturally into a scene inspired by the reference photo(s). "
    "Preserve the product's appearance, color, branding, and proportions exactly. "
    "Match the lighting, color palette, and composition style of the references. "
    "The product is the clear focal point. No text or watermarks. "
    "Realistic, sharp focus, professional commercial photography quality."
)


class GeminiSceneGen(SceneGenProvider):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        key = api_key or settings.gemini_api_key
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        self.client = genai.Client(api_key=key)
        self.model = model or settings.gemini_image_model

    def generate(
        self,
        product_image: Image.Image,
        reference_images: list[Image.Image],
        prompt_hint: str = "",
        n: int = 1,
    ) -> list[Image.Image]:
        prompt = DEFAULT_PROMPT
        if prompt_hint:
            prompt = f"{prompt}\nAdditional direction: {prompt_hint}"

        contents = [prompt, product_image, *reference_images]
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
