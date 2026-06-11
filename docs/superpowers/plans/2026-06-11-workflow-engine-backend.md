# Workflow Engine Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Python backend for a visual e-commerce image workflow — a DAG of image-processing nodes that runs the user's 8-step example end-to-end and is fully verifiable offline.

**Architecture:** New `packages/workflow/` module with a dependency-free graph model, a registry of pure node handlers, a pure topological executor, and an in-memory background-job service that mirrors `packages/tryon/service.py`. Persistence of saved/favorited workflows and prompts reuses the existing generic `drafts.py` (`kind="workflow"` / `kind="prompt"`) — no new persistence code. Three thin API endpoints are added; everything else reuses existing infra (`scene_gen` factory, `storage.save_pil`, `/files` static mount, `/drafts/{kind}`).

**Tech Stack:** Python 3, FastAPI, Pillow, pytest (new dev dep). Frontend is a separate Plan 2.

**Scope note:** This is Plan 1 of 2. It produces working, curl-testable backend software on its own. The React frontend (React Flow canvas) is Plan 2, written after this backend is green.

---

## File Structure

```
packages/workflow/
  __init__.py            (empty marker)
  graph.py               Node/Edge/Workflow dataclasses + JSON (de)serialize + topo + validate
  nodes/
    __init__.py          registry (build_node_registry) + metadata (node_types_meta, port_specs)
    base.py              Port, RunContext, NodeHandler ABC
    input_node.py        InputHandler   (source: emits seeded images)
    crop_node.py         CropHandler    (PIL auto-trim to subject; prompt reserved for future vision provider)
    imagegen_node.py     ImageGenHandler(provider-injected; wraps scene_gen; covers steps 3/4/5)
    upscale_node.py      UpscaleHandler (PIL Lanczos)
    watermark_node.py    WatermarkHandler (M1 passthrough; provider swap later)
    archive_node.py      ArchiveHandler (passthrough; its saved outputs ARE the archive)
  executor.py            run_graph(): pure topological execution, per-node callbacks
  service.py             WorkflowJobStore + start_workflow_run + get_run_state (mirrors tryon/service.py)
tests/workflow/
  test_graph.py, test_nodes.py, test_executor.py, test_service.py, test_api.py
scripts/
  workflow_smoke.py      offline keyless end-to-end (mirrors tryon_smoke.py)
  seed_workflow.py       loads examples/workflows/amazon_8step.json into drafts as a favorited workflow
examples/workflows/
  amazon_8step.json      the user's 8-step example graph (version-controlled)
apps/api/main.py         +3 endpoints (GET /node-types, POST /workflows/run, GET /workflows/runs/{id})
packages/shared/config.py  +workflow_runs_dir + mkdir
requirements.txt         +pytest
```

**Design rules carried from the project (CLAUDE.md / social-marketing skill):**
- Handlers are pure: receive/return PIL Images, no file IO, no `os.environ`, no HTTP. Falling-to-disk is the service's job (same rule as `tryon/pipeline.py`).
- `graph.py` imports nothing from `nodes/` (no cycles). `validate()` receives port metadata as an argument.
- API layer only parses params, maps errors to HTTP, calls packages.
- Provider selection stays behind `scene_gen`'s existing factory; `imagegen` injects it so tests run offline.

---

### Task 0: Scaffolding, config, pytest

**Files:**
- Modify: `requirements.txt`
- Modify: `packages/shared/config.py:91-110`
- Create: `packages/workflow/__init__.py` (empty)
- Create: `packages/workflow/nodes/__init__.py` (empty for now — filled in Task 6)
- Create: `tests/__init__.py` (empty), `tests/workflow/__init__.py` (empty)

- [ ] **Step 1: Add pytest to requirements**

Append to `requirements.txt`:

```
pytest>=8.0
```

- [ ] **Step 2: Install it**

Run: `.venv/bin/pip install "pytest>=8.0"`
Expected: ends with `Successfully installed pytest-...`

- [ ] **Step 3: Add `workflow_runs_dir` to settings**

In `packages/shared/config.py`, in the `# --- Filesystem layout ---` block (after line 96 `tryon_dir: ...`), add:

```python
    workflow_runs_dir: Path = ROOT / "data" / "workflow_runs"
```

Then add it to the mkdir loop at the bottom (the tuple starting line 104):

```python
for d in (
    settings.uploads_dir,
    settings.generated_dir,
    settings.seed_scenes_dir,
    settings.tryon_dir,
    settings.workflow_runs_dir,
):
    d.mkdir(parents=True, exist_ok=True)
```

- [ ] **Step 4: Create empty package/test markers**

Create these four empty files: `packages/workflow/__init__.py`, `packages/workflow/nodes/__init__.py`, `tests/__init__.py`, `tests/workflow/__init__.py`.

- [ ] **Step 5: Verify import + dir creation**

Run: `.venv/bin/python -c "from packages.shared.config import settings; print(settings.workflow_runs_dir.exists())"`
Expected: `True`

- [ ] **Step 6: Commit**

```bash
git add requirements.txt packages/shared/config.py packages/workflow tests
git commit -m "chore(workflow): scaffold workflow package, add workflow_runs_dir + pytest"
```

---

### Task 1: Graph model (`graph.py`)

