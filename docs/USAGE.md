# Usage — organwind

Run every command from the repository root.

```bash
python -m organwind design INPUT.json [-o REPORT.json]
python -m organwind verify REPORT.json
python -m organwind demo
```

## Input schema

### Top level

| Field | Type | Required | Meaning |
|---|---|---|---|
| `name` | string | no | Label used in reports |
| `wind` | object | yes | Operating limits |
| `blower` | object | yes | Blower curve and margin |
| `reservoir` | object | yes | Volume and transient response |
| `catalog` | array | yes | Commercial diameters |
| `network` | object | yes | Nodes and trunks |

### `wind`

| Field | Type | Range | Meaning |
|---|---|---|---|
| `nominal_pressure_mmh2o` | number | 1–2000 | Design pressure |
| `allowed_droop_fraction` | number | 0.001–0.5 | Worst path loss / nominal |
| `max_velocity_mps` | number | 0.1–40 | Limit on every trunk |
| `leakage_fraction` | number | 0–1 | Added to every downstream demand |
| `temperature_c` | number | -20–60 | Default 20 |

### `blower`

`curve` is a list of at least two points, strictly increasing in `flow_lps`,
starting at flow 0. Each point has `flow_lps` and `pressure_mmh2o`.
`supply_margin_fraction` defaults to 0.10 and is applied to the required
pressure.

### `reservoir`

| Field | Type | Range | Meaning |
|---|---|---|---|
| `volume_l` | number | > 0 | Nominal volume |
| `usable_fraction` | number | 0.01–1 | Usable share |
| `response_seconds` | number | 0.1–120 | Blower response window |

### `catalog`

Each entry has `id`, `diameter_mm` (> 0, unique) and `cost_per_m` (>= 0).
Entries are sorted by diameter.

### `network.nodes`

Each node has an `id` (unique) and `kind`:

- `blower` — exactly one.
- `reservoir` — exactly one.
- `junction` — may branch, must lead to at least one chest.
- `chest` — must be a leaf and have `demand_lps` > 0.

Only chests may carry demand.

### `network.edges`

Each edge has:

| Field | Type | Required | Meaning |
|---|---|---|---|
| `id` | string | yes | Unique |
| `from`, `to` | string | yes | Existing node ids |
| `length_m` | number | yes | >= 0 |
| `material` | string | no | Default `galvanised` |
| `fittings` | object | no | Counts of `elbow`, `tee`, `valve`, `inlet`, `outlet` |
| `roughness_mm` | number | no | Overrides the material value |

Exactly one edge may touch the blower, and it must run from the blower to the
reservoir. The remaining edges must form a tree rooted at the reservoir with
every chest as a leaf. Cycles, unreachable nodes, extra blower edges and
junctions without downstream chests are rejected.

## Example

```bash
python -m organwind design examples/chapel.json -o report.json
python -m organwind verify report.json
```

Observed:

```text
status: optimal
droop allowed: 1.80 mm H2O; worst path loss: 1.54 mm H2O
total trunk cost: 202.50 cost units
verify: PASS - 5 trunks, 3 chests, status optimal
```

## Exit codes

| Command | 0 | 1 | 2 |
|---|---|---|---|
| `design` | optimal or feasible | infeasible | invalid input or write error |
| `verify` | report agrees with re-derivation | report disagrees | unreadable/wrong schema/invalid embedded input |
| `demo` | all checks pass | demo failed | — |

## Reading a report

- `plan.status` — `optimal`, `feasible` or `infeasible`.
- `plan.max_path_loss_mmh2o` — worst reservoir-to-chest loss.
- `plan.chests` — absolute pressure at each chest.
- `plan.checks` — one entry per operating constraint with a human detail.
- `plan.edges` — feed first, then downstream trunks; includes flow, velocity,
  loss and cost.
- `plan.input` is not duplicated: the top-level `input` is the embedded source.

## Common errors

| Message | Cause |
|---|---|
| `network must contain exactly one blower node` | Missing or duplicate blower |
| `the blower's only edge must connect it to the reservoir` | Wrong feed wiring |
| `cycle detected at edge ...` | A loop in the trunk graph |
| `chest ... must be a leaf` | A trunk leaves a chest |
| `unknown trunk material ...` | Unknown material without `roughness_mm` |
| `duplicate catalog diameter ...` | Two catalogue entries at the same size |

An `infeasible` design is not an input error. It means the blower, reservoir,
velocity limit or droop budget cannot be met with the given catalogue; the
report states which check failed and by how much.
