# Validation

All numbers on this page come from `uv run pytest -q` (tests named in each
section) or from the commands shown. Run on 7 December 2026 with boardcheck
0.1.0.

## 1. ABB handbook worked example (TR 60890 arithmetic)

Source: ABB SACE, *Electrical installation handbook*, 6th edition (2010),
1SDC010002D0206, Annex B, printed pages 252 to 256. It is public. The same
annex is the source of boardcheck's factor tables, so this case checks the
transcription of the tables, the interpolation and the formulas. It does not
check the physics of the method.

Input: `examples/abb_eih_annex_b.yaml`. Test: `tests/test_validation.py::test_abb_example_within_one_percent`.

| Quantity | ABB | boardcheck | Difference |
|---|---|---|---|
| Total power loss P | 784 W | 783.2 W | ABB's listed items sum to 783.2 W; ABB rounds the total |
| Effective cooling surface Ae | 8.75 m2 | 8.749 m2 | 0.0 % |
| Enclosure constant k | 0.112 | 0.1125 | ABB rounds its interpolated value |
| Factor f = h^1.35 / Ab | 2.107 | 2.107 | 0.0 % |
| Factor c (type 3) | 1.255 | 1.2554 | 0.0 % |
| Air rise at mid-height | 23.8 K | 23.87 K | +0.3 % |
| Air rise at the top | 29.8 K | 29.97 K | +0.6 % |

The differences come from ABB's rounding of k (0.112 instead of 0.1125). ABB's
table also prints the front-face area as 1.64 m2, but its product 2.59 m2 is
2.88 m2 x 0.9, so 1.64 is a misprint for 2.88.

## 2. Siemens SIVACON S4 sample report (partial reproduction)

Source: Siemens, "IEC 61439 @ SIVACON S4" design-verification deck,
07.02.2022, slide "Verification of temperature rise (10.10)", page 33. Public
copy fetched on 7 December 2026:
<https://corporate.kafkas.gr/wp-content/uploads/2023/11/sivacon-s4-iec-61439-design-verification-2.pdf>.

The slide states only these values: three fields 600 mm (incomer), 800 mm
(outgoing) and 400 mm (cable) wide, "0 mm open" on the incomer and outgoing
field, nine outgoing units drawn, emitable power loss 589.1 W, busbar system
loss 261 W, feeder loss 102.4 W, additional loss 5.1 W, and RDF = 80 %. It
does not state the height, the depth, the installation type, the ambient, any
temperature, the device list, or how SIMARIS derives the emitable loss.

Tests: `tests/test_validation.py::test_siemens_*`. Code: `boardcheck.validation.siemens_comparison`.

What boardcheck reproduces:

* Power balance: installed loss 261 + 102.4 + 5.1 = **368.5 W**, which is
  **62.6 %** of the 589.1 W emitable loss. The comparison passes, as on the slide.
* RDF: 102.4 W is exactly 160 W x 0.8^2. The feeder loss is therefore
  consistent with a 160 W feeder loss at full current scaled by RDF squared.
  This is consistent with I^2 scaling. It does not prove it. The busbar figure
  (261 W / 0.64 = 407.8 W) is not a round number, so the busbar loss was
  probably not scaled the same way. That is an inference.

What boardcheck cannot reproduce: the 589.1 W emitable loss itself, and any
temperature. Both need the enclosure geometry and SIMARIS's internal limit,
which the slide does not give.

Sensitivity study (assumptions, not Siemens data). The three fields are
modelled as wall-standing TR 60890 sections without vents (rear covered; end
sections installation type 4, middle section type 5), and the loss is shared
in proportion to field width. Values are the largest top-air rise of the three
sections.

| Height | Depth | Top-air rise at 368.5 W | Top-air rise at 589.1 W |
|---|---|---|---|
| 2.0 m | 0.5 m | refused (outside the c table) | refused |
| 2.0 m | 0.6 m | 14.6 K | 21.3 K |
| 2.0 m | 0.8 m | 12.7 K | 18.5 K |
| 2.2 m | 0.5 m | refused (outside the c table) | refused |
| 2.2 m | 0.6 m | 14.0 K | 20.4 K |
| 2.2 m | 0.8 m | 12.3 K | 18.0 K |

