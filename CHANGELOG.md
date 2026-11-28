# Changelog

## 1.0.0 — 2026-11-28

Initial release.

- Strict JSON schema for one organ wind system: blower curve, reservoir,
  diameter catalogue, chest demand tree.
- Steady-state Darcy-Weisbach hydraulics with Swamee-Jain friction, material
  roughness and fitting losses.
- Exact Pareto dynamic program for minimum-cost diameter selection under a
  common droop budget and per-trunk velocity limit.
- Feed sizing against the blower curve with a supply margin.
- Reservoir transient check.
- Text plan and JSON report with embedded input.
- Independent verifier that re-derives and audits the report.
- 39 tests, exhaustive optimality oracle, demo, CI.
