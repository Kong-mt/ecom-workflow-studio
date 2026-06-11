# packages/workflow/graph.py
from __future__ import annotations

from collections import deque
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
    """Kahn's algorithm. Raises GraphError on a cycle or an edge that
    references a node not present in the graph."""
    ids = [n.id for n in wf.nodes]
    indeg = {i: 0 for i in ids}
    adj: dict[str, list[str]] = {i: [] for i in ids}
    for e in wf.edges:
        if e.source not in adj or e.target not in indeg:
            raise GraphError(f"edge references missing node: {e}")
        adj[e.source].append(e.target)
        indeg[e.target] += 1
    queue = deque(i for i in ids if indeg[i] == 0)
    order: list[str] = []
    while queue:
        node = queue.popleft()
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
