"""Deterministic 17-rule workflow validator and dry-run planner (Ch. 12.2–12.4)."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

import jsonschema

from uags.domain.workflow import WorkflowDocument, WorkflowEdge, WorkflowLimits, WorkflowNode
from uags.services.tools.registry import ToolRegistry

_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{2,64}$")
_VALID_NODE_TYPES = {
    "agent_task",
    "tool_call",
    "gate",
    "approval",
    "subworkflow",
    "join",
    "map",
    "delay",
    "notify",
}
_TYPE_ALIASES = {
    "tool": "tool_call",
    "agent": "agent_task",
    "noop": "delay",
}


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    rule_id: str
    severity: str  # "error" | "warning"
    message: str
    node_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "message": self.message,
            "node_id": self.node_id,
        }


@dataclass(slots=True)
class ValidationReport:
    valid: bool
    issues: list[ValidationIssue] = field(default_factory=list)
    topo_order: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "issues": [i.to_dict() for i in self.issues],
            "topo_order": self.topo_order,
        }


def find_cycle(node_ids: list[str], edges: list[tuple[str, str]]) -> list[str] | None:
    """Return deterministic cycle path [u, ..., u] if graph has a cycle, else None."""
    adj: dict[str, list[str]] = {nid: [] for nid in sorted(node_ids)}
    for src, dst in edges:
        if src in adj and dst in adj:
            adj[src].append(dst)
    for srcs in adj.values():
        srcs.sort()

    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(u: str) -> list[str] | None:
        state[u] = 1
        stack.append(u)
        for v in adj.get(u, []):
            st = state.get(v, 0)
            if st == 1:
                idx = stack.index(v)
                return [*stack[idx:], v]
            if st == 0:
                found = dfs(v)
                if found is not None:
                    return found
        stack.pop()
        state[u] = 2
        return None

    for nid in sorted(node_ids):
        if state.get(nid, 0) == 0:
            found = dfs(nid)
            if found is not None:
                return found
    return None


def topological_order(node_ids: list[str], edges: list[tuple[str, str]]) -> list[str]:
    """Return deterministic Kahn topological ordering for an acyclic graph."""
    in_deg: dict[str, int] = {nid: 0 for nid in node_ids}
    adj: dict[str, list[str]] = defaultdict(list)
    for src, dst in edges:
        if src in in_deg and dst in in_deg:
            adj[src].append(dst)
            in_deg[dst] += 1
    for neighbors in adj.values():
        neighbors.sort()

    queue: deque[str] = deque(sorted(nid for nid, deg in in_deg.items() if deg == 0))
    order: list[str] = []
    while queue:
        u = queue.popleft()
        order.append(u)
        for v in adj.get(u, []):
            in_deg[v] -= 1
            if in_deg[v] == 0:
                queue.append(v)
    return order


def parse_workflow_dict(raw: dict[str, Any]) -> WorkflowDocument:
    """Parse raw dictionary/YAML structure into `WorkflowDocument` domain object."""
    nodes: list[WorkflowNode] = []
    edges: list[WorkflowEdge] = []

    for n in (raw.get("nodes") or []):
        if not isinstance(n, dict):
            continue
        raw_type = str(n.get("type", ""))
        norm_type = _TYPE_ALIASES.get(raw_type, raw_type)
        params = dict(n.get("params") or {})
        if n.get("objective") and "objective" not in params:
            params["objective"] = n.get("objective")
        needs = tuple(str(x) for x in (n.get("needs") or []))
        nid = str(n.get("id", ""))
        for dep in needs:
            edges.append(WorkflowEdge(source=dep, target=nid))
        nodes.append(
            WorkflowNode(
                id=nid,
                type=norm_type,  # type: ignore[arg-type]
                agent=n.get("agent") or n.get("role"),
                tool=n.get("tool"),
                prompt_file=n.get("prompt_file"),
                params=params,
                tools=tuple(str(t) for t in (n.get("tools") or [])),
                needs=needs,
                title=n.get("title"),
                subworkflow_id=n.get("subworkflow_id"),
                condition=n.get("condition"),
            )
        )

    for e in (raw.get("edges") or []):
        if not isinstance(e, dict):
            continue
        edges.append(
            WorkflowEdge(
                source=str(e.get("from") or e.get("source") or ""),
                target=str(e.get("to") or e.get("target") or ""),
                when=e.get("when") or e.get("condition"),
            )
        )

    lim_raw = raw.get("limits") or {}
    limits = WorkflowLimits(
        wall_clock_seconds=int(lim_raw.get("wall_clock_seconds") or lim_raw.get("max_wall_clock_seconds", 900)),
        model_tokens=int(lim_raw.get("model_tokens", 20000)),
        max_parallel=int(lim_raw.get("max_parallel", 1)),
    )
    return WorkflowDocument(
        schema_version=int(raw.get("schema_version") or raw.get("version", 1)),
        id=str(raw.get("id", "")),
        name=str(raw.get("name", "")),
        nodes=tuple(nodes),
        limits=limits,
        description=str(raw.get("description", "")),
        edges=tuple(edges),
    )


def validate_workflow(
    doc: WorkflowDocument,
    *,
    tool_registry: ToolRegistry | None = None,
    known_roles: set[str] | None = None,
    actor_kind: str = "user",
) -> ValidationReport:
    """Evaluate all 17 workflow validation rules (WF001–WF017)."""
    issues: list[ValidationIssue] = []

    # WF001: Document id
    if not doc.id or not _ID_RE.match(doc.id):
        issues.append(ValidationIssue("WF001", "error", "Workflow id must match ^[a-zA-Z0-9_-]{2,64}$"))

    # WF002: Document name
    if not doc.name or not doc.name.strip():
        issues.append(ValidationIssue("WF002", "error", "Workflow name must be non-empty"))

    # WF003: Schema version >= 1
    if doc.schema_version < 1:
        issues.append(ValidationIssue("WF003", "error", "Workflow schema_version must be >= 1"))

    # WF004: Node count bounds (1..100)
    if not doc.nodes:
        issues.append(ValidationIssue("WF004", "error", "Workflow must declare at least 1 node"))
    elif len(doc.nodes) > 100:
        issues.append(ValidationIssue("WF004", "error", "Workflow exceeds maximum of 100 nodes"))

    # WF005 & WF006: Unique node IDs & valid node types
    seen_ids: set[str] = set()
    node_map: dict[str, WorkflowNode] = {}
    for node in doc.nodes:
        if not node.id or not _ID_RE.match(node.id):
            issues.append(ValidationIssue("WF005", "error", f"Invalid node id {node.id!r}", node.id))
        elif node.id in seen_ids:
            issues.append(ValidationIssue("WF005", "error", f"Duplicate node id {node.id!r}", node.id))
        else:
            seen_ids.add(node.id)
            node_map[node.id] = node

        if node.type not in _VALID_NODE_TYPES:
            issues.append(
                ValidationIssue(
                    "WF006",
                    "error",
                    f"Node {node.id!r} has invalid type {node.type!r}",
                    node.id,
                )
            )

    # WF007, WF008, WF009: Edge endpoint checks, self-loops, duplicates
    seen_edges: set[tuple[str, str, str | None]] = set()
    valid_edge_pairs: list[tuple[str, str]] = []
    for edge in doc.edges:
        if edge.source not in node_map or edge.target not in node_map:
            issues.append(
                ValidationIssue(
                    "WF007",
                    "error",
                    f"Edge references unknown node ({edge.source!r} -> {edge.target!r})",
                )
            )
            continue
        if edge.source == edge.target:
            issues.append(
                ValidationIssue(
                    "WF008",
                    "error",
                    f"Self-loop edge detected on node {edge.source!r}",
                    edge.source,
                )
            )
            continue
        key = (edge.source, edge.target, edge.when)
        if key in seen_edges:
            issues.append(
                ValidationIssue(
                    "WF009",
                    "error",
                    f"Duplicate edge {edge.source!r} -> {edge.target!r}",
                    edge.source,
                )
            )
            continue
        seen_edges.add(key)
        valid_edge_pairs.append((edge.source, edge.target))

    # WF010: Cycle detection
    all_node_ids = list(node_map.keys())
    cycle = find_cycle(all_node_ids, valid_edge_pairs)
    if cycle is not None:
        issues.append(
            ValidationIssue(
                "WF010",
                "error",
                f"Cycle detected in workflow graph: {' -> '.join(cycle)}",
                cycle[0],
            )
        )

    # WF011 & WF012: Entry nodes & reachability
    in_degree = {nid: 0 for nid in all_node_ids}
    adj: dict[str, list[str]] = defaultdict(list)
    for s, t in valid_edge_pairs:
        in_degree[t] += 1
        adj[s].append(t)

    entry_nodes = [nid for nid, deg in in_degree.items() if deg == 0]
    if all_node_ids and not entry_nodes and cycle is None:
        issues.append(ValidationIssue("WF011", "error", "Workflow must have at least one entry node"))

    if entry_nodes:
        visited: set[str] = set()
        q: deque[str] = deque(entry_nodes)
        while q:
            cur = q.popleft()
            if cur in visited:
                continue
            visited.add(cur)
            for nxt in adj.get(cur, []):
                q.append(nxt)
        unreachable = sorted(set(all_node_ids) - visited)
        for uid in unreachable:
            issues.append(
                ValidationIssue(
                    "WF012",
                    "error",
                    f"Node {uid!r} is unreachable from workflow entry points",
                    uid,
                )
            )

    # WF013, WF014, WF015, WF016: Per-node semantics
    for node in doc.nodes:
        if node.type == "tool_call":
            if not node.tool:
                issues.append(
                    ValidationIssue("WF013", "error", f"Tool node {node.id!r} missing 'tool'", node.id)
                )
            elif tool_registry is not None:
                if not tool_registry.has(node.tool):
                    issues.append(
                        ValidationIssue(
                            "WF013",
                            "error",
                            f"Tool {node.tool!r} on node {node.id!r} is not registered",
                            node.id,
                        )
                    )
                else:
                    reg = tool_registry.get(node.tool)
                    try:
                        jsonschema.validate(instance=dict(node.params), schema=reg.spec.input_schema)
                    except jsonschema.ValidationError as exc:
                        issues.append(
                            ValidationIssue(
                                "WF014",
                                "error",
                                f"Tool node {node.id!r} params invalid: {exc.message}",
                                node.id,
                            )
                        )
                    if reg.spec.tier == "restricted" and actor_kind == "agent":
                        issues.append(
                            ValidationIssue(
                                "WF015",
                                "error",
                                f"Tool {node.tool!r} has restricted tier and cannot be invoked by agent workflow",
                                node.id,
                            )
                        )

        elif node.type == "agent_task":
            objective = node.params.get("objective") or node.prompt_file or node.title
            if not node.agent or not objective:
                issues.append(
                    ValidationIssue(
                        "WF016",
                        "error",
                        f"Agent node {node.id!r} requires 'agent'/'role' and objective/title",
                        node.id,
                    )
                )
            elif known_roles is not None and node.agent not in known_roles:
                issues.append(
                    ValidationIssue(
                        "WF016",
                        "error",
                        f"Agent node {node.id!r} references unknown role {node.agent!r}",
                        node.id,
                    )
                )

    # WF017: Resource/limit bounds
    if not (1 <= doc.limits.wall_clock_seconds <= 86400):
        issues.append(
            ValidationIssue(
                "WF017",
                "error",
                "limits.wall_clock_seconds must be between 1 and 86400",
            )
        )
    if doc.limits.max_parallel < 1 or doc.limits.max_parallel > 8:
        issues.append(
            ValidationIssue(
                "WF017",
                "error",
                "limits.max_parallel must be between 1 and 8",
            )
        )

    errors = [i for i in issues if i.severity == "error"]
    topo = topological_order(all_node_ids, valid_edge_pairs) if not errors else []
    return ValidationReport(valid=len(errors) == 0, issues=issues, topo_order=topo)


def dry_run_workflow(
    doc: WorkflowDocument,
    *,
    tool_registry: ToolRegistry | None = None,
    known_roles: set[str] | None = None,
) -> dict[str, Any]:
    """Analyze validated workflow execution plan without performing side effects."""
    report = validate_workflow(doc, tool_registry=tool_registry, known_roles=known_roles)
    node_map = {n.id: n for n in doc.nodes}
    steps_plan: list[dict[str, Any]] = []
    requires_approval = False

    for seq, nid in enumerate(report.topo_order, start=1):
        n = node_map[nid]
        tier = "safe"
        if n.type == "tool_call" and n.tool and tool_registry and tool_registry.has(n.tool):
            tier = tool_registry.get(n.tool).spec.tier
            if tier in {"impactive", "restricted"}:
                requires_approval = True
        elif n.type in {"gate", "approval"}:
            tier = "impactive"
            requires_approval = True
        steps_plan.append(
            {
                "seq": seq,
                "node_id": n.id,
                "type": n.type,
                "tool": n.tool,
                "agent": n.agent,
                "tier": tier,
            }
        )

    return {
        "valid": report.valid,
        "issues": [i.to_dict() for i in report.issues],
        "plan": steps_plan,
        "requires_approval": requires_approval,
        "estimated_max_seconds": doc.limits.wall_clock_seconds,
    }