**Files:**
- Create: `packages/workflow/graph.py`
- Test: `tests/workflow/test_graph.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/workflow/test_graph.py
import pytest
from packages.workflow.graph import Workflow, GraphError, topological_order, validate

LINEAR = {
    "name": "wf", "favorite": True,
    "nodes": [
        {"id": "a", "type": "input", "params": {}, "position": {"x": 0, "y": 0}},
        {"id": "b", "type": "crop", "params": {"padding": 0.1}, "position": {}},
    ],
    "edges": [{"source": "a", "source_port": "images", "target": "b", "target_port": "images"}],
}
PORTS = {
    "input": {"inputs": set(), "outputs": {"images"}},
    "crop": {"inputs": {"images"}, "outputs": {"images"}},
}

def test_roundtrip_dict():
    wf = Workflow.from_dict(LINEAR)
    assert wf.name == "wf" and wf.favorite is True
    assert [n.id for n in wf.nodes] == ["a", "b"]
    assert wf.nodes[1].params == {"padding": 0.1}
    assert wf.to_dict() == LINEAR

def test_topological_order_linear():
    assert topological_order(Workflow.from_dict(LINEAR)) == ["a", "b"]

def test_topological_order_detects_cycle():
    data = {
        "name": "c", "nodes": [
            {"id": "a", "type": "crop"}, {"id": "b", "type": "crop"}],
        "edges": [
            {"source": "a", "source_port": "images", "target": "b", "target_port": "images"},
            {"source": "b", "source_port": "images", "target": "a", "target_port": "images"}],
    }
    with pytest.raises(GraphError, match="cycle"):
        topological_order(Workflow.from_dict(data))

def test_validate_ok():
    validate(Workflow.from_dict(LINEAR), PORTS)  # no raise

def test_validate_unknown_type():
    data = {"name": "x", "nodes": [{"id": "a", "type": "nope"}], "edges": []}
    with pytest.raises(GraphError, match="unknown node type"):
        validate(Workflow.from_dict(data), PORTS)

def test_validate_unknown_port():
    data = {
        "name": "x",
        "nodes": [{"id": "a", "type": "input"}, {"id": "b", "type": "crop"}],
        "edges": [{"source": "a", "source_port": "ghost", "target": "b", "target_port": "images"}],
    }
    with pytest.raises(GraphError, match="port"):
        validate(Workflow.from_dict(data), PORTS)

def test_validate_duplicate_id():
    data = {"name": "x", "nodes": [{"id": "a", "type": "input"}, {"id": "a", "type": "crop"}], "edges": []}
    with pytest.raises(GraphError, match="duplicate"):
        validate(Workflow.from_dict(data), PORTS)
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_graph.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'packages.workflow.graph'`

- [ ] **Step 3: Implement `graph.py`**

```python
# packages/workflow/graph.py
from __future__ import annotations

from dataclasses import dataclass, field


class GraphError(ValueError):
    """Invalid workflow graph (cycle, unknown node/port, duplicate id)."""


@dataclass
class Node:
    id: str
    type: str
    params: dict = field(default_factory=dict)
    position: dict = field(default_factory=dict)


@dataclass
class Edge:
    source: str
    source_port: str
    target: str
    target_port: str


@dataclass
class Workflow:
    name: str
    nodes: list[Node]
    edges: list[Edge]
    favorite: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "Workflow":
        return cls(
            name=data["name"],
            favorite=bool(data.get("favorite", False)),
            nodes=[
                Node(
                    id=n["id"],
                    type=n["type"],
                    params=n.get("params", {}),
                    position=n.get("position", {}),
                )
                for n in data.get("nodes", [])
            ],
            edges=[
                Edge(
                    source=e["source"],
                    source_port=e["source_port"],
                    target=e["target"],
                    target_port=e["target_port"],
                )
                for e in data.get("edges", [])
            ],
        )

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "favorite": self.favorite,
            "nodes": [
                {"id": n.id, "type": n.type, "params": n.params, "position": n.position}
                for n in self.nodes
            ],
            "edges": [
                {
                    "source": e.source,
                    "source_port": e.source_port,
                    "target": e.target,
                    "target_port": e.target_port,
                }
                for e in self.edges
            ],
        }


def topological_order(wf: Workflow) -> list[str]:
    """Kahn's algorithm. Raises GraphError on a cycle."""
    ids = [n.id for n in wf.nodes]
    indeg = {i: 0 for i in ids}
    adj: dict[str, list[str]] = {i: [] for i in ids}
    for e in wf.edges:
        if e.source in adj and e.target in indeg:
            adj[e.source].append(e.target)
            indeg[e.target] += 1
    queue = [i for i in ids if indeg[i] == 0]
    order: list[str] = []
    while queue:
        node = queue.pop(0)
        order.append(node)
        for nxt in adj[node]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(ids):
        raise GraphError("graph has a cycle")
    return order


def validate(wf: Workflow, port_specs: dict[str, dict]) -> None:
    """Structural validation against node-type port metadata.

    port_specs maps node type -> {"inputs": set[str], "outputs": set[str]}.
    Raises GraphError on the first problem found.
    """
    seen: set[str] = set()
    for n in wf.nodes:
        if n.id in seen:
            raise GraphError(f"duplicate node id: {n.id}")
        seen.add(n.id)
        if n.type not in port_specs:
            raise GraphError(f"unknown node type: {n.type}")
    by_id = {n.id: n for n in wf.nodes}
    for e in wf.edges:
        if e.source not in by_id or e.target not in by_id:
            raise GraphError(f"edge references missing node: {e}")
        if e.source_port not in port_specs[by_id[e.source].type]["outputs"]:
            raise GraphError(f"unknown output port {e.source_port!r} on node {e.source}")
        if e.target_port not in port_specs[by_id[e.target].type]["inputs"]:
            raise GraphError(f"unknown input port {e.target_port!r} on node {e.target}")
    topological_order(wf)  # cycle check
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_graph.py -q`
Expected: PASS (7 passed)

- [ ] **Step 5: Commit**

