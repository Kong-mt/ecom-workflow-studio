from __future__ import annotations

import base64
import json
from io import BytesIO

from PIL import Image
from anthropic import Anthropic

from packages.caption_gen.base import CaptionProvider, PostDraft
from packages.shared.config import settings


PROMPT_TEMPLATE = """You are a social-media copywriter. Look at this lifestyle product photo and draft a {platform} post.

{product_context}

Output strict JSON with these keys:
- caption: 1-3 sentences, lifestyle / aspirational tone, max 2 emojis
- hashtags: list of 8-15 lowercase hashtags WITHOUT the # symbol, mix of broad + niche
- alt_text: one sentence describing the image for accessibility

Output ONLY the JSON object. No preamble, no code fences."""


class ClaudeCaptionGen(CaptionProvider):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        key = api_key or settings.anthropic_api_key
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        self.client = Anthropic(api_key=key)
        self.model = model or settings.caption_model

    def draft(
        self,
        scene_image: Image.Image,
        product_hint: str = "",
        platform: str = "instagram",
    ) -> PostDraft:
        buf = BytesIO()
        scene_image.convert("RGB").save(buf, format="JPEG", quality=90)
        b64 = base64.standard_b64encode(buf.getvalue()).decode()

        product_context = (
            f"Product context: {product_hint}"
            if product_hint
            else "Infer product purpose from the image."
        )
        prompt = PROMPT_TEMPLATE.format(platform=platform, product_context=product_context)

        msg = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": b64,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }],
        )
        text = msg.content[0].text.strip()
        # Defensive: strip code fences if model added them despite the instruction
        if text.startswith("```"):
            text = text.split("```", 2)[1]
            if text.startswith("json"):
                text = text[4:]
            text = text.strip("` \n")
        data = json.loads(text)
        return PostDraft(
            caption=data["caption"],
            hashtags=[h.lstrip("#").lower() for h in data["hashtags"]],
            alt_text=data["alt_text"],
        )
