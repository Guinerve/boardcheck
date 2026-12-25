"""Regenerate every README figure from real boardcheck runs.

Usage (from the repo root):

    uv run --group figures python scripts/make_figures.py
    uv run --group figures python scripts/make_figures.py --png /some/dir  # also PNG previews

Each figure is written twice, as ``assets/<name>-light.svg`` and
``assets/<name>-dark.svg``, for GitHub's light and dark themes. The README
switches between them with ``<picture>`` and ``prefers-color-scheme``.
Backgrounds are transparent. Text is drawn as paths, so every machine renders
the same glyphs (DejaVu Sans, bundled with matplotlib).

Every number on a figure comes from running boardcheck (and, for the DXF
figure, the sibling Faultline checkout on the network boardcheck exports).
Nothing is typed in by hand except the ABB and Siemens reference values, which
the script reads from ``boardcheck.validation``, plus axis limits, colours and
wording. The script prints the numbers it used, so a reviewer can compare them
with the README.

The palette and sizes follow ``_owner-notes/visual-style.md`` in the parent
workspace (shared by faultline, hushgrid, boardcheck and protected-dispatch).
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import ezdxf
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle

from boardcheck import load_board
from boardcheck.dv import build_record
from boardcheck.extract import evaluate_corpus, extract_file
from boardcheck.rules import run_rules
from boardcheck.sld import make_demo_dxf, read_dxf, to_faultline_yaml
from boardcheck.tr60890 import air_temperature_rise
from boardcheck.validation import ABB_EIH_EXAMPLE, SIEMENS_S4, siemens_comparison

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
ASSETS = ROOT / "assets"
CORPUS = ROOT / "corpus"
GENERATED = "figure-run"  # fixed record date, so the run does not depend on the clock

# The DXF figure runs Faultline on the exported network. Use the sibling
# checkout, as the round-trip test does (override with FAULTLINE_SRC).
_FL = Path(os.environ.get("FAULTLINE_SRC", ROOT.parent / "faultline" / "src"))
if (_FL / "faultline" / "__init__.py").exists() and str(_FL) not in sys.path:
    sys.path.append(str(_FL))

# --------------------------------------------------------------------- style

WIDTH_IN = 8.8  # 880 px at 100 dpi, the width of a GitHub README column
BASE_PT = 10.5


@dataclass(frozen=True)
class Theme:
    name: str
    ink: str  # primary text and lines
    muted: str  # secondary text, axis labels
    faint: str  # grid lines, spines
    neutral: str  # neutral data (other sections, context)
    accent: str  # the repo accent (boardcheck: violet)
    accent_soft: str  # accent at low weight, for fills
    fail: str  # generic fail (Okabe-Ito vermillion)
    warn: str  # generic warn (Okabe-Ito orange)
    ok: str  # pass (Okabe-Ito bluish green)
    undecided: str  # grey for "the method cannot decide" or "needs input"
    survival: str
    sensitivity: str
    selectivity: str
    cell_text: str  # text on status-coloured cells (always dark)


LIGHT = Theme(
    name="light", ink="#1F2328", muted="#59636E", faint="#D1D9E0", neutral="#8C959F",
    accent="#7B4FBF", accent_soft="#7B4FBF", fail="#D55E00", warn="#E69F00", ok="#009E73",
    undecided="#B7BDC5", survival="#D55E00", sensitivity="#E69F00", selectivity="#F0E442",
    cell_text="#111111",
)
DARK = Theme(
    name="dark", ink="#E6EDF3", muted="#9198A1", faint="#3D444D", neutral="#8C959F",
    accent="#B79CF0", accent_soft="#B79CF0", fail="#D55E00", warn="#E69F00", ok="#009E73",
    undecided="#8C959F", survival="#D55E00", sensitivity="#E69F00", selectivity="#F0E442",
    cell_text="#111111",
)


def apply_theme(t: Theme) -> None:
    plt.rcdefaults()
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": BASE_PT,
        "axes.titlesize": BASE_PT + 1,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.labelsize": BASE_PT,
        "axes.labelcolor": t.muted,
        "axes.edgecolor": t.faint,
        "axes.linewidth": 0.8,
        "axes.facecolor": "none",
        "axes.grid": True,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "grid.color": t.faint,
        "grid.linewidth": 0.6,
        "grid.alpha": 0.8,
        "xtick.color": t.muted,
        "ytick.color": t.muted,
        "xtick.labelsize": BASE_PT - 1,
        "ytick.labelsize": BASE_PT - 1,
        "text.color": t.ink,
        "figure.facecolor": "none",
        "savefig.facecolor": "none",
        "savefig.transparent": True,
        "svg.fonttype": "path",
        "svg.hashsalt": "boardcheck",
        "legend.frameon": False,
    })


PREVIEW_DIR: Path | None = None  # set by --png DIR, for checking the figures by eye


def save(fig, name: str, t: Theme) -> Path:
    ASSETS.mkdir(exist_ok=True)
    path = ASSETS / f"{name}-{t.name}.svg"
    fig.savefig(path, format="svg", metadata={"Date": None, "Creator": None})
    if PREVIEW_DIR is not None:
        PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        bg = "#FFFFFF" if t.name == "light" else "#0D1117"
        fig.savefig(PREVIEW_DIR / f"{name}-{t.name}.png", dpi=100, facecolor=bg,
                    transparent=False)
    plt.close(fig)
    return path


def canvas(height_in: float):
    """A figure with one full-size axes whose data units are inches.

    Used for diagrams, where text and boxes are placed by hand. Text widths
    are measured with the renderer, so wrapped and highlighted text lines up.
    """
    fig = plt.figure(figsize=(WIDTH_IN, height_in))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, WIDTH_IN)
    ax.set_ylim(0, height_in)
    ax.axis("off")
    return fig, ax


def text_width_in(fig, s: str, size: float, weight: str = "normal") -> float:
    r = fig.canvas.get_renderer()
    t = fig.text(0, 0, s, fontsize=size, fontweight=weight)
    w = t.get_window_extent(r).width / fig.dpi
    t.remove()
    return w


def box(ax, x, y, w, h, *, edge, face="none", face_alpha=1.0, lw=1.2, r=0.06):
    if face != "none":
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                    facecolor=face, alpha=face_alpha, edgecolor="none"))
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                facecolor="none", edgecolor=edge, lw=lw))


def arrow(ax, p, q, t: Theme, colour=None, lw=1.1, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=11,
                                 color=colour or t.muted, lw=lw, shrinkA=0, shrinkB=0,
                                 linestyle=ls))


def fmt_a(x: float) -> str:
    return f"{x:,.1f} A"


# ---------------------------------------------------------------------- data


@dataclass
class Boards:
    b400: object
    b1250: object
    b2500: object
    r400: object
    r1250: object
    r2500: object
    rules1250: object


def boards() -> Boards:
    b = {n: load_board(EX / f"{n}.yaml") for n in
         ("board_400_single", "board_1250", "board_2500_refused")}
    r = {n: build_record(x, generated=GENERATED) for n, x in b.items()}
    assert r["board_400_single"].status == "pass"
    assert r["board_1250"].status == "pass"
    assert r["board_2500_refused"].status == "refused"
    return Boards(b["board_400_single"], b["board_1250"], b["board_2500_refused"],
                  r["board_400_single"], r["board_1250"], r["board_2500_refused"],
                  run_rules(b["board_1250"]))


def least_margin(rec):
    comps = [(cc, c) for c in rec.compartments for cc in c.components]
    return min(comps, key=lambda p: p[0].margin_k)


# ------------------------------------------------------------------- hero


def fig_hero(d: Boards, t: Theme):
    """The 1250 A board's DV record as a picture: sections, air profile, device margins."""
    board, rec = d.b1250, d.r1250
    comps = {c.id: c for c in board.compartments}
    res = {c.id: c for c in rec.compartments}
    circuits = {c.id: c for c in board.circuits}
    worst, worst_comp = least_margin(rec)

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(WIDTH_IN, 4.9), sharey=True,
                                 layout="constrained", gridspec_kw={"width_ratios": [1.0, 1.2]})
    hmax = max(c.height_m for c in board.compartments)

    # ---- left: front elevation of the sections, to scale ----
    x = 0.0
    centres = {}
    for cid, comp in comps.items():
        r = res[cid]
        hot = cid == worst_comp.id
        edge = t.accent if hot else t.ink
        a1.add_patch(Rectangle((x, 0), comp.width_m, comp.height_m, facecolor=t.accent,
                               alpha=0.10 if hot else 0.0, edgecolor="none"))
        a1.add_patch(Rectangle((x, 0), comp.width_m, comp.height_m, facecolor="none",
                               edgecolor=edge, lw=1.8 if hot else 1.1))
        cx = x + comp.width_m / 2
        centres[cid] = cx
        name, _, role = cid.partition("-")
        a1.text(cx, comp.height_m + 0.2, f"{name} {role}", ha="center", va="bottom",
                color=edge, fontsize=BASE_PT - 1, fontweight="bold")
        a1.text(cx, comp.height_m + 0.06, f"{r.power_w:.0f} W", ha="center", va="bottom",
                color=t.muted, fontsize=BASE_PT - 1.5)
        a1.text(cx, -0.06, f"{comp.width_m:g} m", ha="center", va="top", color=t.muted,
                fontsize=BASE_PT - 2)
        # partitions: the board file gives a count, not positions, so they are spread evenly
        n = comp.horizontal_partitions
        for k in range(1, n + 1):
            yy = comp.height_m * k / (n + 1)
            # stop the line at a device box, so that it does not cross the label
            hit = any(abs(cc.height_fraction * comp.height_m - yy) < 0.08
                      for cc in r.components)
            parts = [(x + 0.03, cx - 0.26), (cx + 0.26, x + comp.width_m - 0.03)] if hit \
                else [(x + 0.03, x + comp.width_m - 0.03)]
            for xa, xb in parts:
                a1.plot([xa, xb], [yy, yy], color=edge, lw=1.0, ls=(0, (4, 2.5)))
        if n:
            a1.text(cx, comp.height_m / (n + 1) - 0.12,
                    f"{n} partitions, {comp.partition_open_area_pct:g} % open",
                    ha="center", va="top", color=t.muted, fontsize=BASE_PT - 2.5)
        # vents: inlet slots at the bottom, outlet slots at the top
        if comp.inlet_area_cm2 > 0:
            for yy, label in ((0.06, f"inlet {comp.inlet_area_cm2:g} cm²"),
                              (comp.height_m - 0.1, f"outlet {comp.outlet_area_cm2:g} cm²")):
                for k in range(4):
                    xs = x + 0.14 + k * 0.07
                    a1.plot([xs, xs + 0.04], [yy, yy], color=t.muted, lw=2.0,
                            solid_capstyle="butt")
                a1.text(x + 0.14, yy + (0.05 if yy < 1 else -0.05), label, color=t.muted,
                        va="bottom" if yy < 1 else "top", fontsize=BASE_PT - 2.5)
        # devices at their stated mounting heights
        for cc in r.components:
            c = circuits[cc.circuit]
            yy = cc.height_fraction * comp.height_m
            bw, bh = 0.48, 0.13
            a1.add_patch(Rectangle((cx - bw / 2, yy - bh / 2), bw, bh, facecolor=t.neutral,
                                   alpha=0.35, edgecolor=t.ink, lw=0.8))
            kind = (c.device.description or "").split(",")[0]
            a1.text(cx, yy, f"{cc.circuit} {kind}".strip(), ha="center", va="center",
                    color=t.ink, fontsize=BASE_PT - 2.5)
        x += comp.width_m
    a1.set_xlim(-0.05, x + 0.05)
    a1.set_ylim(-0.2, hmax + 0.55)
    a1.set_xticks([])
    a1.spines["bottom"].set_visible(False)
    a1.grid(False)
    a1.set_ylabel("Height above floor (m)")
    a1.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([0, 0.5, 1.0, 1.5, 2.0]))
    a1.set_title("Front elevation (partition positions assumed)", color=t.ink,
                 fontsize=BASE_PT, fontweight="normal")

    # ---- right: air temperature against height, devices against their limits ----
    amb = rec.ambient_c
    z = np.linspace(0, 1, 101)
    for cid, comp in comps.items():
        r = res[cid]
        rise = air_temperature_rise(r.power_w, comp.height_m, comp.width_m, comp.depth_m,
                                    comp.surfaces.model_dump(), comp.installation_type,
                                    comp.horizontal_partitions, comp.inlet_area_cm2)
        assert abs(rise.dt_half - r.dt_half_k) < 1e-9 and abs(rise.dt_top - r.dt_top_k) < 1e-9
        hot = cid == worst_comp.id
        colour = t.accent if hot else t.neutral
        temps = [amb + rise.rise_at(v) for v in z]
        a2.plot(temps, z * comp.height_m, color=colour, lw=2.6 if hot else 1.5, zorder=3)
        name = cid.split("-")[0]
        a2.text(r.t_top_c, comp.height_m + 0.05, f"{name}", ha="center", va="bottom",
                color=colour, fontsize=BASE_PT - 1, fontweight="bold")
        if hot:
            for yy, tc, what in ((comp.height_m / 2, r.t_half_c, "mid-height"),
                                 (comp.height_m, r.t_top_c, "top")):
                a2.plot([tc], [yy], "o", color=colour, ms=5.5, zorder=5)
            a2.annotate(f"{r.t_half_c:.1f} °C at\nmid-height\n(+{r.dt_half_k:.1f} K)",
                        xy=(r.t_half_c, comp.height_m / 2), xytext=(43.2, 0.45),
                        color=colour, fontsize=BASE_PT - 2, va="center", fontweight="bold",
                        arrowprops={"arrowstyle": "-", "color": colour, "lw": 0.7})
            a2.text(r.t_top_c + 0.8, comp.height_m - 0.1,
                    f"{r.t_top_c:.1f} °C, top (+{r.dt_top_k:.1f} K)",
                    color=colour, fontsize=BASE_PT - 2, va="center", fontweight="bold")
        for cc in r.components:
            yy = cc.height_fraction * comp.height_m
            a2.plot([cc.air_temp_c, cc.max_air_temp_c], [yy, yy], color=t.ok, lw=2.2,
                    solid_capstyle="butt", zorder=2)
            a2.plot([cc.air_temp_c], [yy], "o", color=colour, ms=4.5, zorder=4)
            a2.plot([cc.max_air_temp_c] * 2, [yy - 0.045, yy + 0.045], color=t.ink, lw=1.4,
                    zorder=4)
            is_worst = cc.circuit == worst.circuit
            a2.text(cc.max_air_temp_c + 0.4, yy,
                    f"{cc.circuit} {cc.margin_k:+.1f} K {cc.status}",
                    va="center", color=t.ink, fontsize=BASE_PT - 2,
                    fontweight="bold" if is_worst else "normal")
    a2.axvline(amb, color=t.muted, lw=0.9, ls=(0, (3, 2)))
    a2.text(amb + 0.3, 0.04, f"ambient {amb:g} °C", color=t.muted, fontsize=BASE_PT - 2.5,
            rotation=90, va="bottom")
    a2.text(56.6, 0.06, "green bar: margin from the\nair around the device to its\n"
            "permissible air limit (tick)", color=t.muted, fontsize=BASE_PT - 2.5,
            va="center", linespacing=1.25)
    a2.grid(axis="y", visible=False)  # the lines would strike through the device labels
    a2.set_xlim(33, 70)
    a2.set_xlabel("Air temperature around the device (°C)")
    a2.tick_params(axis="y", labelleft=False)
    a2.set_title("Air temperature profile and device margins", color=t.ink,
                 fontsize=BASE_PT, fontweight="normal")
    fig.suptitle(f"Synthetic 1250 A board: all {sum(len(c.components) for c in rec.compartments)}"
                 f" devices pass, {worst.circuit} has the least margin "
                 f"({worst.margin_k:.1f} K)", x=0.01, ha="left", fontsize=BASE_PT + 1,
                 fontweight="bold", color=t.ink)
    return fig


