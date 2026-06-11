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
