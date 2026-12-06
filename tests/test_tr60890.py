import itertools
import math

import pytest

from boardcheck import tr60890 as t

ABB_SURF = {"top": "exposed", "front": "exposed", "rear": "covered", "left": "exposed",
            "right": "exposed"}


def test_effective_cooling_surface_abb_example():
    # ABB EIH Annex B: 2.0 x 1.44 x 0.84 m wall-mounted, Ae = 8.75 m2
    ae, terms = t.effective_cooling_surface(2.0, 1.44, 0.84, ABB_SURF)
    assert ae == pytest.approx(8.75, abs=0.005)
    rear = next(x for x in terms if x.face == "rear")
    assert rear.b == 0.5


def test_fictitious_face_not_counted():
    ae_all, _ = t.effective_cooling_surface(2.0, 1.0, 0.5, {})
    ae_cut, _ = t.effective_cooling_surface(2.0, 1.0, 0.5, {"left": "fictitious"})
    assert ae_all - ae_cut == pytest.approx(2.0 * 0.5 * 0.9)


def test_abb_worked_example_reproduced():
    r = t.air_temperature_rise(784.0, 2.0, 1.44, 0.84, ABB_SURF, installation_type=3)
    assert r.k == pytest.approx(0.1125, abs=1e-4)  # ABB: 0.112 interpolated
    assert r.x == 0.804 and r.d == 1.0
    assert r.shape_factor == pytest.approx(2.107, abs=1e-3)
    assert r.c == pytest.approx(1.255, abs=1e-3)
    assert r.dt_half == pytest.approx(23.8, rel=0.01)
    assert r.dt_top == pytest.approx(29.8, rel=0.01)


def test_formula_matches_hand_calculation():
    r = t.air_temperature_rise(500.0, 2.0, 1.0, 0.6, {}, installation_type=1)
    assert r.dt_half == pytest.approx(r.d * r.k * 500.0 ** 0.804)
    assert r.dt_top == pytest.approx(r.c * r.dt_half)


def test_table_points_returned_exactly():
    assert t._interp_pairs(t.K_NO_VENTS_LARGE, 6.0, "k") == 0.14
    assert t._interp_pairs(t.K_NO_VENTS_SMALL, 0.5, "k") == 1.029


def test_partitions_raise_rise():
    base = t.air_temperature_rise(400, 2.0, 1.0, 0.8, {}, 1, partitions=0)
    two = t.air_temperature_rise(400, 2.0, 1.0, 0.8, {}, 1, partitions=2)
    assert two.dt_half / base.dt_half == pytest.approx(1.15)


def test_vented_enclosure_uses_vent_tables():
    r = t.air_temperature_rise(400, 2.0, 1.0, 0.8, {}, 1, inlet_cm2=300)
    assert r.vented and r.x == 0.715
    # Ae = 0.8*1.4 + 2*(2*0.9) + 2*(1.6*0.9) = 7.6; k between 7 and 8 m2 at 300 cm2
    assert 0.1 < r.k < 0.106


def test_small_enclosure_route():
    r = t.air_temperature_rise(50, 0.6, 0.4, 0.2, {}, 1)
    assert r.small_enclosure and r.shape_factor_name == "g"
    assert r.shape_factor == pytest.approx(1.5)
    assert r.c == pytest.approx(1.231)
    # upper quarter is constant for small enclosures
    assert r.rise_at(0.75) == pytest.approx(r.dt_top)
    assert r.rise_at(0.9) == pytest.approx(r.dt_top)


def test_rise_profile_large_enclosure():
    r = t.air_temperature_rise(700, 2.0, 1.0, 0.8, {}, 1)
    assert r.rise_at(0.2) == r.dt_half  # conservative below mid-height
    assert r.rise_at(0.75) == pytest.approx((r.dt_half + r.dt_top) / 2)
    assert r.rise_at(1.0) == r.dt_top


@pytest.mark.parametrize("kwargs", [
    {"partitions": 4},
    {"inlet_cm2": 20},  # below the vent table
    {"inlet_cm2": 900},  # above the vent table
])
def test_out_of_table_inputs_raise(kwargs):
    with pytest.raises(t.OutOfTableRange):
        t.air_temperature_rise(400, 2.0, 1.0, 0.8, {}, 1, **kwargs)


def test_ae_above_table_raises():
    with pytest.raises(t.OutOfTableRange):
        t.air_temperature_rise(400, 2.4, 1.5, 1.2, {}, 1)  # Ae about 14.2 m2


def test_power_for_top_rise_inverts():
    kw = {"h": 2.0, "w": 1.0, "d": 0.8, "surfaces": {}, "installation_type": 1}
    p = t.power_for_top_rise(20.0, **kw)
    assert t.air_temperature_rise(p, **kw).dt_top == pytest.approx(20.0)


def test_busbar_loss_hand_calc():
    # copper 1/58 ohm mm2/m at 20 degC, alpha 0.00393, 70 degC; 80x10 mm, 1 m, 1000 A, 3 phases
    rho = (1 / 58) * (1 + 0.00393 * 50)
    expected = 3 * 1000 ** 2 * rho * 1.0 / 800
    assert t.busbar_loss_w("copper", 80, 10, 1, 1.0, 1000) == pytest.approx(expected)
    assert t.busbar_loss_w("copper", 80, 10, 2, 1.0, 1000) == pytest.approx(expected / 2)


def test_scaled_loss():
    assert t.scaled_loss_w(100, 400, 200) == pytest.approx(25)
    with pytest.raises(ValueError):
        t.scaled_loss_w(100, 0, 10)


def test_every_table_is_marked_unverified_with_a_source():
    for tab in t.ALL_TABLES:
        assert tab.verified_against_standard is False
        assert "1SDC010002D0206" in tab.source
        assert "unverified" in tab.note


def test_tables_are_monotonic():
    ks = [k for _, k in t.K_NO_VENTS_LARGE]
    assert all(a > b for a, b in itertools.pairwise(ks))
    for col in t.C_NO_VENTS_LARGE.values():
        assert all(a <= b for a, b in itertools.pairwise(col))
    assert not any(math.isnan(v) for row in t.K_VENTS for v in row)
