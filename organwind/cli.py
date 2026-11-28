"""Command-line interface for organwind."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile

from .design import solve, verify
from .model import ModelError, load_problem, load_problem_file
from .report import (
    SCHEMA,
    VERSION,
    build_report,
    dump_json,
    load_json,
    render_text,
)

DEMO_INPUT = {
    "name": "chapel two-division organ",
    "wind": {
        "nominal_pressure_mmh2o": 90.0,
        "allowed_droop_fraction": 0.02,
        "max_velocity_mps": 8.0,
        "leakage_fraction": 0.05,
        "temperature_c": 20.0,
    },
    "blower": {
        "curve": [
            {"flow_lps": 0, "pressure_mmh2o": 150},
            {"flow_lps": 60, "pressure_mmh2o": 115},
            {"flow_lps": 120, "pressure_mmh2o": 40},
        ],
        "supply_margin_fraction": 0.10,
    },
    "reservoir": {
        "volume_l": 300,
        "usable_fraction": 0.40,
        "response_seconds": 1.0,
    },
    "catalog": [
        {"id": "d50", "diameter_mm": 50, "cost_per_m": 4.0},
        {"id": "d63", "diameter_mm": 63, "cost_per_m": 6.0},
        {"id": "d80", "diameter_mm": 80, "cost_per_m": 9.0},
        {"id": "d100", "diameter_mm": 100, "cost_per_m": 14.0},
        {"id": "d125", "diameter_mm": 125, "cost_per_m": 22.0},
    ],
    "network": {
        "nodes": [
            {"id": "blower", "kind": "blower"},
            {"id": "reservoir", "kind": "reservoir"},
            {"id": "split", "kind": "junction"},
            {"id": "swell", "kind": "chest", "demand_lps": 16.0},
            {"id": "great", "kind": "chest", "demand_lps": 12.0},
            {"id": "pedal", "kind": "chest", "demand_lps": 6.0},
        ],
        "edges": [
            {
                "id": "feed",
                "from": "blower",
                "to": "reservoir",
                "length_m": 2.5,
                "material": "galvanised",
                "fittings": {"elbow": 2},
            },
            {
                "id": "main",
                "from": "reservoir",
                "to": "split",
                "length_m": 3.0,
                "material": "pvc",
                "fittings": {"tee": 1},
            },
            {
                "id": "run_swell",
                "from": "split",
                "to": "swell",
                "length_m": 5.0,
                "material": "pvc",
                "fittings": {"elbow": 2},
            },
            {
                "id": "run_great",
                "from": "split",
                "to": "great",
                "length_m": 4.0,
                "material": "pvc",
                "fittings": {"elbow": 2},
            },
            {
                "id": "run_pedal",
                "from": "reservoir",
                "to": "pedal",
                "length_m": 2.0,
                "material": "pvc",
                "fittings": {"elbow": 1},
            },
        ],
    },
}


def _design(args: argparse.Namespace) -> int:
    try:
        problem = load_problem_file(args.input)
        plan = solve(problem)
    except ModelError as exc:
        print(f"organwind: {exc}", file=sys.stderr)
        return 2

    report = build_report(problem, plan)
    print(render_text(report))
    if args.output:
        try:
            dump_json(report, args.output)
        except OSError as exc:
            print(f"organwind: cannot write {args.output}: {exc}", file=sys.stderr)
            return 2
        print(f"\nreport written to {args.output}")
    return 0 if plan.status != "infeasible" else 1


def _verify(args: argparse.Namespace) -> int:
    try:
        report = load_json(args.report)
    except (OSError, ValueError) as exc:
        print(f"organwind: cannot read report: {exc}", file=sys.stderr)
        return 2
    if not isinstance(report, dict) or report.get("schema") != SCHEMA:
        print(f"organwind: not an {SCHEMA} report", file=sys.stderr)
        return 2
    try:
        problem = load_problem(report.get("input"))
    except ModelError as exc:
        print(f"organwind: embedded input is invalid: {exc}", file=sys.stderr)
        return 2
    plan = report.get("plan")
    if not isinstance(plan, dict):
        print("organwind: report has no plan object", file=sys.stderr)
        return 2

    errors = verify(problem, plan)
    if errors:
        print(f"verify: FAIL ({len(errors)} problem(s))")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(
        f"verify: PASS - {len(plan.get('edges', []))} trunks, "
        f"{len(plan.get('chests', []))} chests, "
        f"status {plan.get('status')}"
    )
    return 0


def _demo(args: argparse.Namespace) -> int:
    with tempfile.TemporaryDirectory(prefix="organwind-demo-") as directory:
        input_path = os.path.join(directory, "organ.json")
        report_path = os.path.join(directory, "report.json")
        with open(input_path, "w", encoding="utf-8") as handle:
            dump_json(DEMO_INPUT, input_path)
        design_code = _design(
            argparse.Namespace(input=input_path, output=report_path)
        )
        if design_code != 0:
            print("demo: design failed", file=sys.stderr)
            return 1
        verdict = _verify(argparse.Namespace(report=report_path))
        if verdict != 0:
            print("demo: verification failed", file=sys.stderr)
            return 1

        report = load_json(report_path)
        plan = report["plan"]
        if plan["status"] != "optimal":
            print(f"demo: expected optimal, got {plan['status']}", file=sys.stderr)
            return 1
        if not all(check["ok"] for check in plan["checks"]):
            print("demo: a design check failed", file=sys.stderr)
            return 1
        if not plan["edges"] or not plan["chests"]:
            print("demo: empty design", file=sys.stderr)
            return 1
        print(
            f"demo: all checks passed "
            f"({len(plan['edges'])} trunks, cost {plan['total_cost']:.2f}, "
            f"worst droop {plan['max_path_loss_mmh2o']:.2f} mm H2O)"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="organwind",
        description=(
            "Size organ wind trunks from a blower curve, reservoir, chest "
            "demands and a diameter catalogue."
        ),
    )
    parser.add_argument("--version", action="version", version=f"organwind {VERSION}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    design = subparsers.add_parser("design", help="size the trunks for one organ")
    design.add_argument("input", help="input JSON file")
    design.add_argument("-o", "--output", help="write the JSON report here")
    design.set_defaults(func=_design)

    verify_parser = subparsers.add_parser(
        "verify", help="re-derive and audit a saved report"
    )
    verify_parser.add_argument("report", help="report JSON produced by design")
    verify_parser.set_defaults(func=_verify)

    demo_parser = subparsers.add_parser("demo", help="run the built-in self-check")
    demo_parser.set_defaults(func=_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
