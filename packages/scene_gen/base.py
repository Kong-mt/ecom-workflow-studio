from __future__ import annotations

from abc import ABC, abstractmethod

from PIL import Image


class SceneGenProvider(ABC):
    """Provider interface — swap implementations (Gemini / Flux / SDXL+IP-Adapter)
    without touching the API layer."""

    @abstractmethod
    def generate(
        self,
        product_image: Image.Image,
        reference_images: list[Image.Image],
        prompt_hint: str = "",
        n: int = 1,
    ) -> list[Image.Image]:
        ...
