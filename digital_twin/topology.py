"""Infrastructure dependency graph (synthetic e-commerce platform).

Edge direction: A -> B means "A depends on B". A failure in B can therefore affect A, so failure
propagation follows edges in REVERSE (from a dependency to its dependents). The graph contains a
deliberate cycle (payment-service <-> order-queue: the queue's consumer acknowledges via payment),
which the engine handles with bounded fixed-point iteration.
"""
from __future__ import annotations

import hashlib
import json

import networkx as nx

TOPOLOGY_VERSION = "topo-v1"

SERVICES: dict[str, dict] = {
    "api-gateway":       {"type": "gateway",  "critical": True,  "base": {"error_rate": 0.004, "p95_latency_ms": 120}},
    "auth-service":      {"type": "service",  "critical": True,  "base": {"error_rate": 0.002, "p95_latency_ms": 80}},
    "checkout-service":  {"type": "service",  "critical": True,  "base": {"error_rate": 0.004, "p95_latency_ms": 420}},
    "payment-service":   {"type": "service",  "critical": True,  "base": {"error_rate": 0.002, "p95_latency_ms": 380}},
    "inventory-service": {"type": "service",  "critical": False, "base": {"error_rate": 0.003, "p95_latency_ms": 150}},
    "order-queue":       {"type": "queue",    "critical": False, "base": {"error_rate": 0.0, "p95_latency_ms": 40}},
    "orders-db":         {"type": "database", "critical": True,  "base": {"error_rate": 0.0, "p95_latency_ms": 12}},
    "payflow-gateway":   {"type": "external", "critical": False, "base": {"error_rate": 0.001, "p95_latency_ms": 390}},
}

DEPENDENCIES: list[tuple[str, str]] = [
    ("api-gateway", "auth-service"), ("api-gateway", "checkout-service"),
    ("checkout-service", "orders-db"), ("checkout-service", "payment-service"),
    ("checkout-service", "inventory-service"), ("checkout-service", "order-queue"),
    ("payment-service", "payflow-gateway"), ("payment-service", "order-queue"), ("payment-service", "orders-db"),
    ("order-queue", "payment-service"),          # cycle: consumer acknowledgements
    ("inventory-service", "orders-db"),
]


def build_topology() -> nx.DiGraph:
    g = nx.DiGraph(version=TOPOLOGY_VERSION)
    for s, meta in SERVICES.items():
        g.add_node(s, **{k: v for k, v in meta.items() if k != "base"})
    g.add_edges_from(DEPENDENCIES, relation="DEPENDS_ON")
    return g


def validate_topology(g: nx.DiGraph) -> list[str]:
    problems = [f"edge references unknown service {n}" for e in g.edges for n in e if n not in SERVICES]
    problems += [f"self dependency on {n}" for n in g.nodes if g.has_edge(n, n)]
    return problems


def dependents(g: nx.DiGraph, service: str) -> set[str]:
    """Services that (transitively) depend on `service`: the structural exposure if it changes."""
    return set(nx.ancestors(g, service))


def dependencies(g: nx.DiGraph, service: str) -> set[str]:
    return set(nx.descendants(g, service))


def topology_hash(g: nx.DiGraph) -> str:
    raw = json.dumps({"nodes": sorted(g.nodes), "edges": sorted(g.edges)})
    return hashlib.sha256(raw.encode()).hexdigest()[:12]
