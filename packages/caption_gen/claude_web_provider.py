"""Caption generation through the native claude.ai web client (no API key)."""
from __future__ import annotations

from PIL import Image

from packages.caption_gen.base import CaptionProvider, PostDraft
from packages.caption_gen.claude_provider import PROMPT_TEMPLATE
from packages.caption_gen.claude_web import ClaudeWebClient
from packages.tryon.critic import _json_from_text


class ClaudeWebCaptionGen(CaptionProvider):
    """Same draft() contract as ClaudeCaptionGen, backed by claude.ai directly."""

    def __init__(self, client: ClaudeWebClient | None = None, model: str | None = None):
        self.client = client or ClaudeWebClient(model=model)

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
        prompt = PROMPT_TEMPLATE.format(platform=platform, product_context=product_context)
        text = self.client.complete(prompt, images=[scene_image])
        data = _json_from_text(text)
        return PostDraft(
            caption=str(data["caption"]),
            hashtags=[str(h).lstrip("#").lower() for h in data["hashtags"]],
            alt_text=str(data["alt_text"]),
        )
