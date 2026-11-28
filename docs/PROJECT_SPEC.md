# Project specification — organwind

## 1. Vision

Make the wind system of a pipe organ a designed, costed and verifiable
calculation rather than a rule-of-thumb exercise. A builder should be able to
state the blower, the reservoir, the chest demands and the available trunk
sizes, and receive the cheapest layout that holds pressure everywhere, with a
certificate that another person can re-derive.

## 2. Target audience

Organ builders and technicians; project committees commissioning an instrument;
conservation workshops; self-builders; teachers of low-pressure air systems.

## 3. Problem statement

Wind trunk sizing couples every part of the system. Each trunk's loss depends on
its flow, which is the sum of the demand below it. A larger main reduces the
loss available to every branch; a smaller branch may be acceptable if the main
is generous. Choosing each trunk independently either oversizes the system or
fails the pressure budget at the farthest chest. Builders also need to know
whether the blower can supply the resulting flow at the required pressure and
whether the reservoir can carry the transient before the blower responds.

## 4. Existing alternatives

- **Rohlfs Pipe Scale Calculator** — per-pipe scale, flue area, wind velocity,
  volume flow and Ising number.
- **Hauptwerk Custom Organ Design Module** — a wind model for virtual organs,
  with division reservoir size and damping.
- **Chalmers / GOArt wind-system research** — measurement and numerical
  simulation of real wind systems, including reservoir resonance.
- **Mechanical Music Digest trunk tables** — equivalent pipe sizes for feeder
  trunks at equal pressure loss.
- **FIRGELLI bellows calculator** — average delivery of paired feeder bellows.
- **Organ-building guidance (APOBA, IOA papers)** — recommended trunk sizes and
  design practice.
- **Spreadsheets and hand calculations** — the common practice.

## 5. Competitive differentiation

The surveyed tools either calculate one pipe, simulate a virtual instrument,
measure an existing system, or state a rule of thumb. `organwind` solves the
system-level inverse problem: choose one diameter per trunk from a commercial
catalogue, subject to a common droop budget and per-trunk velocity limit,
minimising material cost, and then check the blower and reservoir. It reports
`optimal` only when the tree search is exhaustive, and its verifier re-derives
every number from the embedded input.

## 6. Core functionality

1. Strict JSON schema and tree validation.
2. Subtree demand aggregation with leakage.
3. Darcy-Weisbach and fitting losses.
4. Exact Pareto dynamic programming for diameter selection.
5. Blower operating-point check with supply margin.
6. Reservoir transient check.
7. Text and JSON reports with embedded input.
8. Independent verifier.
9. Built-in demo and test suite.

## 7. Technical architecture

- `model.py` — parsing, bounds, graph checks, orientation, post-order.
- `hydraulics.py` — air properties, Swamee-Jain friction, local losses.
- `design.py` — frontier per subtree, selection, feed sizing, checks, verify.
- `report.py` — serialisation and text.
- `cli.py` — `design`, `verify`, `demo`.

## 8. Main components

| Component | Responsibility |
|---|---|
| `Problem` | Validated immutable design input, tree and feeds |
| `trunk_loss` | One-segment steady pressure loss |
| `_design_distribution` | Pareto frontier of (cost, worst path loss) |
| `_feed_choice` | Cheapest feed the blower can support |
| `solve` | Assemble assignment, checks and status |
| `verify` | Re-derive and audit a report |
| `render_text` | Human-readable plan |

## 9. Data flow

JSON → validation → oriented tree → subtree demand → per-edge candidate losses
→ Pareto combination → cheapest feasible point → feed selection → blower and
reservoir checks → report → verifier reloads the embedded input and repeats the
calculation.

## 10. Dependencies

Python 3.11+ standard library only. `unittest` for tests. GitHub Actions for CI.

## 11. Security considerations

Input is untrusted JSON. Sizes are bounded; the graph must be a tree; the
frontier is capped; the search is deterministic. No network, no subprocess, no
credentials, no file writes except the requested report. Reports embed only the
input the user supplied. See `SECURITY.md`.

## 12. User workflows

- **New design:** write the input, run `design`, inspect the trunk table and
  checks, adjust the catalogue or limits, repeat.
- **Review:** receive a report, run `verify`, read the checks and the worst
  chest.
- **Teaching:** run the demo, then change a diameter and watch the verifier
  reject the edited report.

## 13. Testing strategy

Unit tests for air properties, friction regimes, roughness, fittings and loss
monotonicity; schema tests for every rejection path; solver tests for optimality
against an exhaustive oracle, determinism, blower insufficiency, reservoir
undersizing, droop infeasibility and velocity limits; verifier tests for edited
diameter, loss, cost and status; CLI and demo tests.

## 14. Definition of done

- 39 tests pass.
- `compileall` passes.
- Demo prints `demo: all checks passed`.
- Example design is `optimal`, all four checks pass, and `verify` returns PASS.
- Documentation matches observed output.
- Repository contains no secrets, caches or generated reports.

## 15. Known limitations

Steady-state 1D model; fixed demand at design pressure; tree only; one blower
and reservoir; uniform droop; abstract material cost; simple reservoir
transient; conventional roughness and fitting values; not a safety
certification.

## 16. Future development opportunities

Parallel/looped networks; pressure-dependent demand; per-chest budgets; acoustic
resonance checks; manufacturer data import; fitting and labour cost; multiple
reservoirs; comparison of blower candidates.
