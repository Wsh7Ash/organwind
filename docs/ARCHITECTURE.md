# Architecture — organwind

## Modules

| Module | Contents |
|---|---|
| `organwind/model.py` | `Node`, `Edge`, `CatalogItem`, `Problem`, schema parsing and tree validation |
| `organwind/hydraulics.py` | air density/viscosity, roughness table, fitting coefficients, friction factor, `trunk_loss` |
| `organwind/design.py` | subtree demands, Pareto DP, feed choice, blower curve, `solve`, `verify` |
| `organwind/report.py` | `build_report`, `plan_to_dict`, `render_text` |
| `organwind/cli.py` | `design`, `verify`, `demo`, `DEMO_INPUT` |

## Hydraulics

For each trunk:

```text
A  = pi D^2 / 4
v  = Q / A
Re = v D / nu
```

Density and kinematic viscosity come from the ideal-gas law and Sutherland's
law. The Darcy friction factor is `64/Re` below Re 2300 and Swamee-Jain above:

```text
f = 0.25 / log10(eps/(3.7 D) + 5.74/Re^0.9)^2
```

Loss in pascals:

```text
dp = [f (L/D) + sum(K)] * rho v^2 / 2
```

and in mm H2O after dividing by 9.80665. Fittings use fixed coefficients:
elbow 0.30, tee 1.50, valve 5.00, inlet 0.50, outlet 1.00. Materials use
conventional absolute roughness values (PVC 0.007 mm, copper 0.0015 mm,
galvanised 0.15 mm, steel 0.045 mm, wood 0.5 mm, flexible 3.0 mm), with a
per-edge override.

## Demand and flow

Chest demand is fixed at the design pressure. Subtree demand is the sum of the
chest demands below a node. Every edge carries

```text
Q_edge = subtree_demand * (1 + leakage_fraction)
```

The blower feed carries the whole demand with the same leakage factor. Leakage
is therefore distributed proportionally to demand rather than modelled
explicitly.

## Diameter optimisation

Each distribution edge may take any catalogue diameter. Its loss depends only on
its flow, which is fixed by the tree, so the choice is a discrete assignment
problem with a path constraint.

For a node, a frontier point is `(cost, worst_loss)`:

- chest leaf: `(0, 0)`;
- junction: combine each child's options by summing cost and taking the maximum
  of the child's worst loss plus the connecting edge loss.

After each combination, dominated points (higher or equal cost and higher or
equal loss) are dropped. If a frontier exceeds 512 points, the cap keeps the
cheapest 511 plus the lowest-loss point and the plan is reported `feasible`
rather than `optimal`.

At the reservoir, feasible points satisfy `worst_loss <= nominal * droop`. The
cheapest is chosen; ties go to the lower loss. If no point satisfies the budget,
the minimum achievable loss is reported.

## Feed, blower and reservoir

The feed is a separate edge carrying total flow. For each catalogue diameter the
feed loss is computed; required blower pressure is `nominal + feed_loss`; the
target adds `supply_margin_fraction`. The blower curve is interpolated linearly
between points and must cover the flow. The cheapest diameter that satisfies the
target is chosen.

Reservoir check:

```text
usable = volume_l * usable_fraction
need   = blower_flow * response_seconds
```

`need` assumes the blower delivers nothing during the response window, a simple
worst case for a sudden full demand.

## Status

- `optimal` — all checks pass and the frontier was exhaustive.
- `feasible` — all checks pass but the frontier was truncated.
- `infeasible` — at least one check fails; the reason is the first failure.

A design that fails the reservoir or blower check is still reported with its
assignments where they exist, so the user can see how far the design got.

## Verification

`verify(problem, plan_dict)`:

1. Re-solves the problem from the report's embedded input.
2. Compares status, reason, cost and edge set.
3. Recomputes every reported loss, velocity and cost from the catalogue and
   hydraulics; rejects a mismatch.
4. Re-checks velocity, droop, blower pressure and reservoir.
5. Compares checks and chest pressures, and confirms no published check failed.

Because the report embeds the input, editing a diameter, loss, cost or status
without re-solving is detected. A self-consistent but suboptimal design is also
rejected because the fresh optimum differs.

## Determinism

No randomness, no clock, no environment dependence. Catalogue order is sorted by
diameter, tree traversal is stable, and JSON output uses insertion order.
