import pytest

from boardcheck import load_board
from boardcheck.dv import build_record
from boardcheck.validation import ABB_EIH_EXAMPLE, SIEMENS_S4, siemens_comparison

from .conftest import EXAMPLES


def test_siemens_power_balance_reproduced():
    r = siemens_comparison()
    assert r.installed_w == pytest.approx(368.5)
    assert r.utilisation == pytest.approx(368.5 / 589.1)
    assert r.passes


def test_siemens_feeder_loss_consistent_with_rdf_squared():
    # 102.4 W is exactly 160 W x 0.8^2; consistent with (not proof of) I^2 scaling by RDF
    assert siemens_comparison().feeders_at_rdf1_w == pytest.approx(160.0)
    assert SIEMENS_S4["rdf"] == 0.8


def test_siemens_sensitivity_is_bounded_and_flags_out_of_table():
    rows = siemens_comparison().sensitivity
    inside = [r for r in rows if r["dt_top_emitable_k"] is not None]
    outside = [r for r in rows if r["dt_top_emitable_k"] is None]
    assert outside and all(r["depth_m"] == 0.5 for r in outside)
    for r in inside:
        assert 10 < r["dt_top_installed_k"] < r["dt_top_emitable_k"] < 25


def test_abb_example_within_one_percent():
    rec = build_record(load_board(EXAMPLES / "abb_eih_annex_b.yaml"))
    c = rec.compartments[0]
    assert c.ae_m2 == pytest.approx(ABB_EIH_EXAMPLE["ae_m2"], abs=0.005)
    assert c.factors["c"] == pytest.approx(ABB_EIH_EXAMPLE["c"], abs=0.001)
    assert c.dt_half_k == pytest.approx(ABB_EIH_EXAMPLE["dt_half_k"], rel=0.01)
    assert c.dt_top_k == pytest.approx(ABB_EIH_EXAMPLE["dt_top_k"], rel=0.01)