# ------------------------------------------------------------------- gate


def fig_gate(d: Boards, t: Theme):
    """The applicability gate as a decision flow, with the three example boards."""
    H = 5.3
    fig, ax = canvas(H)
    fs, fsb = BASE_PT - 1.5, BASE_PT - 2.5
    lx, lw = 0.15, 4.2  # decision column
    ox, ow = 5.15, 3.5  # outcome column

    def decision(y, h, head, body=""):
        box(ax, lx, y, lw, h, edge=t.faint, lw=1.2)
        ax.text(lx + 0.12, y + h - 0.1, head, fontweight="bold", color=t.ink, fontsize=fs,
                va="top")
        if body:
            ax.text(lx + 0.12, y + h - 0.33, body, color=t.muted, fontsize=fsb, va="top",
                    linespacing=1.35)

    def outcome(y, h, head, body, face=None):
        """Status outcome (filled, dark text) or calculation outcome (accent outline)."""
        if face is None:
            box(ax, ox, y, ow, h, edge=t.accent, face=t.accent, face_alpha=0.12, lw=1.3)
            tc, bc = t.ink, t.muted
        else:
            box(ax, ox, y, ow, h, edge="none", face=face, lw=0)
            tc = bc = t.cell_text
        ax.text(ox + 0.12, y + h - 0.09, head, fontweight="bold", color=tc, fontsize=fs,
                va="top")
        ax.text(ox + 0.12, y + h - 0.3, body, color=bc, fontsize=fsb, va="top",
                linespacing=1.3)

    def example(y, text, verdict=None, on_fill=False):
        """One example board's result. A verdict gets a status cell with its word."""
        x = ox + 0.12
        colour = t.cell_text if on_fill else t.ink
        if verdict:
            cw = text_width_in(fig, verdict, fsb, "bold") + 0.14
            box(ax, x, y - 0.1, cw, 0.2, edge="none", face=t.ok, r=0.03)
            ax.text(x + 0.07, y, verdict, color=t.cell_text, fontsize=fsb, va="center",
                    fontweight="bold")
            x += cw + 0.08
        ax.text(x, y, text, color=colour, fontsize=fsb, va="center", fontweight="bold")

    def yes_no(p, q, label, colour=None):
        arrow(ax, p, q, t, colour)
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        horiz = abs(p[1] - q[1]) < 1e-6
        ax.text(mx + (0 if horiz else 0.08), my + (0.06 if horiz else 0), label, color=t.muted, fontsize=fsb,
                ha="center" if horiz else "left", va="bottom" if horiz else "center")

    ax.text(0.15, H - 0.12, "The applicability gate: boardcheck calculates only inside the "
            "public calculation routes", fontweight="bold", color=t.ink, fontsize=BASE_PT + 1,
            va="top")

    # rows (y, h)
    r1, r2, r3, r4 = (4.25, 0.5), (3.1, 0.82), (2.05, 0.7), (0.15, 1.6)
    decision(*r1, "1  Forced ventilation?", "fans are outside the calculation method")
    decision(*r2, "2  Assembly current over 1600 A? (cl. 10.10.4.3)",
             "Sources conflict above 1600 A: ABB's 2011-edition workbook says\n"
             "test; one secondary source says comparison plus calculation.\n"
             "boardcheck refuses and writes the conflict into every record.")
    decision(*r3, "3  Single-compartment route? (cl. 10.10.4.2)",
             "one compartment, not over 630 A, no horizontal partitions, a\n"
             "declared enclosure dissipation, and the same 80 % derating")
    decision(*r4, "4  cl. 10.10.4.3 conditions (IEC TR 60890 method)",
             "each circuit's I_nc at most 80 % of its device's free-air rating\n"
             "at most 3 horizontal partitions, each at least 50 % open\n"
             "vent outlet at least 1.1 x the inlet\n"
             "sections not wider than about 1.5 m\n"
             "every input inside the published factor tables\n"
             "3 conditions confirmed by a person (eddy losses, even loss\n"
             "spread, free air circulation); loss data and an air limit per device")

    # vertical "no" arrows between decisions
    cx = lx + 0.35
    for (ya, _ha), (yb, hb) in ((r1, r2), (r2, r3), (r3, r4)):
        yes_no((cx, ya), (cx, yb + hb), "no")

    # outcomes
    gate_n = len(d.r1250.gate)
    worst, _ = least_margin(d.r1250)
    bal = d.r400.power_balance
    ref_top = (3.1, 1.65)
    outcome(*ref_top, "REFUSED",
            "No calculated result and no temperatures.\n"
            "Use test (cl. 10.10.2) or derivation from a\n"
            "tested design (cl. 10.10.3).", t.fail)
    yes_no((lx + lw, r1[0] + r1[1] / 2), (ox, r1[0] + r1[1] / 2), "yes")
    yes_no((lx + lw, r2[0] + r2[1] / 2), (ox, r2[0] + r2[1] / 2), "yes")
    outcome(2.05, 0.7, "Power balance",
            "installed loss against declared loss: pass or fail")
    yes_no((lx + lw, r3[0] + r3[1] / 2), (ox, r3[0] + r3[1] / 2), "yes")

    # row 4 has three outcomes
    o_calc, o_ref, o_need = (1.12, 0.78), (0.6, 0.38), (0.15, 0.36)
    outcome(*o_calc, "Calculate the air temperature",
            "rise at mid-height and top, per device: pass or fail")
    box(ax, ox, o_ref[0], ow, o_ref[1], edge="none", face=t.fail)
    ax.text(ox + 0.12, o_ref[0] + o_ref[1] / 2, "REFUSED: a condition fails",
            fontweight="bold", color=t.cell_text, fontsize=fs, va="center")
    box(ax, ox, o_need[0], ow, o_need[1], edge="none", face=t.undecided)
    ax.text(ox + 0.12, o_need[0] + o_need[1] / 2, "NEEDS INPUT: a value or confirmation is "
            "missing", fontweight="bold", color=t.cell_text, fontsize=fsb + 0.5,
            va="center")
    p = (lx + lw, r4[0] + r4[1] / 2)
    for (yy, hh), label in ((o_calc, "all met"), (o_ref, "one fails"),
                            (o_need, "missing")):
        q = (ox, yy + hh / 2)
        xv = p[0] + 0.1  # shared vertical line, then one level arrow per outcome
        ax.plot([p[0], xv, xv], [p[1], p[1], q[1]], color=t.muted, lw=1.1)
        arrow(ax, (xv, q[1]), q, t)
        ax.text((xv + ox) / 2, q[1] + 0.04, label, color=t.muted, fontsize=fsb,
                ha="center", va="bottom")

    # the three example boards, at the outcome each one reached
    example(ref_top[0] + 0.2, f"Example: 2500 A board, {d.r2500.assembly_current_a:g} A is "
            "over 1600 A", on_fill=True)
    example(2.05 + 0.14, f"400 A board: {bal['installed_w']:.1f} of "
            f"{bal['dissipatable_w']:g} W ({bal['utilisation']:.0%})", d.r400.status)
    example(o_calc[0] + 0.17, f"1250 A board: {gate_n} checks; {worst.circuit} margin "
            f"{worst.margin_k:.1f} K", d.r1250.status)
    return fig


