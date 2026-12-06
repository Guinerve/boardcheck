# Board file format

A board file is YAML. `boardcheck dv` uses the thermal part and `boardcheck
rules` uses `design` and `requirements`. Unknown keys are rejected. Full
examples: `examples/board_1250.yaml`, `examples/board_400_single.yaml`,
`examples/abb_eih_annex_b.yaml`.

## Top level

| Key | Default | Meaning |
|---|---|---|
| `id` | | Board id, used in reports. |
| `description` | `""` | Free text. |
| `rated_current_a` | | Rated current of the assembly, InA. The gate uses the larger of this and the sum of incoming I_nc. |
| `ambient_c` | 35 | Ambient air temperature for the calculation. |
| `forced_ventilation` | `false` | `true` refuses the calculation route. |
| `rdf` | none | Rated diversity factor for outgoing circuits without their own `ing_a` or `rdf`. |
| `verification_route` | `auto` | `auto`, `10.10.4.2`, `10.10.4.3`, `test` or `derivation`. |
| `route_evidence` | `[]` | Report references for `test` or `derivation`. |
| `enclosure_dissipation_w` | none | Enclosure maker's declared dissipation (10.10.4.2 route). |
| `enclosure_dissipation_evidence` | `""` | Its reference. Required for that route. |
| `compartments` | | List, below. |
| `circuits` | | List, below. |
| `conductors` | `[]` | List, below. |
| `other_losses` | `[]` | `{id, compartment, loss_w, evidence}`. |
| `confirmations` | all `null` | `eddy_losses_negligible`, `even_loss_distribution`, `air_circulation_unimpeded`. A person sets each to `true` or `false`. `null` gives "needs input". |
| `design` | | Rule inputs, below. |
| `requirements` | | Specification values, below. |
| `assumptions` | `[]` | Copied into the record. |

`auto` picks 10.10.4.2 for one compartment without horizontal partitions, not
over 630 A, with a declared enclosure dissipation. Otherwise it picks 10.10.4.3.

## Compartments

A compartment is an enclosure, or a section bounded by vertical partitions (a
TR 60890 section). Split sections wider than about 1.5 m and mark the cut
faces `fictitious`.

| Key | Default | Meaning |
|---|---|---|
| `id` | | |
| `height_m`, `width_m`, `depth_m` | | Dimensions. |
| `installation_type` | | 1 to 5, as in the TR 60890 figure (see `boardcheck.tr60890.INSTALLATION_TYPES`). Sets factor c. |
| `surfaces` | all `exposed` | `top`: `exposed` or `covered`. `front`, `rear`, `left`, `right`: `exposed`, `covered` (against a wall), `central` (shared with a neighbouring section) or `fictitious` (not counted). Sets Ae. |
| `horizontal_partitions` | 0 | Number of horizontal partitions. |
| `partition_open_area_pct` | none | Required when partitions > 0. |
| `inlet_area_cm2`, `outlet_area_cm2` | 0 | Natural ventilation openings. |

## Circuits

| Key | Default | Meaning |
|---|---|---|
| `id`, `compartment` | | |
| `role` | `outgoing` | `incoming` or `outgoing`. |
| `inc_a` | | Rated current of the circuit, I_nc. |
| `ing_a` | none | Group rated current, I_ng. Overrides `rdf`. |
| `rdf` | none | Circuit RDF. I_ng = rdf x I_nc. |
| `device.free_air_rating_a` | | Free-air rated current. Needed for the 80 % check. |
| `device.pn_w`, `device.pn_at_a` | | Loss at a stated current. Scaled by (I/In)^2 to the verification current. |
| `loss_w` | none | Loss at the verification current, if you already have it. |
| `height_fraction` | top | Mounting height / section height. Missing means top (conservative). |
| `max_air_temp_c` | | Permissible surrounding air temperature at this loading, from the maker's derating data. |
| `evidence` | `""` | Reference for the data. |

An incoming circuit without `ing_a` carries the sum of all outgoing I_ng,
capped at its I_nc. Several incomers share it equally (an
assumption the record states).

## Conductors

Give one of: `loss_w`; or `w_per_m_at_rated`, `rated_a`, `length_m`,
`current_a` (and `phases`, default 3); or busbar geometry: `material`
(`copper` or `aluminium`), `width_mm`, `thickness_mm`, `bars_per_phase`,
`length_m`, `current_a`, `temp_c` (default 70), `ac_factor` (default 1.0).

## Design (rule inputs)

| Key | Meaning |
|---|---|
| `form` | Form of separation, e.g. `3b`, `4aih`. |
| `ip`, `ip_evidence` | IP code claimed for the assembly, and the assessment reference. |
| `short_circuit.basis` | `test`, `reference_design`, `calculation`, `device_icu` or `unknown`. |
| `short_circuit.icw_ka`, `icw_s`, `ipk_ka` | Assembly ratings. |
| `short_circuit.reference_design` | `{id, icw_ka, icw_s, ipk_ka, report}`. |
| `short_circuit.checklist` | Answers to the checklist items `"1"` to `"10"`: `true`, `false` or `null`. |
| `short_circuit.prospective_ka`, `cutoff_current_ka` | For the exemption hint. |
| `arc.approach` | `separation`, `auto_disconnection`, `both` or `none` (AS/NZS 3000 cl. 2.5.5). |
| `arc.separation_confirmed` | A person confirms the separation design meets the clause. |
| `arc.clearing_time_evidence` | Reference to the clearing-time calculation. |
| `zd_test` | `{report, current_ka, duration_s}`. |

## Requirements

`rated_current_a`, `icw_ka`, `icw_s`, `ipk_ka`, `form`, `ip`, `zd_required`,
`zd_current_ka`, `zd_duration_s`, `ambient_max_c`, `busbar_material`,
`preferred_brands`. `boardcheck requirements extracted.json` prints the
confirmed extractor values in this shape.
