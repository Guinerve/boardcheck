# boardcheck

boardcheck makes draft design-verification (DV) records for low-voltage
switchboards and checks some Australian rules. It does not depend on any
maker's product range.

It has four parts:

1. **Temperature-rise DV record.** A calculation in the style of IEC TR 60890,
   framed by AS/NZS 61439.1:2026 / IEC 61439-1:2020 clause 10.10. It takes the
   group rated current I_ng or the rated diversity factor (RDF) as input. An
   applicability gate refuses to give a result outside the calculation route.
2. **AS/NZS rule engine.** Rules written as questions with the outcomes pass,
   fail, needs_evidence or not_applicable: AS/NZS 3000 clause 2.5.5 (internal
   arcing, 800 A), forms of separation, IP code, Appendix ZD arc-fault testing
   when specified, and the short-circuit comparison checklist.
3. **Specification extractor.** Reads a plain-text or Markdown switchboard
   specification into typed fields. Each value keeps its source sentence, its
   position and a confidence. Each value stays "unconfirmed" until a person
   confirms it.
4. **SLD reader.** Reads a single-line diagram from DXF entities into a graph
   of buses and devices, writes a device schedule, and exports a network file
   for Faultline, a protection-coordination checker.

## Read this first

* This is a personal project. It contains no employer data: no tested
  reference designs, templates, block libraries, prices, drawings or client
  specifications. All data in it is public or synthetic.
* A boardcheck record is **not a signed design verification**. The verifying
  engineer stays responsible for every verification.
* Every rule is paraphrased in our own words from public guides, with the
  clause number. No standard text, table or figure is copied. **Check every
  rule against the purchased standards** (AS/NZS 61439.1 and .2:2026, IEC TR
  60890:2022, AS/NZS 3000).
* The TR 60890 factor tables come from a public ABB handbook (2010). They are
  marked unverified. See [docs/sources.md](docs/sources.md) for the full list of
  unverified values.

## Quick start

```sh
uv sync
uv run boardcheck dv examples/board_1250.yaml        # writes boardcheck-out/board_1250.dv.md and .json
uv run boardcheck rules examples/board_1250.yaml
uv run boardcheck extract corpus/specs/spec03.md --out spec03.json
uv run boardcheck confirm spec03.json icw_ka form --by AB
uv run boardcheck requirements spec03.json            # confirmed values as a requirements block
uv run boardcheck demo-dxf demo.dxf
uv run boardcheck sld demo.dxf --faultline demo.yaml --schedule demo.csv
```

Exit codes: 0 pass, 1 a check failed, 2 refused, needs input or input error.

Input formats: [docs/board-format.md](docs/board-format.md) (board file) and
[docs/sld-dxf.md](docs/sld-dxf.md) (drawing conventions).

## Example DV record

`boardcheck dv examples/board_1250.yaml` on a synthetic 1250 A board with
three sections. Extract from the Markdown record:

```text
* Status: PASS: the calculation indicates that every stated limit is met (draft, unsigned)
* Verification route: Verification by calculation, assembly not over 1600 A
  (AS/NZS 61439.1:2026 / IEC 61439-1:2020 cl. 10.10.4.3) using the IEC TR 60890 method

| Check                     | Status | Detail                              |
| max_1600_a                | pass   | assembly current 1250 A             |
| derating:Q1               | pass   | Q1: I_nc 1250 A / 1600 A = 78%      |
| partition_open:S2-feeders | pass   | S2-feeders: 60 % open               |
| confirm:eddy_losses_...   | pass   | confirmed                           |
  ... 24 gate checks in total, each with its paraphrased condition and source

### S2-feeders
* Power loss P = 302.2 W; effective cooling surface Ae = 6.320 m2
* Factors: k = 0.1368, d = 1.15, x = 0.804, c = 1.3025, f = 3.186, vented = False
* Air at mid-height: rise 15.5 K, temperature 50.5 degC
* Air at the top: rise 20.2 K, temperature 55.2 degC

| Device | Height fraction | Air temp (degC) | Limit (degC) | Margin (K) | Result |
| F1     | 0.85            | 53.8            | 55           | +1.2       | pass   |
| F2     | 0.6             | 51.5            | 55           | +3.5       | pass   |
```

