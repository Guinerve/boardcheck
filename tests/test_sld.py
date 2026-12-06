import csv
import io

import ezdxf
import pytest

from boardcheck.sld import (
    SLDError,
    _define_blocks,
    graph_from_doc,
    make_demo_dxf,
    read_dxf,
    to_faultline_dict,
)


@pytest.fixture
def demo(tmp_path):
    return read_dxf(make_demo_dxf(tmp_path / "demo.dxf"))


def test_demo_graph_topology(demo):
    tagged = {n.id for n in demo.nodes.values() if n.kind == "bus"}
    assert tagged == {"HV", "MSB", "DB1", "DB2"}
    edges = {tag: (a, b) for a, b, tag in demo.edges()}
    assert edges["TX1"][0] == "HV"
    assert edges["Q1"][1] == "MSB"
    assert edges["Q2"][0] == "MSB" and edges["C1"][1] == "DB1"
    assert edges["Q3"][0] == "MSB" and edges["C2"][1] == "DB2"
    # the breaker and its cable share an implicit junction
    assert edges["Q2"][1] == edges["C1"][0]
    assert demo.nodes[edges["Q2"][1]].kind == "junction"
    assert demo.element("L1").nodes == ["DB1"]
    assert demo.warnings == []


def test_voltages_propagate(demo):
    assert demo.nodes["HV"].kv == 11
    assert all(n.kv == 0.415 for nid, n in demo.nodes.items() if nid != "HV")


def test_rotated_block_reads_the_same_topology(tmp_path):
    g = read_dxf(make_demo_dxf(tmp_path / "rot.dxf", rotate_feeder=True))
    edges = {tag: (a, b) for a, b, tag in g.edges()}
    assert edges["Q3"][0] == "MSB" and edges["C2"][1] == "DB2"
    assert edges["Q3"][1] == edges["C2"][0]


def test_schedule_csv(demo):
    rows = list(csv.DictReader(io.StringIO(demo.schedule_csv())))
    q2 = next(r for r in rows if r["tag"] == "Q2")
    assert q2["kind"] == "breaker" and q2["attr_kind"] == "mccb"
    assert q2["in_a"] == "400" and q2["from"] == "MSB"
    assert {r["tag"] for r in rows} >= {"GRID", "TX1", "Q1", "Q2", "Q3", "C1", "C2", "L1", "L2"}


def test_faultline_dict_collapses_breakers_onto_branches(demo):
    d = to_faultline_dict(demo)
    assert d["schema_version"] == "0.1"
    assert [b["id"] for b in d["buses"]] == ["HV", "MSB", "DB1", "DB2"]
    hv = d["buses"][0]
    assert hv["has_load"] is False and hv["fault_study"] is False
    br = {b["id"]: b for b in d["branches"]}
    assert br["TX1"]["from"] == "HV" and br["TX1"]["to"] == "MSB"
    assert br["C1"]["from"] == "MSB" and br["C1"]["to"] == "DB1"
    dev = {x["id"]: x for x in d["devices"]}
    assert dev["Q1"]["branch"] == "TX1" and dev["Q1"]["end"] == "to"
    assert dev["Q2"]["branch"] == "C1" and dev["Q2"]["end"] == "from"
    assert dev["Q2"]["settings"]["normal"]["ii_x"] == 10
    assert d["sources"][0]["z0_z1"] is None
    assert d["modes"] == [{"id": "normal", "sources": ["GRID"], "setting_group": "normal"}]


def _doc_with(build):
    doc = ezdxf.new("R2010")
    _define_blocks(doc)
    build(doc.modelspace())
    return doc


def _cb(msp, x, y, **attrs):
    ref = msp.add_blockref("SLD_CB", (x, y))
    ref.add_auto_attribs({k: str(v) for k, v in attrs.items()})


def _bus(msp, x0, x1, y, bid, kv):
    msp.add_line((x0, y), (x1, y), dxfattribs={"layer": "SLD_BUS"})
    msp.add_blockref("SLD_BUSTAG", (x0, y)).add_auto_attribs({"ID": bid, "KV": str(kv)})


def test_unconnected_terminal_is_an_error():
    def build(msp):
        _bus(msp, -10, 10, 0, "B1", 0.4)
        _cb(msp, 0, -5, TAG="Q9", KIND="mccb", IN_A=100, IR_A=100, TR_S=5)  # top pin on B1
    with pytest.raises(SLDError, match="Q9: terminal 1 is not connected"):
        graph_from_doc(_doc_with(build))


def test_missing_attribute_is_not_invented(tmp_path):
    def build(msp):
        msp.add_blockref("SLD_GRID", (0, 15)).add_auto_attribs({"TAG": "G", "SK_MVA": "100",
                                                                "KV": "0.4"})
        _bus(msp, -10, 10, 10, "B1", 0.4)
        _bus(msp, -10, 10, 0, "B2", 0.4)
        _cb(msp, 0, 5, TAG="Q9", KIND="mccb", IN_A=100)  # no IR_A / TR_S
    g = graph_from_doc(_doc_with(build))
    with pytest.raises(SLDError, match="IR_A is missing"):
        to_faultline_dict(g)


def test_loop_gives_schema_0_2():
    def build(msp):
        msp.add_blockref("SLD_GRID", (0, 15)).add_auto_attribs({"TAG": "G", "SK_MVA": "100",
                                                                "KV": "0.4"})
        _bus(msp, -20, 20, 10, "B1", 0.4)
        _bus(msp, -20, 20, 0, "B2", 0.4)
        for i, x in enumerate((-10, 10)):
            ref = msp.add_blockref("SLD_FUSE", (x, 5))
            ref.add_auto_attribs({"TAG": f"F{i}", "RATING_A": "100"})
    d = to_faultline_dict(graph_from_doc(_doc_with(build)))
    assert d["schema_version"] == "0.2"
    assert {b["kind"] for b in d["branches"]} == {"switch"}
    assert {x["kind"] for x in d["devices"]} == {"fuse"}


def test_both_terminals_on_one_bus_is_an_error():
    def build(msp):
        msp.add_line((0, 5), (0, -5), dxfattribs={"layer": "SLD_BUS"})
        _cb(msp, 0, 0, TAG="Q9", KIND="mccb", IN_A=100, IR_A=100, TR_S=5)
    with pytest.raises(SLDError, match="both terminals"):
        graph_from_doc(_doc_with(build))


def test_unknown_voltage_is_an_error():
    def build(msp):
        msp.add_blockref("SLD_GRID", (0, 15)).add_auto_attribs({"TAG": "G", "SK_MVA": "100"})
        msp.add_line((-10, 10), (10, 10), dxfattribs={"layer": "SLD_BUS"})
    g = graph_from_doc(_doc_with(build))
    with pytest.raises(SLDError, match="voltage unknown"):
        to_faultline_dict(g)
