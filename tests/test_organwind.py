from __future__ import annotations

import copy
import itertools
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

from organwind import cli
from organwind.design import blower_pressure_at, solve, verify
from organwind.hydraulics import friction_factor, roughness_mm, trunk_loss
from organwind.model import ModelError, load_problem
from organwind.report import build_report, render_text


def base_input() -> dict:
    return {
        "name": "test organ",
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


def with_change(change) -> dict:
    data = copy.deepcopy(base_input())
    change(data)
    return data


def oracle_min_cost(data: dict) -> float | None:
    """Independent exhaustive search over every diameter assignment."""
    problem = load_problem(data)
    demand = {
        node_id: problem.nodes[node_id].demand_lps for node_id in problem.nodes
    }
    for node_id in problem.order:
        for _, child in problem.children[node_id]:
            demand[node_id] += demand[child]
    leakage = 1.0 + problem.leakage_fraction

    oriented = []
    parent = {problem.reservoir_id: None}
    queue = [problem.reservoir_id]
    while queue:
        node_id = queue.pop(0)
        for edge, child in problem.children[node_id]:
            oriented.append((edge, node_id, child, demand[child] * leakage))
            parent[child] = node_id
            queue.append(child)

    edge_ids = [problem.feed.id] + [edge.id for edge, _, _, _ in oriented]
    catalog_ids = [item.id for item in problem.catalog]
    items = {item.id: item for item in problem.catalog}
    best: float | None = None

    for combination in itertools.product(catalog_ids, repeat=len(edge_ids)):
        choice = dict(zip(edge_ids, combination))
        feed_item = items[choice[problem.feed.id]]
        flow = problem.total_demand_lps * leakage
        feed = trunk_loss(
            flow,
            feed_item.diameter_mm,
            problem.feed.length_m,
            problem.feed.material,
            problem.feed.fittings,
            problem.temperature_c,
            problem.feed.roughness_override,
        )
        if feed["velocity_mps"] > problem.max_velocity_mps + 1e-12:
            continue
        available = blower_pressure_at(problem.blower_curve, flow)
        required = problem.nominal_pressure_mmh2o + feed["loss_mmh2o"]
        if available is None or available + 1e-12 < required * (
            1.0 + problem.supply_margin_fraction
        ):
            continue

        path = {problem.reservoir_id: 0.0}
        cost = problem.feed.length_m * feed_item.cost_per_m
        feasible = True
        for edge, source, child, edge_flow in oriented:
            item = items[choice[edge.id]]
            result = trunk_loss(
                edge_flow,
                item.diameter_mm,
                edge.length_m,
                edge.material,
                edge.fittings,
                problem.temperature_c,
                edge.roughness_override,
            )
            if result["velocity_mps"] > problem.max_velocity_mps + 1e-12:
                feasible = False
                break
            path[child] = path[source] + result["loss_mmh2o"]
            cost += edge.length_m * item.cost_per_m
        if not feasible:
            continue
        chest_losses = [
            path[node.id] for node in problem.nodes.values() if node.kind == "chest"
        ]
        if max(chest_losses) > problem.allowed_droop + 1e-9:
            continue
        usable = problem.reservoir_volume_l * problem.reservoir_usable_fraction
        if usable + 1e-12 < flow * problem.reservoir_response_s:
            continue
        if best is None or cost < best:
            best = cost
    return best


class HydraulicsTests(unittest.TestCase):
    def test_roughness_table_and_override(self):
        self.assertAlmostEqual(roughness_mm("pvc"), 0.007)
        self.assertAlmostEqual(roughness_mm("galvanised"), 0.15)
        self.assertAlmostEqual(roughness_mm("pvc", 1.25), 1.25)

    def test_unknown_material_rejected(self):
        with self.assertRaises(ValueError):
            roughness_mm("unobtainium")

    def test_friction_factor_regimes(self):
        laminar = friction_factor(1000.0, 0.0)
        turbulent = friction_factor(50000.0, 0.0001)
        self.assertAlmostEqual(laminar, 0.064)
        self.assertGreater(turbulent, 0.0)
        self.assertLess(turbulent, laminar)

    def test_zero_flow_has_no_loss(self):
        result = trunk_loss(0.0, 100.0, 10.0, "pvc", {"elbow": 1})
        self.assertEqual(result["loss_mmh2o"], 0.0)
        self.assertEqual(result["velocity_mps"], 0.0)

    def test_loss_falls_with_diameter(self):
        small = trunk_loss(20.0, 63.0, 5.0, "pvc", {})
        large = trunk_loss(20.0, 100.0, 5.0, "pvc", {})
        self.assertGreater(small["loss_mmh2o"], large["loss_mmh2o"])
        self.assertGreater(small["velocity_mps"], large["velocity_mps"])

    def test_loss_rises_with_length(self):
        short = trunk_loss(20.0, 80.0, 2.0, "pvc", {})
        long = trunk_loss(20.0, 80.0, 20.0, "pvc", {})
        self.assertGreater(long["loss_mmh2o"], short["loss_mmh2o"])

    def test_fittings_add_loss(self):
        plain = trunk_loss(20.0, 80.0, 5.0, "pvc", {})
        fitted = trunk_loss(20.0, 80.0, 5.0, "pvc", {"elbow": 4, "valve": 1})
        self.assertGreater(fitted["loss_mmh2o"], plain["loss_mmh2o"])


class ModelTests(unittest.TestCase):
    def test_valid_input_loads(self):
        problem = load_problem(base_input())
        self.assertEqual(problem.blower_id, "blower")
        self.assertEqual(problem.reservoir_id, "reservoir")
        self.assertAlmostEqual(problem.total_demand_lps, 34.0)
        self.assertEqual(len(problem.edges), 5)
        self.assertEqual(problem.feed.id, "feed")

    def test_missing_blower_rejected(self):
        data = with_change(lambda d: d["network"]["nodes"].pop(0))
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_duplicate_node_rejected(self):
        data = with_change(
            lambda d: d["network"]["nodes"].append({"id": "swell", "kind": "junction"})
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_cycle_rejected(self):
        data = with_change(
            lambda d: d["network"]["edges"].append(
                {
                    "id": "loop",
                    "from": "swell",
                    "to": "great",
                    "length_m": 1.0,
                    "material": "pvc",
                }
            )
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_chest_must_be_leaf(self):
        data = with_change(
            lambda d: d["network"]["edges"].append(
                {
                    "id": "deep",
                    "from": "swell",
                    "to": "great",
                    "length_m": 1.0,
                    "material": "pvc",
                }
            )
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_disconnected_node_rejected(self):
        data = with_change(
            lambda d: d["network"]["nodes"].append(
                {"id": "ghost", "kind": "chest", "demand_lps": 1.0}
            )
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_unknown_material_rejected(self):
        data = with_change(
            lambda d: d["network"]["edges"][1].update({"material": "unobtainium"})
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_negative_demand_rejected(self):
        data = with_change(
            lambda d: d["network"]["nodes"][3].update({"demand_lps": -1})
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_duplicate_catalog_diameter_rejected(self):
        data = with_change(
            lambda d: d["catalog"].append(
                {"id": "d50b", "diameter_mm": 50, "cost_per_m": 1.0}
            )
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_blower_curve_must_start_at_zero(self):
        data = with_change(
            lambda d: d["blower"]["curve"].__setitem__(
                0, {"flow_lps": 5, "pressure_mmh2o": 150}
            )
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_blower_must_have_single_edge(self):
        data = with_change(
            lambda d: d["network"]["edges"].append(
                {
                    "id": "extra",
                    "from": "blower",
                    "to": "split",
                    "length_m": 1.0,
                    "material": "pvc",
                }
            )
        )
        with self.assertRaises(ModelError):
            load_problem(data)

    def test_chest_demand_required(self):
        data = with_change(
            lambda d: d["network"]["nodes"][3].update({"demand_lps": 0})
        )
        with self.assertRaises(ModelError):
            load_problem(data)


class SolverTests(unittest.TestCase):
    def test_demo_solves_optimal(self):
        plan = solve(load_problem(base_input()))
        self.assertEqual(plan.status, "optimal")
        self.assertIsNotNone(plan.total_cost)
        self.assertEqual(len(plan.edges), 5)
        self.assertEqual(set(plan.chests), {"swell", "great", "pedal"})

    def test_all_checks_pass(self):
        plan = solve(load_problem(base_input()))
        self.assertTrue(all(check.ok for check in plan.checks))
        self.assertEqual(
            {check.id for check in plan.checks},
            {"droop", "blower_pressure", "reservoir_transient", "velocity"},
        )

    def test_flows_include_leakage(self):
        plan = solve(load_problem(base_input()))
        self.assertAlmostEqual(plan.blower_flow_lps, 34.0 * 1.05)
        feed = next(edge for edge in plan.edges if edge.role == "feed")
        self.assertAlmostEqual(feed.flow_lps, 35.7)
        main = next(edge for edge in plan.edges if edge.id == "main")
        self.assertAlmostEqual(main.flow_lps, 28.0 * 1.05)
        swell = next(edge for edge in plan.edges if edge.id == "run_swell")
        self.assertAlmostEqual(swell.flow_lps, 16.0 * 1.05)

    def test_chest_pressures_within_droop(self):
        problem = load_problem(base_input())
        plan = solve(problem)
        for pressure in plan.chests.values():
            self.assertGreaterEqual(pressure, problem.nominal_pressure_mmh2o - problem.allowed_droop - 1e-9)
            self.assertLessEqual(pressure, problem.nominal_pressure_mmh2o)

    def test_cost_matches_exhaustive_search(self):
        data = base_input()
        plan = solve(load_problem(data))
        oracle = oracle_min_cost(data)
        self.assertIsNotNone(oracle)
        self.assertAlmostEqual(plan.total_cost, oracle, places=6)

    def test_deterministic(self):
        data = base_input()
        first = build_report(load_problem(data), solve(load_problem(data)))
        second = build_report(load_problem(data), solve(load_problem(data)))
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_velocity_limit_excludes_small_diameters(self):
        data = with_change(
            lambda d: d["wind"].update({"max_velocity_mps": 3.0})
        )
        plan = solve(load_problem(data))
        self.assertEqual(plan.status, "optimal")
        self.assertGreaterEqual(min(edge.diameter_mm for edge in plan.edges), 63.0)
        for edge in plan.edges:
            self.assertLessEqual(edge.velocity_mps, 3.0 + 1e-9)

    def test_droop_infeasible(self):
        data = with_change(
            lambda d: d["wind"].update({"allowed_droop_fraction": 0.001})
        )
        plan = solve(load_problem(data))
        self.assertEqual(plan.status, "infeasible")
        droop = next(check for check in plan.checks if check.id == "droop")
        self.assertFalse(droop.ok)
        self.assertIn("droop", droop.detail)

    def test_blower_insufficient(self):
        def weaken(data):
            data["blower"]["curve"] = [
                {"flow_lps": 0, "pressure_mmh2o": 20},
                {"flow_lps": 60, "pressure_mmh2o": 15},
                {"flow_lps": 120, "pressure_mmh2o": 5},
            ]

        plan = solve(load_problem(with_change(weaken)))
        self.assertEqual(plan.status, "infeasible")
        self.assertFalse(
            next(check for check in plan.checks if check.id == "blower_pressure").ok
        )

    def test_reservoir_too_small(self):
        def shrink(data):
            data["reservoir"]["volume_l"] = 10

        plan = solve(load_problem(with_change(shrink)))
        self.assertEqual(plan.status, "infeasible")
        self.assertFalse(
            next(
                check for check in plan.checks if check.id == "reservoir_transient"
            ).ok
        )

    def test_leakage_changes_flow(self):
        dry = solve(load_problem(base_input()))
        wet_data = with_change(lambda d: d["wind"].update({"leakage_fraction": 0.20}))
        wet = solve(load_problem(wet_data))
        self.assertGreater(wet.blower_flow_lps, dry.blower_flow_lps)
        self.assertAlmostEqual(wet.blower_flow_lps, 34.0 * 1.20)


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.problem = load_problem(base_input())
        self.plan = solve(self.problem)
        self.report = build_report(self.problem, self.plan)
        self.plan_dict = copy.deepcopy(self.report["plan"])

    def test_verify_passes(self):
        self.assertEqual(verify(self.problem, self.plan_dict), [])

    def test_verify_rejects_changed_diameter(self):
        edge = next(entry for entry in self.plan_dict["edges"] if entry["id"] == "main")
        edge["diameter_mm"] = 80.0
        self.assertTrue(verify(self.problem, self.plan_dict))

    def test_verify_rejects_changed_cost(self):
        self.plan_dict["total_cost"] = float(self.plan_dict["total_cost"]) + 1.0
        self.assertTrue(verify(self.problem, self.plan_dict))

    def test_verify_rejects_changed_status(self):
        self.plan_dict["status"] = "infeasible"
        self.assertTrue(verify(self.problem, self.plan_dict))

    def test_verify_rejects_changed_loss(self):
        edge = next(entry for entry in self.plan_dict["edges"] if entry["id"] == "feed")
        edge["loss_mmh2o"] = float(edge["loss_mmh2o"]) * 0.5
        self.assertTrue(verify(self.problem, self.plan_dict))


class ReportAndCliTests(unittest.TestCase):
    def test_text_report(self):
        report = build_report(load_problem(base_input()), solve(load_problem(base_input())))
        text = render_text(report)
        self.assertIn("organwind", text)
        self.assertIn("status: optimal", text)
        self.assertIn("PASS droop", text)
        self.assertIn("Trunks", text)

    def test_cli_design_and_verify(self):
        with tempfile.TemporaryDirectory() as directory:
            input_path = os.path.join(directory, "organ.json")
            report_path = os.path.join(directory, "report.json")
            with open(input_path, "w", encoding="utf-8") as handle:
                json.dump(base_input(), handle)
            quiet = StringIO()
            with redirect_stdout(quiet):
                self.assertEqual(
                    cli.main(["design", input_path, "-o", report_path]), 0
                )
                self.assertEqual(cli.main(["verify", report_path]), 0)
            self.assertTrue(os.path.exists(report_path))
            self.assertIn("verify: PASS", quiet.getvalue())

    def test_cli_rejects_bad_input(self):
        with tempfile.TemporaryDirectory() as directory:
            input_path = os.path.join(directory, "bad.json")
            with open(input_path, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            stderr = StringIO()
            from contextlib import redirect_stderr

            with redirect_stderr(stderr):
                self.assertEqual(cli.main(["design", input_path]), 2)
            self.assertIn("organwind:", stderr.getvalue())

    def test_demo(self):
        quiet = StringIO()
        with redirect_stdout(quiet):
            self.assertEqual(cli.main(["demo"]), 0)
        self.assertIn("demo: all checks passed", quiet.getvalue())


if __name__ == "__main__":
    unittest.main()
