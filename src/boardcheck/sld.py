"""Single-line diagram (SLD) graph from DXF entities, and Faultline export.

Drawing conventions (documented in docs/sld-dxf.md):

* Busbars are LINE or LWPOLYLINE entities on layer ``SLD_BUS``. One entity is one bus.
* Connections are LINE or LWPOLYLINE entities on layer ``SLD_WIRE``. Their two
  end points connect to whatever they touch.
* Equipment is a block reference (INSERT). The block name sets the kind:
  ``SLD_CB``, ``SLD_FUSE``, ``SLD_TX``, ``SLD_CABLE`` (two terminals) and
  ``SLD_GRID``, ``SLD_GEN``, ``SLD_LOAD`` (one terminal). ``SLD_BUSTAG``
  names the bus its insertion point touches.
* Terminals are POINT entities on layer ``PIN`` inside the block definition.
  For two-terminal blocks the pin with the larger block-local y is the
  ``from`` (upstream) terminal.
* Data are block attributes (tags in docs/sld-dxf.md).

boardcheck reads only what the drawing says. It does not invent missing
electrical data: a missing attribute is reported as an error.
"""

from __future__ import annotations

import csv
import io
import itertools
import math
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
import yaml

BUS_LAYER = "SLD_BUS"
WIRE_LAYER = "SLD_WIRE"
PIN_LAYER = "PIN"
TWO_PIN = {"SLD_CB": "breaker", "SLD_FUSE": "fuse", "SLD_TX": "transformer",
           "SLD_CABLE": "cable"}
ONE_PIN = {"SLD_GRID": "grid", "SLD_GEN": "genset", "SLD_LOAD": "load"}
TAG_BLOCK = "SLD_BUSTAG"


class SLDError(ValueError):
    """Raised when a drawing cannot be turned into a consistent graph."""


@dataclass
class Element:
    tag: str
    kind: str  # breaker, fuse, transformer, cable, grid, genset, load
    block: str
    attrs: dict[str, str]
    nodes: list[str]  # [from, to] or [node]
    location: tuple[float, float]


@dataclass
class Node:
    id: str
    kind: str  # "bus" (drawn) or "junction" (implicit)
    kv: float | None = None
    description: str = ""
    fault_study: bool | None = None  # from the bus tag attribute FAULT_STUDY


@dataclass
class SLDGraph:
    source: str
    nodes: dict[str, Node]
    elements: list[Element]
    warnings: list[str] = field(default_factory=list)

    def element(self, tag: str) -> Element:
        for e in self.elements:
            if e.tag == tag:
                return e
        raise KeyError(tag)

    def schedule(self) -> list[dict]:
        rows = []
        for e in self.elements:
            row = {"tag": e.tag, "kind": e.kind, "block": e.block,
                   "from": e.nodes[0], "to": e.nodes[1] if len(e.nodes) > 1 else "",
                   "x": round(e.location[0], 3), "y": round(e.location[1], 3)}
            for k, v in sorted(e.attrs.items()):
                if k == "TAG":
                    continue
                key = k.lower()
                row[f"attr_{key}" if key in row else key] = v
            rows.append(row)
        return rows

    def schedule_csv(self) -> str:
        rows = self.schedule()
        keys: list[str] = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow(r)
        return buf.getvalue()

    def edges(self) -> list[tuple[str, str, str]]:
        return [(e.nodes[0], e.nodes[1], e.tag) for e in self.elements if len(e.nodes) == 2]


# --- geometry helpers --------------------------------------------------------


