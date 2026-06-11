"""Scene generation through the native ChatGPT-web client (no relay)."""
from __future__ import annotations

from PIL import Image

from packages.scene_gen.base import SceneGenProvider
from packages.scene_gen.chatgpt_web import ChatGPTWebClient
from packages.scene_gen.openai_provider import DEFAULT_PROMPT


class ChatGPTWebSceneGen(SceneGenProvider):
    """Same generate() contract as OpenAISceneGen, backed by chatgpt.com directly."""

    def __init__(self, client: ChatGPTWebClient | None = None, model: str | None = None):
        self.client = client or ChatGPTWebClient(model=model)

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
        prompt = (
            "The first attached image is the product; the rest are scene references. "
            + prompt
        )
        images = [product_image, *reference_images]
        return self.client.generate(prompt, input_images=images, n=n)