At 0.5 m depth the 400 mm cable field has f = h^1.35 / Ab above 12.5, the end
of the published c table, so boardcheck refuses it. If the emitable loss is
set by a limit on the top-air rise, these assumptions put that limit near 18
to 21 K. This is a plausibility check only.

SIMARIS therm was not run. It is a Windows program under a Siemens licence
that was not read for this build, so no comparison with it is reported.

## 3. IEEE DataPort LV switchgear temperature-rise dataset

Source: A. Alves et al., "Experimental Dataset for Predicting Temperature Rise
in Low-Voltage Switchgear", IEEE DataPort, doi:10.21227/971z-v517.

**Not compared.** The dataset page, checked on 7 December 2026, says
"Subscription Required" and "LOGIN TO ACCESS DATASET FILES". No file was
downloaded and no value from it is used anywhere in boardcheck.

Notes for a later comparison, from the public abstract: 12 runs at a constant
800 A, with natural, forced or no ventilation, two panel orientations and
painted or unpainted busbars. The thermocouples sit on busbars and
connections. TR 60890 predicts air temperatures, so a comparison needs a
busbar-to-air model, and the forced-ventilation runs are outside the
boardcheck gate. The associated paper is IEEE Access vol. 14, pp. 43727 to
43737, 2026, doi:10.1109/ACCESS.2026.3675360. It was not read for this build.

## 4. Specification extractor: precision and recall

Corpus: `corpus/`, twelve synthetic specifications written by the boardcheck
author (see `corpus/README.md`). Eight are the development set and four are
held out. All twelve and their labels were written and committed (commit
`98fa4de`) before the extractor existed. The extractor was tuned on the
development set only and committed (`f61caa7`) before the first held-out run.
The held-out numbers below are from that first run; no rule was changed
afterwards.

Command: `uv run boardcheck eval-corpus corpus --split <split>`. Threshold:
values with confidence at least 0.5 count as predictions (the default).

| Split | Documents | Labelled values | Precision | Recall |
|---|---|---|---|---|
| Development (tuned on) | 8 | 117 | 1.000 (117/117) | 1.000 (117/117) |
| Held out (first run) | 4 | 59 | **1.000 (58/58)** | **0.983 (58/59)** |
| All | 12 | 176 | 1.000 (175/175) | 0.994 (175/176) |

With no threshold (every value kept, including low-confidence ones), the
whole corpus scores precision 0.989 (175/177) and recall 0.994 (175/176). The
two extra predictions are the deliberately ambiguous busbar statements in
spec04 and spec11, which the extractor marks with confidence 0.3.

The one held-out miss: spec09 asks for the arc-fault test "at the full rated
short-time current". The value (50 kA) is in a different sentence, and a
sentence-level extractor cannot resolve the reference.

How to read these numbers: the corpus is small, synthetic and written by the
same person who wrote the rules, in a similar style. The held-out score shows
that the rules are not fitted to individual sentences. It is not evidence of
performance on real consultant specifications, which are longer, put ratings
in tables and schedules, and refer to drawings.

Test: `tests/test_extract.py::test_corpus_scores_recorded_in_docs` fails if the
scores drop below these values.

## 5. Round trip: DXF to graph to Faultline

Tests: `tests/test_faultline_roundtrip.py` (runs when the sibling
`../faultline` checkout is present; skipped otherwise).

1. `boardcheck.sld.make_demo_dxf` writes a synthetic drawing with ezdxf: an
   11 kV grid, a 1000 kVA Dyn11 transformer, an ACB, a main switchboard and two
   MCCB-protected cable feeders to two distribution boards. Variants: one
   feeder block drawn rotated by 90 degrees, and a one-feeder drawing.
2. `read_dxf` builds the graph (7 nodes, 9 elements for the two-feeder drawing).
3. `to_faultline_yaml` writes the network. Breakers that meet a cable or
   transformer at an implicit junction are placed on that branch.
4. `faultline.load_network` accepts all three files, and `check_network` finds
   0 counterexamples with mode `normal` passing.
5. `faultline check demo.yaml` (the Faultline CLI) exits 0 and prints "All checks passed."

The one-feeder drawing is the same network as Faultline's hand-calculation
example `examples/radial_hand.yaml`. Its fault currents match that file at
both buses, for max and min cases and 3ph, LL and LG faults (12 values, equal
to 1e-9 relative). For example, the max-case three-phase fault is 28135.5 A at
the MSB and 12757.9 A at the DB in both networks.