def _dist_point_segment(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _segments(entity) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    t = entity.dxftype()
    if t == "LINE":
        s, e = entity.dxf.start, entity.dxf.end
        return [((s.x, s.y), (e.x, e.y))]
    if t == "LWPOLYLINE":
        pts = [(p[0], p[1]) for p in entity.get_points("xy")]
        if entity.closed and len(pts) > 2:
            pts.append(pts[0])
        return list(itertools.pairwise(pts))
    return []


class _UF:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def add(self, x: str) -> None:
        self.parent.setdefault(x, x)

    def find(self, x: str) -> str:
        self.add(x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


# --- reader -------------------------------------------------------------------


def read_dxf(path: str | Path, tol: float = 0.5) -> SLDGraph:
    """Read a DXF drawing into an SLD graph."""
    doc = ezdxf.readfile(str(path))
    return graph_from_doc(doc, str(path), tol)


def graph_from_doc(doc, source: str = "<dxf>", tol: float = 0.5) -> SLDGraph:
    msp = doc.modelspace()
    uf = _UF()
    warnings: list[str] = []
    buses: list[tuple[str, list]] = []  # (key, segments)
    wire_ends: list[tuple[str, tuple[float, float]]] = []
    pins: list[tuple[str, tuple[float, float]]] = []  # (pin key, point)
    raw_elements: list[tuple[str, str, dict, list[str], tuple[float, float]]] = []
    tags: list[tuple[dict, tuple[float, float]]] = []

    for i, e in enumerate(msp):
        layer = e.dxf.layer.upper()
        if e.dxftype() in ("LINE", "LWPOLYLINE") and layer == BUS_LAYER:
            key = f"bus#{i}"
            uf.add(key)
            buses.append((key, _segments(e)))
        elif e.dxftype() in ("LINE", "LWPOLYLINE") and layer == WIRE_LAYER:
            segs = _segments(e)
            if not segs:
                continue
            a, b = segs[0][0], segs[-1][1]
            ka, kb = f"wire#{i}:a", f"wire#{i}:b"
            uf.union(ka, kb)
            wire_ends += [(ka, a), (kb, b)]
        elif e.dxftype() == "INSERT":
            name = e.dxf.name.upper()
            # empty attributes count as missing
            attrs = {a.dxf.tag.upper(): a.dxf.text.strip() for a in e.attribs
                     if a.dxf.text.strip()}
            ins = (e.dxf.insert.x, e.dxf.insert.y)
            if name == TAG_BLOCK:
                tags.append((attrs, ins))
                continue
            if name not in TWO_PIN and name not in ONE_PIN:
                continue
            m = e.matrix44()
            local = [p.dxf.location for p in doc.blocks[e.dxf.name]
                     if p.dxftype() == "POINT" and p.dxf.layer.upper() == PIN_LAYER]
            local.sort(key=lambda v: (-v.y, v.x))
            need = 2 if name in TWO_PIN else 1
            if len(local) < need:
                raise SLDError(f"block {name} needs {need} PIN points, found {len(local)}")
            tag = attrs.get("TAG") or f"{name}#{i}"
            keys = []
            for j, lp in enumerate(local[:need]):
                w = m.transform(lp)
                k = f"pin#{i}:{j}"
                uf.add(k)
                pins.append((k, (w.x, w.y)))
                keys.append(k)
            kind = TWO_PIN.get(name) or ONE_PIN[name]
            raw_elements.append((tag, kind, attrs, keys, ins))
            # keep block name in attrs for the schedule
            attrs.setdefault("_BLOCK", name)

    points = wire_ends + pins
    # point-to-bus
    for k, p in points:
        for bk, segs in buses:
            if any(_dist_point_segment(p, a, b) <= tol for a, b in segs):
                uf.union(k, bk)
    # point-to-point
    for x in range(len(points)):
        for y in range(x + 1, len(points)):
            (k1, p1), (k2, p2) = points[x], points[y]
            if math.hypot(p1[0] - p2[0], p1[1] - p2[1]) <= tol:
                uf.union(k1, k2)

    # bus names from tags
    bus_names: dict[str, tuple[str, float | None, str, bool | None]] = {}
    for attrs, p in tags:
        hit = [bk for bk, segs in buses if any(_dist_point_segment(p, a, b) <= tol
                                                for a, b in segs)]
        if not hit:
            warnings.append(f"bus tag {attrs.get('ID')!r} does not touch a bus")
            continue
        kv = attrs.get("KV")
        fs = attrs.get("FAULT_STUDY", "").lower()
        fault_study = None if not fs else fs in ("1", "yes", "true")
        bus_names[hit[0]] = (attrs.get("ID") or hit[0], float(kv) if kv else None,
                             attrs.get("DESC", ""), fault_study)

    # nodes per union-find root
    root_node: dict[str, Node] = {}
    for bk, _ in buses:
        r = uf.find(bk)
        if bk in bus_names:
            bid, kv, desc, fstudy = bus_names[bk]
            if r in root_node and root_node[r].kind == "bus" and root_node[r].id != bid:
                warnings.append(f"buses {root_node[r].id} and {bid} are joined directly; "
                                f"merged as {root_node[r].id}")
                continue
            root_node[r] = Node(bid, "bus", kv, desc, fstudy)
    n_bus = n_j = 0
    for bk, _ in buses:
        r = uf.find(bk)
        if r not in root_node:
            n_bus += 1
            root_node[r] = Node(f"BUS{n_bus}", "bus")
            warnings.append(f"untagged bus named BUS{n_bus}")

    elements: list[Element] = []
    errors: list[str] = []
    for tag, kind, attrs, keys, ins in raw_elements:
        nodes = []
        for k in keys:
            r = uf.find(k)
            if r not in root_node:
                # an implicit junction; it must join at least two things
                members = [p for p, _ in points if uf.find(p) == r]
                if len(members) < 2:
                    errors.append(f"{tag}: terminal {k.split(':')[1]} is not connected")
                n_j += 1
                root_node[r] = Node(f"J{n_j}", "junction")
            nodes.append(root_node[r].id)
        block = attrs.pop("_BLOCK")
        elements.append(Element(tag, kind, block, attrs, nodes, ins))
        if len(nodes) == 2 and nodes[0] == nodes[1]:
            errors.append(f"{tag}: both terminals on {nodes[0]}")
    tags_seen: dict[str, int] = {}
    for e in elements:
        tags_seen[e.tag] = tags_seen.get(e.tag, 0) + 1
    errors += [f"duplicate tag {t}" for t, n in tags_seen.items() if n > 1]
    if errors:
        raise SLDError("; ".join(errors))
    nodes = {n.id: n for n in root_node.values()}
    used = {nid for e in elements for nid in e.nodes}
    for nid in list(nodes):
        if nid not in used:
            warnings.append(f"bus {nid} has no equipment connected")
    g = SLDGraph(source, nodes, elements, warnings)
    _propagate_kv(g)
    return g


def _propagate_kv(g: SLDGraph) -> None:
    for e in g.elements:
        if e.kind == "transformer":
            for idx, key in ((0, "HV_KV"), (1, "LV_KV")):
                if key in e.attrs and g.nodes[e.nodes[idx]].kv is None:
                    g.nodes[e.nodes[idx]].kv = float(e.attrs[key])
        if e.kind in ("grid", "genset") and "KV" in e.attrs and g.nodes[e.nodes[0]].kv is None:
            g.nodes[e.nodes[0]].kv = float(e.attrs["KV"])
    changed = True
    while changed:
        changed = False
        for e in g.elements:
            if len(e.nodes) != 2 or e.kind == "transformer":
                continue
            a, b = (g.nodes[n] for n in e.nodes)
            if a.kv is not None and b.kv is None:
                b.kv, changed = a.kv, True
            elif b.kv is not None and a.kv is None:
                a.kv, changed = b.kv, True
            elif a.kv is not None and b.kv is not None and abs(a.kv - b.kv) > 1e-9:
                g.warnings.append(f"{e.tag} joins {a.id} ({a.kv} kV) and {b.id} ({b.kv} kV)")


# --- Faultline export ---------------------------------------------------------


def _req(e: Element, key: str, cast=float):
    if key not in e.attrs or e.attrs[key] == "":
        raise SLDError(f"{e.tag}: attribute {key} is missing; boardcheck does not invent it")
    try:
        return cast(e.attrs[key])
    except ValueError as exc:
        raise SLDError(f"{e.tag}: attribute {key}={e.attrs[key]!r} is not valid") from exc


def _opt(e: Element, key: str, cast=float):
    v = e.attrs.get(key, "")
    if v == "":
        return None
    if v.lower() in ("null", "none"):
        return "null"
    return cast(v)


def _device_dict(e: Element, branch: str, end: str) -> dict:
    if e.kind == "fuse":
        return {"kind": "fuse", "id": e.tag, "branch": branch, "end": end,
                "rating_a": _req(e, "RATING_A")}
    kind = e.attrs.get("KIND", "").lower()
    if kind == "mcb":
        return {"kind": "mcb", "id": e.tag, "branch": branch, "end": end,
                "rating_a": _req(e, "RATING_A"), "curve": _req(e, "CURVE", str).upper()}
    if kind == "fuse":
        return {"kind": "fuse", "id": e.tag, "branch": branch, "end": end,
                "rating_a": _req(e, "RATING_A")}
    if kind not in ("acb", "mccb"):
        raise SLDError(f"{e.tag}: KIND must be acb, mccb, mcb or fuse (got {kind!r})")
    s = {"ir_a": _req(e, "IR_A"), "tr_s": _req(e, "TR_S")}
    for key, name in (("ISD_X", "isd_x"), ("TSD_S", "tsd_s"), ("II_X", "ii_x"),
                      ("IG_X", "ig_x"), ("TG_S", "tg_s")):
        v = _opt(e, key)
        if v is not None and v != "null":
            s[name] = v
    if e.attrs.get("SD_I2T", "").lower() in ("1", "true", "yes"):
        s["sd_i2t"] = True
    return {"kind": kind, "id": e.tag, "branch": branch, "end": end, "in_a": _req(e, "IN_A"),
            "settings": {e.attrs.get("GROUP", "normal") or "normal": s}}


def _branch_dict(e: Element, frm: str, to: str) -> dict:
    if e.kind == "cable":
        d = {"kind": "cable", "id": e.tag, "from": frm, "to": to,
             "length_m": _req(e, "LENGTH_M"), "r1_ohm_per_km": _req(e, "R1"),
             "x1_ohm_per_km": _req(e, "X1"), "r0_ohm_per_km": _req(e, "R0"),
             "x0_ohm_per_km": _req(e, "X0")}
        par = _opt(e, "PARALLEL", int)
        if par not in (None, "null"):
            d["parallel"] = par
        return d
    if e.kind == "transformer":
        d = {"kind": "transformer", "id": e.tag, "from": frm, "to": to,
             "sn_kva": _req(e, "SN_KVA"), "uk_pct": _req(e, "UK_PCT"), "x_r": _req(e, "XR")}
        if e.attrs.get("VECTOR"):
            d["vector_group"] = e.attrs["VECTOR"]
        return d
    raise SLDError(f"{e.tag}: {e.kind} is not a branch")


def _has_cycle(nodes: list[str], edges: list[tuple[str, str]]) -> bool:
    uf = _UF()
    for n in nodes:
        uf.add(n)
    for a, b in edges:
        if uf.find(a) == uf.find(b):
            return True
        uf.union(a, b)
    return False


def to_faultline_dict(g: SLDGraph, name: str | None = None) -> dict:
    """Build a Faultline network mapping (schema 0.1 if radial, else 0.2)."""
    for n in g.nodes.values():
        if n.kv is None:
            raise SLDError(f"bus {n.id}: voltage unknown; add KV to its SLD_BUSTAG")
    incident: dict[str, list[Element]] = {nid: [] for nid in g.nodes}
    for e in g.elements:
        for nid in e.nodes:
            incident[nid].append(e)
    removed: set[str] = set()
    placed: dict[str, tuple[str, str]] = {}  # device tag -> (branch tag, end)
    endpoint: dict[str, list[str]] = {e.tag: list(e.nodes) for e in g.elements
                                      if e.kind in ("cable", "transformer")}
    for e in g.elements:
        if e.kind not in ("breaker", "fuse"):
            continue
        for side in (0, 1):
            j = e.nodes[side]
            other = e.nodes[1 - side]
            if g.nodes[j].kind != "junction" or j in removed:
                continue
            rest = [x for x in incident[j] if x is not e]
            if len(rest) == 1 and rest[0].kind in ("cable", "transformer"):
                br = rest[0]
                ends = endpoint[br.tag]
                idx = ends.index(j)
                ends[idx] = other
                placed[e.tag] = (br.tag, "from" if idx == 0 else "to")
                removed.add(j)
                break

    buses, branches, sources, devices = [], [], [], []
    loads = {e.nodes[0] for e in g.elements if e.kind == "load"}
    src_nodes = {e.nodes[0] for e in g.elements if e.kind in ("grid", "genset")}
    for n in g.nodes.values():
        if n.id in removed:
            continue
        d = {"id": n.id, "kv": n.kv}
        if n.kind == "junction" or (n.id not in loads and n.id in src_nodes):
            d["has_load"] = False
        if n.fault_study is False:
            d["fault_study"] = False
        if n.description:
            d["description"] = n.description
        buses.append(d)
    edges = []
    for e in g.elements:
        if e.kind in ("cable", "transformer"):
            frm, to = endpoint[e.tag]
            branches.append(_branch_dict(e, frm, to))
            edges.append((frm, to))
    for e in g.elements:
        if e.kind in ("breaker", "fuse"):
            if e.tag in placed:
                br, end = placed[e.tag]
                devices.append(_device_dict(e, br, end))
            else:
                sw = f"SW_{e.tag}"
                branches.append({"kind": "switch", "id": sw, "from": e.nodes[0],
                                 "to": e.nodes[1], "description": f"position of {e.tag}"})
                edges.append((e.nodes[0], e.nodes[1]))
                devices.append(_device_dict(e, sw, "from"))
    for e in g.elements:
        if e.kind == "grid":
            d = {"kind": "grid", "id": e.tag, "bus": e.nodes[0], "sk_mva": _req(e, "SK_MVA")}
            for key, nm in (("SK_MIN_MVA", "sk_min_mva"), ("XR", "x_r"), ("Z0Z1", "z0_z1")):
                v = _opt(e, key)
                if v is not None:
                    d[nm] = None if v == "null" else v
            sources.append(d)
        elif e.kind == "genset":
            d = {"kind": "genset", "id": e.tag, "bus": e.nodes[0],
                 "sn_kva": _req(e, "SN_KVA"), "xd_pp": _req(e, "XD_PP")}
            v = _opt(e, "XR")
            if v not in (None, "null"):
                d["x_r"] = v
            sources.append(d)
    if not sources:
        raise SLDError("the drawing has no SLD_GRID or SLD_GEN source")
    has_trip_units = any(d["kind"] in ("acb", "mccb") for d in devices)
    mode = {"id": "normal", "sources": [s["id"] for s in sources]}
    if has_trip_units:
        groups = {g for d in devices if "settings" in d for g in d["settings"]}
        mode["setting_group"] = min(groups)
    radial = not _has_cycle([b["id"] for b in buses], edges)
    return {
        "schema_version": "0.1" if radial else "0.2",
        "name": name or Path(g.source).stem,
        "description": f"Exported by boardcheck from {Path(g.source).name}. Every value comes "
                       "from block attributes in the drawing.",
        "buses": buses,
        "branches": branches,
        "sources": sources,
        "devices": devices,
        "modes": [mode],
        "assumptions": [
            ("Topology and data read from DXF block attributes by boardcheck; check them "
            "against the drawing."),
            ("One operating mode ('normal') with every source in service was generated; add "
            "other modes by hand."),
        ] + [f"boardcheck warning: {w}" for w in g.warnings],
    }


def to_faultline_yaml(g: SLDGraph, name: str | None = None) -> str:
    return yaml.safe_dump(to_faultline_dict(g, name), sort_keys=False)


# --- synthetic drawing generator ---------------------------------------------

_BLOCK_ATTRS = {
    "SLD_CB": ["TAG", "KIND", "IN_A", "IR_A", "TR_S", "ISD_X", "TSD_S", "II_X", "RATING_A",
               "CURVE"],
    "SLD_FUSE": ["TAG", "RATING_A"],
    "SLD_TX": ["TAG", "SN_KVA", "UK_PCT", "XR", "VECTOR", "HV_KV", "LV_KV"],
    "SLD_CABLE": ["TAG", "LENGTH_M", "R1", "X1", "R0", "X0", "PARALLEL"],
    "SLD_GRID": ["TAG", "KV", "SK_MVA", "SK_MIN_MVA", "XR", "Z0Z1"],
    "SLD_GEN": ["TAG", "KV", "SN_KVA", "XD_PP", "XR"],
    "SLD_LOAD": ["TAG", "KW"],
    "SLD_BUSTAG": ["ID", "KV", "DESC", "FAULT_STUDY"],
}


def _define_blocks(doc) -> None:
    for name, tags in _BLOCK_ATTRS.items():
        if name in doc.blocks:
            continue
        blk = doc.blocks.new(name)
        if name in TWO_PIN:
            blk.add_lwpolyline([(-2, -3), (2, -3), (2, 3), (-2, 3)], close=True)
            blk.add_line((0, 3), (0, 5))
            blk.add_line((0, -3), (0, -5))
            blk.add_point((0, 5), dxfattribs={"layer": PIN_LAYER})
            blk.add_point((0, -5), dxfattribs={"layer": PIN_LAYER})
        elif name in ("SLD_GRID", "SLD_GEN"):
            blk.add_circle((0, 3), 2.5)
            blk.add_line((0, 0.5), (0, -5))
            blk.add_point((0, -5), dxfattribs={"layer": PIN_LAYER})
        elif name == "SLD_LOAD":
            blk.add_lwpolyline([(-2, -3), (2, -3), (0, -6)], close=True)
            blk.add_line((0, 5), (0, -3))
            blk.add_point((0, 5), dxfattribs={"layer": PIN_LAYER})
        else:  # bus tag: insertion point on the bus
            blk.add_point((0, 0), dxfattribs={"layer": PIN_LAYER})
        for k, tag in enumerate(tags):
            blk.add_attdef(tag, insert=(3, 2 - 1.6 * k), dxfattribs={"height": 1.2})


def _place(msp, name: str, x: float, y: float, values: dict) -> None:
    ref = msp.add_blockref(name, (x, y))
    ref.add_auto_attribs({k: str(v) for k, v in values.items()})


def make_demo_dxf(path: str | Path, rotate_feeder: bool = False,
                  second_feeder: bool = True) -> Path:
    """Write a synthetic SLD: grid, transformer, MSB, one or two feeders and DBs.

    All values are illustrative (no maker data). With ``second_feeder=False``
    the drawing is the same network as Faultline's hand-calculation example
    (faultline/examples/radial_hand.yaml), which the round-trip test uses.
    """
    doc = ezdxf.new("R2010")
    for layer in (BUS_LAYER, WIRE_LAYER, PIN_LAYER):
        doc.layers.add(layer)
    _define_blocks(doc)
    msp = doc.modelspace()

    def bus(x0, x1, y, bid, kv, desc="", fault_study=""):
        msp.add_line((x0, y), (x1, y), dxfattribs={"layer": BUS_LAYER})
        _place(msp, TAG_BLOCK, x0, y, {"ID": bid, "KV": kv, "DESC": desc,
                                       "FAULT_STUDY": fault_study})

    def wire(a, b):
        msp.add_line(a, b, dxfattribs={"layer": WIRE_LAYER})

    # grid at the top; its pin is at (0, 95)
    _place(msp, "SLD_GRID", 0, 100, {"TAG": "GRID", "KV": 11, "SK_MVA": 250, "SK_MIN_MVA": 150,
                                      "XR": 10, "Z0Z1": "null"})
    bus(-20, 20, 90, "HV", 11, "11 kV supply point (network protection, not studied)", "no")
    wire((0, 95), (0, 90))
    # transformer: pins at (0, 85) and (0, 75)
    _place(msp, "SLD_TX", 0, 80, {"TAG": "TX1", "SN_KVA": 1000, "UK_PCT": 5, "XR": 6,
                                   "VECTOR": "Dyn11"})
    wire((0, 90), (0, 85))
    # ACB directly below the transformer (pins touch): (0, 75) and (0, 65)
    _place(msp, "SLD_CB", 0, 70, {"TAG": "Q1", "KIND": "acb", "IN_A": 1600, "IR_A": 1400,
                                   "TR_S": 12, "ISD_X": 4, "TSD_S": 0.3})
    bus(-60, 60, 60, "MSB", 0.415, "main switchboard")
    wire((0, 65), (0, 60))
    # feeder 1: MCCB Q2, cable C1, DB1
    _place(msp, "SLD_CB", -30, 50, {"TAG": "Q2", "KIND": "mccb", "IN_A": 400, "IR_A": 400,
                                     "TR_S": 6, "ISD_X": 6, "TSD_S": 0.1, "II_X": 10})
    wire((-30, 60), (-30, 55))
    _place(msp, "SLD_CABLE", -30, 35, {"TAG": "C1", "LENGTH_M": 120, "R1": 0.0754, "X1": 0.0710,
                                        "R0": 0.3016, "X0": 0.2840})
    wire((-30, 45), (-30, 40))
    bus(-45, -15, 20, "DB1", 0.415, "distribution board 1")
    wire((-30, 30), (-30, 20))
    _place(msp, "SLD_LOAD", -35, 10, {"TAG": "L1", "KW": 150})
    wire((-35, 20), (-35, 15))
    # feeder 2: MCCB Q3, cable C2, DB2 (optionally drawn rotated by 90 degrees)
    if not second_feeder:
        pass
    elif rotate_feeder:
        ref = msp.add_blockref("SLD_CB", (35, 52), dxfattribs={"rotation": 90})
        ref.add_auto_attribs({"TAG": "Q3", "KIND": "mccb", "IN_A": "250", "IR_A": "200",
                              "TR_S": "4", "ISD_X": "8", "TSD_S": "0.1", "II_X": "12"})
        # rotated pins: local (0,5) -> (30, 52); local (0,-5) -> (40, 52)
        wire((30, 60), (30, 52))
        wire((40, 52), (40, 45))
        _place(msp, "SLD_CABLE", 40, 40, {"TAG": "C2", "LENGTH_M": 60, "R1": 0.193,
                                           "X1": 0.0739, "R0": 0.772, "X0": 0.296})
        wire((40, 35), (40, 20))
        bus(25, 55, 20, "DB2", 0.415, "distribution board 2")
        _place(msp, "SLD_LOAD", 45, 10, {"TAG": "L2", "KW": 80})
        wire((45, 20), (45, 15))
    else:
        _place(msp, "SLD_CB", 30, 50, {"TAG": "Q3", "KIND": "mccb", "IN_A": 250, "IR_A": 200,
                                        "TR_S": 4, "ISD_X": 8, "TSD_S": 0.1, "II_X": 12})
        wire((30, 60), (30, 55))
        _place(msp, "SLD_CABLE", 30, 35, {"TAG": "C2", "LENGTH_M": 60, "R1": 0.193,
                                           "X1": 0.0739, "R0": 0.772, "X0": 0.296})
        wire((30, 45), (30, 40))
        bus(15, 45, 20, "DB2", 0.415, "distribution board 2")
        wire((30, 30), (30, 20))
        _place(msp, "SLD_LOAD", 35, 10, {"TAG": "L2", "KW": 80})
        wire((35, 20), (35, 15))
    out = Path(path)
    doc.saveas(out)
    return out
