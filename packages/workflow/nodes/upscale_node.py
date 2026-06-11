# packages/workflow/nodes/upscale_node.py
from __future__ import annotations

from PIL import Image

from packages.workflow.nodes.base import NodeHandler, Port, RunContext


class UpscaleHandler(NodeHandler):
    """M1: PIL Lanczos resize. A real upscale provider (Real-ESRGAN / API) can
    replace the body later without changing the node interface."""

    type = "upscale"
    inputs = [Port("images")]
    outputs = [Port("images")]
    params_schema = {"scale": {"type": "number", "default": 2, "label": "放大倍数"}}

    def run(self, inputs, params, ctx: RunContext) -> dict[str, list[Image.Image]]:
        scale = float(params.get("scale", 2))
        out = []
        for img in inputs.get("images", []):
            w, h = img.size
            out.append(img.resize((int(w * scale), int(h * scale)), Image.LANCZOS))
        return {"images": out}
