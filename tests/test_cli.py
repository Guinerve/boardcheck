import json

from boardcheck.cli import main

from .conftest import CORPUS, EXAMPLES


def test_dv_pass_writes_record(tmp_path, capsys):
    code = main(["dv", str(EXAMPLES / "board_1250.yaml"), "--out-dir", str(tmp_path)])
    assert code == 0
    assert "PASS" in capsys.readouterr().out
    data = json.loads((tmp_path / "board_1250.dv.json").read_text())
    assert data["status"] == "pass"
    assert (tmp_path / "board_1250.dv.md").read_text().startswith("# Design verification record")


def test_dv_refused_exit_code(tmp_path, capsys):
    code = main(["dv", str(EXAMPLES / "board_2500_refused.yaml"), "--out-dir", str(tmp_path)])
    assert code == 2
    assert "REFUSED" in capsys.readouterr().out


def test_rules_exit_codes(tmp_path, capsys):
    assert main(["rules", str(EXAMPLES / "board_2500_refused.yaml")]) == 1
    assert main(["rules", str(EXAMPLES / "board_1250.yaml"), "--out",
                 str(tmp_path / "r.md")]) == 2  # one needs_evidence
    assert "ASNZS3000-2.5.5" in (tmp_path / "r.md").read_text()
    capsys.readouterr()
    main(["rules", str(EXAMPLES / "board_1250.yaml"), "--json"])
    assert json.loads(capsys.readouterr().out)["config"]["arc_threshold_inclusive"] is True


def test_extract_confirm_requirements(tmp_path, capsys):
    out = tmp_path / "x.json"
    assert main(["extract", str(CORPUS / "specs" / "spec01.md"), "--out", str(out)]) == 0
    assert main(["confirm", str(out), "icw_ka", "form", "--by", "AB"]) == 0
    capsys.readouterr()
    assert main(["requirements", str(out)]) == 0
    text = capsys.readouterr().out
    assert "icw_ka: 50.0" in text and "form: 3b" in text and "rated_current_a" not in text
    assert main(["confirm", str(out), "nope", "--by", "AB"]) == 2


def test_eval_corpus(capsys):
    assert main(["eval-corpus", str(CORPUS), "--split", "held_out"]) == 0
    assert "Micro precision" in capsys.readouterr().out


def test_sld_and_demo(tmp_path, capsys):
    dxf = tmp_path / "d.dxf"
    assert main(["demo-dxf", str(dxf)]) == 0
    fl, sch = tmp_path / "n.yaml", tmp_path / "s.csv"
    assert main(["sld", str(dxf), "--faultline", str(fl), "--schedule", str(sch)]) == 0
    assert "schema_version" in fl.read_text() and sch.read_text().startswith("tag,")


def test_bad_input_returns_2(tmp_path, capsys):
    bad = tmp_path / "b.yaml"
    bad.write_text("id: x\n")
    assert main(["dv", str(bad)]) == 2
    assert "error" in capsys.readouterr().err
