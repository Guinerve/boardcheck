"""Command-line interface.

``boardcheck dv board.yaml``            temperature-rise DV record (Markdown and JSON)
``boardcheck rules board.yaml``         AS/NZS rule check
``boardcheck extract spec.md``          specification extractor
``boardcheck confirm out.json FIELD..`` mark extracted values confirmed by a person
``boardcheck requirements out.json``    confirmed values as a board ``requirements`` block
``boardcheck eval-corpus corpus/``      precision and recall on a labelled corpus
``boardcheck sld drawing.dxf --faultline out.yaml``  SLD graph and Faultline export
``boardcheck demo-dxf out.dxf``         write the synthetic demo drawing

Exit codes: 0 pass or success; 1 a check failed; 2 refused, needs input or an
input error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from . import __version__
from .board import BoardError, load_board
from .dv import STATUS_TEXT, build_record
from .extract import DEFAULT_THRESHOLD, ExtractionResult, evaluate_corpus, extract_file
from .rules import RuleConfig, run_rules
from .sld import SLDError, make_demo_dxf, read_dxf, to_faultline_yaml


def _cmd_dv(args: argparse.Namespace) -> int:
    board = load_board(args.board)
    rec = build_record(board)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(args.board).stem
    md, js = out / f"{stem}.dv.md", out / f"{stem}.dv.json"
    md.write_text(rec.to_markdown(), encoding="utf-8")
    js.write_text(rec.to_json() + "\n", encoding="utf-8")
    print(f"{board.id}: {STATUS_TEXT[rec.status]}")
    print(f"route: {rec.route}")
    for g in rec.gate:
        if g.status in ("fail", "needs_input"):
            print(f"  gate {g.id}: {g.status}: {g.detail}")
    for c in rec.compartments:
        if c.t_top_c is not None:
            print(f"  {c.id}: P {c.power_w:.0f} W, air {c.t_half_c:.1f} degC at mid-height, "
                  f"{c.t_top_c:.1f} degC at top")
            for cc in c.components:
                print(f"    {cc.circuit}: {cc.air_temp_c:.1f} degC vs limit "
                      f"{cc.max_air_temp_c:g} degC: {cc.status}")
    if rec.power_balance:
        b = rec.power_balance
        print(f"  installed {b['installed_w']:.1f} W vs dissipatable {b['dissipatable_w']:.1f} W")
    print(f"wrote {md} and {js}")
    return {"pass": 0, "fail": 1, "evidence_route": 0}.get(rec.status, 2)


def _cmd_rules(args: argparse.Namespace) -> int:
    board = load_board(args.board)
    cfg = RuleConfig(arc_threshold_a=args.arc_threshold,
                     arc_threshold_inclusive=not args.arc_exclusive)
    rep = run_rules(board, cfg)
    if args.json:
        print(rep.to_json())
    else:
        for r in rep.results:
            print(f"{r.id:<16} {r.outcome:<15} {r.reason}")
        print("counts:", ", ".join(f"{k} {v}" for k, v in sorted(rep.counts().items())))
    if args.out:
        Path(args.out).write_text(rep.to_markdown(), encoding="utf-8")
    outcomes = {r.outcome for r in rep.results}
    if "fail" in outcomes:
        return 1
    return 2 if "needs_evidence" in outcomes else 0


def _cmd_extract(args: argparse.Namespace) -> int:
    res = extract_file(args.spec)
    if args.out:
        Path(args.out).write_text(res.to_json() + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    if args.markdown:
        print(res.to_markdown())
    else:
        for e in res.extractions:
            flag = "" if e.confidence >= DEFAULT_THRESHOLD else "  (low confidence)"
            print(f"{e.field:<18} {e.value!s:<28} conf {e.confidence:.2f} line {e.line:<3} "
                  f"[{e.status}]{flag}")
            print(f"{'':<18} \"{e.source_sentence}\"")
    return 0


def _cmd_confirm(args: argparse.Namespace) -> int:
    path = Path(args.extracted)
    res = ExtractionResult.from_dict(json.loads(path.read_text(encoding="utf-8")))
    changed = res.confirm(args.fields, by=args.by, reject=args.reject)
    missing = sorted(set(args.fields) - set(changed))
    path.write_text(res.to_json() + "\n", encoding="utf-8")
    state = "rejected" if args.reject else "confirmed"
    print(f"{state}: {', '.join(changed) or 'none'}")
    if missing:
        print(f"not found: {', '.join(missing)}", file=sys.stderr)
        return 2
    return 0


def _cmd_requirements(args: argparse.Namespace) -> int:
    res = ExtractionResult.from_dict(json.loads(Path(args.extracted).read_text(encoding="utf-8")))
    req = res.to_requirements(require_confirmed=not args.include_unconfirmed)
    data = {k: v for k, v in req.model_dump().items() if v not in (None, [])}
    print(yaml.safe_dump({"requirements": data}, sort_keys=False), end="")
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    rep = evaluate_corpus(args.corpus, split=args.split, threshold=args.threshold)
    print(rep.to_markdown(), end="")
    return 0


def _cmd_sld(args: argparse.Namespace) -> int:
    g = read_dxf(args.drawing, tol=args.tol)
    print(f"{len(g.nodes)} nodes, {len(g.elements)} elements")
    for a, b, tag in g.edges():
        print(f"  {tag}: {a} -> {b}")
    for w in g.warnings:
        print(f"  warning: {w}")
    if args.schedule:
        Path(args.schedule).write_text(g.schedule_csv(), encoding="utf-8")
        print(f"wrote {args.schedule}")
    if args.faultline:
        Path(args.faultline).write_text(to_faultline_yaml(g, args.name), encoding="utf-8")
        print(f"wrote {args.faultline}")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    p = make_demo_dxf(args.out, rotate_feeder=args.rotated)
    print(f"wrote {p}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="boardcheck", description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=f"boardcheck {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("dv", help="temperature-rise DV record")
    d.add_argument("board")
    d.add_argument("--out-dir", default="boardcheck-out")
    d.set_defaults(func=_cmd_dv)

    r = sub.add_parser("rules", help="AS/NZS rule check")
    r.add_argument("board")
    r.add_argument("--arc-threshold", type=float, default=800.0)
    r.add_argument("--arc-exclusive", action="store_true",
                   help="apply cl. 2.5.5 only above the threshold (default: at or above)")
    r.add_argument("--json", action="store_true")
    r.add_argument("--out", help="write a Markdown report")
    r.set_defaults(func=_cmd_rules)

    e = sub.add_parser("extract", help="extract requirements from a specification")
    e.add_argument("spec")
    e.add_argument("--out", help="write JSON (all values unconfirmed)")
    e.add_argument("--markdown", action="store_true")
    e.set_defaults(func=_cmd_extract)

    c = sub.add_parser("confirm", help="confirm or reject extracted values")
    c.add_argument("extracted")
    c.add_argument("fields", nargs="+")
    c.add_argument("--by", required=True, help="name or initials of the person confirming")
    c.add_argument("--reject", action="store_true")
    c.set_defaults(func=_cmd_confirm)

    q = sub.add_parser("requirements", help="print confirmed values as a requirements block")
    q.add_argument("extracted")
    q.add_argument("--include-unconfirmed", action="store_true")
    q.set_defaults(func=_cmd_requirements)

    v = sub.add_parser("eval-corpus", help="precision and recall on a labelled corpus")
    v.add_argument("corpus")
    v.add_argument("--split", default="all", choices=["all", "dev", "held_out"])
    v.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    v.set_defaults(func=_cmd_eval)

    s = sub.add_parser("sld", help="read a DXF SLD; export a Faultline network")
    s.add_argument("drawing")
    s.add_argument("--faultline", help="write a Faultline network YAML")
    s.add_argument("--schedule", help="write the device schedule as CSV")
    s.add_argument("--name", help="network name (default: drawing file stem)")
    s.add_argument("--tol", type=float, default=0.5, help="connection snap tolerance")
    s.set_defaults(func=_cmd_sld)

    m = sub.add_parser("demo-dxf", help="write the synthetic demo SLD drawing")
    m.add_argument("out")
    m.add_argument("--rotated", action="store_true")
    m.set_defaults(func=_cmd_demo)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except (BoardError, SLDError, FileNotFoundError, ValueError) as exc:
        print(f"boardcheck: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
