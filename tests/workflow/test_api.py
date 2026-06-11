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
