# organwind

Minimum-cost wind trunk sizing for pipe organs.

`organwind` answers a design question an organ builder usually settles with
experience and a calculator: given the blower curve, the reservoir, the air
demand of every chest and a catalogue of commercial trunk sizes, which diameter
should each trunk be so that every chest keeps its pressure at the lowest
material cost?

The result is an exact, auditable design. Every report embeds its input, so the
`verify` command can re-derive the hydraulics and reject a report whose
diameters, losses, cost or status were edited.

## The problem

A pipe organ's wind system is a tree: blower to reservoir, reservoir to
division trunks, trunks to chests. Every trunk adds friction and fitting loss.
Too small, and the chest pressure sags under full demand, which shifts pitch and
unsteadies speech. Too large, and the builder wastes money and space. The
constraints are coupled: a generous main can buy back loss for every branch
below it, so choosing each trunk in isolation is not optimal.

`organwind` models the whole tree at once, enforces the pressure budget at every
chest and the velocity limit on every trunk, and returns the cheapest diameter
assignment that satisfies both.

## Who it is for

Organ builders, organ technicians, church and concert-hall project committees,
conservation workshops and self-builders who need to justify a wind layout
before cutting material. It is also a teaching aid for the hydraulics of
low-pressure air.

## What makes it different

Tools exist for individual pieces of the problem. A pipe-scale calculator gives
the flue area, wind velocity and flow of one pipe; Hauptwerk's CODM simulates
the wind behaviour of a virtual organ; the Chalmers work measures and simulates
real wind systems; published tables give equivalent pipe lengths. None of the
tools examined for this project takes a blower curve, a reservoir, a chest
demand tree, a diameter catalogue and a pressure budget and returns a
cost-minimal, verified trunk schedule. `organwind` does that.

## Features

- Strict input validation: one blower, one reservoir, a tree of trunks, bounded
  sizes, useful errors.
- Steady-state Darcy-Weisbach losses with Swamee-Jain friction, material
  roughness and fitting coefficients.
- Demand aggregation with a configurable leakage allowance.
- Exact Pareto dynamic program over the trunk tree: no greedy diameter choice.
- Discrete commercial catalogue, per-trunk velocity limit, common droop budget.
- Feed trunk sized against the blower curve with a supply margin.
- Reservoir transient check against the blower response time.
- Text plan plus JSON report with embedded input.
- `verify` re-solves the design and audits every reported diameter, flow, loss,
  cost, chest pressure and check.
- Exit codes: `0` feasible/optimal, `1` infeasible, `2` bad input.

## Observed output

For the included chapel example (34.0 L/s demand, 5 % leakage, 90 mm H2O,
1.80 mm allowed droop):

```text
organwind 1.0.0 - chapel two-division organ
status: optimal
demand: 34.0 L/s (blower flow 35.7 L/s)
droop allowed: 1.80 mm H2O; worst path loss: 1.54 mm H2O
total trunk cost: 202.50 cost units
blower at 35.7 L/s: 129.18 mm H2O available, 94.50 mm H2O required
reservoir: 120.0 L usable, 35.7 L transient demand

Trunks
  feed           blower -> reservoir        80 mm    35.7 L/s   7.10 m/s  loss   4.50 mm  cost   22.50
  main           reservoir -> split        125 mm    29.4 L/s   2.40 m/s  loss   0.75 mm  cost   66.00
  run_pedal      reservoir -> pedal         50 mm     6.3 L/s   3.21 m/s  loss   0.97 mm  cost    8.00
  run_swell      split -> swell            100 mm    16.8 L/s   2.14 m/s  loss   0.57 mm  cost   70.00
  run_great      split -> great             80 mm    12.6 L/s   2.51 m/s  loss   0.79 mm  cost   36.00

Chests
  great            88.46 mm H2O
  pedal            89.03 mm H2O
  swell            88.69 mm H2O

Checks
  PASS droop: worst path loss 1.536 mm H2O within the allowed 1.800 mm H2O
  PASS blower_pressure: blower delivers 129.18 mm H2O at 35.7 L/s; 103.95 mm H2O required including margin
  PASS reservoir_transient: usable volume 120.0 L against a 35.7 L transient demand
  PASS velocity: highest velocity 7.10 m/s against the 8.00 m/s limit
```

The small pedal run is deliberately cheap: it carries only 6.3 L/s, so 50 mm
keeps it inside both limits. The main needs 125 mm to stay inside the 1.80 mm
season-wide droop budget.

## Architecture

```text
organwind/
├── model.py        strict schema, tree validation, demand accounting
├── hydraulics.py   air properties, friction factor, trunk loss
├── design.py       Pareto DP, blower/reservoir checks, verifier
├── report.py       JSON report and text rendering
└── cli.py          design / verify / demo
```

Data flow: JSON → validated `Problem` → subtree demands → Pareto frontier per
subtree → cheapest point inside the droop budget → feed selection against the
blower curve → reservoir check → report → independent re-derivation in
`verify`.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the equations and the
dynamic program.

## Requirements

Python 3.11 or newer. Standard library only.

## Installation

```bash
git clone https://github.com/Wsh7Ash/organwind.git
cd organwind
```

No package installation is required. Run from the repository root.

## Quick start

```bash
python -m organwind design examples/chapel.json -o report.json
python -m organwind verify report.json
python -m organwind demo
```

## Usage

Design a system and write a report:

```bash
python -m organwind design my-organ.json -o my-organ-report.json
```

Verify a report another machine produced:

```bash
python -m organwind verify my-organ-report.json
```

`design` prints the full text plan. `verify` checks the embedded input,
re-derives the optimum, recomputes every loss and cost, and confirms every
check. The full input schema is in [`docs/USAGE.md`](docs/USAGE.md).

## Configuration

The input has five parts: `wind` limits, a `blower` curve, a `reservoir`, a
diameter `catalog`, and a `network` of nodes and trunks. Every distribution
trunk must be reachable from the reservoir; chests must be leaves. See
[`docs/USAGE.md`](docs/USAGE.md) for every field, defaults and error behaviour.

## Testing

```bash
python -m unittest discover -s tests -v
python -m compileall -q organwind
bash scripts/demo.sh
```

The suite includes an exhaustive diameter search that independently reproduces
the optimiser's cost on the example problem, plus blower, reservoir, droop,
velocity, validation, determinism and tamper-detection cases. See
[`RESULTS.md`](RESULTS.md) for the observed run.

## Limitations

- Steady-state, one-dimensional hydraulics. No acoustic resonance, wave
  propagation, tremulant behaviour or blower dynamics.
- Chest demand is a fixed flow at the design pressure; real pipe flow varies
  with pressure.
- Trees only: no parallel trunks, loops or multiple reservoirs. One blower and
  one reservoir per design.
- A single common droop budget applies to every chest.
- Costs are trunk material only, in abstract cost units. Fittings, labour,
  space and fabrication complexity are not priced.
- The reservoir transient check is deliberately simple: usable volume against
  blower flow times response time.
- Roughness and fitting coefficients are conventional estimates, not
  measurements of the user's actual components.
- A passing design is a calculation, not a safety certification. Have the
  finished wind system checked by a qualified organ builder.

## Roadmap

- Parallel and looped trunk networks.
- Pressure-dependent chest demand.
- Per-chest droop limits in the same exact search.
- Acoustic/resonance checks based on measured trunk data.
- Importer for manufacturer blower curves and catalogue price lists.
- Fitting and installation costs in the objective.

## License

MIT. See [`LICENSE`](LICENSE).
