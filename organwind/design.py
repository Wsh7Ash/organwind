"""Minimum-cost trunk sizing for a tree-shaped organ wind system.

The design problem: each distribution trunk must be given one diameter from a
catalogue. Flows follow from chest demand and leakage. Losses follow from the
hydraulics. The reservoir sets a common pressure, so the binding constraint is
the worst root-to-chest path loss. The optimiser is an exact Pareto dynamic
program over the tree: for every subtree it keeps the non-dominated
(cost, worst-loss) pairs, then the reservoir picks the cheapest pair inside the
allowed droop. The feed trunk is sized separately against the blower curve.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .hydraulics import trunk_loss
from .model import Edge, ModelError, Problem

FRONTIER_CAP = 512
TOL = 1e-9


@dataclass
class Assignment:
    id: str
    source: str
    target: str
    role: str
    catalog_id: str
    diameter_mm: float
    flow_lps: float
    velocity_mps: float
    loss_mmh2o: float
    cost: float


@dataclass
class Check:
    id: str
    ok: bool
    detail: str


@dataclass
class Plan:
    status: str
    reason: str | None
    total_cost: float | None
    total_demand_lps: float
    blower_flow_lps: float
    allowed_droop_mmh2o: float
    max_path_loss_mmh2o: float | None
    blower_required_mmh2o: float | None
    blower_available_mmh2o: float | None
    reservoir_usable_l: float
    reservoir_need_l: float
    edges: list[Assignment] = field(default_factory=list)
    chests: dict[str, float] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)


@dataclass
class _Point:
    cost: float
    loss: float
    choice: dict[str, str]


def _subtree_demands(problem: Problem) -> dict[str, float]:
    demand = {node_id: problem.nodes[node_id].demand_lps for node_id in problem.nodes}
    for node_id in problem.order:
        for _, child in problem.children[node_id]:
            demand[node_id] += demand[child]
    return demand


def _edge_flow(problem: Problem, downstream_demand_lps: float) -> float:
    return downstream_demand_lps * (1.0 + problem.leakage_fraction)


def _evaluate_edge(
    problem: Problem, edge: Edge, flow_lps: float, item
) -> tuple[float, float, float] | None:
    """Return (loss, velocity, cost) or None when the diameter is too fast."""
    try:
        result = trunk_loss(
            flow_lps=flow_lps,
            diameter_mm=item.diameter_mm,
            length_m=edge.length_m,
            material=edge.material,
            fittings=edge.fittings,
            temperature_c=problem.temperature_c,
            roughness_override=edge.roughness_override,
        )
    except ValueError as exc:
        raise ModelError(f"edge {edge.id!r}: {exc}") from None
    if result["velocity_mps"] > problem.max_velocity_mps + TOL:
        return None
    return result["loss_mmh2o"], result["velocity_mps"], edge.length_m * item.cost_per_m


def _pareto(points: list[_Point]) -> list[_Point]:
    """Drop points dominated on both cost and worst path loss."""
    ordered = sorted(points, key=lambda point: (point.cost, point.loss))
    frontier: list[_Point] = []
    best_loss = math.inf
    for point in ordered:
        if point.loss < best_loss - 1e-12:
            frontier.append(point)
            best_loss = point.loss
    return frontier


def _design_distribution(
    problem: Problem, demand: dict[str, float]
) -> tuple[list[_Point], bool]:
    """Pareto frontier at the reservoir: (cost, worst loss below that node)."""
    cache: dict[str, list[_Point]] = {}
    truncated = False

    def visit(node_id: str) -> list[_Point]:
        nonlocal truncated
        if node_id in cache:
            return cache[node_id]
        if not problem.children[node_id]:
            cache[node_id] = [_Point(0.0, 0.0, {})]
            return cache[node_id]

        combined = [_Point(0.0, 0.0, {})]
        for edge, child in problem.children[node_id]:
            child_points = visit(child)
            if not child_points:
                cache[node_id] = []
                return []
            flow = _edge_flow(problem, demand[child])
            options: list[_Point] = []
            for item in problem.catalog:
                evaluated = _evaluate_edge(problem, edge, flow, item)
                if evaluated is None:
                    continue
                loss, _, cost = evaluated
                for child_point in child_points:
                    options.append(
                        _Point(
                            cost + child_point.cost,
                            loss + child_point.loss,
                            {edge.id: item.id, **child_point.choice},
                        )
                    )
            if not options:
                cache[node_id] = []
                return []

            merged: list[_Point] = []
            for left in combined:
                for right in options:
                    merged.append(
                        _Point(
                            left.cost + right.cost,
                            max(left.loss, right.loss),
                            {**left.choice, **right.choice},
                        )
                    )
            combined = _pareto(merged)
            if len(combined) > FRONTIER_CAP:
                truncated = True
                lowest_loss = min(combined, key=lambda point: point.loss)
                combined = _pareto(combined[: FRONTIER_CAP - 1] + [lowest_loss])
        cache[node_id] = combined
        return combined

    return visit(problem.reservoir_id), truncated


def blower_pressure_at(curve: list[tuple[float, float]], flow_lps: float) -> float | None:
    if flow_lps < -TOL or flow_lps > curve[-1][0] + TOL:
        return None
    for (flow0, pressure0), (flow1, pressure1) in zip(curve, curve[1:]):
        if flow_lps <= flow1 + TOL:
            if flow1 == flow0:
                return pressure1
            ratio = (flow_lps - flow0) / (flow1 - flow0)
            return pressure0 + (pressure1 - pressure0) * ratio
    return curve[-1][1]


def _feed_choice(problem: Problem) -> tuple[Assignment | None, float | None, str | None]:
    """Pick the cheapest feed diameter the blower can support."""
    flow = problem.blower_flow_lps
    available = blower_pressure_at(problem.blower_curve, flow)
    candidates: list[tuple[float, float, object, float, float]] = []
    fallback: tuple[float, float, object, float] | None = None

    for item in problem.catalog:
        evaluated = _evaluate_edge(problem, problem.feed, flow, item)
        if evaluated is None:
            continue
        loss, velocity, cost = evaluated
        required = problem.nominal_pressure_mmh2o + loss
        target = required * (1.0 + problem.supply_margin_fraction)
        if available is not None and available + TOL >= target:
            candidates.append((cost, loss, item, velocity, required))
        if fallback is None:
            fallback = (cost, loss, item, velocity)

    if candidates:
        cost, loss, item, velocity, required = min(
            candidates, key=lambda entry: (entry[0], entry[1])
        )
        assignment = Assignment(
            id=problem.feed.id,
            source=problem.feed.source,
            target=problem.feed.target,
            role="feed",
            catalog_id=item.id,
            diameter_mm=item.diameter_mm,
            flow_lps=flow,
            velocity_mps=velocity,
            loss_mmh2o=loss,
            cost=cost,
        )
        return assignment, required, None

    if available is None:
        return (
            None,
            None,
            f"blower curve ends at {problem.blower_curve[-1][0]:.1f} L/s "
            f"but {flow:.1f} L/s is required",
        )
    if fallback is None:
        return (
            None,
            None,
            f"no feed diameter keeps velocity at or below "
            f"{problem.max_velocity_mps:.1f} m/s at {flow:.1f} L/s",
        )
    _, loss, _, _ = fallback
    required = problem.nominal_pressure_mmh2o + loss
    target = required * (1.0 + problem.supply_margin_fraction)
    return (
        None,
        required,
        f"blower delivers {available:.2f} mm H2O at {flow:.1f} L/s but "
        f"{target:.2f} mm H2O is required",
    )


def solve(problem: Problem) -> Plan:
    demand = _subtree_demands(problem)
    flow = problem.blower_flow_lps
    allowed = problem.allowed_droop
    usable_volume = problem.reservoir_volume_l * problem.reservoir_usable_fraction
    need_volume = flow * problem.reservoir_response_s

    points, truncated = _design_distribution(problem, demand)
    feed_assignment, blower_required, feed_error = _feed_choice(problem)

    allowed_tol = allowed + TOL
    feasible_points = [point for point in points if point.loss <= allowed_tol]
    chosen: _Point | None = None
    if feasible_points:
        chosen = min(feasible_points, key=lambda point: (point.cost, point.loss))

    checks: list[Check] = []
    if not points:
        checks.append(
            Check(
                "droop",
                False,
                f"no diameter assignment keeps velocity at or below "
                f"{problem.max_velocity_mps:.1f} m/s on every trunk",
            )
        )
    elif chosen is None:
        minimum = min(point.loss for point in points)
        checks.append(
            Check(
                "droop",
                False,
                f"minimum achievable worst-path loss {minimum:.3f} mm H2O "
                f"exceeds the allowed droop {allowed:.3f} mm H2O",
            )
        )
    else:
        checks.append(
            Check(
                "droop",
                True,
                f"worst path loss {chosen.loss:.3f} mm H2O within the allowed "
                f"{allowed:.3f} mm H2O",
            )
        )

    if feed_assignment is not None:
        available = blower_pressure_at(problem.blower_curve, flow)
        target = (blower_required or 0.0) * (1.0 + problem.supply_margin_fraction)
        checks.append(
            Check(
                "blower_pressure",
                True,
                f"blower delivers {available:.2f} mm H2O at {flow:.1f} L/s; "
                f"{target:.2f} mm H2O required including margin",
            )
        )
    else:
        checks.append(Check("blower_pressure", False, feed_error or "blower cannot supply the design"))

    checks.append(
        Check(
            "reservoir_transient",
            usable_volume + TOL >= need_volume,
            f"usable volume {usable_volume:.1f} L against a "
            f"{need_volume:.1f} L transient demand",
        )
    )

    assignments: list[Assignment] = []
    chest_pressures: dict[str, float] = {}
    max_path_loss: float | None = None

    if chosen is not None:
        path_loss: dict[str, float] = {problem.reservoir_id: 0.0}
        queue = [problem.reservoir_id]
        while queue:
            node_id = queue.pop(0)
            for edge, child in problem.children[node_id]:
                item_id = chosen.choice.get(edge.id)
                if item_id is None:
                    raise ModelError(f"internal error: no diameter chosen for {edge.id!r}")
                item = next(entry for entry in problem.catalog if entry.id == item_id)
                child_demand = demand[child]
                edge_flow = _edge_flow(problem, child_demand)
                evaluated = _evaluate_edge(problem, edge, edge_flow, item)
                if evaluated is None:
                    raise ModelError(f"internal error: chosen diameter fails on {edge.id!r}")
                loss, velocity, cost = evaluated
                assignments.append(
                    Assignment(
                        id=edge.id,
                        source=node_id,
                        target=child,
                        role="distribution",
                        catalog_id=item.id,
                        diameter_mm=item.diameter_mm,
                        flow_lps=edge_flow,
                        velocity_mps=velocity,
                        loss_mmh2o=loss,
                        cost=cost,
                    )
                )
                path_loss[child] = path_loss[node_id] + loss
                queue.append(child)

        for node in problem.nodes.values():
            if node.kind == "chest":
                chest_pressures[node.id] = (
                    problem.nominal_pressure_mmh2o - path_loss[node.id]
                )
        max_path_loss = max(path_loss[node.id] for node in problem.nodes.values() if node.kind == "chest")

    if feed_assignment is not None:
        assignments.insert(0, feed_assignment)

    total_cost = sum(edge.cost for edge in assignments) if assignments else None
    velocity_ok = all(
        edge.velocity_mps <= problem.max_velocity_mps + TOL for edge in assignments
    )
    checks.append(
        Check(
            "velocity",
            velocity_ok,
            f"highest velocity "
            f"{max((edge.velocity_mps for edge in assignments), default=0.0):.2f} m/s "
            f"against the {problem.max_velocity_mps:.2f} m/s limit",
        )
    )

    all_ok = all(check.ok for check in checks)
    if all_ok and chosen is not None and feed_assignment is not None:
        status = "feasible" if truncated else "optimal"
        reason = (
            "search frontier truncated; result is the best design found"
            if truncated
            else None
        )
    else:
        status = "infeasible"
        failures = [check.detail for check in checks if not check.ok]
        reason = failures[0] if failures else "no feasible design"

    return Plan(
        status=status,
        reason=reason,
        total_cost=total_cost,
        total_demand_lps=problem.total_demand_lps,
        blower_flow_lps=flow,
        allowed_droop_mmh2o=allowed,
        max_path_loss_mmh2o=max_path_loss,
        blower_required_mmh2o=blower_required,
        blower_available_mmh2o=blower_pressure_at(problem.blower_curve, flow),
        reservoir_usable_l=usable_volume,
        reservoir_need_l=need_volume,
        edges=assignments,
        chests=chest_pressures,
        checks=checks,
    )


def verify(problem: Problem, plan_data: dict) -> list[str]:
    """Re-derive the design from the embedded input and audit the report."""
    errors: list[str] = []
    expected = solve(problem)

    if plan_data.get("status") != expected.status:
        errors.append(
            f"status is {plan_data.get('status')!r}, re-derived {expected.status!r}"
        )
    if plan_data.get("reason") != expected.reason:
        errors.append("reason does not match the re-derived design")

    if (plan_data.get("total_cost") is None) != (expected.total_cost is None):
        errors.append("total cost presence does not match the re-derived design")
    elif expected.total_cost is not None:
        try:
            reported_cost = float(plan_data.get("total_cost"))
        except (TypeError, ValueError):
            errors.append("total_cost is not a number")
        else:
            if abs(reported_cost - expected.total_cost) > 1e-6:
                errors.append(
                    f"total cost {reported_cost:.6f} does not match "
                    f"{expected.total_cost:.6f}"
                )

    reported_edges = plan_data.get("edges")
    if not isinstance(reported_edges, list):
        errors.append("plan.edges must be a list")
        reported_edges = []
    by_id: dict[str, dict] = {}
    for entry in reported_edges:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            errors.append("plan.edges contains a malformed entry")
            continue
        by_id[entry["id"]] = entry

    expected_edges = {edge.id: edge for edge in expected.edges}
    if set(by_id) != set(expected_edges):
        errors.append(
            f"edge set differs: report {sorted(by_id)} vs re-derived "
            f"{sorted(expected_edges)}"
        )
    for edge_id, planned in expected_edges.items():
        reported = by_id.get(edge_id)
        if reported is None:
            continue
        try:
            diameter = float(reported.get("diameter_mm"))
            flow = float(reported.get("flow_lps"))
            loss = float(reported.get("loss_mmh2o"))
            velocity = float(reported.get("velocity_mps"))
        except (TypeError, ValueError):
            errors.append(f"edge {edge_id!r} has a non-numeric field")
            continue
        if abs(diameter - planned.diameter_mm) > 1e-9:
            errors.append(
                f"edge {edge_id!r} diameter {diameter} does not match the "
                f"re-derived {planned.diameter_mm}"
            )
            continue
        if abs(flow - planned.flow_lps) > 1e-6:
            errors.append(f"edge {edge_id!r} flow {flow} does not match {planned.flow_lps}")
        if abs(loss - planned.loss_mmh2o) > 1e-6:
            errors.append(f"edge {edge_id!r} loss {loss} does not match {planned.loss_mmh2o}")
        if abs(velocity - planned.velocity_mps) > 1e-6:
            errors.append(
                f"edge {edge_id!r} velocity {velocity} does not match "
                f"{planned.velocity_mps}"
            )
        if velocity > problem.max_velocity_mps + TOL:
            errors.append(
                f"edge {edge_id!r} velocity {velocity:.3f} exceeds the limit "
                f"{problem.max_velocity_mps}"
            )
        edge = next(edge for edge in problem.edges if edge.id == edge_id)
        item = next(item for item in problem.catalog if item.id == planned.catalog_id)
        expected_cost = edge.length_m * item.cost_per_m
        try:
            reported_cost = float(reported.get("cost"))
        except (TypeError, ValueError):
            errors.append(f"edge {edge_id!r} cost is not a number")
        else:
            if abs(reported_cost - expected_cost) > 1e-6:
                errors.append(
                    f"edge {edge_id!r} cost {reported_cost} does not match "
                    f"{expected_cost}"
                )

    reported_checks = plan_data.get("checks")
    if not isinstance(reported_checks, list):
        errors.append("plan.checks must be a list")
        reported_checks = []
    reported_check_map = {
        entry.get("id"): entry for entry in reported_checks if isinstance(entry, dict)
    }
    for check in expected.checks:
        entry = reported_check_map.get(check.id)
        if entry is None:
            errors.append(f"check {check.id!r} is missing")
        elif bool(entry.get("ok")) != check.ok:
            errors.append(f"check {check.id!r} reports ok={entry.get('ok')} but re-derives {check.ok}")

    if expected.status != "infeasible":
        for check in expected.checks:
            if not check.ok:
                errors.append(f"published design fails its own check {check.id!r}")
        if expected.max_path_loss_mmh2o is not None:
            if expected.max_path_loss_mmh2o > problem.allowed_droop + 1e-6:
                errors.append("worst path loss exceeds the allowed droop")
        for chest_id, pressure in expected.chests.items():
            if pressure < problem.nominal_pressure_mmh2o - problem.allowed_droop - 1e-6:
                errors.append(f"chest {chest_id!r} pressure {pressure:.3f} is below the allowed minimum")

    return errors
