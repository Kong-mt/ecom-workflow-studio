# packages/workflow/nodes/input_node.py
from __future__ import annotations

from PIL import Image

from packages.workflow.nodes.base import NodeHandler, Port, RunContext


class InputHandler(NodeHandler):
    type = "input"
    inputs: list[Port] = []
    outputs = [Port("images")]
    params_schema: dict = {}

    def run(self, inputs, params, ctx: RunContext) -> dict[str, list[Image.Image]]:
        return {"images": list(ctx.source_images.get(ctx.node_id, []))}