# ------------------------------------------------------------------- pipeline


@dataclass
class PipelineCounts:
    spec_values: int
    spec_name: str
    rules: int
    gate: int
    sections: int
    status: str
    nodes: int
    elements: int
    fl_counterexamples: int | None
    fl_faults: int | None


def fig_pipeline(c: PipelineCounts, t: Theme):
    H = 4.0
    fig, ax = canvas(H)
    fs, fsb = BASE_PT - 1, BASE_PT - 2.5
    cols = [0.12, 2.32, 4.52, 6.72]
    w, h = 1.98, 0.86
    rows = {"A": 2.76, "B": 1.48, "C": 0.12}
    fl = ("0 counterexamples" if c.fl_counterexamples == 0 else
          f"{c.fl_counterexamples} counterexamples") if c.fl_counterexamples is not None \
        else "needs ../faultline"
    boxes = {
        ("A", 0): ("Specification text", "Markdown or plain text\n(synthetic or public)"),
        ("A", 1): ("Extractor", (f"{c.spec_values} typed values from {c.spec_name},\n"
                                "each with its sentence,\nline, span and confidence")),
        ("A", 2): ("A person confirms", ("values start 'unconfirmed';\nconfirmed ones become "
                                        "the\nboard's requirements block")),
        ("A", 3): ("Rule engine", (f"{c.rules} AS/NZS rules on the\n1250 A example: arc, form,\n"
                                  "IP, ZD, short circuit")),
        ("B", 0): ("Board YAML", ("geometry, circuits, I_nc,\nRDF, losses, air limits,\n"
                                 "evidence references")),
        ("B", 1): ("Applicability gate", (f"{c.gate} checks on the 1250 A\nexample; refuses "
                                         "outside\nthe calculation routes")),
        ("B", 2): ("TR 60890 calculation", (f"{c.sections} sections: air rise at\nmid-height "
                                           "and top,\nmargin per device")),
        ("B", 3): ("DV record", (f"Markdown and JSON;\nstatus {c.status}, unsigned,\n"
                                "unverified values listed")),
        ("C", 0): ("SLD drawing (DXF)", "blocks with attributes,\nwires and buses"),
        ("C", 1): ("SLD graph", (f"{c.nodes} nodes, {c.elements} elements;\nCSV device "
                                "schedule")),
        ("C", 2): ("Faultline network", ("YAML export; values come\nonly from block "
                                        "attributes")),
        ("C", 3): ("faultline check", f"demo drawing:\n{fl} in\n"
                                      f"{c.fl_faults} solved faults" if c.fl_faults else fl),
    }
    hi = {("B", 1), ("B", 3)}
    for (r, k), (head, body) in boxes.items():
        x0, y0 = cols[k], rows[r]
        on = (r, k) in hi
        box(ax, x0, y0, w, h, edge=t.accent if on else t.faint,
            face=t.accent if on else "none", face_alpha=0.12, lw=1.3)
        ax.text(x0 + 0.1, y0 + h - 0.09, head, fontweight="bold", color=t.ink, fontsize=fs,
                va="top")
        ax.text(x0 + 0.1, y0 + h - 0.3, body, color=t.muted, fontsize=fsb, va="top",
                linespacing=1.3)
    for r, y_row in rows.items():
        for k in range(3):
            if r == "A" and k == 2:
                continue
            y = y_row + h / 2
            arrow(ax, (cols[k] + w, y), (cols[k + 1], y), t)
    # confirmed requirements go into the board file (upper path); the board file
    # feeds the rule engine (lower path). The two paths do not cross.
    ya = rows["A"]
    yb = rows["B"] + h
    y_hi, y_lo = ya - 0.11, yb + 0.11
    xc, xin, xout = cols[2] + w / 2, cols[0] + 0.3 * w, cols[0] + 0.8 * w
    ax.plot([xc, xc, xin], [ya, y_hi, y_hi], color=t.muted, lw=1.1)
    arrow(ax, (xin, y_hi), (xin, yb), t)
    ax.plot([xout, xout, cols[3] + w / 2], [yb, y_lo, y_lo], color=t.muted, lw=1.1)
    arrow(ax, (cols[3] + w / 2, y_lo), (cols[3] + w / 2, ya), t)
    ax.text(0.12, H - 0.1, "How boardcheck works (counts from the examples in this repo)",
            fontweight="bold", color=t.ink, fontsize=BASE_PT + 1, va="top")
    ax.text(0.12, rows["C"] + h + 0.1, "SLD reader: an independent path to Faultline",
            color=t.muted, fontsize=fsb, va="bottom")
    return fig