```bash
git add packages/workflow/graph.py tests/workflow/test_graph.py
git commit -m "feat(workflow): graph model with topo sort + validation"
```

---

### Task 2: Node base (`nodes/base.py`)

**Files:**
- Create: `packages/workflow/nodes/base.py`
- Test: covered in Task 3 (no standalone test for the ABC).

- [ ] **Step 1: Implement `base.py`**

```python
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
```

- [ ] **Step 2: Verify import**

Run: `.venv/bin/python -c "from packages.workflow.nodes.base import NodeHandler, Port, RunContext; print('ok')"`
Expected: `ok`

- [ ] **Step 3: Commit**

```bash
git add packages/workflow/nodes/base.py
git commit -m "feat(workflow): node handler base (Port, RunContext, NodeHandler)"
```

---

### Task 3: Input + Crop nodes

**Files:**
- Create: `packages/workflow/nodes/input_node.py`
- Create: `packages/workflow/nodes/crop_node.py`
- Test: `tests/workflow/test_nodes.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/workflow/test_nodes.py
from PIL import Image
from packages.workflow.nodes.base import RunContext
from packages.workflow.nodes.input_node import InputHandler
from packages.workflow.nodes.crop_node import CropHandler

def _img(color, size=(40, 40)):
    return Image.new("RGB", size, color)

def test_input_emits_seeded_images():
    imgs = [_img("red"), _img("blue")]
    ctx = RunContext(node_id="n1", source_images={"n1": imgs})
    out = InputHandler().run({}, {}, ctx)
    assert out["images"] == imgs

def test_crop_trims_uniform_border():
    # white 40x40 with a 10x10 black square at (15,15) -> bbox shrinks to subject
    img = Image.new("RGB", (40, 40), "white")
    for x in range(15, 25):
        for y in range(15, 25):
            img.putpixel((x, y), (0, 0, 0))
    out = CropHandler().run({"images": [img]}, {"padding": 0.0}, RunContext(node_id="c"))
    w, h = out["images"][0].size
    assert (w, h) == (10, 10)

def test_crop_padding_expands_box():
    img = Image.new("RGB", (40, 40), "white")
    for x in range(15, 25):
        for y in range(15, 25):
            img.putpixel((x, y), (0, 0, 0))
    out = CropHandler().run({"images": [img]}, {"padding": 0.5}, RunContext(node_id="c"))
    w, h = out["images"][0].size
    assert w > 10 and h > 10  # padded beyond the 10px subject
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_nodes.py -q`
Expected: FAIL — `ModuleNotFoundError: ...input_node`

- [ ] **Step 3: Implement `input_node.py`**

```python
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
```

- [ ] **Step 4: Implement `crop_node.py`**

```python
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
```

- [ ] **Step 5: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_nodes.py -q`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add packages/workflow/nodes/input_node.py packages/workflow/nodes/crop_node.py tests/workflow/test_nodes.py
git commit -m "feat(workflow): input + crop (PIL auto-trim) nodes"
```

---

### Task 4: ImageGen node (provider-injected)

**Files:**
- Create: `packages/workflow/nodes/imagegen_node.py`
- Test: append to `tests/workflow/test_nodes.py`

- [ ] **Step 1: Write the failing test (append)**

```python
# append to tests/workflow/test_nodes.py
from packages.workflow.nodes.imagegen_node import ImageGenHandler

class _FakeSceneGen:
    def __init__(self):
        self.calls = []
    def generate(self, product_image, reference_images, prompt_hint="", n=1):
        self.calls.append((prompt_hint, n))
        return [Image.new("RGB", (8, 8), "green") for _ in range(n)]

def test_imagegen_one_image_per_prompt_times_n():
    fake = _FakeSceneGen()
    handler = ImageGenHandler(provider_factory=lambda p, m: fake)
    params = {"prompts": ["正面", "反面", " "], "n_per_prompt": 2}
    out = handler.run({"images": [_img("red"), _img("blue")]}, params, RunContext(node_id="g"))
    # 2 non-blank prompts * 2 each = 4 images; blank prompt skipped
    assert len(out["images"]) == 4
    assert fake.calls == [("正面", 2), ("反面", 2)]

def test_imagegen_requires_input_images():
    handler = ImageGenHandler(provider_factory=lambda p, m: _FakeSceneGen())
    try:
        handler.run({"images": []}, {"prompts": ["x"]}, RunContext(node_id="g"))
        assert False, "expected ValueError"
    except ValueError:
        pass
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_nodes.py -q`
Expected: FAIL — `ModuleNotFoundError: ...imagegen_node`

- [ ] **Step 3: Implement `imagegen_node.py`**

```python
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
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_nodes.py -q`
Expected: PASS (5 passed)

- [ ] **Step 5: Commit**

```bash
git add packages/workflow/nodes/imagegen_node.py tests/workflow/test_nodes.py
git commit -m "feat(workflow): imagegen node wrapping scene_gen (covers steps 3/4/5)"
```

---

### Task 5: Upscale + Watermark + Archive nodes

**Files:**
- Create: `packages/workflow/nodes/upscale_node.py`
- Create: `packages/workflow/nodes/watermark_node.py`
- Create: `packages/workflow/nodes/archive_node.py`
- Test: append to `tests/workflow/test_nodes.py`

- [ ] **Step 1: Write the failing tests (append)**

