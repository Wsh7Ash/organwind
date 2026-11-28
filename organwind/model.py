"""Input schema and network validation for organwind.

A problem describes one wind system: a blower feeding a reservoir, a tree of
trunks from the reservoir to the chests, the air demand of each chest, a
catalogue of commercial trunk diameters, and the operating limits.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

from .hydraulics import ROUGHNESS_MM, FITTING_K


class ModelError(ValueError):
    """Raised when a design file is not valid."""


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    demand_lps: float = 0.0


@dataclass(frozen=True)
class Edge:
    id: str
    source: str
    target: str
    length_m: float
    material: str
    fittings: dict[str, int] = field(default_factory=dict)
    roughness_override: float | None = None


@dataclass(frozen=True)
class CatalogItem:
    id: str
    diameter_mm: float
    cost_per_m: float


@dataclass
class Problem:
    name: str
    nominal_pressure_mmh2o: float
    allowed_droop_fraction: float
    max_velocity_mps: float
    leakage_fraction: float
    temperature_c: float
    blower_curve: list[tuple[float, float]]
    supply_margin_fraction: float
    reservoir_volume_l: float
    reservoir_usable_fraction: float
    reservoir_response_s: float
    catalog: list[CatalogItem]
    nodes: dict[str, Node]
    edges: list[Edge]
    feed: Edge
    children: dict[str, list[tuple[Edge, str]]]
    order: list[str]
    blower_id: str
    reservoir_id: str
    total_demand_lps: float
    raw: dict[str, Any]

    @property
    def allowed_droop(self) -> float:
        return self.nominal_pressure_mmh2o * self.allowed_droop_fraction

    @property
    def blower_flow_lps(self) -> float:
        return self.total_demand_lps * (1.0 + self.leakage_fraction)


def _number(
    value: Any,
    name: str,
    minimum: float | None = None,
    maximum: float | None = None,
    exclusive_minimum: bool = False,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ModelError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ModelError(f"{name} must be finite")
    if minimum is not None:
        if exclusive_minimum and number <= minimum:
            raise ModelError(f"{name} must be > {minimum}")
        if not exclusive_minimum and number < minimum:
            raise ModelError(f"{name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise ModelError(f"{name} must be <= {maximum}")
    return number


def _string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModelError(f"{name} must be a non-empty string")
    return value.strip()


def _object(value: Any, name: str) -> dict:
    if not isinstance(value, dict):
        raise ModelError(f"{name} must be an object")
    return value


def _list(value: Any, name: str) -> list:
    if not isinstance(value, list):
        raise ModelError(f"{name} must be a list")
    return value


def load_problem(data: Any) -> Problem:
    root = _object(data, "input")
    name = _string(root.get("name", "unnamed organ"), "name")

    wind = _object(root.get("wind"), "wind")
    nominal = _number(wind.get("nominal_pressure_mmh2o"), "wind.nominal_pressure_mmh2o", 1.0, 2000.0)
    droop = _number(wind.get("allowed_droop_fraction"), "wind.allowed_droop_fraction", 0.001, 0.5)
    max_velocity = _number(wind.get("max_velocity_mps"), "wind.max_velocity_mps", 0.1, 40.0)
    leakage = _number(wind.get("leakage_fraction"), "wind.leakage_fraction", 0.0, 1.0)
    temperature = _number(wind.get("temperature_c", 20.0), "wind.temperature_c", -20.0, 60.0)

    blower = _object(root.get("blower"), "blower")
    curve_raw = _list(blower.get("curve"), "blower.curve")
    if len(curve_raw) < 2:
        raise ModelError("blower.curve must contain at least two points")
    curve: list[tuple[float, float]] = []
    for index, point in enumerate(curve_raw):
        entry = _object(point, f"blower.curve[{index}]")
        flow = _number(entry.get("flow_lps"), f"blower.curve[{index}].flow_lps", 0.0)
        pressure = _number(entry.get("pressure_mmh2o"), f"blower.curve[{index}].pressure_mmh2o", 0.0)
        if curve and flow <= curve[-1][0]:
            raise ModelError("blower.curve flows must be strictly increasing")
        curve.append((flow, pressure))
    if curve[0][0] != 0.0:
        raise ModelError("blower.curve must start at flow 0")
    margin = _number(blower.get("supply_margin_fraction", 0.10), "blower.supply_margin_fraction", 0.0, 2.0)

    reservoir = _object(root.get("reservoir"), "reservoir")
    volume = _number(reservoir.get("volume_l"), "reservoir.volume_l", 0.1)
    usable = _number(reservoir.get("usable_fraction"), "reservoir.usable_fraction", 0.01, 1.0)
    response = _number(reservoir.get("response_seconds"), "reservoir.response_seconds", 0.1, 120.0)

    catalog_raw = _list(root.get("catalog"), "catalog")
    if not catalog_raw:
        raise ModelError("catalog must contain at least one diameter")
    catalog: list[CatalogItem] = []
    seen_catalog: set[str] = set()
    seen_diameters: set[float] = set()
    for index, item_raw in enumerate(catalog_raw):
        item = _object(item_raw, f"catalog[{index}]")
        item_id = _string(item.get("id"), f"catalog[{index}].id")
        if item_id in seen_catalog:
            raise ModelError(f"duplicate catalog id {item_id!r}")
        diameter = _number(item.get("diameter_mm"), f"catalog[{index}].diameter_mm", 1.0, 2000.0)
        if diameter in seen_diameters:
            raise ModelError(f"duplicate catalog diameter {diameter} mm")
        cost = _number(item.get("cost_per_m"), f"catalog[{index}].cost_per_m", 0.0)
        seen_catalog.add(item_id)
        seen_diameters.add(diameter)
        catalog.append(CatalogItem(item_id, diameter, cost))
    catalog.sort(key=lambda entry: entry.diameter_mm)

    network = _object(root.get("network"), "network")
    nodes_raw = _list(network.get("nodes"), "network.nodes")
    if not nodes_raw:
        raise ModelError("network.nodes must not be empty")
    nodes: dict[str, Node] = {}
    for index, node_raw in enumerate(nodes_raw):
        entry = _object(node_raw, f"network.nodes[{index}]")
        node_id = _string(entry.get("id"), f"network.nodes[{index}].id")
        if node_id in nodes:
            raise ModelError(f"duplicate node id {node_id!r}")
        kind = _string(entry.get("kind"), f"network.nodes[{index}].kind")
        if kind not in {"blower", "reservoir", "junction", "chest"}:
            raise ModelError(
                f"network.nodes[{index}].kind must be blower, reservoir, junction or chest"
            )
        demand = _number(entry.get("demand_lps", 0.0), f"network.nodes[{index}].demand_lps", 0.0)
        if kind == "chest" and demand <= 0:
            raise ModelError(f"chest {node_id!r} must have demand_lps > 0")
        if kind != "chest" and demand != 0:
            raise ModelError(f"only a chest may have demand_lps; {node_id!r} is a {kind}")
        nodes[node_id] = Node(node_id, kind, demand)

    blowers = [node for node in nodes.values() if node.kind == "blower"]
    reservoirs = [node for node in nodes.values() if node.kind == "reservoir"]
    if len(blowers) != 1:
        raise ModelError("network must contain exactly one blower node")
    if len(reservoirs) != 1:
        raise ModelError("network must contain exactly one reservoir node")
    blower_id = blowers[0].id
    reservoir_id = reservoirs[0].id

    edges_raw = _list(network.get("edges"), "network.edges")
    if not edges_raw:
        raise ModelError("network.edges must not be empty")
    edges: list[Edge] = []
    seen_edges: set[str] = set()
    for index, edge_raw in enumerate(edges_raw):
        entry = _object(edge_raw, f"network.edges[{index}]")
        edge_id = _string(entry.get("id"), f"network.edges[{index}].id")
        if edge_id in seen_edges:
            raise ModelError(f"duplicate edge id {edge_id!r}")
        source = _string(entry.get("from"), f"network.edges[{index}].from")
        target = _string(entry.get("to"), f"network.edges[{index}].to")
        if source not in nodes:
            raise ModelError(f"edge {edge_id!r} references unknown node {source!r}")
        if target not in nodes:
            raise ModelError(f"edge {edge_id!r} references unknown node {target!r}")
        if source == target:
            raise ModelError(f"edge {edge_id!r} is a self-loop")
        length = _number(entry.get("length_m"), f"network.edges[{index}].length_m", 0.0)
        material = _string(entry.get("material", "galvanised"), f"network.edges[{index}].material")
        if material.strip().lower() not in ROUGHNESS_MM and "roughness_mm" not in entry:
            raise ModelError(
                f"edge {edge_id!r} has unknown material {material!r}; "
                f"use one of {sorted(ROUGHNESS_MM)} or provide roughness_mm"
            )
        roughness = None
        if "roughness_mm" in entry:
            roughness = _number(entry.get("roughness_mm"), f"network.edges[{index}].roughness_mm", 0.0)
        fittings_raw = _object(entry.get("fittings", {}), f"network.edges[{index}].fittings")
        fittings: dict[str, int] = {}
        for fitting_name, count in fittings_raw.items():
            key = str(fitting_name).strip().lower()
            if key not in FITTING_K:
                raise ModelError(
                    f"edge {edge_id!r} has unknown fitting {fitting_name!r}; "
                    f"use one of {sorted(FITTING_K)}"
                )
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ModelError(
                    f"edge {edge_id!r} fitting {fitting_name!r} must be a "
                    "non-negative integer"
                )
            fittings[key] = count
        seen_edges.add(edge_id)
        edges.append(Edge(edge_id, source, target, length, material, fittings, roughness))

    incident_blower = [edge for edge in edges if blower_id in (edge.source, edge.target)]
    if len(incident_blower) != 1:
        raise ModelError("the blower must connect to exactly one edge")
    feed = incident_blower[0]
    if {feed.source, feed.target} != {blower_id, reservoir_id}:
        raise ModelError("the blower's only edge must connect it to the reservoir")
    if feed.source != blower_id:
        raise ModelError("the blower feed edge must run from the blower to the reservoir")

    distribution = [edge for edge in edges if edge.id != feed.id]
    adjacency: dict[str, list[tuple[Edge, str]]] = {node_id: [] for node_id in nodes}
    for edge in distribution:
        if blower_id in (edge.source, edge.target):
            raise ModelError("no edge other than the blower feed may touch the blower")
        adjacency[edge.source].append((edge, edge.target))
        adjacency[edge.target].append((edge, edge.source))

    # Traverse the distribution network from the reservoir, orienting every
    # edge away from it. Any cycle, disconnected component or second parent
    # makes the design invalid.
    children: dict[str, list[tuple[Edge, str]]] = {node_id: [] for node_id in nodes}
    visited: set[str] = {reservoir_id}
    queue = [reservoir_id]
    used_edges: set[str] = set()
    while queue:
        current = queue.pop(0)
        for edge, neighbour in adjacency.get(current, []):
            if edge.id in used_edges:
                continue
            if neighbour in visited:
                raise ModelError(f"cycle detected at edge {edge.id!r}")
            used_edges.add(edge.id)
            visited.add(neighbour)
            children[current].append((edge, neighbour))
            queue.append(neighbour)

    expected = set(nodes) - {blower_id}
    if visited != expected:
        missing = sorted(expected - visited)
        raise ModelError(f"network is disconnected; unreachable nodes: {missing}")
    if len(used_edges) != len(distribution):
        raise ModelError("network contains an edge that cannot be oriented from the reservoir")

    for node in nodes.values():
        if node.kind == "chest" and children[node.id]:
            raise ModelError(f"chest {node.id!r} must be a leaf")
        if node.kind == "junction" and not children[node.id]:
            raise ModelError(f"junction {node.id!r} has no downstream chests")

    total_demand = sum(node.demand_lps for node in nodes.values() if node.kind == "chest")
    if total_demand <= 0:
        raise ModelError("at least one chest must have positive demand")

    order: list[str] = []
    stack = [(reservoir_id, False)]
    while stack:
        node_id, done = stack.pop()
        if done:
            order.append(node_id)
            continue
        stack.append((node_id, True))
        for _, child in children[node_id]:
            stack.append((child, False))

    return Problem(
        name=name,
        nominal_pressure_mmh2o=nominal,
        allowed_droop_fraction=droop,
        max_velocity_mps=max_velocity,
        leakage_fraction=leakage,
        temperature_c=temperature,
        blower_curve=curve,
        supply_margin_fraction=margin,
        reservoir_volume_l=volume,
        reservoir_usable_fraction=usable,
        reservoir_response_s=response,
        catalog=catalog,
        nodes=nodes,
        edges=edges,
        feed=feed,
        children=children,
        order=order,
        blower_id=blower_id,
        reservoir_id=reservoir_id,
        total_demand_lps=total_demand,
        raw=root,
    )


def load_problem_file(path: str) -> Problem:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        raise ModelError(f"input file not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise ModelError(f"input is not valid JSON: {exc}") from None
    return load_problem(data)