# ------------------------------------------------------------------- validation


@dataclass
class Validation:
    abb_half: float
    abb_top: float
    ours_half: float
    ours_top: float
    siemens: object


def validation_data() -> Validation:
    rec = build_record(load_board(EX / "abb_eih_annex_b.yaml"), generated=GENERATED)
    c = rec.compartments[0]
    return Validation(ABB_EIH_EXAMPLE["dt_half_k"], ABB_EIH_EXAMPLE["dt_top_k"], c.dt_half_k,
                      c.dt_top_k, siemens_comparison())


def fig_validation(v: Validation, t: Theme):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(WIDTH_IN, 3.9), layout="constrained",
                                 gridspec_kw={"width_ratios": [1, 1.25]})
    # ---- ABB worked example ----
    rows = [("top of the\nenclosure", v.abb_top, v.ours_top),
            ("mid-height", v.abb_half, v.ours_half)]
    for k, (label, ref, ours) in enumerate(rows):
        a1.plot([ref, ours], [k, k], color=t.faint, lw=2, zorder=1)
        a1.plot([ref], [k], "o", ms=9, mfc="none", mec=t.ink, mew=1.5, zorder=3)
        a1.plot([ours], [k], "o", ms=6.5, color=t.accent, zorder=4)
        a1.text(ref - 0.2, k + 0.2, f"ABB {ref:.1f} K", ha="right", color=t.ink,
                fontsize=BASE_PT - 1.5)
        a1.text(33, k - 0.16, f"boardcheck {ours:.2f} K ({(ours / ref - 1):+.1%})",
                ha="right", va="top", color=t.accent, fontsize=BASE_PT - 1.5,
                fontweight="bold")
    a1.set_yticks([0, 1], [r[0] for r in rows])
    a1.tick_params(axis="y", length=0, colors=t.ink)
    a1.grid(axis="y", visible=False)
    a1.set_ylim(-1.35, 1.6)
    a1.set_xlim(20.5, 33)
    a1.set_xlabel("Air temperature rise (K)")
    a1.set_title("ABB handbook worked example", color=t.ink, fontsize=BASE_PT)
    a1.text(20.7, -1.05, "Same factor tables as boardcheck, so this\nchecks transcription "
            "and arithmetic, not\nthe physics of the method.", color=t.muted,
            fontsize=BASE_PT - 2.5, va="center", linespacing=1.3)

    # ---- Siemens SIVACON S4 power balance ----
    s = SIEMENS_S4
    parts = [("busbars", s["busbar_w"], 1.0), ("feeders", s["feeders_w"], 0.6),
             ("additional", s["addition_w"], 0.3)]
    left = 0.0
    for name, val, alpha in parts:
        a2.barh(1, val, left=left, height=0.5, color=t.accent, alpha=alpha, lw=0)
        left += val
    inst = v.siemens.installed_w
    a2.text(s["busbar_w"] / 2, 1, f"busbars\n{s['busbar_w']:g} W", ha="center", va="center",
            color="#FFFFFF" if t.name == "light" else t.cell_text, fontsize=BASE_PT - 2)
    a2.text(s["busbar_w"] + s["feeders_w"] / 2, 1, f"feeders\n{s['feeders_w']:g} W",
            ha="center", va="center", color=t.ink,
            fontsize=BASE_PT - 2)
    a2.annotate(f"additional {s['addition_w']:g} W", xy=(inst - s["addition_w"] / 2, 1.25),
                xytext=(inst - 20, 1.55), color=t.muted, fontsize=BASE_PT - 2, ha="left",
                arrowprops={"arrowstyle": "-", "color": t.muted, "lw": 0.7})
    a2.text(inst + 14, 1, f"= {inst:.1f} W\ninstalled", va="center", color=t.accent,
            fontsize=BASE_PT - 1.5, fontweight="bold")
    a2.barh(0, s["emitable_w"], height=0.5, facecolor="none", edgecolor=t.ink, lw=1.2)
    a2.text(inst / 2, 0, f"emitable loss {s['emitable_w']:g} W\n(stated on the "
            "slide)", ha="center", va="center", color=t.ink, fontsize=BASE_PT - 2)
    a2.plot([inst, inst], [-0.3, 0.75], color=t.accent, lw=0.9, ls=(0, (3, 2)))
    a2.text(s["emitable_w"] / 2, -0.47, f"installed is {v.siemens.utilisation:.1%} of the emitable "
            "loss: pass", color=t.ink, fontsize=BASE_PT - 1.5, va="center", ha="center")
    a2.set_yticks([1, 0], ["boardcheck\nsum", "Siemens\nlimit"])
    a2.tick_params(axis="y", length=0, colors=t.ink)
    a2.grid(axis="y", visible=False)
    a2.set_ylim(-1.35, 1.85)
    a2.set_xlim(0, 640)
    a2.set_xlabel("Power loss (W)")
    a2.set_title("Siemens SIVACON S4 sample report", color=t.ink, fontsize=BASE_PT)
    a2.text(8, -1.05, f"Partial reproduction: feeders {s['feeders_w']:g} W = "
            f"{v.siemens.feeders_at_rdf1_w:.0f} W x {s['rdf']:g}². The\n{s['emitable_w']:g} W "
            "limit itself needs a height, depth and\nambient that the slide does not give.",
            color=t.muted, fontsize=BASE_PT - 2.5, va="center", linespacing=1.3)
    fig.suptitle("Two public cases: the arithmetic reproduces; neither is an independent "
                 "test of the method", x=0.01, ha="left", fontsize=BASE_PT + 1,
                 fontweight="bold", color=t.ink)
    return fig