```python
# append to tests/workflow/test_nodes.py
from packages.workflow.nodes.upscale_node import UpscaleHandler
from packages.workflow.nodes.watermark_node import WatermarkHandler
from packages.workflow.nodes.archive_node import ArchiveHandler

def test_upscale_resizes_by_scale():
    out = UpscaleHandler().run({"images": [_img("red", (10, 20))]}, {"scale": 3}, RunContext(node_id="u"))
    assert out["images"][0].size == (30, 60)

def test_watermark_passthrough():
    src = [_img("red"), _img("blue")]
    out = WatermarkHandler().run({"images": src}, {}, RunContext(node_id="w"))
    assert out["images"] == src

def test_archive_passthrough_marks_final():
    events = []
    ctx = RunContext(node_id="a", on_event=events.append)
    src = [_img("red")]
    out = ArchiveHandler().run({"images": src}, {"folder": "archive"}, ctx)
    assert out["images"] == src
    assert any(e.get("payload", {}).get("final") for e in events)
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_nodes.py -q`
Expected: FAIL — `ModuleNotFoundError: ...upscale_node`

- [ ] **Step 3: Implement `upscale_node.py`**

```python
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
```

- [ ] **Step 4: Implement `watermark_node.py`**

```python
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
```

- [ ] **Step 5: Implement `archive_node.py`**

```python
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
```

- [ ] **Step 6: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_nodes.py -q`
Expected: PASS (8 passed)

- [ ] **Step 7: Commit**

```bash
git add packages/workflow/nodes/upscale_node.py packages/workflow/nodes/watermark_node.py packages/workflow/nodes/archive_node.py tests/workflow/test_nodes.py
git commit -m "feat(workflow): upscale (Lanczos) + watermark (passthrough) + archive nodes"
```

---

### Task 6: Node registry + metadata (`nodes/__init__.py`)

**Files:**
- Modify: `packages/workflow/nodes/__init__.py` (currently empty)
- Test: `tests/workflow/test_registry.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/workflow/test_registry.py
from packages.workflow.nodes import build_node_registry, node_types_meta, port_specs

def test_registry_has_all_six_types():
    reg = build_node_registry()
    assert set(reg) == {"input", "crop", "imagegen", "upscale", "watermark", "archive"}

def test_port_specs_shape():
    specs = port_specs()
    assert specs["input"] == {"inputs": set(), "outputs": {"images"}}
    assert specs["crop"] == {"inputs": {"images"}, "outputs": {"images"}}

def test_meta_exposes_params_schema():
    meta = {m["type"]: m for m in node_types_meta()}
    assert "padding" in meta["crop"]["params_schema"]
    assert meta["imagegen"]["inputs"][0]["name"] == "images"
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_registry.py -q`
Expected: FAIL — `ImportError: cannot import name 'build_node_registry'`

- [ ] **Step 3: Implement `nodes/__init__.py`**

```python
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
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_registry.py -q`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add packages/workflow/nodes/__init__.py tests/workflow/test_registry.py
git commit -m "feat(workflow): node registry + metadata (node_types_meta, port_specs)"
```

---

### Task 7: Executor (`executor.py`)

**Files:**
- Create: `packages/workflow/executor.py`
- Test: `tests/workflow/test_executor.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/workflow/test_executor.py
from PIL import Image
from packages.workflow.graph import Workflow
from packages.workflow.nodes.base import NodeHandler, Port, RunContext
from packages.workflow.executor import run_graph

def _img(c="red"):
    return Image.new("RGB", (4, 4), c)

class _Tag(NodeHandler):
    """Appends a marker image; lets us trace routing by output count."""
    type = "tag"
    inputs = [Port("images")]
    outputs = [Port("images")]
    def run(self, inputs, params, ctx):
        return {"images": list(inputs.get("images", [])) + [_img("green")]}

class _Src(NodeHandler):
    type = "src"
    inputs: list = []
    outputs = [Port("images")]
    def run(self, inputs, params, ctx):
        return {"images": list(ctx.source_images.get(ctx.node_id, []))}

REGISTRY = {"src": _Src(), "tag": _Tag()}

def _wf(nodes, edges):
    return Workflow.from_dict({"name": "t", "nodes": nodes, "edges": edges})

def test_linear_routing():
    wf = _wf(
        [{"id": "s", "type": "src"}, {"id": "a", "type": "tag"}, {"id": "b", "type": "tag"}],
        [{"source": "s", "source_port": "images", "target": "a", "target_port": "images"},
         {"source": "a", "source_port": "images", "target": "b", "target_port": "images"}],
    )
    out = run_graph(wf, {"s": [_img()]}, REGISTRY)
    assert len(out["b"]["images"]) == 3  # 1 seed + tag + tag

def test_fan_in_concatenates_inputs():
    wf = _wf(
        [{"id": "s", "type": "src"}, {"id": "a", "type": "tag"},
         {"id": "b", "type": "tag"}, {"id": "c", "type": "tag"}],
        [{"source": "s", "source_port": "images", "target": "a", "target_port": "images"},
         {"source": "s", "source_port": "images", "target": "b", "target_port": "images"},
         {"source": "a", "source_port": "images", "target": "c", "target_port": "images"},
         {"source": "b", "source_port": "images", "target": "c", "target_port": "images"}],
    )
    out = run_graph(wf, {"s": [_img()]}, REGISTRY)
    # c receives a(2) + b(2) = 4, then appends 1 -> 5
    assert len(out["c"]["images"]) == 5

def test_on_node_done_called_per_node():
    wf = _wf([{"id": "s", "type": "src"}, {"id": "a", "type": "tag"}],
             [{"source": "s", "source_port": "images", "target": "a", "target_port": "images"}])
    done = []
    run_graph(wf, {"s": [_img()]}, REGISTRY, on_node_done=lambda nid, out: done.append(nid))
    assert done == ["s", "a"]
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_executor.py -q`
Expected: FAIL — `ModuleNotFoundError: ...executor`

