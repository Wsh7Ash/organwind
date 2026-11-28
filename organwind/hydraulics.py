"""Air-flow hydraulics for low-pressure pipe-organ wind trunks.

Pressures are reported in millimetres of water gauge (mm H2O), the unit organ
builders use. Losses are computed in pascals and converted at the boundary.

The model is deliberately steady-state and one-dimensional: Darcy-Weisbach
friction in each trunk plus local losses from fittings. It is a design aid,
not a substitute for measurement on the finished instrument.
"""

from __future__ import annotations

import math
from typing import Mapping

PA_PER_MMH2O = 9.80665

# Absolute roughness, millimetres. Values are conventional design estimates.
ROUGHNESS_MM = {
    "pvc": 0.007,
    "copper": 0.0015,
    "galvanised": 0.15,
    "steel": 0.045,
    "wood": 0.5,
    "flexible": 3.0,
}

# Local-loss coefficients (dimensionless). Estimates for ordinary fittings.
FITTING_K = {
    "elbow": 0.30,
    "tee": 1.50,
    "valve": 5.00,
    "inlet": 0.50,
    "outlet": 1.00,
}


def air_properties(temperature_c: float) -> tuple[float, float]:
    """Return (density kg/m3, kinematic viscosity m2/s) for dry air."""
    t = temperature_c + 273.15
    density = 101325.0 / (287.05 * t)
    dynamic = 1.458e-6 * t**1.5 / (t + 110.4)
    return density, dynamic / density


def roughness_mm(material: str, override: float | None = None) -> float:
    if override is not None:
        if override < 0:
            raise ValueError("roughness_mm must be >= 0")
        return float(override)
    key = str(material).strip().lower()
    if key not in ROUGHNESS_MM:
        raise ValueError(
            f"unknown trunk material {material!r}; use one of "
            f"{sorted(ROUGHNESS_MM)} or set roughness_mm"
        )
    return ROUGHNESS_MM[key]


def fitting_k(fittings: Mapping[str, int]) -> float:
    total = 0.0
    for name, count in fittings.items():
        key = str(name).strip().lower()
        if key not in FITTING_K:
            raise ValueError(
                f"unknown fitting {name!r}; use one of {sorted(FITTING_K)}"
            )
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"fitting count for {name!r} must be a non-negative integer")
        total += FITTING_K[key] * count
    return total


def friction_factor(reynolds: float, relative_roughness: float) -> float:
    """Darcy friction factor. Laminar below Re 2300, Swamee-Jain above."""
    if reynolds <= 0:
        return 0.0
    if reynolds < 2300.0:
        return 64.0 / reynolds
    argument = relative_roughness / 3.7 + 5.74 / (reynolds**0.9)
    if argument <= 0:
        return 0.0
    return 0.25 / (math.log10(argument) ** 2)


def trunk_loss(
    flow_lps: float,
    diameter_mm: float,
    length_m: float,
    material: str,
    fittings: Mapping[str, int],
    temperature_c: float = 20.0,
    roughness_override: float | None = None,
) -> dict:
    """Steady pressure loss for one trunk segment.

    Returns velocity, Reynolds number, friction factor and loss in mm H2O.
    """
    if flow_lps < 0:
        raise ValueError("flow_lps must be >= 0")
    if diameter_mm <= 0:
        raise ValueError("diameter_mm must be > 0")
    if length_m < 0:
        raise ValueError("length_m must be >= 0")

    density, viscosity = air_properties(temperature_c)
    diameter_m = diameter_mm / 1000.0
    area_m2 = math.pi * diameter_m**2 / 4.0
    flow_m3s = flow_lps / 1000.0
    velocity = flow_m3s / area_m2

    if velocity == 0:
        return {
            "velocity_mps": 0.0,
            "reynolds": 0.0,
            "friction_factor": 0.0,
            "loss_mmh2o": 0.0,
        }

    reynolds = velocity * diameter_m / viscosity
    relative_roughness = roughness_mm(material, roughness_override) / diameter_mm
    factor = friction_factor(reynolds, relative_roughness)
    dynamic_pressure = 0.5 * density * velocity**2
    major = factor * (length_m / diameter_m) * dynamic_pressure
    minor = fitting_k(fittings) * dynamic_pressure
    loss_mmh2o = (major + minor) / PA_PER_MMH2O

    return {
        "velocity_mps": velocity,
        "reynolds": reynolds,
        "friction_factor": factor,
        "loss_mmh2o": loss_mmh2o,
    }