# ------------------------------------------------------------------- extractor


# Text forms that locate each extracted value inside its sentence, for the
# highlight only. The extractor itself stores the whole sentence, its line and
# its character span in the document.
def value_pattern(field: str, value) -> str:
    num = (f"{value:g}" if isinstance(value, float) else str(value))
    return {
        "rated_current_a": rf"\b{num}\s*A\b",
        "voltage_v": rf"\b{num}\s*V\b",
        "frequency_hz": rf"\b{num}\s*Hz",
        "icw_ka": rf"\b{num}\s*kA",
        "icw_s": rf"(?<=for\s){num}\s*s\b",
        "ipk_ka": rf"\b{num}\s*kA",
        "form": rf"Form\s+{num}",
        "ip_rating": rf"{num}",
        "zd_required": r"Appendix ZD",
        "zd_duration_s": rf"\b{num}\s*s\b",
        "ambient_max_c": rf"{num}\s*°C",
        "installation": rf"{num}",
        "busbar_material": rf"{num}",
    }.get(field, re.escape(num))


@dataclass
class ExtractorData:
    source: str
    shown: list  # (line, sentence, [(start, end, field, value, conf)], doc_start, doc_end)
    missed: tuple  # (line, sentence, phrase, field, gold)
    scores: dict  # split -> (tp, fp, fn)
    n_values: int


def extractor_data() -> ExtractorData:
    name = "spec09"
    res = extract_file(CORPUS / "specs" / f"{name}.md")
    by_sentence: dict[tuple[int, int], list] = {}
    for e in res.extractions:
        if e.confidence < 0.5:
            continue
        by_sentence.setdefault((e.line, e.start), []).append(e)
    shown = []
    for (line, start), es in sorted(by_sentence.items()):
        if line not in (7, 8, 14):
            continue
        sent = es[0].source_sentence
        spans = []
        for e in es:
            m = re.search(value_pattern(e.field, e.value), sent)
            assert m, (e.field, e.value, sent)
            spans.append((m.start(), m.end(), e.field, e.value, e.confidence))
        shown.append((line, sent, sorted(spans), start, es[0].end))
    # the one held-out miss: the arc-fault test current is in another sentence
    rep = evaluate_corpus(CORPUS, split="held_out")
    miss = [x for x in rep.errors if x.startswith(f"{name}.")]
    assert miss == [f"{name}.zd_current_ka: missed 50"], miss
    zd = next(s for s in shown if s[0] == 14)
    phrase = "at the full rated short-time current"
    assert phrase in zd[1]
    scores = {}
    for split in ("dev", "held_out", "all"):
        tot = evaluate_corpus(CORPUS, split=split).total
        scores[split] = (tot.tp, tot.fp, tot.fn)
    return ExtractorData(f"corpus/specs/{name}.md", shown,
                         (14, zd[1], phrase, "zd_current_ka", 50), scores,
                         len(res.values(threshold=0.5)))