- [ ] **Step 3: Implement `executor.py`**

```python
# packages/workflow/executor.py
from __future__ import annotations

from typing import Callable

from PIL import Image

from packages.workflow.graph import Workflow, topological_order
from packages.workflow.nodes.base import NodeHandler, RunContext

Outputs = dict[str, dict[str, list[Image.Image]]]


def run_graph(
    wf: Workflow,
    source_images: dict[str, list[Image.Image]],
    registry: dict[str, NodeHandler],
    on_event: Callable[[dict], None] | None = None,
    on_node_done: Callable[[str, dict[str, list[Image.Image]]], None] | None = None,
) -> Outputs:
    """Execute the graph in topological order. Pure: no file IO.

    on_event(dict)            — progress/log dicts from the executor and nodes.
    on_node_done(id, result)  — called after each node so a caller (the service)
                                can persist partial results before any later failure.
    """
    on_event = on_event or (lambda event: None)
    on_node_done = on_node_done or (lambda node_id, result: None)

    order = topological_order(wf)
    nodes = {n.id: n for n in wf.nodes}
    outputs: Outputs = {}

    for node_id in order:
        node = nodes[node_id]
        inputs: dict[str, list[Image.Image]] = {}
        for e in wf.edges:
            if e.target == node_id:
                upstream = outputs.get(e.source, {}).get(e.source_port, [])
                inputs.setdefault(e.target_port, []).extend(upstream)

        handler = registry[node.type]
        ctx = RunContext(node_id=node_id, source_images=source_images, on_event=on_event)
        on_event({"node": node_id, "stage": "node_start", "type": node.type})
        result = handler.run(inputs, node.params, ctx)
        outputs[node_id] = result
        on_node_done(node_id, result)
        on_event(
            {"node": node_id, "stage": "node_done", "type": node.type,
             "n_out": sum(len(v) for v in result.values())}
        )

    return outputs
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_executor.py -q`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add packages/workflow/executor.py tests/workflow/test_executor.py
git commit -m "feat(workflow): pure topological executor with per-node callbacks"
```

---

### Task 8: Run service (`service.py`)

**Files:**
- Create: `packages/workflow/service.py`
- Test: `tests/workflow/test_service.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/workflow/test_service.py
import time
from PIL import Image
from packages.workflow.graph import Workflow
from packages.workflow.nodes.base import NodeHandler, Port
from packages.workflow.service import start_workflow_run, get_run_state

def _img():
    return Image.new("RGB", (4, 4), "red")

class _Src(NodeHandler):
    type = "src"
    inputs: list = []
    outputs = [Port("images")]
    def run(self, inputs, params, ctx):
        return {"images": list(ctx.source_images.get(ctx.node_id, []))}

class _Pass(NodeHandler):
    type = "pass"
    inputs = [Port("images")]
    outputs = [Port("images")]
    def run(self, inputs, params, ctx):
        return {"images": list(inputs.get("images", []))}

class _Boom(NodeHandler):
    type = "boom"
    inputs = [Port("images")]
    outputs = [Port("images")]
    def run(self, inputs, params, ctx):
        raise RuntimeError("kaboom")

