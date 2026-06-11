# packages/workflow/nodes/crop_node.py
from __future__ import annotations

from PIL import Image, ImageChops

from packages.workflow.nodes.base import NodeHandler, Port, RunContext


class CropHandler(NodeHandler):
    """Auto-crop to the foreground subject by trimming the uniform border.

    M1 uses a deterministic PIL heuristic (keyless, offline-testable). The
    `prompt` param is stored so the step is user-editable/favoritable per the
    product requirement; a future vision-based crop provider will consume it.
    """

    type = "crop"
    inputs = [Port("images")]
    outputs = [Port("images")]
    params_schema = {
        "prompt": {"type": "string", "default": "聚焦服装主体", "label": "裁剪提示词"},
        "padding": {"type": "number", "default": 0.05, "label": "留白比例"},
    }

    def run(self, inputs, params, ctx: RunContext) -> dict[str, list[Image.Image]]:
        padding = float(params.get("padding", 0.05))
        return {"images": [_autocrop(img, padding) for img in inputs.get("images", [])]}


def _autocrop(img: Image.Image, padding: float) -> Image.Image:
    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    bbox = ImageChops.difference(rgb, bg).getbbox()
    if not bbox:
        return img
    left, top, right, bottom = bbox
    pad_w = int((right - left) * padding)
    pad_h = int((bottom - top) * padding)
    box = (
        max(0, left - pad_w),
        max(0, top - pad_h),
        min(img.width, right + pad_w),
        min(img.height, bottom + pad_h),
    )
    return img.crop(box)
