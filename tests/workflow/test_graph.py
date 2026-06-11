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

def test_topological_order_raises_on_unknown_edge_node():
    data = {
        "name": "bad",
        "nodes": [{"id": "a", "type": "input"}],
        "edges": [{"source": "a", "source_port": "images", "target": "ghost", "target_port": "images"}],
    }
    with pytest.raises(GraphError, match="missing node"):
        topological_order(Workflow.from_dict(data))

def test_topological_order_tolerates_duplicate_edges():
    data = {
        "name": "dup",
        "nodes": [{"id": "a", "type": "input"}, {"id": "b", "type": "crop"}],
        "edges": [
            {"source": "a", "source_port": "images", "target": "b", "target_port": "images"},
            {"source": "a", "source_port": "images", "target": "b", "target_port": "images"},
        ],
    }
    assert topological_order(Workflow.from_dict(data)) == ["a", "b"]