def show_value(field: str, value) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def fig_extractor(xd: ExtractorData, t: Theme):
    H = 5.0
    fig, ax = canvas(H)
    fs = BASE_PT - 1.5
    fsb = BASE_PT - 2.5
    ax.text(0.15, H - 0.12, "Each value keeps its source sentence and stays unconfirmed "
            "until a person checks it", fontweight="bold", color=t.ink,
            fontsize=BASE_PT + 1, va="top")
    ax.text(0.15, H - 0.4, f"{xd.source} (held out, synthetic): {xd.n_values} values "
            "extracted. Highlights mark each value inside its sentence.", color=t.muted,
            fontsize=fsb, va="top")
    space = text_width_in(fig, "x x", fs) - text_width_in(fig, "xx", fs)
    line_h = 0.25
    x_text, x_max = 0.85, WIDTH_IN - 0.2
    y = H - 0.85
    miss_line, _miss_sent, miss_phrase, miss_field, miss_gold = xd.missed
    for line, sent, spans, d0, d1 in xd.shown:
        ax.text(0.15, y, f"line {line}", color=t.muted, fontsize=fsb, va="baseline")
        # split the sentence into plain, value and missed segments
        marks = [(a, b, "value") for a, b, *_ in spans]
        if line == miss_line:
            k = sent.index(miss_phrase)
            marks.append((k, k + len(miss_phrase), "miss"))
        marks.sort()
        segs, pos = [], 0
        for a, b, kind in marks:
            if a > pos:
                segs.append((sent[pos:a], "plain"))
            segs.append((sent[a:b], kind))
            pos = b
        if pos < len(sent):
            segs.append((sent[pos:], "plain"))
        x = x_text
        for seg, kind in segs:
            words = seg.split(" ") if kind == "plain" else [seg]
            for i, wd in enumerate(words):
                if wd == "":  # a leading or trailing space next to a highlight
                    if i < len(words) - 1:
                        x += space
                    continue
                ww = text_width_in(fig, wd, fs, "bold" if kind == "value" else "normal")
                if x + ww > x_max:
                    x, y = x_text, y - line_h
                if kind != "plain":
                    colour = t.accent if kind == "value" else t.undecided
                    ax.add_patch(Rectangle((x - 0.02, y - 0.055), ww + 0.04, 0.2,
                                           facecolor=colour,
                                           alpha=0.28 if kind == "value" else 0.45,
                                           edgecolor=colour, lw=0.8))
                ax.text(x, y, wd, color=t.ink, fontsize=fs, va="baseline",
                        fontweight="bold" if kind == "value" else "normal")
                x += ww
                if i < len(words) - 1:
                    x += space
        y -= line_h
        fields = "   ".join(f"{f} = {show_value(f, v)}" for _a, _b, f, v, _c in spans)
        conf = sorted({c for *_r, c in spans})
        ax.text(x_text, y + 0.02, f"{fields}", color=t.accent, fontsize=fsb, va="baseline",
                fontweight="bold")
        ax.text(x_max, y + 0.02, f"chars {d0} to {d1}, confidence "
                f"{' / '.join(f'{c:.2f}' for c in conf)}", color=t.muted, fontsize=fsb,
                va="baseline", ha="right")
        if line == miss_line:
            y -= line_h * 0.85
            ax.text(x_text, y + 0.02, f"{miss_field} missed (grey): the value, "
                    f"{miss_gold} kA, is in another sentence; a sentence-level extractor "
                    "cannot follow the reference", color=t.muted, fontsize=fsb,
                    va="baseline")
        y -= line_h * 1.25

    # ---- precision and recall ----
    ax.plot([0.15, WIDTH_IN - 0.2], [y + 0.12, y + 0.12], color=t.faint, lw=0.8)
    ax.text(0.15, y - 0.05, "Precision and recall. The corpus is synthetic and written by the "
            "same author, so the scores do not predict results on real specifications.", color=t.muted, fontsize=fsb, va="top")
    top_in = y - 0.35
    a2 = fig.add_axes((0.27, 0.42 / H, 0.4, (top_in - 0.42) / H))
    labels = {"dev": "development set, tuned on", "held_out": "held out, first run",
              "all": "all 12 specifications"}
    order = ["all", "held_out", "dev"]
    for k, split in enumerate(order):
        tp, fp, fn = xd.scores[split]
        p, r = tp / (tp + fp), tp / (tp + fn)
        hot = split == "held_out"
        colour = t.accent if hot else t.neutral
        a2.plot([p], [k], "s", ms=7, color=colour, zorder=3)
        a2.plot([r], [k], "o", ms=7, mfc="none" if r == p else colour, mec=colour, mew=1.5,
                zorder=4)
        a2.text(1.0045, k, f"P {p:.3f} ({tp}/{tp + fp})   R {r:.3f} ({tp}/{tp + fn})",
                va="center", fontsize=fsb, color=t.ink,
                fontweight="bold" if hot else "normal")
    a2.set_yticks(range(3), [labels[s] for s in order])
    a2.tick_params(axis="y", length=0, colors=t.ink, labelsize=fsb + 0.5)
    a2.grid(axis="y", visible=False)
    a2.set_xlim(0.97, 1.003)
    a2.set_ylim(-0.6, 2.6)
    a2.xaxis.set_major_locator(matplotlib.ticker.FixedLocator([0.97, 0.98, 0.99, 1.0]))
    a2.tick_params(axis="x", labelsize=fsb)
    a2.set_xlabel("Score (square: precision P, circle: recall R)", fontsize=fsb + 0.5)
    return fig


# ------------------------------------------------------------------- DXF to Faultline


@dataclass
class SLDData:
    dxf: Path
    graph: object
    fl_yaml: str
    faults: dict | None  # bus -> (max, min) 3ph A
    report: object | None
    hand_match: tuple[int, int] | None  # (equal, total)
    n_inserts: int
    n_lines: int


def sld_data() -> SLDData:
    tmp = Path(tempfile.mkdtemp(prefix="boardcheck-fig-"))
    dxf = make_demo_dxf(tmp / "demo_sld.dxf")
    g = read_dxf(dxf)
    y = to_faultline_yaml(g, "demo_sld")
    doc = ezdxf.readfile(dxf)
    msp = doc.modelspace()
    n_ins = len(msp.query("INSERT"))
    n_lin = len(msp.query("LINE LWPOLYLINE"))
    try:
        from faultline import check_network, load_network, solve_fault
    except ImportError:
        print("warning: faultline not importable; the DXF figure shows no fault currents")
        return SLDData(dxf, g, y, None, None, None, n_ins, n_lin)
    p = tmp / "demo_sld.yaml"
    p.write_text(y)
    net = load_network(p)
    rep = check_network(net)
    faults = {}
    for b in net.buses:
        if b.fault_study is False:
            continue
        faults[b.id] = tuple(solve_fault(net, "normal", c, b.id, "3ph").fault_current_a
                             for c in ("max", "min"))
    # the one-feeder drawing is Faultline's radial_hand example
    hand = None
    ref_path = ROOT.parent / "faultline" / "examples" / "radial_hand.yaml"
    if ref_path.exists():
        g1 = read_dxf(make_demo_dxf(tmp / "one.dxf", second_feeder=False))
        p1 = tmp / "one.yaml"
        p1.write_text(to_faultline_yaml(g1))
        ours, ref = load_network(p1), load_network(ref_path)
        eq = tot = 0
        for case in ("max", "min"):
            for bus in ("MSB", "DB"):
                for ft in ("3ph", "LL", "LG"):
                    a = solve_fault(ours, "normal", case, "DB1" if bus == "DB" else bus, ft)
                    b = solve_fault(ref, "grid", case, bus, ft)
                    tot += 1
                    eq += abs(a.fault_current_a / b.fault_current_a - 1) < 1e-9
        hand = (eq, tot)
    return SLDData(dxf, g, y, faults, rep, hand, n_ins, n_lin)


