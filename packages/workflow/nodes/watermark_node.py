# packages/workflow/nodes/watermark_node.py
from __future__ import annotations

from PIL import Image

from packages.workflow.nodes.base import NodeHandler, Port, RunContext


class WatermarkHandler(NodeHandler):
    """M1: passthrough. The `prompt` keeps the step user-editable/favoritable;
    a real inpaint provider (LaMa / API) swaps into run() later."""

    type = "watermark"
    inputs = [Port("images")]
    outputs = [Port("images")]
    params_schema = {"prompt": {"type": "string", "default": "去除水印", "label": "去水印提示词"}}

    def run(self, inputs, params, ctx: RunContext) -> dict[str, list[Image.Image]]:
        ctx.on_event({"node": ctx.node_id, "stage": "watermark", "message": "M1 passthrough"})
        return {"images": list(inputs.get("images", []))}
