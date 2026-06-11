# packages/workflow/nodes/base.py
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image


@dataclass
class Port:
    name: str
    type: str = "image[]"  # M1 flows only lists of images on edges


@dataclass
class RunContext:
    node_id: str
    # Seeded images for source nodes (input). Keyed by node id.
    source_images: dict[str, list[Image.Image]] = field(default_factory=dict)
    # Progress reporter. Receives JSON-ish dicts (no PIL images).
    on_event: Callable[[dict], None] = lambda event: None


class NodeHandler(ABC):
    """Pure node: PIL in, PIL out. No file IO, no env reads (service handles those)."""

    type: str = ""
    inputs: list[Port] = []
    outputs: list[Port] = []
    params_schema: dict = {}

    @abstractmethod
    def run(
        self,
        inputs: dict[str, list[Image.Image]],
        params: dict,
        ctx: RunContext,
    ) -> dict[str, list[Image.Image]]:
        ...
