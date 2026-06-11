from __future__ import annotations

import base64
from io import BytesIO

from openai import OpenAI
from PIL import Image

from packages.caption_gen.base import CaptionProvider, PostDraft
from packages.shared.config import settings
from packages.shared.openai_compat import chat_completion_json
from packages.tryon.critic import _json_from_text


PROMPT_TEMPLATE = """You are a social-media copywriter. Look at this lifestyle product photo and draft a {platform} post.

{product_context}

Output strict JSON with these keys:
- caption: 1-3 sentences, lifestyle / aspirational tone, max 2 emojis
- hashtags: list of 8-15 lowercase hashtags WITHOUT the # symbol, mix of broad + niche
- alt_text: one sentence describing the image for accessibility

Output ONLY the JSON object. No preamble, no code fences."""


class OpenAICaptionGen(CaptionProvider):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        key = api_key or settings.openai_api_key
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        self.client = OpenAI(api_key=key)
        self.model = model or settings.caption_model

    def draft(
        self,
        scene_image: Image.Image,
        product_hint: str = "",
        platform: str = "instagram",
    ) -> PostDraft:
        product_context = (
            f"Product context: {product_hint}"
            if product_hint
            else "Infer product purpose from the image."
        )
        prompt = PROMPT_TEMPLATE.format(
            platform=platform,
            product_context=product_context,
        )
        resp = chat_completion_json(
            self.client,
            model=self.model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": _image_data_url(scene_image)},
                        },
                    ],
                }
            ],
        )
        data = _json_from_text(resp.choices[0].message.content or "{}")
        return PostDraft(
            caption=str(data["caption"]),
            hashtags=[str(h).lstrip("#").lower() for h in data["hashtags"]],
            alt_text=str(data["alt_text"]),
        )


def _image_data_url(image: Image.Image) -> str:
    buf = BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=90)
    b64 = base64.standard_b64encode(buf.getvalue()).decode()
    return f"data:image/jpeg;base64,{b64}"
