import json

import pytest

from boardcheck import board_from_dict, build_record
from boardcheck.board import BoardError


def rec(d):
    return build_record(board_from_dict(d), generated="2026-12-07")


def gate(r, gid):
    return next(g for g in r.gate if g.id == gid)


# --- results ----------------------------------------------------------------


def test_example_1250_passes_with_results(board1250):
    r = rec(board1250)
    assert r.status == "pass"
    assert "10.10.4.3" in r.route
    assert len(r.compartments) == 3
    for c in r.compartments:
        assert c.t_top_c >= c.t_half_c > r.ambient_c


def test_abb_example_passes_and_matches(abb_board):
    r = rec(abb_board)
    assert r.status == "pass"
    c = r.compartments[0]
    assert c.dt_half_k == pytest.approx(23.8, rel=0.01)
    assert c.dt_top_k == pytest.approx(29.8, rel=0.01)


def test_lower_limit_fails(board1250):
    board1250["circuits"][1]["max_air_temp_c"] = 45  # F1 near the top of S2
    r = rec(board1250)
    assert r.status == "fail"
    f1 = next(cc for c in r.compartments for cc in c.components if cc.circuit == "F1")
    assert f1.status == "fail" and f1.margin_k < 0


def test_missing_height_uses_top_and_notes(board1250):
    del board1250["circuits"][3]["height_fraction"]  # F3
    r = rec(board1250)
    f3 = next(cc for c in r.compartments for cc in c.components if cc.circuit == "F3")
    s2 = next(c for c in r.compartments if c.id == "S2-feeders")
    assert f3.height_assumed and f3.air_temp_c == pytest.approx(s2.t_top_c)
    assert any("F3: mounting height not given" in n for n in r.notes)


# --- loads: I_ng and RDF ------------------------------------------------------


def test_rdf_sets_group_current_and_loss(board1250):
    r = rec(board1250)
    f1 = next(ln for ln in r.loads if ln.item == "F1")
    assert f1.current_a == pytest.approx(200.0)  # 0.8 x 250
    assert f1.loss_w == pytest.approx(60 * (200 / 400) ** 2)
    q1 = next(ln for ln in r.loads if ln.item == "Q1")
    assert q1.current_a == pytest.approx(0.8 * (3 * 250 + 2 * 400))


def test_ing_overrides_rdf(board1250):
    board1250["circuits"][1]["ing_a"] = 125
    r = rec(board1250)
    f1 = next(ln for ln in r.loads if ln.item == "F1")
    assert f1.current_a == 125 and f1.rdf == pytest.approx(0.5)


def test_incomer_capped_at_its_rating(board1250):
    board1250["rdf"] = 1.0  # sum of I_ng = 1550 A > I_nc 1250 A
    r = rec(board1250)
    q1 = next(ln for ln in r.loads if ln.item == "Q1")
    assert q1.current_a == 1250 and "capped" in q1.basis


def test_missing_rdf_needs_input(board1250):
    del board1250["rdf"]
    r = rec(board1250)
    assert r.status == "needs_input"
    assert gate(r, "loss_data").status == "needs_input"
    assert r.compartments == []


# --- gate refusals ------------------------------------------------------------


def test_above_1600_refused_and_conflict_recorded(board1250):
    board1250["rated_current_a"] = 2000
    r = rec(board1250)
    assert r.status == "refused"
    assert gate(r, "max_1600_a").status == "fail"
    assert r.compartments == []
    assert any("Sources disagree about calculation above 1600 A" in n for n in r.notes)


def test_exactly_1600_allowed(board1250):
    board1250["rated_current_a"] = 1600
    assert gate(rec(board1250), "max_1600_a").status == "pass"


def test_incoming_sum_counts_towards_limit(board1250):
    extra = dict(board1250["circuits"][0], id="Q2")
    board1250["circuits"].append(extra)  # two 1250 A incomers -> 2500 A
    r = rec(board1250)
    assert r.status == "refused" and gate(r, "max_1600_a").status == "fail"


def test_forced_ventilation_refused(board1250):
    board1250["forced_ventilation"] = True
    r = rec(board1250)
    assert r.status == "refused"
    assert gate(r, "no_forced_ventilation").status == "fail"


def test_derating_above_80_percent_refused(board1250):
    board1250["circuits"][0]["inc_a"] = 1300  # 1300 / 1600 = 81 %
    board1250["rated_current_a"] = 1300
    r = rec(board1250)
    assert r.status == "refused"
    assert gate(r, "derating:Q1").status == "fail"


def test_derating_exactly_80_percent_allowed(board1250):
    board1250["circuits"][1]["inc_a"] = 320  # 320 / 400 = 80 %
    assert gate(rec(board1250), "derating:F1").status == "pass"


def test_partition_open_area_below_50_refused(board1250):
    board1250["compartments"][1]["partition_open_area_pct"] = 40
    r = rec(board1250)
    assert r.status == "refused"
    assert gate(r, "partition_open:S2-feeders").status == "fail"


def test_partition_open_area_missing_needs_input(board1250):
    del board1250["compartments"][1]["partition_open_area_pct"]
    r = rec(board1250)
    assert r.status == "needs_input"