def attr_label(name: str, a: dict) -> str:
    if name == "SLD_CB":
        return f"{a['TAG']}  {a['KIND']} {a['IN_A']} A"
    if name == "SLD_TX":
        return f"{a['TAG']}  {a['SN_KVA']} kVA {a.get('VECTOR', '')}".strip()
    if name == "SLD_CABLE":
        return f"{a['TAG']}  {a['LENGTH_M']} m"
    if name == "SLD_GRID":
        return f"{a['TAG']}  {a['KV']} kV, {a['SK_MVA']} MVA"
    if name == "SLD_LOAD":
        return f"{a['TAG']}  {a.get('KW', '')} kW"
    return a.get("TAG", "")


def draw_dxf(ax, path: Path, t: Theme) -> None:
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    for e in msp.query("LINE"):
        s, f = e.dxf.start, e.dxf.end
        bus = e.dxf.layer == "SLD_BUS"
        ax.plot([s.x, f.x], [s.y, f.y], color=t.ink, lw=3.2 if bus else 1.0,
                solid_capstyle="butt")
    for ins in msp.query("INSERT"):
        attrs = {a.dxf.tag: a.dxf.text for a in ins.attribs}
        name = ins.dxf.name
        for v in ins.virtual_entities():
            kind = v.dxftype()
            if kind == "LINE":
                ax.plot([v.dxf.start.x, v.dxf.end.x], [v.dxf.start.y, v.dxf.end.y],
                        color=t.ink, lw=1.0)
            elif kind == "LWPOLYLINE":
                pts = [(p[0], p[1]) for p in v.get_points("xy")]
                ax.add_patch(Polygon(pts, closed=v.closed, facecolor="none", edgecolor=t.ink,
                                     lw=1.0))
            elif kind == "CIRCLE":
                ax.add_patch(Circle((v.dxf.center.x, v.dxf.center.y), v.dxf.radius,
                                    facecolor="none", edgecolor=t.ink, lw=1.0))
            elif kind == "POINT" and name != "SLD_BUSTAG":
                ax.plot([v.dxf.location.x], [v.dxf.location.y], "o", ms=2.2, color=t.accent)
        x, y = ins.dxf.insert.x, ins.dxf.insert.y
        if name == "SLD_BUSTAG":
            # Beside the bus, so that no wire crosses the text. A long bus has free
            # space above its left end.
            long_bus = any(e.dxf.layer == "SLD_BUS" and abs(e.dxf.start.x - x) < 1e-6
                           and abs(e.dxf.start.y - y) < 1e-6 and e.dxf.end.x - x > 80
                           for e in msp.query("LINE"))
            if long_bus:
                ax.text(x, y + 1.6, f"{attrs['ID']}  {attrs['KV']} kV", color=t.ink,
                        fontsize=BASE_PT - 2.5, fontweight="bold", va="bottom")
            else:
                ax.text(x - 1.5, y, f"{attrs['ID']}\n{attrs['KV']} kV", color=t.ink,
                        ha="right", fontsize=BASE_PT - 2.5, fontweight="bold", va="center")
        else:
            ax.text(x + 3.2, y, attr_label(name, attrs), color=t.muted, fontsize=BASE_PT - 3,
                    va="center")
    ax.set_aspect("equal")
    ax.axis("off")


def node_positions(g) -> dict[str, tuple[float, float]]:
    pos: dict[str, list] = {n: [] for n in g.nodes}
    for e in g.elements:
        for n in e.nodes:
            pos[n].append(e.location)
    return {n: (float(np.mean([p[0] for p in v])), float(np.mean([p[1] for p in v])))
            for n, v in pos.items()}


def fig_sld(sd: SLDData, t: Theme):
    H = 5.0
    fig = plt.figure(figsize=(WIDTH_IN, H))
    fs = BASE_PT - 2.5
    a1 = fig.add_axes((0.0, 0.05, 0.38, 0.78))
    a2 = fig.add_axes((0.41, 0.05, 0.27, 0.78))
    a3 = fig.add_axes((0.755, 0.42, 0.225, 0.36))
    fig.text(0.01, 0.975, "One DXF drawing gives a graph, a network file and "
             + (f"fault currents ({fmt_a(sd.faults['MSB'][0])} at the MSB)" if sd.faults else
                "(with ../faultline) fault currents"),
             fontweight="bold", fontsize=BASE_PT + 1, color=t.ink, va="top")
    sub = {"fontsize": BASE_PT - 1, "color": t.ink, "va": "top", "fontweight": "bold"}
    fig.text(0.01, 0.9, "1  Synthetic drawing, read as DXF entities", **sub)
    fig.text(0.41, 0.9, "2  Graph from boardcheck sld", **sub)
    fig.text(0.72, 0.9, "3  Faultline on the export", **sub)
    fig.text(0.01, 0.86, f"{sd.n_inserts} block inserts, {sd.n_lines} lines; pins in colour",
             fontsize=fs, color=t.muted, va="top")
    g = sd.graph
    n_bus = sum(1 for n in g.nodes.values() if n.kind == "bus")
    fig.text(0.41, 0.86, f"{len(g.nodes)} nodes ({n_bus} buses), {len(g.elements)} elements",
             fontsize=fs, color=t.muted, va="top")

    draw_dxf(a1, sd.dxf, t)
    a1.set_xlim(-72, 68)
    a1.set_ylim(2, 108)

    # ---- graph ----
    pos = node_positions(g)
    for e in g.elements:
        if len(e.nodes) == 2:
            (x0, y0), (x1, y1) = pos[e.nodes[0]], pos[e.nodes[1]]
            a2.plot([x0, x1], [y0, y1], color=t.muted, lw=1.2, zorder=1)
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            left = x1 < x0 - 5  # put the label outside a branch that leans left
            a2.text(mx + (-3.0 if left else 3.0), my, f"{e.tag} {e.kind}", fontsize=fs - 0.5,
                    color=t.muted, va="center", ha="right" if left else "left")
        else:
            (x0, y0) = pos[e.nodes[0]]
            lx, ly = e.location
            a2.plot([x0, lx], [y0, ly], color=t.faint, lw=1.0, ls=(0, (2, 2)), zorder=1)
            a2.plot([lx], [ly], "s", ms=5, color=t.neutral, zorder=2)
            a2.text(lx + 2.5, ly, f"{e.tag} {e.kind}", fontsize=fs - 0.5, color=t.muted,
                    va="center")
    for nid, n in g.nodes.items():
        x, y = pos[nid]
        if n.kind == "bus":
            a2.plot([x], [y], "o", ms=11, color=t.accent, zorder=3)
            a2.text(x - 5.0, y, nid, ha="right", va="center", fontsize=fs + 0.5,
                    color=t.accent, fontweight="bold")
        else:
            a2.plot([x], [y], "o", ms=6, mfc="none", mec=t.ink, mew=1.1, zorder=3)
            a2.text(x - 3.5, y, nid, ha="right", va="center", fontsize=fs - 0.5, color=t.ink)
    a2.set_xlim(-55, 60)
    a2.set_ylim(2, 108)
    a2.axis("off")

    # arrows between the panels
    for xa, xb, label in ((0.36, 0.415, "read_dxf"), (0.665, 0.735, "export")):
        fig.patches.append(FancyArrowPatch((xa, 0.5), (xb, 0.5), transform=fig.transFigure,
                                           arrowstyle="-|>", mutation_scale=14,
                                           color=t.accent, lw=1.6))
        fig.text((xa + xb) / 2, 0.53, label, ha="center", va="bottom", fontsize=fs - 0.5,
                 color=t.accent)

    # ---- Faultline results ----
    if sd.faults:
        buses = [b for b in ("MSB", "DB1", "DB2") if b in sd.faults]
        yy = np.arange(len(buses))[::-1]
        for k, b in zip(yy, buses, strict=True):
            mx, mn = sd.faults[b]
            a3.barh(k, mx / 1000, height=0.5, color=t.accent, lw=0)
            a3.plot([mn / 1000], [k], "|", ms=14, mew=2, color=t.ink)
            a3.text(mx / 1000 + 0.6, k, f"{mx:,.1f} A", va="center", fontsize=fs,
                    color=t.ink)
        a3.set_yticks(yy, buses)
        a3.tick_params(axis="y", length=0, colors=t.ink, labelsize=fs + 0.5)
        a3.tick_params(axis="x", labelsize=fs)
        a3.grid(axis="y", visible=False)
        a3.set_xlim(0, 42)
        a3.set_xlabel("3ph fault current (kA)\nbar: max case, tick: min case", fontsize=fs)
        rep = sd.report
        lines = [f"faultline check: {rep.faults_solved} faults,",
                 f"{rep.checks} rule checks, {len(rep.counterexamples)} counterexamples;",
                 f"mode {', '.join(rep.passing_modes())} passes"]
        if sd.hand_match:
            eq, tot = sd.hand_match
            lines += ["", "One-feeder variant of the drawing", ("against Faultline's hand "
                      "example:"), f"{eq} of {tot} fault currents equal"]
        fig.text(0.72, 0.27, "\n".join(lines), fontsize=fs, color=t.muted, va="top",
                 linespacing=1.35)
    else:
        a3.axis("off")
    return fig


