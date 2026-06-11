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
