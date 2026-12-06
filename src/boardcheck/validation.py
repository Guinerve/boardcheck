"""Validation cases built from public documents. Used by tests and docs/validation.md."""

from __future__ import annotations

from dataclasses import dataclass

from . import tr60890

# Siemens, "IEC 61439 @ SIVACON S4" design-verification deck, 07.02.2022,
# slide "Verification of temperature rise (10.10)", page 33. Public copy:
# https://corporate.kafkas.gr/wp-content/uploads/2023/11/sivacon-s4-iec-61439-design-verification-2.pdf
# Everything the slide states is below. It does not state the enclosure height
# or depth, the installation type, the ambient, the internal temperatures, the
# device list or how SIMARIS derives the "emitable" loss.
SIEMENS_S4 = {
    "source": "Siemens SIVACON S4 IEC 61439 DV deck (07.02.2022), p. 33",
    "emitable_w": 589.1,
    "busbar_w": 261.0,
    "feeders_w": 102.4,
    "addition_w": 5.1,
    "rdf": 0.80,
    "field_widths_m": {"incomer": 0.6, "outgoing": 0.8, "cable": 0.4},
    "openings_mm": 0,
    "outgoing_units_drawn": 9,
}


@dataclass
class SiemensComparison:
    installed_w: float
    emitable_w: float
    utilisation: float
    passes: bool
    feeders_at_rdf1_w: float
    sensitivity: list[dict]


def siemens_comparison(heights=(2.0, 2.2), depths=(0.5, 0.6, 0.8)) -> SiemensComparison:
    """Reproduce what the slide allows, plus a labelled sensitivity study.

    1. The power balance: installed loss = busbars + feeders + addition,
       compared with the emitable loss.
    2. Feeder loss at RDF 1.0 if it scales with current squared (assumption).
    3. Sensitivity (assumptions, not Siemens data): the three fields as
       wall-standing TR 60890 sections (rear covered; end sections type 4,
       middle section type 5) without vents, with the loss shared in proportion
       to width. For each assumed height and depth, the top-air rise of the
       sections at the installed loss and at the emitable loss.
    """
    s = SIEMENS_S4
    installed = s["busbar_w"] + s["feeders_w"] + s["addition_w"]
    feeders_rdf1 = s["feeders_w"] / s["rdf"] ** 2
    widths = s["field_widths_m"]
    total_w = sum(widths.values())
    layout = {
        "incomer": (4, {"left": "exposed", "right": "central"}),
        "outgoing": (5, {"left": "central", "right": "central"}),
        "cable": (4, {"left": "central", "right": "exposed"}),
    }
    rows = []
    for h in heights:
        for d in depths:
            row = {"height_m": h, "depth_m": d}
            for label, power in (("installed", installed), ("emitable", s["emitable_w"])):
                worst: float | None = 0.0
                for name, w in widths.items():
                    itype, sides = layout[name]
                    surf = {"top": "exposed", "front": "exposed", "rear": "covered", **sides}
                    try:
                        rise = tr60890.air_temperature_rise(power * w / total_w, h, w, d, surf,
                                                            itype)
                    except tr60890.OutOfTableRange:
                        worst = None  # a section lies outside the published tables
                        break
                    worst = max(worst, rise.dt_top)
                row[f"dt_top_{label}_k"] = worst
            rows.append(row)
    return SiemensComparison(installed, s["emitable_w"], installed / s["emitable_w"],
                             installed <= s["emitable_w"], feeders_rdf1, rows)


# ABB SACE Electrical installation handbook, 6th ed. (2010), 1SDC010002D0206,
# Annex B worked example, printed pp. 254-256.
ABB_EIH_EXAMPLE = {
    "source": "ABB EIH 1SDC010002D0206 Annex B, pp. 254-256",
    "power_w": 784.0,  # ABB's rounded total; the listed items sum to 783.2 W
    "ae_m2": 8.75,
    "k": 0.112,
    "dt_half_k": 23.8,
    "c": 1.255,
    "dt_top_k": 29.8,
}