def test_more_than_three_partitions_refused(board1250):
    board1250["compartments"][1]["horizontal_partitions"] = 4
    r = rec(board1250)
    assert r.status == "refused"
    assert gate(r, "partitions:S2-feeders").status == "fail"


def test_outlet_smaller_than_1_1_inlet_refused(board1250):
    board1250["compartments"][0]["outlet_area_cm2"] = 210  # 1.05 x inlet
    r = rec(board1250)
    assert r.status == "refused" and gate(r, "vents:S1-incomer").status == "fail"


def test_wide_section_refused(board1250):
    board1250["compartments"][1]["width_m"] = 1.8
    r = rec(board1250)
    assert r.status == "refused" and gate(r, "section_size:S2-feeders").status == "fail"


@pytest.mark.parametrize("key", ["eddy_losses_negligible", "even_loss_distribution",
                                 "air_circulation_unimpeded"])
def test_unconfirmed_conditions_need_input(board1250, key):
    board1250["confirmations"][key] = None
    assert rec(board1250).status == "needs_input"
    board1250["confirmations"][key] = False
    assert rec(board1250).status == "refused"


def test_missing_permissible_temperature_needs_input(board1250):
    del board1250["circuits"][2]["max_air_temp_c"]
    r = rec(board1250)
    assert r.status == "needs_input"
    assert "F2" in gate(r, "permissible_air_temp").detail


def test_factor_range_refusal(board1250):
    # a tall, narrow, shallow section pushes f = h^1.35/Ab above the table
    board1250["compartments"][2].update(width_m=0.3, depth_m=0.4, height_m=2.2)
    r = rec(board1250)
    assert r.status == "refused"
    assert gate(r, "factor_range:S3-cables").status == "fail"
    assert r.compartments == []


def test_specified_ambient_above_calculation_ambient_needs_input(board1250):
    board1250["requirements"]["ambient_max_c"] = 40
    r = rec(board1250)
    assert r.status == "needs_input" and gate(r, "ambient").status == "needs_input"


# --- 630 A single-compartment route -----------------------------------------


def test_630_route_power_balance(board400):
    r = rec(board400)
    assert "10.10.4.2" in r.route and r.status == "pass"
    b = r.power_balance
    assert b["installed_w"] == pytest.approx(sum(ln.loss_w for ln in r.loads))
    assert b["installed_w"] <= b["dissipatable_w"]


def test_630_route_fails_when_loss_exceeds_declared(board400):
    board400["enclosure_dissipation_w"] = 50
    assert rec(board400).status == "fail"


def test_630_route_refuses_partitions(board400):
    board400["verification_route"] = "10.10.4.2"
    board400["compartments"][0]["horizontal_partitions"] = 1
    r = rec(board400)
    assert r.status == "refused" and gate(r, "no_partitions").status == "fail"


def test_630_route_refuses_above_630(board400):
    board400["verification_route"] = "10.10.4.2"
    board400["rated_current_a"] = 800
    r = rec(board400)
    assert r.status == "refused" and gate(r, "max_630_a").status == "fail"


def test_630_route_refuses_two_compartments(board400):
    board400["verification_route"] = "10.10.4.2"
    second = dict(board400["compartments"][0], id="DB2")
    board400["compartments"].append(second)
    r = rec(board400)
    assert r.status == "refused" and gate(r, "single_compartment").status == "fail"


def test_630_route_needs_dissipation_evidence(board400):
    board400["enclosure_dissipation_evidence"] = ""
    board400["verification_route"] = "10.10.4.2"
    assert rec(board400).status == "needs_input"


def test_auto_uses_tr60890_without_declared_dissipation(board400):
    del board400["enclosure_dissipation_w"]
    r = rec(board400)
    assert "10.10.4.3" in r.route  # then needs confirmations and limits
    assert r.status == "needs_input"


# --- evidence routes and output ---------------------------------------------


def test_test_route_needs_evidence(board1250):
    board1250["verification_route"] = "test"
    assert rec(board1250).status == "needs_input"
    board1250["route_evidence"] = ["test report TR-123 (placeholder)"]
    r = rec(board1250)
    assert r.status == "evidence_route" and r.compartments == []
    assert "route evidence: test report TR-123 (placeholder)" in r.evidence


def test_markdown_and_json_contents(board1250):
    r = rec(board1250)
    md = r.to_markdown()
    for text in ("not a signed design verification", "verifying engineer stays responsible",
                 "Applicability gate", "Results per compartment", "S2-feeders",
                 "Verified by:", "Unverified values", "1SDC010002D0206"):
        assert text in md
    d = json.loads(r.to_json())
    assert d["status"] == "pass" and d["generated"] == "2026-12-07"
    assert d["compartments"][0]["factors"]["x"] in (0.804, 0.715)


def test_refused_markdown_has_no_results(board1250):
    board1250["rated_current_a"] = 2500
    md = rec(board1250).to_markdown()
    assert "REFUSED" in md and "Results per compartment" not in md


def test_board_validation_errors():
    with pytest.raises(BoardError):
        board_from_dict({"id": "x", "rated_current_a": 100, "circuits": [
            {"id": "a", "compartment": "nope", "inc_a": 10}]})
    with pytest.raises(BoardError):
        board_from_dict({"id": "x", "rated_current_a": 100, "unknown_key": 1})
