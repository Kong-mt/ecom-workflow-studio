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
