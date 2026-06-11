"""OpenAI gpt-image-1 / gpt-image-2 provider.

Uses the multi-image `images.edit` endpoint: passes the product image first,
then the reference scenes. The model composes a new image. No mask needed.

Set in .env:
    SCENE_GEN_PROVIDER=openai
    OPENAI_API_KEY=sk-...
    OPENAI_IMAGE_MODEL=gpt-image-1   # or gpt-image-2 once available to your account
"""
from __future__ import annotations

import base64
from io import BytesIO

from PIL import Image
from openai import OpenAI

from packages.scene_gen.base import SceneGenProvider
from packages.shared.config import settings


DEFAULT_PROMPT = (
    "Compose a high-quality lifestyle photograph that places the product (the first "
    "image) naturally into a scene inspired by the reference photo(s). "
    "Preserve the product's appearance, color, branding, and proportions exactly. "
    "Match the lighting, color palette, and composition style of the references. "
    "The product is the clear focal point. No text, no watermarks. "
    "Realistic, sharp focus, professional commercial photography quality."
)

# gpt-image-1 supports: 1024x1024, 1024x1536 (portrait), 1536x1024 (landscape), auto.
DEFAULT_SIZE = "1024x1024"


def _pil_to_png_buf(img: Image.Image, name: str) -> BytesIO:
    buf = BytesIO()
    img.convert("RGBA").save(buf, format="PNG")
    buf.seek(0)
    buf.name = name  # OpenAI SDK derives filename + mimetype from .name
    return buf


class OpenAISceneGen(SceneGenProvider):
    """Works against any OpenAI-compatible /v1/images/edits endpoint.

    Set `base_url` to point at a relay (e.g. chatgpt2api) instead of
    api.openai.com — same client code, different upstream.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        size: str = DEFAULT_SIZE,
        base_url: str | None = None,
    ):
        key = api_key or settings.openai_api_key
        if not key:
            raise RuntimeError("API key is not set for the OpenAI-compatible client")
        client_kwargs: dict = {"api_key": key}
        if base_url:
            client_kwargs["base_url"] = base_url
        self.client = OpenAI(**client_kwargs)
        self.model = model or settings.openai_image_model
        self.size = size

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

        outputs: list[Image.Image] = []
        for i in range(max(1, n)):
            # Re-build buffers each iteration — OpenAI SDK consumes the streams.
            files = [_pil_to_png_buf(product_image, "product.png")]
            files.extend(
                _pil_to_png_buf(r, f"ref_{j}.png")
                for j, r in enumerate(reference_images)
            )
            resp = self.client.images.edit(
                model=self.model,
                image=files,
                prompt=prompt,
                size=self.size,
                n=1,
            )
            for item in resp.data:
                if item.b64_json:
                    outputs.append(
                        Image.open(BytesIO(base64.b64decode(item.b64_json)))
                    )
        return outputs
