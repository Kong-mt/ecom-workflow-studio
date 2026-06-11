from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TypedDict

from PIL import Image


class PostDraft(TypedDict):
    caption: str
    hashtags: list[str]
    alt_text: str


class CaptionProvider(ABC):
    @abstractmethod
    def draft(
        self,
        scene_image: Image.Image,
        product_hint: str = "",
        platform: str = "instagram",
    ) -> PostDraft:
        ...