The full record also lists every load and its loss basis, the evidence
references, the notes (including the source conflict above 1600 A), the
unverified values and an empty sign-off block. The same board at 2000 A gives
`REFUSED` and no temperatures.

## The applicability gate

boardcheck gives a calculated result only when all of these hold. Each
condition is paraphrased from a public guide (sources in each record):

* No forced ventilation.
* Assembly current not over 1600 A (clause 10.10.4.3). The sources disagree
  above 1600 A: ABB's 2011-edition workbook requires a test, and one secondary
  source says the 2020 edition allows comparison plus calculation. boardcheck
  refuses above 1600 A and records the conflict.
* Clause 10.10.4.2 route: one compartment, not over 630 A, no horizontal
  partitions, and a declared enclosure dissipation with its reference.
* Clause 10.10.4.3 route: each circuit's I_nc at most 80 % of its device's
  free-air rating; at most three horizontal partitions per section, each at
  least 50 % open; vent outlet at least 1.1 times the inlet; sections no wider
  than about 1.5 m; inputs inside the published factor tables; three
  conditions confirmed by a person (eddy losses, even loss spread, free air
  circulation); loss data and a permissible air temperature for every device.

A failed condition gives `REFUSED`. A missing input gives `NEEDS INPUT`. For
test (10.10.2) or derivation (10.10.3), set `verification_route` and list the
report references; boardcheck records them and does not check them.

## Validation

Details and caveats: [docs/validation.md](docs/validation.md).

| Check | Result |
|---|---|
| ABB handbook worked example (same tables, so this checks transcription and arithmetic) | Air rise 23.87 K at mid-height (ABB 23.8 K) and 29.97 K at the top (ABB 29.8 K); within 0.6 % |
| Siemens SIVACON S4 sample report | Power balance reproduced: 368.5 W installed, 62.6 % of the 589.1 W emitable loss. Feeder loss 102.4 W = 160 W x 0.8^2. The emitable loss itself cannot be reproduced: the slide gives no height, depth or ambient. |
| IEEE DataPort LV switchgear dataset (12 runs) | Not compared. The files need a subscription. No data from it is used. |
| Extractor, held-out specs (first run) | Precision 1.000 (58/58), recall 0.983 (58/59) |
| Extractor, all 12 specs | Precision 1.000 (175/175), recall 0.994 (175/176) |
| DXF to graph to Faultline YAML to `faultline check` | Loads and checks with 0 counterexamples. The one-feeder drawing gives the same 12 fault currents as Faultline's hand example. |

The specification corpus is small, synthetic and written by the same person
who wrote the extractor. The scores do not predict results on real
consultant specifications.

## Limits

* Temperature rise only for the calculation routes. No test or derivation
  checking, no thermal claims above 1600 A, no forced ventilation, no solar
  radiation (Appendix ZF), no uneven loss distribution.
* No device, enclosure or busbar library. Losses and permissible temperatures
  are user inputs with evidence references.
* The rule engine does not assess arc-fault performance (Appendix ZD) or
  compute short-circuit withstand. It checks declared answers and evidence.
* The extractor reads sentences. It does not read tables, schedules or
  drawings, and it cannot follow cross-references.
* The SLD reader needs drawings that follow the conventions in
  docs/sld-dxf.md. It does not read PDFs or images.
* boardcheck does not sign anything.

## Tests

```sh
uv run ruff check .
uv run pytest -q
```

The Faultline round-trip tests run when a Faultline checkout sits next to this
one (`../faultline`, or set `FAULTLINE_SRC`). They are skipped otherwise.

## Licence

MIT. See [LICENSE](LICENSE).
