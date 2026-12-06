"""Board description: the input format of ``boardcheck dv`` and ``boardcheck rules``.

The format is documented in docs/board-format.md. All values are user inputs.
boardcheck holds no device, enclosure or busbar library: loss data and
permissible air temperatures come from the user, with an evidence reference.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class BoardError(ValueError):
    """Raised for an invalid board file."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


SideCondition = Literal["exposed", "covered", "central", "fictitious"]


class Surfaces(_Model):
    top: Literal["exposed", "covered"] = "exposed"
    front: SideCondition = "exposed"
    rear: SideCondition = "exposed"
    left: SideCondition = "exposed"
    right: SideCondition = "exposed"


class Compartment(_Model):
    """An enclosure, or a section bounded by vertical partitions (a TR 60890 'section')."""

    id: str
    height_m: float = Field(gt=0)
    width_m: float = Field(gt=0)
    depth_m: float = Field(gt=0)
    installation_type: int = Field(ge=1, le=5)
    surfaces: Surfaces = Surfaces()
    horizontal_partitions: int = Field(default=0, ge=0)
    partition_open_area_pct: float | None = Field(default=None, ge=0, le=100)
    inlet_area_cm2: float = Field(default=0.0, ge=0)
    outlet_area_cm2: float = Field(default=0.0, ge=0)
    description: str = ""


class Device(_Model):
    description: str = ""
    free_air_rating_a: float | None = Field(default=None, gt=0)
    pn_w: float | None = Field(default=None, ge=0)
    pn_at_a: float | None = Field(default=None, gt=0)


class Circuit(_Model):
    id: str
    role: Literal["incoming", "outgoing"] = "outgoing"
    compartment: str
    device: Device = Device()
    inc_a: float = Field(gt=0, description="rated current of the circuit, I_nc")
    ing_a: float | None = Field(default=None, gt=0, description="group rated current, I_ng")
    rdf: float | None = Field(default=None, gt=0, le=1)
    loss_w: float | None = Field(default=None, ge=0)
    height_fraction: float | None = Field(default=None, ge=0, le=1)
    max_air_temp_c: float | None = None
    evidence: str = ""


class Conductor(_Model):
    """A busbar or connection run. Give ``loss_w``, maker data, or busbar geometry."""

    id: str
    compartment: str
    loss_w: float | None = Field(default=None, ge=0)
    # maker-table style: loss per metre at a rated current (all phases or per phase)
    w_per_m_at_rated: float | None = Field(default=None, ge=0)
    rated_a: float | None = Field(default=None, gt=0)
    # geometry style
    material: Literal["copper", "aluminium"] | None = None
    width_mm: float | None = Field(default=None, gt=0)
    thickness_mm: float | None = Field(default=None, gt=0)
    bars_per_phase: int = Field(default=1, ge=1)
    temp_c: float = 70.0
    ac_factor: float = Field(default=1.0, ge=1.0)
    phases: int = Field(default=3, ge=1)
    # common
    length_m: float | None = Field(default=None, gt=0)
    current_a: float | None = Field(default=None, ge=0)
    evidence: str = ""


class OtherLoss(_Model):
    id: str
    compartment: str
    loss_w: float = Field(ge=0)
    evidence: str = ""


class Confirmations(_Model):
    """Conditions of the calculation route that only a person can confirm."""

    eddy_losses_negligible: bool | None = None
    even_loss_distribution: bool | None = None
    air_circulation_unimpeded: bool | None = None


class ReferenceDesign(_Model):
    id: str
    icw_ka: float | None = None
    icw_s: float | None = None
    ipk_ka: float | None = None
    report: str = ""


class ShortCircuit(_Model):
    icw_ka: float | None = None
    icw_s: float | None = None
    ipk_ka: float | None = None
    basis: Literal["test", "reference_design", "calculation", "device_icu", "unknown"] = "unknown"
    reference_design: ReferenceDesign | None = None
    checklist: dict[str, bool | None] = Field(default_factory=dict)
    prospective_ka: float | None = None
    cutoff_current_ka: float | None = None


class ArcProtection(_Model):
    approach: Literal["separation", "auto_disconnection", "both", "none"] | None = None
    separation_confirmed: bool | None = None
    clearing_time_evidence: str = ""


class ZdTest(_Model):
    report: str = ""
    current_ka: float | None = None
    duration_s: float | None = None


class Design(_Model):
    form: str | None = None
    ip: str | None = None
    ip_evidence: str = ""
    short_circuit: ShortCircuit = ShortCircuit()
    arc: ArcProtection = ArcProtection()
    zd_test: ZdTest | None = None
    busbar_material: str | None = None


class Requirements(_Model):
    """Requirements from the specification. Fill from confirmed extractor output."""

    rated_current_a: float | None = None
    icw_ka: float | None = None
    icw_s: float | None = None
    ipk_ka: float | None = None
    form: str | None = None
    ip: str | None = None
    zd_required: bool | None = None
    zd_current_ka: float | None = None
    zd_duration_s: float | None = None
    ambient_max_c: float | None = None
    busbar_material: str | None = None
    preferred_brands: list[str] = Field(default_factory=list)


Route = Literal["auto", "10.10.4.2", "10.10.4.3", "test", "derivation"]


class Board(_Model):
    id: str
    description: str = ""
    rated_current_a: float = Field(gt=0, description="rated current of the assembly, InA")
    ambient_c: float = 35.0
    forced_ventilation: bool = False
    rdf: float | None = Field(default=None, gt=0, le=1)
    verification_route: Route = "auto"
    route_evidence: list[str] = Field(default_factory=list)
    enclosure_dissipation_w: float | None = Field(default=None, gt=0)
    enclosure_dissipation_evidence: str = ""
    compartments: list[Compartment] = Field(default_factory=list)
    circuits: list[Circuit] = Field(default_factory=list)
    conductors: list[Conductor] = Field(default_factory=list)
    other_losses: list[OtherLoss] = Field(default_factory=list)
    confirmations: Confirmations = Confirmations()
    design: Design = Design()
    requirements: Requirements = Requirements()
    assumptions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_refs(self) -> Board:
        ids = [c.id for c in self.compartments]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate compartment id")
        known = set(ids)
        for group in (self.circuits, self.conductors, self.other_losses):
            for item in group:
                if item.compartment not in known:
                    raise ValueError(f"{item.id}: unknown compartment {item.compartment!r}")
        cids = [c.id for c in self.circuits]
        if len(cids) != len(set(cids)):
            raise ValueError("duplicate circuit id")
        return self

    def compartment(self, cid: str) -> Compartment:
        for c in self.compartments:
            if c.id == cid:
                return c
        raise KeyError(cid)


def board_from_dict(data: dict) -> Board:
    if not isinstance(data, dict):
        raise BoardError("board file must be a mapping")
    try:
        return Board.model_validate(data)
    except ValidationError as exc:
        raise BoardError(str(exc)) from exc


def load_board(path: str | Path) -> Board:
    text = Path(path).read_text(encoding="utf-8")
    return board_from_dict(yaml.safe_load(text))