def _wait(run_id, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        state = get_run_state(run_id)
        if state["status"] in ("done", "error"):
            return state
        time.sleep(0.02)
    raise AssertionError("run did not finish")

def test_run_saves_node_outputs_and_finishes():
    wf = Workflow.from_dict({
        "name": "t",
        "nodes": [{"id": "s", "type": "src"}, {"id": "p", "type": "pass"}],
        "edges": [{"source": "s", "source_port": "images", "target": "p", "target_port": "images"}],
    })
    run_id = start_workflow_run(wf, {"s": [_img()]}, {"src": _Src(), "pass": _Pass()})
    state = _wait(run_id)
    assert state["status"] == "done"
    assert len(state["nodes"]["p"]["images"]) == 1
    assert state["nodes"]["p"]["images"][0].startswith("/files/workflow_runs/")

def test_failure_preserves_completed_nodes():
    wf = Workflow.from_dict({
        "name": "t",
        "nodes": [{"id": "s", "type": "src"}, {"id": "b", "type": "boom"}],
        "edges": [{"source": "s", "source_port": "images", "target": "b", "target_port": "images"}],
    })
    run_id = start_workflow_run(wf, {"s": [_img()]}, {"src": _Src(), "boom": _Boom()})
    state = _wait(run_id)
    assert state["status"] == "error"
    assert "kaboom" in state["error"]
    assert "s" in state["nodes"]  # completed node preserved
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_service.py -q`
Expected: FAIL — `ModuleNotFoundError: ...service`

- [ ] **Step 3: Implement `service.py`**

```python
# packages/workflow/service.py
"""In-memory background runner for workflow graphs. Mirrors
packages/tryon/service.py: a thread-safe store, a daemon thread per run, and
polling via get_run_state. This module owns all file IO (handlers stay pure)."""
from __future__ import annotations

import copy
import threading
import uuid
from datetime import datetime, timezone

from PIL import Image

from packages.shared.config import settings
from packages.shared.storage import save_pil
from packages.workflow.executor import run_graph
from packages.workflow.graph import Workflow
from packages.workflow.nodes.base import NodeHandler


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStore:
    def __init__(self):
        self._runs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def create(self, name: str) -> str:
        run_id = uuid.uuid4().hex
        with self._lock:
            self._runs[run_id] = {
                "id": run_id,
                "name": name,
                "status": "running",
                "events": [],
                "nodes": {},      # node_id -> {"images": [url, ...]}
                "error": None,
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
        return run_id

    def add_event(self, run_id: str, event: dict) -> None:
        with self._lock:
            run = self._require(run_id)
            run["events"].append({**event, "created_at": _now_iso()})
            run["updated_at"] = _now_iso()

    def set_node_result(self, run_id: str, node_id: str, image_urls: list[str]) -> None:
        with self._lock:
            run = self._require(run_id)
            run["nodes"][node_id] = {"images": image_urls}
            run["updated_at"] = _now_iso()

    def finish(self, run_id: str) -> None:
        with self._lock:
            run = self._require(run_id)
            run["status"] = "done"
            run["updated_at"] = _now_iso()

    def fail(self, run_id: str, error: str) -> None:
        with self._lock:
            run = self._require(run_id)
            run["status"] = "error"
            run["error"] = error
            run["events"].append({"stage": "error", "message": error, "created_at": _now_iso()})
            run["updated_at"] = _now_iso()

    def snapshot(self, run_id: str) -> dict:
        with self._lock:
            return copy.deepcopy(self._require(run_id))

    def _require(self, run_id: str) -> dict:
        if run_id not in self._runs:
            raise KeyError(run_id)
        return self._runs[run_id]


STORE = RunStore()


def start_workflow_run(
    wf: Workflow,
    source_images: dict[str, list[Image.Image]],
    registry: dict[str, NodeHandler],
) -> str:
    run_id = STORE.create(wf.name)
    thread = threading.Thread(
        target=_run_job,
        kwargs={"run_id": run_id, "wf": wf, "source_images": source_images, "registry": registry},
        daemon=True,
    )
    thread.start()
    return run_id


def get_run_state(run_id: str) -> dict:
    return STORE.snapshot(run_id)


def _run_job(*, run_id, wf, source_images, registry) -> None:
    run_dir = settings.workflow_runs_dir / run_id

    def on_event(event: dict) -> None:
        STORE.add_event(run_id, event)

    def on_node_done(node_id: str, result: dict[str, list[Image.Image]]) -> None:
        urls: list[str] = []
        for images in result.values():
            for img in images:
                path = save_pil(img, run_dir / node_id)
                rel = path.relative_to(settings.data_dir).as_posix()
                urls.append(f"/files/{rel}")
        STORE.set_node_result(run_id, node_id, urls)

    try:
        run_graph(wf, source_images, registry, on_event=on_event, on_node_done=on_node_done)
        STORE.finish(run_id)
    except Exception as exc:  # noqa: BLE001 — surface any node failure as run error
        STORE.fail(run_id, str(exc))
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_service.py -q`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add packages/workflow/service.py tests/workflow/test_service.py
git commit -m "feat(workflow): in-memory run service (mirrors tryon JobStore)"
```

---

### Task 9: API endpoints

**Files:**
- Modify: `apps/api/main.py` (add imports near line 14-27; add 3 endpoints after the `/models` endpoint at line ~362)
- Test: `tests/workflow/test_api.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/workflow/test_api.py
import io, json, time
from PIL import Image
from fastapi.testclient import TestClient
from apps.api.main import app

client = TestClient(app)

def _png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, format="PNG")
    return buf.getvalue()

def test_node_types_lists_six():
    r = client.get("/node-types")
    assert r.status_code == 200
    assert {n["type"] for n in r.json()["node_types"]} == {
        "input", "crop", "upscale", "watermark", "archive", "imagegen"}

def test_run_rejects_graph_without_input_node():
    graph = {"name": "x", "nodes": [{"id": "c", "type": "crop"}], "edges": []}
    r = client.post("/workflows/run", data={"graph": json.dumps(graph)})
    assert r.status_code == 400

def test_run_linear_keyless_graph_completes():
    # input -> crop -> upscale -> watermark -> archive (no imagegen => no API key)
    graph = {
        "name": "keyless",
        "nodes": [
            {"id": "i", "type": "input"}, {"id": "c", "type": "crop"},
            {"id": "u", "type": "upscale", "params": {"scale": 2}},
            {"id": "w", "type": "watermark"}, {"id": "a", "type": "archive"},
        ],
        "edges": [
            {"source": "i", "source_port": "images", "target": "c", "target_port": "images"},
            {"source": "c", "source_port": "images", "target": "u", "target_port": "images"},
            {"source": "u", "source_port": "images", "target": "w", "target_port": "images"},
            {"source": "w", "source_port": "images", "target": "a", "target_port": "images"},
        ],
    }
    r = client.post(
        "/workflows/run",
        data={"graph": json.dumps(graph)},
        files=[("images", ("p.png", _png_bytes(), "image/png"))],
    )
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    state = {}
    for _ in range(250):
        state = client.get(f"/workflows/runs/{run_id}").json()
        if state["status"] in ("done", "error"):
            break
        time.sleep(0.02)
    assert state["status"] == "done", state
    assert len(state["nodes"]["a"]["images"]) == 1

def test_run_state_404_for_unknown_id():
    assert client.get("/workflows/runs/nope").status_code == 404
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/workflow/test_api.py -q`
Expected: FAIL — 404 on `/node-types` (endpoint not defined yet)

- [ ] **Step 3: Add imports to `apps/api/main.py`**

After the existing `from packages.tryon...` imports (around line 27), add:

```python
from packages.workflow.graph import GraphError, Workflow, validate
from packages.workflow.nodes import build_node_registry, node_types_meta, port_specs
from packages.workflow.service import get_run_state, start_workflow_run
```

- [ ] **Step 4: Add the three endpoints**

Append after the `/models` endpoint (after line ~360):

```python
# ---------- Workflow engine ----------
# Persistence reuses the generic drafts endpoints:
#   workflows  -> /drafts/workflow   (params = graph dict)
#   prompts    -> /drafts/prompt     (params = {"text": ..., "node_type": ...})


@app.get("/node-types")
def node_types():
    """Palette + per-node param schema for the editor."""
    return {"node_types": node_types_meta()}


@app.post("/workflows/run")
async def workflows_run(
    graph: str = Form(...),
    images: list[UploadFile] = File(default=[]),
):
    try:
        wf = Workflow.from_dict(json.loads(graph))
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise HTTPException(400, f"Invalid workflow graph: {e}") from e
    try:
        validate(wf, port_specs())
    except GraphError as e:
        raise HTTPException(400, str(e)) from e

    input_nodes = [n.id for n in wf.nodes if n.type == "input"]
    if not input_nodes:
        raise HTTPException(400, "Workflow needs an input node")

    pil_images = [
        Image.open(BytesIO(await f.read())).convert("RGB") for f in images
    ]
    # M1: all uploads seed the first input node.
    source_images = {input_nodes[0]: pil_images}
    run_id = start_workflow_run(wf, source_images, build_node_registry())
    return {"run_id": run_id}


@app.get("/workflows/runs/{run_id}")
def workflows_run_state(run_id: str):
    try:
        return get_run_state(run_id)
    except KeyError as e:
        raise HTTPException(404, "run not found") from e
```

- [ ] **Step 5: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/workflow/test_api.py -q`
Expected: PASS (4 passed)

- [ ] **Step 6: Run the whole suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS (all tasks' tests green)

- [ ] **Step 7: Commit**

```bash
git add apps/api/main.py tests/workflow/test_api.py
git commit -m "feat(api): node-types + workflow run/poll endpoints (persistence reuses /drafts)"
```

---

### Task 10: Offline end-to-end smoke script

**Files:**
- Create: `scripts/workflow_smoke.py`

- [ ] **Step 1: Implement the smoke script**

```python
# scripts/workflow_smoke.py
"""Offline end-to-end workflow smoke — NO API keys needed.

Builds the full 8-step shape (input -> crop -> imagegen -> {amazon, scene} ->
upscale -> watermark -> archive) but injects a stub imagegen provider so it runs
without network/keys. Asserts the run completes and the archive node persisted
images. Mirrors scripts/tryon_smoke.py.
"""
from __future__ import annotations

import sys
import time

from PIL import Image

from packages.workflow.graph import Workflow
from packages.workflow.nodes import build_node_registry
from packages.workflow.nodes.imagegen_node import ImageGenHandler
from packages.workflow.service import get_run_state, start_workflow_run


class _StubSceneGen:
    def generate(self, product_image, reference_images, prompt_hint="", n=1):
        return [Image.new("RGB", (64, 64), "purple") for _ in range(n)]


GRAPH = {
    "name": "smoke-8step",
    "nodes": [
        {"id": "input", "type": "input"},
        {"id": "crop", "type": "crop", "params": {"padding": 0.05}},
        {"id": "mannequin", "type": "imagegen",
         "params": {"prompts": ["正面人台", "反面人台", "左侧人台", "右侧人台"], "n_per_prompt": 1}},
        {"id": "amazon", "type": "imagegen",
         "params": {"prompts": ["亚马逊标准展示图"], "n_per_prompt": 5}},
        {"id": "scene", "type": "imagegen",
         "params": {"prompts": ["生活场景图"], "n_per_prompt": 5}},
        {"id": "upscale", "type": "upscale", "params": {"scale": 2}},
        {"id": "watermark", "type": "watermark"},
        {"id": "archive", "type": "archive"},
    ],
    "edges": [
        {"source": "input", "source_port": "images", "target": "crop", "target_port": "images"},
        {"source": "crop", "source_port": "images", "target": "mannequin", "target_port": "images"},
        {"source": "mannequin", "source_port": "images", "target": "amazon", "target_port": "images"},
        {"source": "mannequin", "source_port": "images", "target": "scene", "target_port": "images"},
        {"source": "amazon", "source_port": "images", "target": "upscale", "target_port": "images"},
        {"source": "scene", "source_port": "images", "target": "upscale", "target_port": "images"},
        {"source": "upscale", "source_port": "images", "target": "watermark", "target_port": "images"},
        {"source": "watermark", "source_port": "images", "target": "archive", "target_port": "images"},
    ],
}


def main() -> int:
    wf = Workflow.from_dict(GRAPH)
    registry = build_node_registry()
    registry["imagegen"] = ImageGenHandler(provider_factory=lambda p, m: _StubSceneGen())

    seed = [Image.new("RGB", (200, 200), "white")]
    run_id = start_workflow_run(wf, {"input": seed}, registry)

    end = time.time() + 15
    state = {}
    while time.time() < end:
        state = get_run_state(run_id)
        if state["status"] in ("done", "error"):
            break
        time.sleep(0.05)

    if state.get("status") != "done":
        print("FAIL:", state.get("status"), state.get("error"))
        return 1
    archived = state["nodes"]["archive"]["images"]
    # mannequin=4 -> amazon=5, scene=5 -> upscale fan-in=10 -> watermark=10 -> archive=10
    print(f"OK: run {run_id} done; archive holds {len(archived)} images")
    assert len(archived) == 10, archived
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Run the smoke offline (no keys)**

Run: `.venv/bin/python scripts/workflow_smoke.py`
Expected: `OK: run <hex> done; archive holds 10 images` and exit code 0

- [ ] **Step 3: Commit**

```bash
git add scripts/workflow_smoke.py
git commit -m "test(workflow): offline keyless end-to-end smoke (8-step shape)"
```

---

### Task 11: Seed the example workflow

**Files:**
- Create: `examples/workflows/amazon_8step.json`
- Create: `scripts/seed_workflow.py`

- [ ] **Step 1: Create the example graph JSON**

```json
{
  "name": "亚马逊商品图(示例)",
  "favorite": true,
  "nodes": [
    {"id": "input", "type": "input", "params": {}, "position": {"x": 0, "y": 160}},
    {"id": "crop", "type": "crop", "params": {"prompt": "聚焦服装主体", "padding": 0.05}, "position": {"x": 220, "y": 160}},
    {"id": "mannequin", "type": "imagegen", "params": {"prompts": ["正面3D透明人台", "反面3D透明人台", "左侧3D透明人台", "右侧3D透明人台"], "n_per_prompt": 1}, "position": {"x": 440, "y": 160}},
    {"id": "amazon", "type": "imagegen", "params": {"prompts": ["亚马逊标准白底商品展示图"], "n_per_prompt": 5}, "position": {"x": 680, "y": 40}},
    {"id": "scene", "type": "imagegen", "params": {"prompts": ["真实生活场景展示图"], "n_per_prompt": 5}, "position": {"x": 680, "y": 300}},
    {"id": "upscale", "type": "upscale", "params": {"scale": 2}, "position": {"x": 920, "y": 160}},
    {"id": "watermark", "type": "watermark", "params": {"prompt": "去除水印"}, "position": {"x": 1140, "y": 160}},
    {"id": "archive", "type": "archive", "params": {"folder": "archive"}, "position": {"x": 1360, "y": 160}}
  ],
  "edges": [
    {"source": "input", "source_port": "images", "target": "crop", "target_port": "images"},
    {"source": "crop", "source_port": "images", "target": "mannequin", "target_port": "images"},
    {"source": "mannequin", "source_port": "images", "target": "amazon", "target_port": "images"},
    {"source": "mannequin", "source_port": "images", "target": "scene", "target_port": "images"},
    {"source": "amazon", "source_port": "images", "target": "upscale", "target_port": "images"},
    {"source": "scene", "source_port": "images", "target": "upscale", "target_port": "images"},
    {"source": "upscale", "source_port": "images", "target": "watermark", "target_port": "images"},
    {"source": "watermark", "source_port": "images", "target": "archive", "target_port": "images"}
  ]
}
```

- [ ] **Step 2: Implement the seed script**

```python
# scripts/seed_workflow.py
"""Register the example 8-step workflow as a favorited workflow draft so the UI
shows it on first run. Validates it against the live node registry first."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from packages.shared.config import ROOT
from packages.shared.drafts import save_draft
from packages.workflow.graph import Workflow, validate
from packages.workflow.nodes import port_specs

EXAMPLE = ROOT / "examples" / "workflows" / "amazon_8step.json"


def main() -> int:
    data = json.loads(EXAMPLE.read_text())
    wf = Workflow.from_dict(data)
    validate(wf, port_specs())  # raises if the example drifts from the registry
    save_draft("workflow", wf.name, wf.to_dict())
    print(f"OK: seeded workflow draft {wf.name!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 3: Run the seed script**

Run: `.venv/bin/python scripts/seed_workflow.py`
Expected: `OK: seeded workflow draft '亚马逊商品图(示例)'`

- [ ] **Step 4: Verify it persisted via the drafts API path**

Run: `.venv/bin/python -c "from packages.shared.drafts import load_drafts; print([d['name'] for d in load_drafts('workflow')])"`
Expected: list containing `'亚马逊商品图(示例)'`

- [ ] **Step 5: Commit**

```bash
git add examples/workflows/amazon_8step.json scripts/seed_workflow.py
git commit -m "feat(workflow): version-controlled 8-step example + seed script"
```

---

## Final Verification

- [ ] Full suite: `.venv/bin/python -m pytest tests/ -q` → all green
- [ ] Offline E2E: `.venv/bin/python scripts/workflow_smoke.py` → `archive holds 10 images`, exit 0
- [ ] API boots: `.venv/bin/uvicorn apps.api.main:app --port 8000` then `curl -s localhost:8000/node-types | python -m json.tool` lists 6 types
- [ ] No secrets committed: `git status` clean; `git ls-files | grep -iE '\.env\.bak|^logs/'` empty

---

## Self-Review (completed during authoring)

- **Spec coverage:** input/crop/imagegen/upscale/watermark/archive → Tasks 3-5; graph schema → Task 1; registry/metadata → Task 6; executor → Task 7; service (job + poll, partial-preservation) → Task 8; endpoints (node-types, run, poll) → Task 9; persistence (workflow + prompt) → reuses existing `/drafts/{kind}` (documented in Task 9); offline smoke → Task 10; example workflow → Task 11. Frontend (React canvas) is intentionally Plan 2.
- **Deviation from spec (deliberate, M1):** crop uses a PIL auto-trim heuristic rather than a vision-bbox call, and watermark is passthrough — both honor "simplest real / API later" and keep the smoke fully offline. The `prompt` params still exist so both steps are user-editable/favoritable as required; provider swaps are the documented upgrade path.
- **Type consistency:** `run_graph(wf, source_images, registry, on_event=, on_node_done=)`, `RunContext(node_id, source_images, on_event)`, registry shape `dict[str, NodeHandler]`, run-state shape `{"status","nodes":{id:{"images":[url]}},"error",...}`, and `imagegen` param keys (`prompts`, `n_per_prompt`, `provider`, `model`) are used identically across Tasks 4, 7, 8, 9, 10, 11.
- **No placeholders:** every code step contains complete, runnable code.
