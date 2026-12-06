"""Round trip: synthetic DXF -> SLD graph -> Faultline YAML -> faultline check.

Needs the sibling Faultline checkout (../faultline). Skips when it is absent.
"""

import pytest

from boardcheck.sld import make_demo_dxf, read_dxf, to_faultline_yaml

from .conftest import ROOT

faultline = pytest.importorskip("faultline")
from faultline import check_network, load_network, solve_fault
from faultline.cli import main as faultline_main


@pytest.mark.parametrize("kw", [{}, {"rotate_feeder": True}, {"second_feeder": False}])
def test_export_loads_and_checks(tmp_path, kw):
    g = read_dxf(make_demo_dxf(tmp_path / "d.dxf", **kw))
    path = tmp_path / "net.yaml"
    path.write_text(to_faultline_yaml(g))
    net = load_network(path)
    report = check_network(net)
    assert report.passing_modes() == ["normal"]
    assert report.counterexamples == []


def test_faultline_cli_check_runs(tmp_path, capsys):
    g = read_dxf(make_demo_dxf(tmp_path / "d.dxf"))
    path = tmp_path / "net.yaml"
    path.write_text(to_faultline_yaml(g))
    code = faultline_main(["check", str(path), "--out-dir", str(tmp_path / "rep")])
    assert code == 0
    assert (tmp_path / "rep" / "net.faultline.json").exists()


def test_single_feeder_drawing_matches_faultline_hand_example(tmp_path):
    """The one-feeder drawing is Faultline's radial_hand network; fault currents must match."""
    g = read_dxf(make_demo_dxf(tmp_path / "d.dxf", second_feeder=False))
    path = tmp_path / "net.yaml"
    path.write_text(to_faultline_yaml(g))
    ours = load_network(path)
    ref = load_network(ROOT.parent / "faultline" / "examples" / "radial_hand.yaml")
    for case in ("max", "min"):
        for bus in ("MSB", "DB"):
            for ft in ("3ph", "LL", "LG"):
                a = solve_fault(ours, "normal", case, "DB1" if bus == "DB" else bus, ft)
                b = solve_fault(ref, "grid", case, bus, ft)
                assert a.fault_current_a == pytest.approx(b.fault_current_a, rel=1e-9)
