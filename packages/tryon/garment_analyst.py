from __future__ import annotations

import base64
import json
from io import BytesIO

from openai import OpenAI
from PIL import Image

from packages.shared.config import settings
from packages.shared.openai_compat import chat_completion_json
from packages.tryon.base import GarmentAnalyst, GarmentSpec
from packages.tryon.critic import _json_from_text


ANALYST_PROMPT = """You are a strict garment analyst for e-commerce virtual try-on.
Look only at the garment studio reference image(s), which all describe the same garment, and extract visible, verifiable garment facts.

Output STRICT JSON only with these keys:
{
  "category": "specific garment category",
  "primary_colors": ["color name plus approximate hex, e.g. navy #1f2a44"],
  "fabric": "visible fabric type or best visual estimate",
  "texture": "visible texture, weave, sheen, thickness",
  "pattern": "solid/striped/printed/etc with concrete details",
  "structure": ["collar/sleeve/placket/hem/fit/closures/pockets and construction details"],
  "logos_text": ["visible logo/text content and position, or empty list"],
  "must_preserve": ["non-negotiable visible details the generator must preserve"]
}

Be concrete. If something is not visible, say "not visible" instead of inventing."""


class ClaudeGarmentAnalyst(GarmentAnalyst):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        from anthropic import Anthropic

        key = api_key or settings.anthropic_api_key
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        self.client = Anthropic(api_key=key)
        self.model = model or settings.tryon_analyst_model

    def analyze(self, garment_images: list[Image.Image]) -> GarmentSpec:
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        content = []
        for image in garment_images:
            buf = BytesIO()
            image.convert("RGB").save(buf, format="JPEG", quality=92)
            b64 = base64.standard_b64encode(buf.getvalue()).decode()
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": b64,
                    },
                }
            )
        content.append({"type": "text", "text": ANALYST_PROMPT})
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=1200,
            messages=[
                {
                    "role": "user",
                    "content": content,
                }
            ],
        )
        text = msg.content[0].text.strip()
        data = _json_from_text(text)
        return spec_from_dict(data)


class OpenAIGarmentAnalyst(GarmentAnalyst):
    def __init__(self, api_key: str | None = None, model: str | None = None):
        key = api_key or settings.openai_api_key
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        self.client = OpenAI(api_key=key)
        self.model = model or settings.tryon_analyst_model

    def analyze(self, garment_images: list[Image.Image]) -> GarmentSpec:
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        content = [{"type": "text", "text": ANALYST_PROMPT}]
        for image in garment_images:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": _image_data_url(image)},
                }
            )
        resp = chat_completion_json(
            self.client,
            model=self.model,
            messages=[{"role": "user", "content": content}],
        )
        text = resp.choices[0].message.content or "{}"
        data = _json_from_text(text)
        return spec_from_dict(data)


def spec_from_dict(data: dict) -> GarmentSpec:
    return GarmentSpec(
        category=str(data.get("category", "unknown garment")).strip(),
        primary_colors=_list_field(data, "primary_colors", "colors"),
        fabric=str(data.get("fabric", "not visible")).strip(),
        texture=str(data.get("texture", "not visible")).strip(),
        pattern=str(data.get("pattern", "not visible")).strip(),
        structure=_list_field(data, "structure"),
        logos_text=_list_field(data, "logos_text", "logos", "text"),
        must_preserve=_list_field(data, "must_preserve"),
        raw=json.loads(json.dumps(data, ensure_ascii=False)),
    )


def _list_field(data: dict, *keys: str) -> list[str]:
    value = None
    for key in keys:
        if key in data:
            value = data[key]
            break
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _image_data_url(image: Image.Image) -> str:
    buf = BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=92)
    b64 = base64.standard_b64encode(buf.getvalue()).decode()
    return f"data:image/jpeg;base64,{b64}"
