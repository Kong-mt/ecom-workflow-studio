# packages/workflow/nodes/imagegen_node.py
from __future__ import annotations

from typing import Callable

from PIL import Image

from packages.scene_gen import build_scene_gen
from packages.workflow.nodes.base import NodeHandler, Port, RunContext


class ImageGenHandler(NodeHandler):
    """Image-from-image generation. Covers the mannequin / Amazon / scene steps —
    same node, different (favoritable) prompts. First input image is the product;
    any remaining inputs are references. Each non-blank prompt yields
    `n_per_prompt` images.

    `provider_factory(provider, model) -> SceneGenProvider` is injected so tests
    run offline; it defaults to the existing scene_gen factory.
    """

    type = "imagegen"
    inputs = [Port("images")]
    outputs = [Port("images")]
    params_schema = {
        "prompts": {"type": "string[]", "default": [""], "label": "提示词(每条→一图)"},
        "n_per_prompt": {"type": "number", "default": 1, "label": "每条提示词出图数"},
        "provider": {"type": "string", "default": "", "label": "Provider(空=默认)"},
        "model": {"type": "string", "default": "", "label": "Model(空=默认)"},
    }

    def __init__(self, provider_factory: Callable = build_scene_gen):
        self._provider_factory = provider_factory

    def run(self, inputs, params, ctx: RunContext) -> dict[str, list[Image.Image]]:
        imgs = inputs.get("images", [])
        if not imgs:
            raise ValueError("imagegen 需要上游图片输入")
        product, refs = imgs[0], imgs[1:]
        prompts = [p for p in params.get("prompts", []) if str(p).strip()]
        n = int(params.get("n_per_prompt", 1))
        provider = self._provider_factory(
            params.get("provider") or None, params.get("model") or None
        )
        out: list[Image.Image] = []
        for i, prompt in enumerate(prompts):
            ctx.on_event(
                {"node": ctx.node_id, "stage": "imagegen",
                 "message": f"prompt {i + 1}/{len(prompts)}"}
            )
            out.extend(provider.generate(product, refs, prompt_hint=prompt, n=n))
        return {"images": out}
