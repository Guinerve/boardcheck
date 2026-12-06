"""Temperature-rise design-verification (DV) record with an applicability gate.

Framing: AS/NZS 61439.1:2026 (a modified adoption of IEC 61439-1:2020),
clause 10.10. Temperature rise may be verified by test (10.10.2), by
derivation from a tested design (10.10.3), or by calculation: 10.10.4.2 for a
single-compartment assembly not over 630 A, and 10.10.4.3 for assemblies not
over 1600 A using the IEC TR 60890 method. Clause numbers follow the public
ABB and Siemens guides cited in docs/sources.md. All conditions below are
written in our own words and must be checked against the purchased standards.

boardcheck refuses to give a calculated result when any gate condition fails,
and it gives no result while a condition still needs input.
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import asdict, dataclass, field
from typing import Literal

from . import __version__, tr60890
from .board import Board, Circuit, Compartment, Conductor

GateStatus = Literal["pass", "fail", "needs_input", "info"]
RecordStatus = Literal["pass", "fail", "refused", "needs_input", "evidence_route"]

LIMIT_630_A = 630.0
LIMIT_1600_A = 1600.0
DERATING_LIMIT = 0.80
PARTITION_OPEN_MIN_PCT = 50.0
OUTLET_INLET_MIN_RATIO = 1.1
MAX_PARTITIONS = 3

SRC_ABB_PRES = ("ABB, 'Low Voltage Switchgear and IEC 61439' presentation (quotes cl. 10.10.4.2 "
                "methods a to c)")
SRC_ABB_WB = "ABB workbook 'The standard IEC 61439 in practice', 2CPC000313B0201 (2011 basis)"
SRC_BEAMA = "BEAMA guide to IEC 61439 (conditions of the 1600 A calculation route)"
SRC_ABB_QT11 = "ABB Technical Application Paper No. 11, 1SDC007110G0203, section 7.3"
SRC_ABB_EIH = tr60890.ABB_EIH
SRC_NIE = "New India Electricals blog on IEC 61439 (secondary source)"
SRC_KEMA = "KEMA Labs white paper 'IEC 61439-1:2020 What's new' (RDF = I_ng / I_nc)"

CONFLICT_ABOVE_1600 = (
    "Sources disagree about calculation above 1600 A. ABB's 2011-edition workbook says "
    "verification above 1600 A must be by test. A secondary source (New India Electricals) "
    "says IEC 61439-2:2020 allows comparison with a reference design combined with "
    "calculation above 1600 A. boardcheck refuses a calculated result above 1600 A. Check "
    "AS/NZS 61439.2:2026 before you change this."
)

DISCLAIMER = (
    "This is a draft record produced by software. It is not a signed design verification. "
    "The verifying engineer stays responsible for the verification. Rules are paraphrased "
    "and must be checked against the purchased standards (AS/NZS 61439.1:2026, "
    "AS/NZS 61439.2:2026, IEC TR 60890:2022). Factor tables come from a public manufacturer "
    "guide and are unverified against the standard."
)


@dataclass
class GateCheck:
    id: str
    status: GateStatus
    condition: str
    detail: str
    citation: str
    unverified: bool = True


@dataclass
class LoadLine:
    item: str
    kind: str
    compartment: str
    current_a: float | None
    loss_w: float | None
    basis: str
    inc_a: float | None = None
    ing_a: float | None = None
    rdf: float | None = None
    derating_ratio: float | None = None


@dataclass
class ComponentCheck:
    circuit: str
    height_fraction: float
    height_assumed: bool
    air_temp_c: float
    max_air_temp_c: float
    margin_k: float
    status: Literal["pass", "fail"]


@dataclass
class CompartmentResult:
    id: str
    power_w: float
    ae_m2: float | None = None
    factors: dict = field(default_factory=dict)
    dt_half_k: float | None = None
    dt_top_k: float | None = None
    t_half_c: float | None = None
    t_top_c: float | None = None
    components: list[ComponentCheck] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)


@dataclass
class DVRecord:
    board_id: str
    description: str
    generated: str
    tool: str
    status: RecordStatus
    route: str
    route_reason: str
    assembly_current_a: float
    ambient_c: float
    gate: list[GateCheck]
    loads: list[LoadLine]
    compartments: list[CompartmentResult]
    power_balance: dict | None
    evidence: list[str]
    notes: list[str]
    unverified: list[str]
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    def to_markdown(self) -> str:
        return render_markdown(self)


# --- loads ------------------------------------------------------------------


def _outgoing_current(c: Circuit, board: Board) -> tuple[float | None, float | None, str]:
    if c.ing_a is not None:
        return c.ing_a, c.ing_a / c.inc_a, "I_ng given"
    if c.rdf is not None:
        return c.rdf * c.inc_a, c.rdf, "I_ng = circuit RDF x I_nc"
    if board.rdf is not None:
        return board.rdf * c.inc_a, board.rdf, "I_ng = board RDF x I_nc"
    return None, None, "missing: give ing_a, a circuit rdf or a board rdf"


def _circuit_loss(c: Circuit, current: float | None) -> tuple[float | None, str]:
    if c.loss_w is not None:
        return c.loss_w, "loss at the verification current, given by the user"
    if c.device.pn_w is not None and current is not None:
        rated = c.device.pn_at_a or c.device.free_air_rating_a
        if rated is None:
            return None, "missing: pn_at_a or free_air_rating_a for the loss scaling"
        loss = tr60890.scaled_loss_w(c.device.pn_w, rated, current)
        return loss, f"Pn {c.device.pn_w:g} W at {rated:g} A scaled by (I/In)^2"
    return None, "missing: loss_w, or device pn_w with a verification current"


def _conductor_loss(k: Conductor) -> tuple[float | None, str, str | None]:
    """Return (loss, basis, assumption)."""
    if k.loss_w is not None:
        return k.loss_w, "loss given by the user", None
    if k.w_per_m_at_rated is not None:
        if None in (k.rated_a, k.length_m, k.current_a):
            return None, "missing: rated_a, length_m and current_a for the per-metre loss", None
        loss = k.w_per_m_at_rated * k.length_m * k.phases * (k.current_a / k.rated_a) ** 2
        return loss, (f"{k.w_per_m_at_rated:g} W/m per conductor at {k.rated_a:g} A, x "
                      f"{k.phases} conductors x {k.length_m:g} m, scaled by (I/Ir)^2"), None
    if k.material is not None:
        if None in (k.width_mm, k.thickness_mm, k.length_m, k.current_a):
            return None, "missing: width_mm, thickness_mm, length_m and current_a", None
        loss = tr60890.busbar_loss_w(k.material, k.width_mm, k.thickness_mm, k.bars_per_phase,
                                     k.length_m, k.current_a, k.temp_c, k.ac_factor, k.phases)
        src = tr60890.CONDUCTOR_DATA[k.material]["source"]
        basis = (f"I^2 R, {k.material} {k.bars_per_phase}x{k.width_mm:g}x{k.thickness_mm:g} mm, "
                 f"{k.length_m:g} m, {k.current_a:g} A, {k.temp_c:g} degC, ac factor "
                 f"{k.ac_factor:g} ({src})")
        assumption = None
        if k.ac_factor == 1.0:
            assumption = (f"{k.id}: DC resistance used (ac_factor 1.0); skin and proximity "
                          "effect ignored")
        return loss, basis, assumption
    return None, "missing: loss_w, maker per-metre data or busbar geometry", None


# --- gate -------------------------------------------------------------------


def assembly_current(board: Board) -> float:
    incoming = sum(c.inc_a for c in board.circuits if c.role == "incoming")
    return max(board.rated_current_a, incoming)


def _choose_route(board: Board, current: float) -> tuple[str, str]:
    if board.verification_route != "auto":
        return board.verification_route, "route chosen by the user"
    single = len(board.compartments) == 1
    if (current <= LIMIT_630_A and single and board.compartments[0].horizontal_partitions == 0
            and board.enclosure_dissipation_w is not None):
        return "10.10.4.2", ("single compartment, not over 630 A, with a declared enclosure "
                             "dissipation")
    return "10.10.4.3", "TR 60890 calculation route (default when 10.10.4.2 does not apply)"


def _derating_checks(board: Board, loads: dict[str, LoadLine], cite: str) -> list[GateCheck]:
    out = []
    for c in board.circuits:
        rating = c.device.free_air_rating_a
        if rating is None:
            out.append(GateCheck(f"derating:{c.id}", "needs_input",
                                 "Each circuit's rated current I_nc is at most 80 % of the free-air "
                                 "rated current of its device.",
                                 f"{c.id}: device free_air_rating_a is missing", cite))
            continue
        ratio = c.inc_a / rating
        loads[c.id].derating_ratio = ratio
        ok = ratio <= DERATING_LIMIT + 1e-9
        out.append(GateCheck(f"derating:{c.id}", "pass" if ok else "fail",
                             "Each circuit's rated current I_nc is at most 80 % of the free-air "
                             "rated current of its device.",
                             f"{c.id}: I_nc {c.inc_a:g} A / {rating:g} A = {ratio:.0%}", cite))
    return out


def _confirmation_checks(board: Board) -> list[GateCheck]:
    items = [
        ("eddy_losses_negligible", "Conductors above 200 A and structural parts are arranged so "
         "that eddy-current losses are negligible."),
        ("even_loss_distribution", "Power loss is spread roughly evenly in each section and "
         "nothing blocks its escape from the assembly."),
        ("air_circulation_unimpeded", "The installed assembly is arranged so that air circulation "
         "is little impeded."),
    ]
    out = []
    for key, text in items:
        val = getattr(board.confirmations, key)
        status: GateStatus = "needs_input" if val is None else ("pass" if val else "fail")
        detail = {None: "not confirmed by a person", True: "confirmed", False: "not met"}[val]
        out.append(GateCheck(f"confirm:{key}", status, text, detail,
                             f"{SRC_ABB_EIH} (conditions list); IEC TR 60890 assumptions"))
    return out


def _compartment_gate(comp: Compartment) -> list[GateCheck]:
    out = []
    n = comp.horizontal_partitions
    out.append(GateCheck(
        f"partitions:{comp.id}", "pass" if n <= MAX_PARTITIONS else "fail",
        "No more than three horizontal partitions in each section.",
        f"{comp.id}: {n} horizontal partitions", SRC_ABB_EIH))
    if n > 0:
        pct = comp.partition_open_area_pct
        if pct is None:
            st: GateStatus = "needs_input"
            det = f"{comp.id}: partition_open_area_pct is missing"
        else:
            st = "pass" if pct >= PARTITION_OPEN_MIN_PCT else "fail"
            det = f"{comp.id}: {pct:g} % open"
        out.append(GateCheck(
            f"partition_open:{comp.id}", st,
            "Each horizontal partition has an open area of at least 50 % for convection.",
            det, f"{SRC_BEAMA}; {SRC_ABB_EIH}"))
    if comp.inlet_area_cm2 > 0:
        ratio = comp.outlet_area_cm2 / comp.inlet_area_cm2
        out.append(GateCheck(
            f"vents:{comp.id}", "pass" if ratio >= OUTLET_INLET_MIN_RATIO - 1e-9 else "fail",
            "With ventilation openings, the outlet area is at least 1.1 times the inlet area.",
            f"{comp.id}: outlet/inlet = {ratio:.2f}", f"{SRC_ABB_EIH}; {SRC_ABB_QT11}"))
    ae, _ = tr60890.effective_cooling_surface(comp.height_m, comp.width_m, comp.depth_m,
                                              comp.surfaces.model_dump())
    size_ok = comp.width_m <= tr60890.MAX_SECTION_WIDTH_M + 1e-9 and \
        ae <= tr60890.MAX_SECTION_AE_M2 + 1e-9
    out.append(GateCheck(
        f"section_size:{comp.id}", "pass" if size_ok else "fail",
        "A section wider than about 1.5 m or with Ae above about 11.5 m2 is split into "
        "fictitious sections before the calculation (mark the cut faces 'fictitious').",
        f"{comp.id}: width {comp.width_m:g} m, Ae {ae:.2f} m2", SRC_ABB_EIH))
    return out


def _evidence_list(board: Board) -> list[str]:
    ev = []
    for c in board.circuits:
        if c.evidence:
            ev.append(f"{c.id}: {c.evidence}")
    for k in board.conductors:
        if k.evidence:
            ev.append(f"{k.id}: {k.evidence}")
    for o in board.other_losses:
        if o.evidence:
            ev.append(f"{o.id}: {o.evidence}")
    if board.enclosure_dissipation_evidence:
        ev.append(f"enclosure dissipation: {board.enclosure_dissipation_evidence}")
    ev.extend(f"route evidence: {e}" for e in board.route_evidence)
    return ev


def build_record(board: Board, generated: str | None = None) -> DVRecord:
    """Run the gate and, when it passes, the calculation. Return a DV record."""
    generated = generated or _dt.date.today().isoformat()
    current = assembly_current(board)
    notes: list[str] = [CONFLICT_ABOVE_1600]
    notes.extend(board.assumptions)
    unverified = [f"{t.name}: {t.source} ({t.note})" for t in tr60890.ALL_TABLES]
    unverified += [
        "Air temperature profile between mid-height and top, and the use of the mid-height "
        "value below mid-height (boardcheck interpretation)",
        "All gate conditions: paraphrased from public guides, not from the standard text",
        "Clause numbers 10.10.2, 10.10.3, 10.10.4.2, 10.10.4.3: from ABB and Siemens guides",
    ]
    gate: list[GateCheck] = []

    # --- loads ---
    loads: dict[str, LoadLine] = {}
    outgoing = [c for c in board.circuits if c.role == "outgoing"]
    incoming = [c for c in board.circuits if c.role == "incoming"]
    sum_out = 0.0
    out_missing = False
    for c in outgoing:
        cur, rdf, basis_i = _outgoing_current(c, board)
        if cur is None:
            out_missing = True
        else:
            sum_out += cur
        loss, basis_p = _circuit_loss(c, cur)
        loads[c.id] = LoadLine(c.id, "outgoing circuit", c.compartment, cur, loss,
                               f"{basis_i}; {basis_p}", c.inc_a, c.ing_a, rdf)
    for c in incoming:
        if c.ing_a is not None:
            cur, basis_i = c.ing_a, "current given"
        elif out_missing or not outgoing:
            cur, basis_i = None, "missing: needs outgoing group currents or ing_a"
        else:
            share = sum_out / len(incoming)
            cur = min(share, c.inc_a)
            basis_i = "sum of outgoing I_ng"
            if len(incoming) > 1:
                basis_i += f" shared equally by {len(incoming)} incomers (assumption)"
            if share > c.inc_a:
                basis_i += f", capped at I_nc {c.inc_a:g} A"
        loss, basis_p = _circuit_loss(c, cur)
        loads[c.id] = LoadLine(c.id, "incoming circuit", c.compartment, cur, loss,
                               f"{basis_i}; {basis_p}", c.inc_a, c.ing_a, None)
    load_list = [loads[c.id] for c in board.circuits]
    for k in board.conductors:
        loss, basis, assumption = _conductor_loss(k)
        load_list.append(LoadLine(k.id, "conductor", k.compartment, k.current_a, loss, basis))
        if assumption:
            notes.append(assumption)
    for o in board.other_losses:
        load_list.append(LoadLine(o.id, "other", o.compartment, None, o.loss_w, "given"))

    # --- route ---
    route, reason = _choose_route(board, current)
    evidence = _evidence_list(board)

    def record(status: RecordStatus, comps=None, balance=None) -> DVRecord:
        return DVRecord(board.id, board.description, generated, f"boardcheck {__version__}",
                        status, route_label(route), reason, current, board.ambient_c, gate,
                        load_list, comps or [], balance, evidence, notes, unverified)

    if route in ("test", "derivation"):
        has = bool(board.route_evidence)
        gate.append(GateCheck(
            "route_evidence", "info" if has else "needs_input",
            "Verification by test (10.10.2) or derivation from a tested design (10.10.3) needs "
            "the test report or derivation reference.",
            "evidence listed; boardcheck does not check its content" if has else
            "route_evidence is empty", SRC_ABB_PRES))
        return record("evidence_route" if has else "needs_input")

    # --- common gate ---
    gate.append(GateCheck(
        "no_forced_ventilation", "fail" if board.forced_ventilation else "pass",
        "The calculation route covers enclosures without forced ventilation.",
        "forced ventilation declared" if board.forced_ventilation else "no forced ventilation",
        "IEC TR 60890 scope (per iTeh preview and secondary summaries); " + SRC_ABB_EIH))
    gate.append(GateCheck(
        "max_1600_a", "pass" if current <= LIMIT_1600_A else "fail",
        "Calculation is limited to assemblies not over 1600 A (10.10.4.3).",
        f"assembly current {current:g} A (max of InA and the sum of incoming I_nc)",
        f"{SRC_ABB_PRES}; {SRC_ABB_WB}; conflicting: {SRC_NIE}"))
    if not board.compartments:
        gate.append(GateCheck("compartments", "needs_input", "The enclosure geometry is known.",
                              "no compartments given", SRC_ABB_EIH))
    req_amb = board.requirements.ambient_max_c
    if req_amb is not None and board.ambient_c < req_amb:
        gate.append(GateCheck(
            "ambient", "needs_input",
            "The calculation ambient is not below the ambient in the specification.",
            f"calculation uses {board.ambient_c:g} degC, specification states {req_amb:g} degC; "
            "confirm which value the device data refers to", "specification"))

    # --- loads complete ---
    missing = [ln.item for ln in load_list if ln.loss_w is None]
    gate.append(GateCheck(
        "loss_data", "needs_input" if missing else "pass",
        "Power-loss data is available for every component and conductor, at its verification "
        "current (I_ng for outgoing circuits).",
        ("missing for: " + ", ".join(missing)) if missing else "complete",
        f"{SRC_ABB_EIH}; {SRC_KEMA}"))

    if route == "10.10.4.2":
        gate.append(GateCheck(
            "single_compartment", "pass" if len(board.compartments) == 1 else "fail",
            "The 630 A route applies to a single-compartment assembly.",
            f"{len(board.compartments)} compartment(s)", f"{SRC_ABB_PRES}; {SRC_ABB_WB}"))
        gate.append(GateCheck(
            "max_630_a", "pass" if current <= LIMIT_630_A else "fail",
            "The single-compartment route is limited to 630 A (10.10.4.2).",
            f"assembly current {current:g} A", SRC_ABB_PRES))
        parts = sum(c.horizontal_partitions for c in board.compartments)
        gate.append(GateCheck(
            "no_partitions", "pass" if parts == 0 else "fail",
            "No internal partition restricts the heat flow (losses assumed evenly spread).",
            f"{parts} horizontal partitions", SRC_ABB_WB))
        gate.extend(_derating_checks(board, loads, SRC_ABB_WB + " (0.8 derating, up to 630 A)"))
        has_diss = board.enclosure_dissipation_w is not None
        gate.append(GateCheck(
            "enclosure_dissipation", "pass" if has_diss and board.enclosure_dissipation_evidence
            else "needs_input",
            "The enclosure maker declares the power loss the empty enclosure can dissipate, "
            "with its reference.",
            f"{board.enclosure_dissipation_w} W; evidence: "
            f"{board.enclosure_dissipation_evidence or 'missing'}", SRC_ABB_WB))
        status = _gate_status(gate)
        if status != "ok":
            return record(status)
        total = sum(ln.loss_w for ln in load_list)
        diss = board.enclosure_dissipation_w
        balance = {"installed_w": total, "dissipatable_w": diss,
                   "utilisation": total / diss, "passes": total <= diss}
        comps = [CompartmentResult(board.compartments[0].id, total)]
        return record("pass" if total <= diss else "fail", comps, balance)

    # --- 10.10.4.3, TR 60890 ---
    gate.extend(_derating_checks(board, loads, f"{SRC_BEAMA}; {SRC_ABB_QT11}"))
    for comp in board.compartments:
        gate.extend(_compartment_gate(comp))
    gate.extend(_confirmation_checks(board))
    no_limit = [c.id for c in board.circuits if c.max_air_temp_c is None]
    gate.append(GateCheck(
        "permissible_air_temp", "needs_input" if no_limit else "pass",
        "Each device has a permissible surrounding air temperature at its loading, from the "
        "device maker's derating data.",
        ("missing for: " + ", ".join(no_limit)) if no_limit else "complete",
        f"{SRC_ABB_QT11}; {SRC_ABB_EIH} (worked example)"))
    status = _gate_status(gate)
    if status != "ok":
        return record(status)

    comps: list[CompartmentResult] = []
    for comp in board.compartments:
        power = sum(ln.loss_w for ln in load_list if ln.compartment == comp.id)
        try:
            rise = tr60890.air_temperature_rise(
                power, comp.height_m, comp.width_m, comp.depth_m, comp.surfaces.model_dump(),
                comp.installation_type, comp.horizontal_partitions, comp.inlet_area_cm2)
        except tr60890.OutOfTableRange as exc:
            gate.append(GateCheck(f"factor_range:{comp.id}", "fail",
                                  "All inputs lie inside the published factor tables.",
                                  f"{comp.id}: {exc}", SRC_ABB_EIH))
            continue
        gate.append(GateCheck(f"factor_range:{comp.id}", "pass",
                              "All inputs lie inside the published factor tables.",
                              f"{comp.id}: in range", SRC_ABB_EIH))
        res = CompartmentResult(
            comp.id, power, rise.ae_m2,
            {"k": rise.k, "d": rise.d, "x": rise.x, "c": rise.c,
             rise.shape_factor_name: rise.shape_factor, "vented": rise.vented,
             "small_enclosure": rise.small_enclosure,
             "installation_type": comp.installation_type},
            rise.dt_half, rise.dt_top, board.ambient_c + rise.dt_half,
            board.ambient_c + rise.dt_top, tables=rise.tables)
        for c in board.circuits:
            if c.compartment != comp.id:
                continue
            assumed = c.height_fraction is None
            z = 1.0 if assumed else c.height_fraction
            t_air = board.ambient_c + rise.rise_at(z)
            margin = c.max_air_temp_c - t_air
            res.components.append(ComponentCheck(c.id, z, assumed, t_air, c.max_air_temp_c,
                                                 margin, "pass" if margin >= 0 else "fail"))
            if assumed:
                notes.append(f"{c.id}: mounting height not given; top-of-section air "
                             "temperature used (conservative)")
        comps.append(res)
    if any(g.status == "fail" for g in gate):
        return record("refused")
    ok = all(cc.status == "pass" for r in comps for cc in r.components)
    return record("pass" if ok else "fail", comps)


def _gate_status(gate: list[GateCheck]) -> str:
    if any(g.status == "fail" for g in gate):
        return "refused"
    if any(g.status == "needs_input" for g in gate):
        return "needs_input"
    return "ok"


def route_label(route: str) -> str:
    return {
        "10.10.4.2": "Verification by calculation, single-compartment assembly not over 630 A "
                     "(AS/NZS 61439.1:2026 / IEC 61439-1:2020 cl. 10.10.4.2): installed power "
                     "loss compared with the enclosure's declared dissipation",
        "10.10.4.3": "Verification by calculation, assembly not over 1600 A "
                     "(AS/NZS 61439.1:2026 / IEC 61439-1:2020 cl. 10.10.4.3) using the "
                     "IEC TR 60890 method",
        "test": "Verification by test (cl. 10.10.2); evidence supplied by the user",
        "derivation": "Verification by derivation from a tested design (cl. 10.10.3); evidence "
                      "supplied by the user",
    }.get(route, route)


STATUS_TEXT = {
    "pass": "PASS: the calculation indicates that the air temperature at every device is within "
            "its stated limit (draft, unsigned)",
    "fail": "FAIL: the calculation indicates that at least one limit is exceeded",
    "refused": "REFUSED: the design is outside the permitted calculation route; boardcheck gives "
               "no calculated result. Use test (10.10.2) or derivation (10.10.3).",
    "needs_input": "NEEDS INPUT: a gate condition is not yet confirmed; no result is given",
    "evidence_route": "EVIDENCE ROUTE: verification relies on the listed test or derivation "
                      "evidence, which boardcheck does not check",
}


def _f(v, fmt=".1f") -> str:
    return "-" if v is None else format(v, fmt)


def render_markdown(r: DVRecord) -> str:
    L: list[str] = []
    L.append(f"# Design verification record, temperature rise: {r.board_id}")
    L.append("")
    L.append(f"> {r.disclaimer}")
    L.append("")
    if r.description:
        L.append(r.description.strip())
        L.append("")
    L.append(f"* Generated: {r.generated} by {r.tool}")
    L.append(f"* Status: **{STATUS_TEXT[r.status]}**")
    L.append(f"* Verification route: {r.route}")
    L.append(f"* Why this route: {r.route_reason}")
    L.append(f"* Assembly current used by the gate: {r.assembly_current_a:g} A")
    L.append(f"* Ambient air temperature used: {r.ambient_c:g} degC")
    L.append("")
    L.append("## Applicability gate")
    L.append("")
    L.append("| Check | Status | Condition (paraphrased) | Detail | Source |")
    L.append("|---|---|---|---|---|")
    for g in r.gate:
        L.append(f"| {g.id} | {g.status} | {g.condition} | {g.detail} | {g.citation} |")
    L.append("")
    L.append("## Loads and power losses")
    L.append("")
    L.append("| Item | Kind | Compartment | I_nc (A) | RDF | Current used (A) | Loss (W) | "
             "I_nc / free-air rating | Basis |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for ln in r.loads:
        ratio = "-" if ln.derating_ratio is None else f"{ln.derating_ratio:.0%}"
        L.append(f"| {ln.item} | {ln.kind} | {ln.compartment} | {_f(ln.inc_a, 'g')} | "
                 f"{_f(ln.rdf, '.2f')} | {_f(ln.current_a, '.0f')} | {_f(ln.loss_w)} | {ratio} | "
                 f"{ln.basis} |")
    L.append("")
    if r.power_balance:
        b = r.power_balance
        L.append("## Power balance (cl. 10.10.4.2 style)")
        L.append("")
        L.append(f"* Installed power loss: {b['installed_w']:.1f} W")
        L.append(f"* Declared dissipatable loss: {b['dissipatable_w']:.1f} W")
        L.append(f"* Utilisation: {b['utilisation']:.1%}; {'within' if b['passes'] else 'above'} "
                 "the declared value")
        L.append("")
    if r.compartments and not r.power_balance:
        L.append("## Results per compartment")
        L.append("")
        for c in r.compartments:
            fx = c.factors
            shape = "f" if "f" in fx else "g"
            L.append(f"### {c.id}")
            L.append("")
            L.append(f"* Power loss P = {c.power_w:.1f} W; effective cooling surface "
                     f"Ae = {c.ae_m2:.3f} m2")
            L.append(f"* Factors: k = {fx['k']:.4f}, d = {fx['d']:g}, x = {fx['x']:g}, "
                     f"c = {fx['c']:.4f}, {shape} = {fx[shape]:.3f}, vented = {fx['vented']}, "
                     f"installation type {fx['installation_type']}")
            L.append(f"* Air at mid-height: rise {c.dt_half_k:.1f} K, temperature "
                     f"{c.t_half_c:.1f} degC")
            L.append(f"* Air at the top: rise {c.dt_top_k:.1f} K, temperature {c.t_top_c:.1f} degC")
            L.append("")
            L.append("| Device | Height fraction | Air temp (degC) | Limit (degC) | Margin (K) | "
                     "Result |")
            L.append("|---|---|---|---|---|---|")
            for cc in c.components:
                h = f"{cc.height_fraction:g}" + (" (assumed top)" if cc.height_assumed else "")
                L.append(f"| {cc.circuit} | {h} | {cc.air_temp_c:.1f} | {cc.max_air_temp_c:g} | "
                         f"{cc.margin_k:+.1f} | {cc.status} |")
            L.append("")
    L.append("## Evidence referenced")
    L.append("")
    if r.evidence:
        L.extend(f"* {e}" for e in r.evidence)
    else:
        L.append("* none given")
    L.append("")
    L.append("## Notes, conflicts and assumptions")
    L.append("")
    L.extend(f"* {n}" for n in r.notes)
    L.append("")
    L.append("## Unverified values")
    L.append("")
    L.extend(f"* {u}" for u in r.unverified)
    L.append("")
    L.append("## Sign-off")
    L.append("")
    L.append("boardcheck does not sign design verifications. The verifying engineer completes "
             "this block after checking every input, condition and factor.")
    L.append("")
    L.append("* Verified by: ____________________")
    L.append("* Date: ____________________")
    L.append("")
    return "\n".join(L)