# ---------------------------------------------------------------------- main


def main(argv: list[str]) -> int:
    global PREVIEW_DIR
    if len(argv) == 2 and argv[0] == "--png":
        PREVIEW_DIR = Path(argv[1])
    d = boards()
    v = validation_data()
    xd = extractor_data()
    sd = sld_data()
    worst, worst_comp = least_margin(d.r1250)
    counts = PipelineCounts(
        spec_values=xd.n_values, spec_name="spec09", rules=len(d.rules1250.results),
        gate=len(d.r1250.gate), sections=len(d.r1250.compartments),
        status=d.r1250.status.upper(), nodes=len(sd.graph.nodes),
        elements=len(sd.graph.elements),
        fl_counterexamples=len(sd.report.counterexamples) if sd.report else None,
        fl_faults=sd.report.faults_solved if sd.report else None)

    written = []
    for t in (LIGHT, DARK):
        apply_theme(t)
        written.append(save(fig_hero(d, t), "hero-dv-record", t))
        written.append(save(fig_pipeline(counts, t), "pipeline", t))
        written.append(save(fig_gate(d, t), "applicability-gate", t))
        written.append(save(fig_validation(v, t), "validation-public-cases", t))
        written.append(save(fig_extractor(xd, t), "spec-extractor", t))
        written.append(save(fig_sld(sd, t), "dxf-to-faultline", t))

    # numbers used, for the README and for review
    print("1250 A example board:")
    for c in d.r1250.compartments:
        print(f"  {c.id}: P {c.power_w:.1f} W, Ae {c.ae_m2:.3f} m2, mid {c.dt_half_k:.2f} K "
              f"({c.t_half_c:.1f} degC), top {c.dt_top_k:.2f} K ({c.t_top_c:.1f} degC)")
        for cc in c.components:
            print(f"    {cc.circuit}: h {cc.height_fraction:g}, air {cc.air_temp_c:.2f} degC, "
                  f"limit {cc.max_air_temp_c:g}, margin {cc.margin_k:+.2f} K, {cc.status}")
    print(f"  least margin: {worst.circuit} in {worst_comp.id}, {worst.margin_k:.2f} K")
    print(f"  gate checks: {len(d.r1250.gate)}, all pass: "
          f"{all(g.status == 'pass' for g in d.r1250.gate)}")
    print(f"  rules: {len(d.rules1250.results)} results")
    b = d.r400.power_balance
    print(f"400 A example: {d.r400.status}, installed {b['installed_w']:.1f} W of "
          f"{b['dissipatable_w']:g} W ({b['utilisation']:.1%})")
    failed = [g for g in d.r2500.gate if g.status == "fail"]
    print(f"2500 A example: {d.r2500.status}, failed gate: "
          + ", ".join(f"{g.id} ({g.detail})" for g in failed))
    print(f"ABB example: mid {v.ours_half:.3f} K vs {v.abb_half} K, top {v.ours_top:.3f} K vs "
          f"{v.abb_top} K")
    s = v.siemens
    print(f"Siemens S4: installed {s.installed_w:.1f} W of {s.emitable_w} W "
          f"({s.utilisation:.1%}); feeders at RDF 1: {s.feeders_at_rdf1_w:.1f} W")
    print(f"Extractor {xd.source}: {xd.n_values} values")
    for line, sent, spans, d0, d1 in xd.shown:
        print(f"  line {line} chars {d0}-{d1}: "
              + ", ".join(f"{f}={v!r} ({c})" for _a, _b, f, v, c in spans))
    for split, (tp, fp, fn) in xd.scores.items():
        print(f"  {split}: P {tp / (tp + fp):.3f} ({tp}/{tp + fp}), R {tp / (tp + fn):.3f} "
              f"({tp}/{tp + fn})")
    print(f"SLD: {len(sd.graph.nodes)} nodes, {len(sd.graph.elements)} elements, "
          f"{sd.n_inserts} inserts, {sd.n_lines} lines")
    if sd.faults:
        for bus, (mx, mn) in sd.faults.items():
            print(f"  Faultline 3ph {bus}: max {mx:.1f} A, min {mn:.1f} A")
        r = sd.report
        print(f"  faultline check: {r.faults_solved} faults, {r.checks} checks, "
              f"{len(r.counterexamples)} counterexamples, passing {r.passing_modes()}")
        print(f"  one-feeder vs radial_hand: {sd.hand_match}")
    for p in written:
        print(f"wrote {p.relative_to(ROOT)} ({p.stat().st_size / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
