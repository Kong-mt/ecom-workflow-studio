# packages/workflow/nodes/archive_node.py
from __future__ import annotations

from PIL import Image

from packages.workflow.nodes.base import NodeHandler, Port, RunContext


class ArchiveHandler(NodeHandler):
    """Terminal step. Stays pure (passthrough); the service persists every node's
    outputs, so this node's saved output directory IS the archive."""

    type = "archive"
    inputs = [Port("images")]
    outputs = [Port("images")]
    params_schema = {"folder": {"type": "string", "default": "archive", "label": "存档目录名"}}

    def run(self, inputs, params, ctx: RunContext) -> dict[str, list[Image.Image]]:
        images = list(inputs.get("images", []))
        ctx.on_event(
            {"node": ctx.node_id, "stage": "archive",
             "message": f"archive {len(images)} 张",
             "payload": {"final": True, "folder": params.get("folder", "archive")}}
        )
        return {"images": images}
