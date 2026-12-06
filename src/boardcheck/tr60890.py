"""Air temperature rise inside an enclosure, in the style of IEC TR 60890.

This module holds the numeric factors and the formulas. It does not decide
whether the method is allowed; that is the job of :mod:`boardcheck.dv`.

Source of every factor table
----------------------------
All factor tables below were transcribed from a public manufacturer guide:

    ABB SACE, "Electrical installation handbook: Protection, control and
    electrical devices", 6th edition (2010), document 1SDC010002D0206,
    Annex B "Temperature rise evaluation according to IEC 60890",
    printed pages 247 to 251 (Tables 4 to 12 and the procedure diagram).
    https://search.abb.com/library/Download.aspx?DocumentID=1SDC010002D0206

ABB's tables restate the IEC TR 60890 edition that was current in 2010. IEC TR
60890:2022 (edition 3) may have changed values or added annexes. Every table
is therefore marked ``verified_against_standard = False``: unverified, check
against the purchased standard before you rely on a result.

The formulas (effective cooling surface, mid-height rise, top rise) are written
here in our own words from the same ABB annex.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field

ABB_EIH = (
    "ABB SACE, Electrical installation handbook, 6th ed. (2010), 1SDC010002D0206, "
    "Annex B, pp. 247-251"
)
UNVERIFIED = "unverified, check against the purchased standard (IEC TR 60890:2022)"


@dataclass(frozen=True)
class FactorTable:
    """A factor table with its source and verification status."""

    name: str
    source: str
    note: str = ""
    verified_against_standard: bool = False


# --- surface factor b (ABB EIH Table 4) -------------------------------------
SURFACE_FACTOR_B = {
    "top_exposed": 1.4,
    "top_covered": 0.7,
    "side_exposed": 0.9,  # front, rear and side walls that are free
    "side_covered": 0.5,  # e.g. rear of a wall-mounted enclosure
    "side_central": 0.5,  # side faces of a central (adjacent) enclosure
}
TABLE_B = FactorTable("surface factor b", f"{ABB_EIH}, Table 4", UNVERIFIED)

# --- factor d for horizontal partitions (ABB EIH Tables 5 and 6) ------------
D_NO_VENTS = {0: 1.0, 1: 1.05, 2: 1.15, 3: 1.3}
D_VENTS = {0: 1.0, 1: 1.05, 2: 1.1, 3: 1.15}
TABLE_D = FactorTable("factor d", f"{ABB_EIH}, Tables 5 and 6", UNVERIFIED)

# --- exponent x (ABB EIH procedure diagram, p. 247) --------------------------
X_NO_VENTS = 0.804
X_VENTS = 0.715
TABLE_X = FactorTable("exponent x", f"{ABB_EIH}, procedure diagram p. 247", UNVERIFIED)

# --- enclosure constant k, no vents, Ae > 1.25 m2 (ABB EIH Table 7) ----------
K_NO_VENTS_LARGE = [
    (1.25, 0.524), (1.5, 0.45), (2.0, 0.35), (2.5, 0.275), (3.0, 0.225), (3.5, 0.2),
    (4.0, 0.185), (4.5, 0.17), (5.0, 0.16), (5.5, 0.15), (6.0, 0.14), (6.5, 0.135),
    (7.0, 0.13), (7.5, 0.125), (8.0, 0.12), (8.5, 0.115), (9.0, 0.11), (9.5, 0.105),
    (10.0, 0.1), (10.5, 0.095), (11.0, 0.09), (11.5, 0.085),
]
TABLE_K7 = FactorTable("k, no vents, Ae > 1.25 m2", f"{ABB_EIH}, Table 7", UNVERIFIED)

# --- factor c, no vents, Ae > 1.25 m2 (ABB EIH Table 8) ----------------------
# Rows: f = h^1.35 / Ab. Columns: installation type 1 to 5.
C_NO_VENTS_LARGE_F = [0.6, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0,
                      7.5, 8.0, 8.5, 9.0, 9.5, 10.0, 10.5, 11.0, 11.5, 12.0, 12.5]
C_NO_VENTS_LARGE = {
    1: [1.225, 1.24, 1.265, 1.285, 1.31, 1.325, 1.35, 1.37, 1.395, 1.415, 1.435, 1.45, 1.47,
        1.48, 1.495, 1.51, 1.52, 1.535, 1.55, 1.56, 1.57, 1.575, 1.585, 1.59, 1.6],
    2: [1.21, 1.225, 1.245, 1.27, 1.29, 1.31, 1.33, 1.355, 1.375, 1.395, 1.415, 1.435, 1.45,
        1.47, 1.48, 1.49, 1.505, 1.52, 1.53, 1.54, 1.55, 1.565, 1.57, 1.58, 1.585],
    3: [1.19, 1.21, 1.23, 1.25, 1.275, 1.295, 1.315, 1.34, 1.36, 1.38, 1.4, 1.42, 1.435,
        1.45, 1.465, 1.475, 1.49, 1.5, 1.515, 1.52, 1.535, 1.549, 1.55, 1.56, 1.57],
    4: [1.17, 1.185, 1.21, 1.23, 1.25, 1.27, 1.29, 1.32, 1.34, 1.36, 1.38, 1.395, 1.41,
        1.43, 1.44, 1.455, 1.47, 1.48, 1.49, 1.5, 1.51, 1.52, 1.525, 1.535, 1.54],
    5: [1.113, 1.14, 1.17, 1.19, 1.21, 1.23, 1.255, 1.275, 1.295, 1.32, 1.34, 1.355, 1.37,
        1.39, 1.4, 1.415, 1.43, 1.44, 1.455, 1.47, 1.475, 1.485, 1.49, 1.5, 1.51],
}
TABLE_C8 = FactorTable("c, no vents, Ae > 1.25 m2", f"{ABB_EIH}, Table 8", UNVERIFIED)

INSTALLATION_TYPES = {
    1: "separate enclosure, detached on all sides",
    2: "first or last enclosure, detached type",
    3: "separate enclosure for wall-mounting; or central enclosure, detached type",
    4: "first or last enclosure, wall-mounting type; or central enclosure for wall-mounting "
       "with covered top surface",
    5: "central enclosure, wall-mounting type",
}

# --- k with vents, Ae > 1.25 m2 (ABB EIH Table 9) ----------------------------
VENT_AREAS_CM2 = [50, 100, 150, 200, 250, 300, 350, 400, 450, 500, 550, 600, 650, 700]
K_VENTS_AE = [1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 10.0, 12.0, 14.0]
K_VENTS = [
    [0.36, 0.33, 0.3, 0.28, 0.26, 0.24, 0.22, 0.208, 0.194, 0.18, 0.165, 0.145, 0.135],
    [0.293, 0.27, 0.25, 0.233, 0.22, 0.203, 0.187, 0.175, 0.165, 0.153, 0.14, 0.128, 0.119],
    [0.247, 0.227, 0.21, 0.198, 0.187, 0.173, 0.16, 0.15, 0.143, 0.135, 0.123, 0.114, 0.107],
    [0.213, 0.196, 0.184, 0.174, 0.164, 0.152, 0.143, 0.135, 0.127, 0.12, 0.11, 0.103, 0.097],
    [0.19, 0.175, 0.165, 0.155, 0.147, 0.138, 0.13, 0.121, 0.116, 0.11, 0.1, 0.095, 0.09],
    [0.17, 0.157, 0.148, 0.14, 0.133, 0.125, 0.118, 0.115, 0.106, 0.1, 0.093, 0.088, 0.084],
    [0.152, 0.141, 0.135, 0.128, 0.121, 0.115, 0.109, 0.103, 0.098, 0.093, 0.087, 0.082,
     0.079],
    [0.138, 0.129, 0.121, 0.117, 0.11, 0.106, 0.1, 0.096, 0.091, 0.088, 0.081, 0.078, 0.075],
    [0.126, 0.119, 0.111, 0.108, 0.103, 0.099, 0.094, 0.09, 0.086, 0.083, 0.078, 0.074, 0.07],
    [0.116, 0.11, 0.104, 0.1, 0.096, 0.092, 0.088, 0.085, 0.082, 0.078, 0.073, 0.07, 0.067],
    [0.107, 0.102, 0.097, 0.093, 0.09, 0.087, 0.083, 0.08, 0.078, 0.075, 0.07, 0.068, 0.065],
    [0.1, 0.095, 0.09, 0.088, 0.085, 0.082, 0.079, 0.076, 0.073, 0.07, 0.067, 0.065, 0.063],
    [0.094, 0.09, 0.086, 0.083, 0.08, 0.077, 0.075, 0.072, 0.07, 0.068, 0.065, 0.063, 0.061],
    [0.089, 0.085, 0.08, 0.078, 0.076, 0.074, 0.072, 0.07, 0.068, 0.066, 0.064, 0.062, 0.06],
]
TABLE_K9 = FactorTable("k, with vents, Ae > 1.25 m2", f"{ABB_EIH}, Table 9", UNVERIFIED)

# --- c with vents, Ae > 1.25 m2 (ABB EIH Table 10) ---------------------------
C_VENTS_F = [1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
C_VENTS = [
    [1.3, 1.35, 1.43, 1.5, 1.57, 1.63, 1.68, 1.74, 1.78, 1.83],
    [1.41, 1.46, 1.55, 1.62, 1.68, 1.74, 1.79, 1.84, 1.88, 1.92],
    [1.5, 1.55, 1.63, 1.69, 1.75, 1.8, 1.85, 1.9, 1.94, 1.97],
    [1.56, 1.61, 1.67, 1.75, 1.8, 1.85, 1.9, 1.94, 1.97, 2.01],
    [1.61, 1.65, 1.73, 1.78, 1.84, 1.88, 1.93, 1.97, 2.01, 2.04],
    [1.65, 1.69, 1.75, 1.82, 1.86, 1.92, 1.96, 2.0, 2.03, 2.06],
    [1.68, 1.72, 1.78, 1.85, 1.9, 1.94, 1.97, 2.02, 2.05, 2.08],
    [1.71, 1.75, 1.81, 1.87, 1.92, 1.96, 2.0, 2.04, 2.07, 2.1],
    [1.74, 1.77, 1.83, 1.88, 1.94, 1.97, 2.02, 2.05, 2.08, 2.12],
    [1.76, 1.79, 1.85, 1.9, 1.95, 1.99, 2.04, 2.06, 2.1, 2.13],
    [1.77, 1.82, 1.88, 1.93, 1.97, 2.01, 2.05, 2.08, 2.11, 2.14],
    [1.8, 1.83, 1.88, 1.94, 1.98, 2.02, 2.06, 2.09, 2.12, 2.15],
    [1.81, 1.85, 1.9, 1.95, 1.99, 2.04, 2.07, 2.1, 2.14, 2.17],
    [1.83, 1.87, 1.92, 1.96, 2.0, 2.05, 2.08, 2.12, 2.15, 2.18],
]
TABLE_C10 = FactorTable("c, with vents, Ae > 1.25 m2", f"{ABB_EIH}, Table 10", UNVERIFIED)

# --- k, no vents, Ae <= 1.25 m2 (ABB EIH Table 11) ---------------------------
K_NO_VENTS_SMALL = [
    (0.08, 3.973), (0.09, 3.643), (0.1, 3.371), (0.15, 2.5), (0.2, 2.022), (0.25, 1.716),
    (0.3, 1.5), (0.35, 1.339), (0.4, 1.213), (0.45, 1.113), (0.5, 1.029), (0.55, 0.960),
    (0.6, 0.9), (0.65, 0.848), (0.7, 0.803), (0.75, 0.764), (0.8, 0.728), (0.85, 0.696),
    (0.9, 0.668), (0.95, 0.641), (1.0, 0.618), (1.05, 0.596), (1.1, 0.576), (1.15, 0.557),
    (1.2, 0.540), (1.25, 0.524),
]
TABLE_K11 = FactorTable("k, no vents, Ae <= 1.25 m2", f"{ABB_EIH}, Table 11", UNVERIFIED)

# --- c, no vents, Ae <= 1.25 m2, versus g = h / w (ABB EIH Table 12) ---------
C_NO_VENTS_SMALL = [
    (0.0, 1.0), (0.1, 1.02), (0.2, 1.04), (0.3, 1.06), (0.4, 1.078), (0.5, 1.097),
    (0.6, 1.118), (0.7, 1.137), (0.8, 1.156), (0.9, 1.174), (1.0, 1.188), (1.1, 1.2),
    (1.2, 1.21), (1.3, 1.22), (1.4, 1.226), (1.5, 1.231), (1.6, 1.237), (1.7, 1.24),
    (1.8, 1.244), (1.9, 1.246), (2.0, 1.249), (2.1, 1.251), (2.2, 1.253), (2.3, 1.254),
    (2.4, 1.255), (2.5, 1.256), (2.6, 1.257), (2.7, 1.258), (2.8, 1.259),
]
TABLE_C12 = FactorTable("c, no vents, Ae <= 1.25 m2", f"{ABB_EIH}, Table 12", UNVERIFIED)

ALL_TABLES = [TABLE_B, TABLE_D, TABLE_X, TABLE_K7, TABLE_C8, TABLE_K9, TABLE_C10, TABLE_K11,
              TABLE_C12]

# Section-size guidance (ABB EIH p. 247): sections larger than these should be
# split into fictitious sections for the calculation.
MAX_SECTION_AE_M2 = 11.5
MAX_SECTION_WIDTH_M = 1.5
SMALL_AE_LIMIT_M2 = 1.25


class OutOfTableRange(ValueError):
    """An input lies outside the published factor table."""


def _interp1(xs: list[float], ys: list[float], x: float, what: str) -> float:
    if x < xs[0] - 1e-9 or x > xs[-1] + 1e-9:
        raise OutOfTableRange(f"{what} = {x:.4g} is outside the table range "
                              f"{xs[0]:g} to {xs[-1]:g}")
    x = min(max(x, xs[0]), xs[-1])
    i = bisect.bisect_left(xs, x)
    if i < len(xs) and abs(xs[i] - x) < 1e-12:
        return ys[i]
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def _interp_pairs(pairs: list[tuple[float, float]], x: float, what: str) -> float:
    return _interp1([p[0] for p in pairs], [p[1] for p in pairs], x, what)


def _interp2(rows: list[float], cols: list[float], grid: list[list[float]], r: float, c: float,
             what: str) -> float:
    """Bilinear interpolation: interpolate along columns in each row, then across rows."""
    if r < rows[0] - 1e-9 or r > rows[-1] + 1e-9:
        raise OutOfTableRange(f"{what}: ventilation opening {r:.4g} cm2 is outside "
                              f"{rows[0]:g} to {rows[-1]:g} cm2")
    vals = [_interp1(cols, row, c, what) for row in grid]
    return _interp1(rows, vals, r, what)


# --- formulas ---------------------------------------------------------------

SURFACE_KEYS = ("top", "front", "rear", "left", "right")


def surface_factor(face: str, condition: str) -> float | None:
    """Return b for a face, or None when the face is not counted.

    ``face`` is one of top, front, rear, left, right. ``condition`` is
    ``exposed``, ``covered``, ``central`` (side face shared with a neighbouring
    section) or ``fictitious`` (a cut made only for the calculation; not counted).
    """
    if condition == "fictitious":
        return None
    if face == "top":
        if condition == "exposed":
            return SURFACE_FACTOR_B["top_exposed"]
        if condition == "covered":
            return SURFACE_FACTOR_B["top_covered"]
        raise ValueError(f"top surface condition {condition!r}: use exposed or covered")
    if condition == "exposed":
        return SURFACE_FACTOR_B["side_exposed"]
    if condition == "covered":
        return SURFACE_FACTOR_B["side_covered"]
    if condition == "central":
        return SURFACE_FACTOR_B["side_central"]
    raise ValueError(f"surface condition {condition!r}: use exposed, covered, central or "
                     "fictitious")


@dataclass
class SurfaceTerm:
    face: str
    condition: str
    area_m2: float
    b: float | None

    @property
    def effective_m2(self) -> float:
        return 0.0 if self.b is None else self.area_m2 * self.b


def effective_cooling_surface(h: float, w: float, d: float,
                              surfaces: dict[str, str]) -> tuple[float, list[SurfaceTerm]]:
    """Ae = sum of each free face area times its surface factor b. The floor is not counted."""
    areas = {"top": w * d, "front": h * w, "rear": h * w, "left": h * d, "right": h * d}
    terms = []
    for face in SURFACE_KEYS:
        cond = surfaces.get(face, "exposed")
        terms.append(SurfaceTerm(face, cond, areas[face], surface_factor(face, cond)))
    return sum(t.effective_m2 for t in terms), terms


@dataclass
class AirRise:
    """Result of the TR 60890-style calculation for one section."""

    power_w: float
    ae_m2: float
    vented: bool
    inlet_cm2: float
    partitions: int
    k: float
    d: float
    x: float
    c: float
    shape_factor_name: str  # "f" or "g"
    shape_factor: float
    dt_half: float  # K at mid-height
    dt_top: float  # K at the top
    small_enclosure: bool
    tables: list[str] = field(default_factory=list)

    def rise_at(self, height_fraction: float) -> float:
        """Air temperature rise at a fraction of the enclosure height (0 = floor, 1 = top).

        Interpretation used by boardcheck (an assumption, check against the
        standard): above mid-height the rise varies linearly from dt_half to
        dt_top (for small enclosures it reaches dt_top at 0.75 h and stays
        constant in the upper quarter). Below mid-height boardcheck uses
        dt_half, which is conservative because the real profile falls towards
        the floor.
        """
        z = min(max(height_fraction, 0.0), 1.0)
        if z <= 0.5:
            return self.dt_half
        top_z = 0.75 if self.small_enclosure else 1.0
        if z >= top_z:
            return self.dt_top
        return self.dt_half + (self.dt_top - self.dt_half) * (z - 0.5) / (top_z - 0.5)


def air_temperature_rise(power_w: float, h: float, w: float, d: float, surfaces: dict[str, str],
                         installation_type: int, partitions: int = 0,
                         inlet_cm2: float = 0.0) -> AirRise:
    """Mid-height and top air temperature rise of one enclosure or section.

    Raises :class:`OutOfTableRange` when an input lies outside the published
    factor tables. The caller (the applicability gate) treats that as a refusal.
    """
    if power_w < 0:
        raise ValueError("power loss must not be negative")
    if partitions not in (0, 1, 2, 3):
        raise OutOfTableRange(f"{partitions} horizontal partitions; the tables cover 0 to 3")
    if installation_type not in C_NO_VENTS_LARGE:
        raise ValueError("installation_type must be 1 to 5")
    ae, _ = effective_cooling_surface(h, w, d, surfaces)
    vented = inlet_cm2 > 0
    ab = w * d
    tables: list[str] = [TABLE_B.source]
    if ae > SMALL_AE_LIMIT_M2:
        f = h ** 1.35 / ab
        if vented:
            k = _interp2(VENT_AREAS_CM2, K_VENTS_AE, K_VENTS, inlet_cm2, ae, "k (vents)")
            c = _interp2(VENT_AREAS_CM2, C_VENTS_F, C_VENTS, inlet_cm2, f, "c (vents) versus f")
            dd = D_VENTS[partitions]
            x = X_VENTS
            tables += [TABLE_K9.source, TABLE_C10.source, TABLE_D.source, TABLE_X.source]
        else:
            k = _interp_pairs(K_NO_VENTS_LARGE, ae, "Ae for k")
            c = _interp1(C_NO_VENTS_LARGE_F, C_NO_VENTS_LARGE[installation_type], f, "f for c")
            dd = D_NO_VENTS[partitions]
            x = X_NO_VENTS
            tables += [TABLE_K7.source, TABLE_C8.source, TABLE_D.source, TABLE_X.source]
        dt_half = dd * k * power_w ** x if power_w > 0 else 0.0
        return AirRise(power_w, ae, vented, inlet_cm2, partitions, k, dd, x, c, "f", f,
                       dt_half, c * dt_half, False, tables)
    # Small enclosures: the ABB procedure covers them only without vents and
    # without a partition factor.
    if vented:
        raise OutOfTableRange("Ae <= 1.25 m2 with ventilation openings is not covered by the "
                              "public tables used here")
    if partitions:
        raise OutOfTableRange("Ae <= 1.25 m2 with horizontal partitions is not covered by the "
                              "public tables used here")
    k = _interp_pairs(K_NO_VENTS_SMALL, ae, "Ae for k (small enclosure)")
    g = h / w
    c = _interp_pairs(C_NO_VENTS_SMALL, g, "g = h/w for c")
    dt_half = k * power_w ** X_NO_VENTS if power_w > 0 else 0.0
    tables += [TABLE_K11.source, TABLE_C12.source, TABLE_X.source]
    return AirRise(power_w, ae, False, 0.0, 0, k, 1.0, X_NO_VENTS, c, "g", g, dt_half,
                   c * dt_half, True, tables)


def power_for_top_rise(target_dt_top: float, **kwargs) -> float:
    """Invert :func:`air_temperature_rise`: the loss that gives a stated top-air rise.

    Used only for sensitivity studies (for example the Siemens comparison in
    docs/validation.md). The factors do not depend on power, so the inverse is
    closed-form.
    """
    probe = air_temperature_rise(1000.0, **kwargs)
    return (target_dt_top / (probe.c * probe.d * probe.k)) ** (1.0 / probe.x)


# --- conductor losses (brand-neutral helper) --------------------------------

# Resistivity at 20 degC in ohm mm2/m and temperature coefficient per K.
# Copper: International Annealed Copper Standard value 1/58 (IEC 60028).
# Aluminium: 61 % IACS (EC grade 1350), a widely published value.
# Common reference values, not maker data; use the busbar maker's data where you have it.
CONDUCTOR_DATA = {
    "copper": {"rho20": 1.0 / 58.0, "alpha": 0.00393,
               "source": "IEC 60028 annealed copper (1/58 ohm mm2/m), widely published"},
    "aluminium": {"rho20": 0.028264, "alpha": 0.00403,
                  "source": "61 % IACS aluminium (grade 1350), widely published"},
}


def busbar_loss_w(material: str, width_mm: float, thickness_mm: float, bars_per_phase: int,
                  length_m: float, current_a: float, temp_c: float = 70.0,
                  ac_factor: float = 1.0, phases: int = 3) -> float:
    """I^2 R loss of a rectangular busbar run, all phases.

    ``ac_factor`` multiplies the DC resistance to allow for skin and proximity
    effect. The default 1.0 ignores them; that is an assumption the DV record
    reports.
    """
    if material not in CONDUCTOR_DATA:
        raise ValueError(f"material {material!r}: use copper or aluminium")
    data = CONDUCTOR_DATA[material]
    area = width_mm * thickness_mm * bars_per_phase
    rho = data["rho20"] * (1 + data["alpha"] * (temp_c - 20.0))
    r_per_phase = rho * length_m / area * ac_factor
    return phases * current_a ** 2 * r_per_phase


def scaled_loss_w(pn_w: float, rated_a: float, current_a: float) -> float:
    """Loss at a part load: P = Pn (I / In)^2."""
    if rated_a <= 0 or not math.isfinite(rated_a):
        raise ValueError("rated current must be positive")
    return pn_w * (current_a / rated_a) ** 2
