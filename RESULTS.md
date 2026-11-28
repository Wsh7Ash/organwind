# Results — organwind

Observed on 2026-11-28 locally on Windows, Python 3.14.3. The GitHub Actions
workflow runs the same suite on Ubuntu with Python 3.11–3.13. No numbers here
are projected.

## Commands

```bash
python -m unittest discover -s tests -v
python -m compileall -q organwind
python -m organwind design examples/chapel.json -o results/chapel-report.json
python -m organwind verify results/chapel-report.json
python -m organwind demo
```

## Test and build

| Check | Result |
|---|---|
| Unit tests | **39 passed**, 0 failed |
| `compileall` | exit 0 |
| `design` on example | exit 0, status `optimal` |
| `verify` on example report | PASS, 5 trunks, 3 chests |
| `demo` | `demo: all checks passed` |

The suite includes an independent exhaustive search over all 3,125 diameter
assignments for the example; it reproduces the optimiser's total cost.

## Example design

Input: `examples/chapel.json`. Three chests (swell 16 L/s, great 12 L/s,
pedal 6 L/s), 5 % leakage, 90 mm H2O nominal, 1.80 mm allowed droop, 8 m/s
velocity limit.

| Edge | Route | Flow | Diameter | Velocity | Loss | Cost |
|---|---|---:|---:|---:|---:|---:|
| feed | blower → reservoir | 35.7 L/s | 80 mm | 7.10 m/s | 4.50 mm | 22.50 |
| main | reservoir → split | 29.4 L/s | 125 mm | 2.40 m/s | 0.75 mm | 66.00 |
| run_pedal | reservoir → pedal | 6.3 L/s | 50 mm | 3.21 m/s | 0.97 mm | 8.00 |
| run_swell | split → swell | 16.8 L/s | 100 mm | 2.14 m/s | 0.57 mm | 70.00 |
| run_great | split → great | 12.6 L/s | 80 mm | 2.51 m/s | 0.79 mm | 36.00 |

Total material cost: **202.50 cost units**.

Chest pressures: great 88.46, pedal 89.03, swell 88.69 mm H2O. Worst path loss
1.536 mm against 1.800 allowed.

Blower: 129.18 mm H2O available at 35.7 L/s; 94.50 mm required before the 10 %
margin, 103.95 mm with it. Reservoir: 120.0 L usable against a 35.7 L transient
demand.

## Infeasibility checks

The suite confirms that the solver reports `infeasible`, with the failing check
identified, when:

- the allowed droop is tightened to 0.09 mm;
- the blower curve is weakened to 20/15/5 mm H2O;
- the reservoir is shrunk to 4 L usable.

It also confirms that a 3 m/s velocity limit still yields an optimal design with
no trunk below 50 mm, and that every chosen trunk respects the limit.

## Verifier behaviour

`verify` returns PASS on the unmodified report and non-empty errors after any of:

- a diameter is changed in the report;
- a loss is halved;
- the total cost is increased by 1;
- the status is changed to `infeasible`.

## Limits of this evidence

- No real organ was measured or built from this design.
- Roughness and fitting coefficients are conventional estimates.
- The demo is a small synthetic case selected to exercise all four checks, not a
  representative instrument.
- CI results are not part of these local numbers; see the Actions tab on the
  repository for the workflow outcome.
