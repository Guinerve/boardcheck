import pytest

from boardcheck import board_from_dict
from boardcheck.rules import (
    CHECKLIST,
    EXEMPTION_LIMITS,
    RuleConfig,
    form_meets,
    parse_form,
    parse_ip,
    rule_arc_255,
    rule_form,
    rule_ip,
    rule_sc_basis,
    rule_sc_exemption,
    rule_sc_reference,
    rule_zd,
    run_rules,
)


def mk(**kw):
    d = {"id": "t", "rated_current_a": kw.pop("rated_current_a", 1000)}
    d.update(kw)
    return board_from_dict(d)


CFG = RuleConfig()


# --- AS/NZS 3000 cl. 2.5.5 ----------------------------------------------------


def test_arc_rule_boundary_is_configurable():
    b = mk(rated_current_a=800, design={"form": "2b"})
    assert rule_arc_255(b, RuleConfig(arc_threshold_inclusive=True)).outcome == "fail"
    assert rule_arc_255(b, RuleConfig(arc_threshold_inclusive=False)).outcome == "not_applicable"


def test_arc_rule_below_threshold_not_applicable():
    assert rule_arc_255(mk(rated_current_a=630), CFG).outcome == "not_applicable"


def test_arc_rule_form_3b_needs_confirmation_then_passes():
    b = mk(design={"form": "3b", "arc": {"approach": "separation"}})
    assert rule_arc_255(b, CFG).outcome == "needs_evidence"
    b = mk(design={"form": "4aih", "arc": {"approach": "separation", "separation_confirmed": True}})
    assert rule_arc_255(b, CFG).outcome == "pass"


def test_arc_rule_form_3a_fails_separation_route():
    b = mk(design={"form": "3a", "arc": {"approach": "separation"}})
    r = rule_arc_255(b, CFG)
    assert r.outcome == "fail" and "Form 3a" in r.reason


def test_arc_rule_auto_disconnection_with_calculation_passes_even_form_1():
    b = mk(design={"form": "1", "arc": {"approach": "auto_disconnection",
                                         "clearing_time_evidence": "calc CT-01 (placeholder)"}})
    assert rule_arc_255(b, CFG).outcome == "pass"


def test_arc_rule_auto_disconnection_without_calculation_needs_evidence():
    b = mk(design={"arc": {"approach": "auto_disconnection"}})
    assert rule_arc_255(b, CFG).outcome == "needs_evidence"


def test_arc_rule_nothing_declared_needs_evidence_and_none_fails():
    assert rule_arc_255(mk(), CFG).outcome == "needs_evidence"
    assert rule_arc_255(mk(design={"arc": {"approach": "none"}}), CFG).outcome == "fail"


def test_arc_rule_records_threshold_conflict():
    r = rule_arc_255(mk(), CFG)
    assert any("800 A or more" in u and "more than" in u for u in r.unverified)
    assert "2.5.5" in r.citation


# --- forms ---------------------------------------------------------------------


@pytest.mark.parametrize("text,base,suffix", [
    ("Form 1", "1", ""), ("2b", "2b", ""), ("form 4aih", "4a", "ih"), ("4bhi", "4b", "ih"),
    ("3b i", "3b", "i"), ("Form 3bh", "3b", "h"),
])
def test_parse_form(text, base, suffix):
    f = parse_form(text)
    assert (f.base, f.suffix) == (base, suffix)


@pytest.mark.parametrize("bad", ["Form 5", "Form 3", "1a", "4c"])
def test_parse_form_rejects(bad):
    with pytest.raises(ValueError):
        parse_form(bad)


def test_form_ordering_by_features():
    f = parse_form
    assert form_meets(f("4b"), f("3b"))
    assert form_meets(f("3b"), f("2b"))
    assert not form_meets(f("3a"), f("2b"))  # 3a lacks terminal/busbar separation
    assert not form_meets(f("2b"), f("3a"))  # 2b lacks unit-to-unit separation
    assert form_meets(f("4a"), f("3b"))
    assert not form_meets(f("4a"), f("4b"))


def test_form_rule_outcomes():
    ok = mk(design={"form": "4b"}, requirements={"form": "3b"})
    assert rule_form(ok, CFG).outcome == "pass"
    bad = mk(design={"form": "3a"}, requirements={"form": "3b"})
    assert rule_form(bad, CFG).outcome == "fail"
    suffix = mk(design={"form": "4bih"}, requirements={"form": "4aih"})
    r = rule_form(suffix, CFG)
    assert r.outcome == "needs_evidence" and any("not confirmed" in u for u in r.unverified)
    missing_suffix = mk(design={"form": "4b"}, requirements={"form": "4bi"})
    assert rule_form(missing_suffix, CFG).outcome == "fail"
    assert rule_form(mk(), CFG).outcome == "not_applicable"


# --- IP ------------------------------------------------------------------------


def test_parse_ip():
    assert parse_ip("IP54") == (5, 4)
    assert parse_ip("IP 2X") == (2, None)
    with pytest.raises(ValueError):
        parse_ip("IP7")


