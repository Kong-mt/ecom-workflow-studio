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
