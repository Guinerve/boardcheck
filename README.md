# boardcheck

Makes draft temperature-rise design-verification (DV) records for low-voltage switchboards, refuses when the calculation route does not apply, and checks a set of Australian rules. It is not tied to one maker's products.

[![CI](https://github.com/Guinerve/boardcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/Guinerve/boardcheck/actions/workflows/ci.yml) [![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE) [![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml) [![Status: research prototype](https://img.shields.io/badge/status-research%20prototype-lightgrey.svg)](#limits)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dv-record-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-dv-record-light.svg">
  <img alt="Left: front elevation of a synthetic 1250 A switchboard with an incomer, a feeder and a cable section. Right: air temperature against height for each section. The feeder section reaches 50.5 °C at mid-height and 55.2 °C at the top. All six devices are below their air limits. Feeder F1 has the least margin, 1.2 K." src="assets/hero-dv-record-light.svg">
</picture>

*The feeder section loses 302 W. Its air rises 15.5 K to 50.5 °C at mid-height, and 20.2 K to 55.2 °C at the top. All six devices pass, but feeder F1 sits high in the section and has only 1.2 K to its 55 °C limit. The board, its losses and its limits are synthetic.*

> [!IMPORTANT]
> **A boardcheck record is not a signed design verification.** The verifying engineer stays responsible for every verification.
> * This is a personal project. It contains no employer data. All data in it is synthetic or public.
> * The rules are paraphrased from secondary sources, mostly makers' guides. **Check every rule and factor against the purchased standards** (AS/NZS 61439.1 and .2:2026, IEC TR 60890:2022, AS/NZS 3000). See [Unverified values](#unverified-values).

## Why

Switchboards are slow to get, and demand is rising. In the US, switchgear lead times averaged 44 weeks in Q2 2025 ([Wood Mackenzie 2025](https://powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf)). AEMO forecasts that data-centre consumption in Australia's National Electricity Market will rise from about 5 TWh in 2025-26 to 34 TWh in 2035-36 ([Utility Magazine 2026](https://utilitymagazine.com.au/data-centre-demand-to-reach-34twh-by-2036-aemo-reports)). A 2023 workforce study says Australia needs 32,000 more electricians by 2030 and already has a shortage of engineers ([Clean Energy Council](https://cleanenergycouncil.org.au/news-resources/jobs-report-guides-future-for-the-clean-energy-workforce)).

Each board also needs a verification record, and calculation is allowed only inside narrow limits. Makers' configurators mostly serve their own ranges: Schneider's Rapsody, for example, configures [PrismaSeT boards](https://www.se.com/nz/en/product-range/2309-ecostruxure-power-build-rapsody). Siemens' free SIMARIS therm does accept [other makers' devices](https://publikacje.siemens-info.com/pdf/500/simaris-therm.pdf). The research for this project found no maker's tool that reads a consultant's written specification, and no tool that checks one against AS/NZS 61439. boardcheck is an open attempt at those missing parts.

## What it does

| Part | Command | What it does |
|---|---|---|
| Temperature-rise DV record | `boardcheck dv` | Runs an applicability gate, then a calculation in the style of IEC TR 60890. It writes a Markdown and a JSON record with the route, each condition, the losses, the evidence and the margin per device. Outside the route it gives `REFUSED` and no temperatures. |
| AS/NZS rule engine | `boardcheck rules` | Asks seven rules as questions: AS/NZS 3000 clause 2.5.5 (internal arcing, 800 A), form of separation, IP code, Appendix ZD arc-fault testing, and three on short-circuit verification. Each answer is `pass`, `fail`, `needs_evidence` or `not_applicable`. |
| Specification extractor | `boardcheck extract` | Reads a plain-text or Markdown specification into typed fields. Each value keeps its source sentence, position and confidence, and stays `unconfirmed` until a named person confirms it. |
| SLD reader | `boardcheck sld` | Reads a single-line diagram from DXF entities into a graph, a device schedule and a network file for [Faultline](https://github.com/Guinerve/faultline), a protection-coordination checker. |

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/pipeline-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/pipeline-light.svg">
  <img alt="Pipeline. Specification text goes to the extractor, then to a person who confirms values, then into the board YAML. The board YAML feeds the rule engine and the applicability gate, then the TR 60890 calculation and the DV record. Separately, a DXF single-line diagram becomes a graph, a Faultline network and a Faultline check." src="assets/pipeline-light.svg">
</picture>

*The top two rows share one board file. The gate runs 24 checks on the 1250 A example before any temperature is calculated. The SLD reader in the bottom row does not feed the DV record.*

### The applicability gate

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/applicability-gate-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/applicability-gate-light.svg">
  <img alt="Decision flow. Forced ventilation or more than 1600 A leads to refused. A single compartment up to 630 A uses a power balance: the 400 A example passes with 71 of 260 W. Other boards must meet the clause 10.10.4.3 conditions: the 1250 A example passes 24 checks. The 2500 A example is refused." src="assets/applicability-gate-light.svg">
</picture>

*The three example boards take three paths. The 400 A board passes a power balance (71.0 W installed, 260 W allowed), the 1250 A board passes the full calculation, and the 2500 A board is refused. The conditions come from public ABB and BEAMA guides, not from the standard's text.*

The sources disagree above 1600 A. ABB's 2011-edition workbook requires a test. One secondary source says the 2020 edition also allows comparison with a reference design plus calculation. boardcheck refuses, and writes the conflict into every record. For a board verified by test or derivation, set `verification_route` and list the reports. boardcheck records them but does not check them.

This excerpt from [`examples/board_1250.yaml`](examples/board_1250.yaml) defines the feeder section and one circuit:

```yaml
rated_current_a: 1250
ambient_c: 35
rdf: 0.8                        # rated diversity factor; or give ing_a per circuit
compartments:
  - id: S2-feeders
    height_m: 2.0
    width_m: 1.0
    depth_m: 0.8
    installation_type: 3
    surfaces: {top: exposed, front: exposed, rear: exposed, left: central, right: central}
    horizontal_partitions: 2
    partition_open_area_pct: 60
circuits:
  - {id: F1, compartment: S2-feeders, inc_a: 250, height_fraction: 0.85, max_air_temp_c: 55,
     device: {description: "MCCB, 400 A frame (synthetic data)", free_air_rating_a: 400,
              pn_w: 60, pn_at_a: 400}, evidence: "synthetic illustrative value"}
confirmations:                  # a person sets these; null gives NEEDS INPUT
  eddy_losses_negligible: true
```

<details>
<summary>The calculation in brief, and every gate condition</summary>

For each section, boardcheck adds the losses at the group rated current, `P = Pn (I / In)^2` for devices and `I^2 R` for busbars. The air rise at mid-height is `d k P^x`, and the rise at the top is `c` times that. `k` depends on the effective cooling surface, `c` on the shape and installation type, `d` on the number of partitions, and `x` on ventilation. Between mid-height and the top the rise is taken as linear. Below mid-height the mid-height value is used, which is conservative. Each device's margin is its permissible air temperature minus the air temperature at its height.

Conditions, all paraphrased from public guides:

* No forced ventilation, and an assembly current not over 1600 A.
* Clause 10.10.4.2 route: one compartment, not over 630 A, no horizontal partitions, and a declared enclosure dissipation with its reference.
* Both routes: each circuit's I_nc is at most 80 % of its device's free-air rating, and loss data exists for every item.
* Clause 10.10.4.3 route: at most three horizontal partitions per section, each at least 50 % open; vent outlet at least 1.1 times the inlet; sections no wider than about 1.5 m; every input inside the published factor tables; a permissible air temperature for every device; and three conditions confirmed by a person (eddy losses, even loss spread, free air circulation).

A failed condition gives `REFUSED`. A missing input gives `NEEDS INPUT`. All file fields are in [docs/board-format.md](docs/board-format.md).

</details>

### From specification to requirements

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/spec-extractor-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/spec-extractor-light.svg">
  <img alt="Three sentences from a synthetic specification with extracted values highlighted, such as 2000 A, 50 kA, 105 kA and 0.3 s, each with its line, character span and confidence. One value is missed because it is stated in another sentence. Below: held-out precision 1.000 (58 of 58) and recall 0.983 (58 of 59)." src="assets/spec-extractor-light.svg">
</picture>

*On four held-out specifications the extractor finds 58 of 59 values with no wrong value. The one miss is shown in grey: the arc-fault current is given only as "the full rated short-time current". The corpus is synthetic and was written by the same author, so these scores do not predict results on real specifications.*

### From drawing to Faultline

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/dxf-to-faultline-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/dxf-to-faultline-light.svg">
  <img alt="Left: a synthetic single-line diagram drawn from its DXF entities. Middle: the extracted graph with 7 nodes and 9 elements. Right: Faultline's three-phase fault currents on the exported network: 28,135.5 A at the MSB, 12,757.9 A at DB1 and 13,928.6 A at DB2." src="assets/dxf-to-faultline-light.svg">
</picture>

*The synthetic drawing becomes a graph of 7 nodes and 9 elements. On the exported network, Faultline finds 28,135.5 A at the main switchboard and no coordination failure in 18 faults. Every exported value comes from a block attribute. A missing one stops the export.*

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Python 3.11 or later.

```sh
git clone https://github.com/Guinerve/boardcheck
cd boardcheck
uv sync
uv run boardcheck dv examples/board_1250.yaml            # PASS; writes boardcheck-out/board_1250.dv.md and .json
uv run boardcheck dv examples/board_2500_refused.yaml    # REFUSED, exit code 2
uv run boardcheck rules examples/board_1250.yaml         # one rule needs evidence, exit code 2
```

The exit code is 0 for a pass, 1 for a failed check, and 2 for a refusal, missing input or evidence, or an input error.

Read a specification, confirm two values, and print them as a `requirements` block for a board file:

```sh
uv run boardcheck extract corpus/specs/spec09.md --out spec09.json
uv run boardcheck confirm spec09.json rated_current_a icw_ka --by "AB"
uv run boardcheck requirements spec09.json
```

Read a drawing and export it:

```sh
uv run boardcheck demo-dxf demo.dxf
uv run boardcheck sld demo.dxf --schedule demo.csv --faultline demo.yaml
```

With a Faultline checkout next to this one, check the export from there: `uv run faultline check ../boardcheck/demo.yaml`.

From Python:

```python
from boardcheck import build_record, load_board

rec = build_record(load_board("examples/board_1250.yaml"))
rec.status                                   # "pass"
rec.compartments[1].components[0].margin_k   # 1.19 (F1)
```

## Example output

```
$ uv run boardcheck dv examples/board_1250.yaml
example-msb-1250: PASS: the calculation indicates that every stated limit is met (draft, unsigned)
route: Verification by calculation, assembly not over 1600 A (AS/NZS 61439.1:2026 / IEC 61439-1:2020 cl. 10.10.4.3) using the IEC TR 60890 method
  S1-incomer: P 293 W, air 42.8 degC at mid-height, 48.7 degC at top
    Q1: 42.8 degC vs limit 60 degC: pass
  S2-feeders: P 302 W, air 50.5 degC at mid-height, 55.2 degC at top
    F1: 53.8 degC vs limit 55 degC: pass
...
```

The Markdown record it writes (trimmed, with the long source column removed):

```text
| Check                     | Status | Detail                                                            |
| max_1600_a                | pass   | assembly current 1250 A (max of InA and the sum of incoming I_nc) |
| derating:Q1               | pass   | Q1: I_nc 1250 A / 1600 A = 78%                                    |
| partition_open:S2-feeders | pass   | S2-feeders: 60 % open                                             |

### S2-feeders
* Power loss P = 302.2 W; effective cooling surface Ae = 6.320 m2
* Factors: k = 0.1368, d = 1.15, x = 0.804, c = 1.3025, f = 3.186, vented = False, installation type 3
* Air at mid-height: rise 15.5 K, temperature 50.5 degC
* Air at the top: rise 20.2 K, temperature 55.2 degC

| Device | Height fraction | Air temp (degC) | Limit (degC) | Margin (K) | Result |
| F1     | 0.85            | 53.8            | 55           | +1.2       | pass   |
| F2     | 0.6             | 51.5            | 55           | +3.5       | pass   |

## Sign-off
* Verified by: ____________________
```

The full record also lists every load with its loss basis, the evidence references, the notes, and the unverified values.

<details>
<summary>Rule engine output for the same board</summary>

```
$ uv run boardcheck rules examples/board_1250.yaml
ASNZS3000-2.5.5  needs_evidence  Form 3b is a candidate; confirm the separation design against the clause
FORM             pass            Form 3b meets Form 3b
IP               pass            IP42 covers IP42; evidence: synthetic: assembly IP assessment reference to be added
ZD               not_applicable  ZD test not specified
SC-BASIS         pass            basis 'reference_design' and ratings cover the specification
SC-REF           pass            every checklist item answered yes against REF-A (synthetic)
SC-EXEMPT        not_applicable  no exemption data given
counts: needs_evidence 1, not_applicable 2, pass 4
```

A `pass` here means that the declared answers and evidence references are consistent. boardcheck does not check the evidence itself.

</details>

## Validation

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/validation-public-cases-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/validation-public-cases-light.svg">
  <img alt="Left: ABB worked example. boardcheck gives 23.87 K at mid-height against ABB's 23.8 K, and 29.97 K at the top against 29.8 K. Right: Siemens SIVACON S4 sample. 261 + 102.4 + 5.1 = 368.5 W installed, 62.6 % of the 589.1 W emitable loss." src="assets/validation-public-cases-light.svg">
</picture>

*boardcheck matches ABB's worked example within 0.6 %, but it uses ABB's own factor tables. For the Siemens sample it reproduces only the power balance. No result here has been compared with a measured temperature.*

Details and caveats are in [docs/validation.md](docs/validation.md). The last column says how independent each check is.

| Check | Reference | boardcheck | Kind |
|---|---|---|---|
| ABB handbook worked example, air rise | 23.8 K at mid-height, 29.8 K at the top | 23.87 K, 29.97 K | not independent: same factor tables, so it checks transcription and arithmetic |
| Siemens SIVACON S4 sample report, power balance | 261 W busbars, 102.4 W feeders, 5.1 W additional, 589.1 W emitable | 368.5 W installed, 62.6 % of the emitable loss | partial: the 589.1 W itself cannot be reproduced, because the slide gives no height, depth or ambient |
| IEEE DataPort switchgear dataset (12 measured runs) | needs a subscription | not compared | not done: no data from it is used |
| Extractor, 4 held-out specifications | 59 labelled values | precision 1.000 (58/58), recall 0.983 (58/59) | held out, but synthetic and by the same author |
| Extractor, all 12 specifications | 176 labelled values | precision 1.000 (175/175), recall 0.994 (175/176) | includes the 8 specifications used for tuning |
| One-feeder DXF drawing, 12 fault currents | Faultline's hand-calculation example | all 12 equal | round trip: checks the export, not the solver |

## Unverified values

Nothing in boardcheck has been checked against the purchased standards yet. The code and every record mark these values as unverified. The full list of 14 items is in [docs/sources.md](docs/sources.md). The ones that matter most:

* **All TR 60890 factor tables.** They come from a public ABB handbook of 2010. IEC TR 60890:2022 may differ.
* **The gate conditions and clause numbers**, including the 1600 A limit and the source conflict above it.
* **The air temperature profile** between mid-height and the top, which is boardcheck's reading of the method.
* **The clause 2.5.5 boundary.** Sources say "800 A or more" or "more than 800 A". The default is 800 A or more, and it can be changed.
* **The form suffixes "i" and "h"**, whose definitions were not found in a primary source.

No standard text, table or figure is copied into this repo.

## Prior art

SIMARIS therm is the nearest existing tool. It is free, accepts other makers' devices, and gives a calculation result for IEC 61439 temperature-rise verification. Schneider's Rapsody and Eaton's xEnergy configurator cover their own ranges. Two small products read specifications in nearby fields: [Simorgh](https://simorghai.com/products/simorgh-design-suite) for medium-voltage switchgear and [Outerport](https://outerport.com) for control panels.

The calculation is not new. The narrower claim is the combination in open code: a gate that refuses, Australian rules, values traced to a specification sentence, and a drawing export for protection checks. The search behind this claim was short, and it did not include a full search for other open TR 60890 tools.

## Limits

* **Scope of the calculation.** No result above 1600 A or with forced ventilation. No solar radiation (Appendix ZF) and no uneven loss distribution. Test and derivation evidence is listed, not checked.
* **No product library.** Losses and permissible temperatures are user inputs with evidence references. A wrong input gives a wrong record.
* **Rules check declarations.** The rule engine does not assess arc-fault performance or calculate short-circuit withstand.
* **The extractor reads sentences.** It does not read tables, schedules or drawings, and it cannot follow cross-references.
* **The SLD reader needs its own drawing conventions** ([docs/sld-dxf.md](docs/sld-dxf.md)). It does not read PDFs, images or other block libraries.
* **boardcheck does not sign anything.**

## Project family

boardcheck is the third of four related tools. They are private for now.

* [faultline](https://github.com/Guinerve/faultline): checks low-voltage protection coordination in every operating mode of an inverter-dominated microgrid. It reads the network file that boardcheck exports.
* [hushgrid](https://github.com/Guinerve/hushgrid): dispatches a PV, battery and diesel microgrid, and names the operating mode of each interval.
* [protected-dispatch](https://github.com/Guinerve/protected-dispatch): joins boardcheck, Faultline and hushgrid. It tests one claim: a dispatcher that goes silent puts the site into an inverter-only island, its weakest protection state.

## Development

```sh
uv sync
uv run ruff check .
uv run pytest -q
uv run boardcheck eval-corpus corpus --split held_out            # extractor scores
uv run --group figures python scripts/make_figures.py            # redraw every figure in assets/
```

The Faultline round-trip tests, the DXF figure and the last box of the pipeline figure need a Faultline checkout at `../faultline` (or set `FAULTLINE_SRC`). Without it, the tests are skipped and those two figures lose their Faultline results, so do not commit them. The figure script prints every number it draws, and two runs give identical SVGs.

Documentation: [board file format](docs/board-format.md), [SLD drawing conventions](docs/sld-dxf.md), [validation](docs/validation.md), [sources and unverified values](docs/sources.md).

## Licence

MIT. See [LICENSE](LICENSE).