@pytest.mark.parametrize("got,req,outcome", [
    ("IP54", "IP42", "pass"), ("IP41", "IP42", "fail"), ("IP31", "IP42", "fail"),
    ("IP67", "IP65", "fail"),  # immersion does not imply jets
    ("IP66", "IP65", "pass"), ("IP67", "IP44", "pass"), ("IP5X", "IP4X", "pass"),
])
def test_ip_rule(got, req, outcome):
    b = mk(design={"ip": got, "ip_evidence": "assessment A1 (placeholder)"},
           requirements={"ip": req})
    assert rule_ip(b, CFG).outcome == outcome


def test_ip_rule_needs_assembly_evidence():
    b = mk(design={"ip": "IP54"}, requirements={"ip": "IP54"})
    assert rule_ip(b, CFG).outcome == "needs_evidence"


# --- Appendix ZD ----------------------------------------------------------------


def test_zd_only_when_specified():
    assert rule_zd(mk(requirements={"zd_required": False}), CFG).outcome == "not_applicable"
    assert rule_zd(mk(), CFG).outcome == "needs_evidence"  # spec not checked
    assert rule_zd(mk(requirements={"zd_required": True}), CFG).outcome == "needs_evidence"


def test_zd_report_compared_with_specified_values():
    req = {"zd_required": True, "zd_current_ka": 50, "zd_duration_s": 0.3}
    good = mk(requirements=req, design={"zd_test": {"report": "R1", "current_ka": 65,
                                                     "duration_s": 0.5}})
    assert rule_zd(good, CFG).outcome == "pass"
    low = mk(requirements=req, design={"zd_test": {"report": "R1", "current_ka": 36,
                                                    "duration_s": 0.5}})
    assert rule_zd(low, CFG).outcome == "fail"
    unknown = mk(requirements=req, design={"zd_test": {"report": "R1"}})
    assert rule_zd(unknown, CFG).outcome == "needs_evidence"


# --- short circuit ----------------------------------------------------------------


def _sc(checklist, **ref):
    return {"basis": "reference_design", "checklist": checklist,
            "reference_design": {"id": "REF", "report": "RPT", "icw_ka": 50, "icw_s": 1,
                                 "ipk_ka": 105, **ref}}


ALL_YES = {k: True for k, _ in CHECKLIST}


def test_checklist_all_yes_passes():
    b = mk(design={"short_circuit": _sc(ALL_YES)}, requirements={"icw_ka": 50, "ipk_ka": 105})
    assert rule_sc_reference(b, CFG).outcome == "pass"


def test_checklist_any_no_fails_and_names_item():
    cl = dict(ALL_YES, **{"4": False})
    r = rule_sc_reference(mk(design={"short_circuit": _sc(cl)}), CFG)
    assert r.outcome == "fail" and "item(s) 4" in r.reason and "10.11.5" in r.reason


def test_checklist_unanswered_needs_evidence():
    cl = dict(ALL_YES)
    del cl["7"]
    assert rule_sc_reference(mk(design={"short_circuit": _sc(cl)}), CFG).outcome == \
        "needs_evidence"


def test_checklist_reference_rating_too_low_fails():
    b = mk(design={"short_circuit": _sc(ALL_YES, icw_ka=36)}, requirements={"icw_ka": 50})
    assert rule_sc_reference(b, CFG).outcome == "fail"


def test_checklist_has_ten_paraphrased_questions():
    assert [k for k, _ in CHECKLIST] == [str(i) for i in range(1, 11)]
    assert all(q.endswith("?") for _, q in CHECKLIST)


def test_icu_basis_fails():
    b = mk(design={"short_circuit": {"basis": "device_icu", "icw_ka": 50}})
    assert rule_sc_basis(b, CFG).outcome == "fail"


def test_basis_ratings_compared():
    b = mk(design={"short_circuit": {"basis": "test", "icw_ka": 36, "icw_s": 1}},
           requirements={"icw_ka": 50, "icw_s": 1})
    assert rule_sc_basis(b, CFG).outcome == "fail"
    b = mk(design={"short_circuit": {"basis": "test", "icw_ka": 50, "icw_s": 1}},
           requirements={"icw_ka": 50, "icw_s": 1})
    assert rule_sc_basis(b, CFG).outcome == "pass"


def test_exemption_never_passes_and_is_unverified():
    assert EXEMPTION_LIMITS["verified_against_standard"] is False
    b = mk(design={"short_circuit": {"prospective_ka": 6}})
    r = rule_sc_exemption(b, CFG)
    assert r.outcome == "needs_evidence" and "unverified" in r.unverified[0]
    b = mk(design={"short_circuit": {"prospective_ka": 25}})
    assert rule_sc_exemption(b, CFG).outcome == "not_applicable"


def test_run_rules_report(board1250):
    rep = run_rules(board_from_dict(board1250))
    ids = [r.id for r in rep.results]
    assert ids == ["ASNZS3000-2.5.5", "FORM", "IP", "ZD", "SC-BASIS", "SC-REF", "SC-EXEMPT"]
    md = rep.to_markdown()
    assert "paraphrased" in md and "verifying engineer stays responsible" in md
    assert rep.counts()["pass"] >= 3
