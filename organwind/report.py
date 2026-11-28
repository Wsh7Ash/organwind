"""JSON report construction and text rendering for organwind."""

from __future__ import annotations

import json

from .design import Plan
from .model import Problem

VERSION = "1.0.0"
SCHEMA = "organwind/report/v1"


def plan_to_dict(plan: Plan) -> dict:
    return {
        "status": plan.status,
        "reason": plan.reason,
        "total_cost": plan.total_cost,
        "total_demand_lps": plan.total_demand_lps,
        "blower_flow_lps": plan.blower_flow_lps,
        "allowed_droop_mmh2o": plan.allowed_droop_mmh2o,
        "max_path_loss_mmh2o": plan.max_path_loss_mmh2o,
        "blower_required_mmh2o": plan.blower_required_mmh2o,
        "blower_available_mmh2o": plan.blower_available_mmh2o,
        "reservoir_usable_l": plan.reservoir_usable_l,
        "reservoir_need_l": plan.reservoir_need_l,
        "edges": [
            {
                "id": edge.id,
                "from": edge.source,
                "to": edge.target,
                "role": edge.role,
                "catalog_id": edge.catalog_id,
                "diameter_mm": edge.diameter_mm,
                "flow_lps": edge.flow_lps,
                "velocity_mps": edge.velocity_mps,
                "loss_mmh2o": edge.loss_mmh2o,
                "cost": edge.cost,
            }
            for edge in plan.edges
        ],
        "chests": [
            {"id": chest_id, "pressure_mmh2o": pressure}
            for chest_id, pressure in sorted(plan.chests.items())
        ],
        "checks": [
            {"id": check.id, "ok": check.ok, "detail": check.detail}
            for check in plan.checks
        ],
    }


def build_report(problem: Problem, plan: Plan) -> dict:
    return {
        "schema": SCHEMA,
        "generator": f"organwind {VERSION}",
        "input": problem.raw,
        "plan": plan_to_dict(plan),
    }


def dump_json(report: dict, path: str | None = None) -> str:
    text = json.dumps(report, indent=2, sort_keys=False) + "\n"
    if path:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    return text


def load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def render_text(report: dict) -> str:
    plan = report["plan"]
    source = report["input"]
    name = source.get("name", "unnamed organ")
    lines = [
        f"organwind {VERSION} - {name}",
        f"status: {plan['status']}",
    ]
    if plan.get("reason"):
        lines.append(f"reason: {plan['reason']}")
    lines.append(
        f"demand: {plan['total_demand_lps']:.1f} L/s "
        f"(blower flow {plan['blower_flow_lps']:.1f} L/s)"
    )
    lines.append(
        f"droop allowed: {plan['allowed_droop_mmh2o']:.2f} mm H2O; "
        f"worst path loss: "
        + (
            f"{plan['max_path_loss_mmh2o']:.2f} mm H2O"
            if plan.get("max_path_loss_mmh2o") is not None
            else "n/a"
        )
    )
    if plan.get("total_cost") is not None:
        lines.append(f"total trunk cost: {plan['total_cost']:.2f} cost units")
    if plan.get("blower_available_mmh2o") is not None:
        lines.append(
            f"blower at {plan['blower_flow_lps']:.1f} L/s: "
            f"{plan['blower_available_mmh2o']:.2f} mm H2O available, "
            f"{plan['blower_required_mmh2o'] or 0.0:.2f} mm H2O required"
        )
    lines.append(
        f"reservoir: {plan['reservoir_usable_l']:.1f} L usable, "
        f"{plan['reservoir_need_l']:.1f} L transient demand"
    )

    if plan["edges"]:
        lines.append("")
        lines.append("Trunks")
        for edge in plan["edges"]:
            lines.append(
                f"  {edge['id']:<14} {edge['from']} -> {edge['to']:<12} "
                f"{edge['diameter_mm']:>6.0f} mm  "
                f"{edge['flow_lps']:>6.1f} L/s  "
                f"{edge['velocity_mps']:>5.2f} m/s  "
                f"loss {edge['loss_mmh2o']:>6.2f} mm  "
                f"cost {edge['cost']:>7.2f}"
            )

    if plan["chests"]:
        lines.append("")
        lines.append("Chests")
        for chest in plan["chests"]:
            lines.append(
                f"  {chest['id']:<14} {chest['pressure_mmh2o']:>7.2f} mm H2O"
            )

    lines.append("")
    lines.append("Checks")
    for check in plan["checks"]:
        lines.append(
            f"  {'PASS' if check['ok'] else 'FAIL'} {check['id']}: {check['detail']}"
        )
    return "\n".join(lines)
