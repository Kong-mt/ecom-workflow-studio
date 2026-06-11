# packages/workflow/nodes/__init__.py
"""Node registry. To add a node type: implement NodeHandler in a new module and
append its class to _HANDLER_CLASSES — nothing else changes (mirrors the
scene_gen provider factory)."""
from __future__ import annotations

from packages.workflow.nodes.base import NodeHandler, Port, RunContext
from packages.workflow.nodes.input_node import InputHandler
from packages.workflow.nodes.crop_node import CropHandler
from packages.workflow.nodes.imagegen_node import ImageGenHandler
from packages.workflow.nodes.upscale_node import UpscaleHandler
from packages.workflow.nodes.watermark_node import WatermarkHandler
from packages.workflow.nodes.archive_node import ArchiveHandler

_HANDLER_CLASSES: list[type[NodeHandler]] = [
    InputHandler,
    CropHandler,
    ImageGenHandler,
    UpscaleHandler,
    WatermarkHandler,
    ArchiveHandler,
]


def build_node_registry() -> dict[str, NodeHandler]:
    """type -> handler instance (built with default/real providers)."""
    return {cls.type: cls() for cls in _HANDLER_CLASSES}


def port_specs() -> dict[str, dict]:
    """type -> {"inputs": set, "outputs": set}, for graph.validate()."""
    return {
        cls.type: {
            "inputs": {p.name for p in cls.inputs},
            "outputs": {p.name for p in cls.outputs},
        }
        for cls in _HANDLER_CLASSES
    }


def node_types_meta() -> list[dict]:
    """Palette/config metadata for the frontend (GET /node-types)."""
    return [
        {
            "type": cls.type,
            "inputs": [{"name": p.name, "type": p.type} for p in cls.inputs],
            "outputs": [{"name": p.name, "type": p.type} for p in cls.outputs],
            "params_schema": cls.params_schema,
        }
        for cls in _HANDLER_CLASSES
    ]


__all__ = [
    "NodeHandler",
    "Port",
    "RunContext",
    "build_node_registry",
    "port_specs",
    "node_types_meta",
]
