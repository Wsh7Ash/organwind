# Originality investigation — organwind

## Closest existing alternatives

1. **Rohlfs Pipe Scale Calculator** — analyses an organ pipe's scale and prints
   flue area, wind velocity, volume flow and Ising intonation number. It is a
   per-pipe tool.
2. **Hauptwerk Custom Organ Design Module** — models reservoir and wind-chest
   behaviour for a virtual organ, including reservoir volume and damping. It
   simulates sound, not material sizing.
3. **Chalmers, “On Dynamic Behaviour of Wind Systems for Pipe Organs”** —
   measurements and numerical simulation of pressure waves in real wind
   systems. Research, not a design optimiser.
4. **Mechanical Music Digest trunk-sizing table** — tabulates equivalent pipe
   diameters for equal loss at different lengths. A lookup, not a network
   design.
5. **FIRGELLI double organ-blowing bellows calculator** — average delivery from
   feeder displacement and cycles. A component calculator.
6. **APOBA planning guidance and organ-building handbooks** — recommended wind
   line diameters and practice. Rules of thumb.

## Similarities

All of these deal with the same physical quantity: low-pressure air moving
through trunks, and the pressure loss that follows from flow and diameter.
Several also use the same friction and fitting-loss framework.

## Meaningful differences

`organwind` does not analyse a given pipe, simulate a virtual organ or publish a
rule of thumb. It treats the whole trunk tree as one discrete optimisation:
choose a catalogue diameter for every edge so that every chest stays inside a
common pressure budget and every trunk stays inside a velocity limit, at the
lowest material cost. It then checks the blower curve with a supply margin and
the reservoir against a transient demand. The result is a reproducible
assignment with a certificate, not a suggested size for one component.

The mechanism — Pareto dynamic programming over a tree with a worst-path
constraint, plus a separate feed/operating-point check — was not found in the
surveyed organ-building tools.

## Unique mechanism

For each subtree, keep the non-dominated set of (material cost, worst
root-to-chest loss below this node). Combine children by summing cost and taking
the maximum loss, then prune dominated pairs. At the reservoir, choose the
cheapest pair whose worst loss is inside the droop budget. The feed trunk is
sized independently against the blower curve, because reservoir regulation
decouples it from the chest droop budget.

## Why this deserves an independent repository

The input is organ-specific, the units are organ-specific (mm H2O, L/s, wind
trunks), and the intended output is a buildable schedule. It is not a generic
pipe-network solver wrapped in a README: the demand tree, the pressure budget,
the diameter catalogue, the blower curve and the reservoir transient are the
product.

## Remaining originality uncertainties

- The survey was web-based and covered named tools and research; a specialist
  organ-building spreadsheet or an unpublished builder's tool may exist.
- No commercial organ-building CAD package was inspected directly. Some may
  include a wind-sizing module.
- The underlying hydraulics and tree DP are established engineering and
  computer-science techniques. The claim is system-level packaging and
  verification for this domain, not new physics.
- The model's roughness and fitting coefficients are conventional estimates;
  different workshops use different values, which may change the chosen
  diameters.
