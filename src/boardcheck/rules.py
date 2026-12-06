"""AS/NZS rule engine.

Each rule is a short list of structured questions written in our own words.
A rule returns one outcome: ``pass``, ``fail``, ``needs_evidence`` or
``not_applicable``. Every rule cites the clause it paraphrases and lists the
values it could not verify. No standard text is reproduced. Check every rule
against the purchased standards.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Literal

from .board import Board

Outcome = Literal["pass", "fail", "needs_evidence", "not_applicable"]


@dataclass
class Answer:
    question: str
    answer: str  # "yes", "no", "unknown" or a value
    source: str  # where the answer came from in the board file


@dataclass
class RuleResult:
    id: str
    title: str
    citation: str
    outcome: Outcome
    reason: str
    answers: list[Answer] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


@dataclass
class RuleConfig:
    """Configurable boundaries where the sources disagree."""

    # AS/NZS 3000 cl. 2.5.5: Risentric says "800 A or more per phase";
    # SparkyCalc says "more than 800 A". Default: inclusive (the stricter reading).
    arc_threshold_a: float = 800.0
    arc_threshold_inclusive: bool = True


@dataclass
class RulesReport:
    board_id: str
    config: RuleConfig
    results: list[RuleResult]

    def to_dict(self) -> dict:
        return {"board_id": self.board_id, "config": asdict(self.config),
                "results": [asdict(r) for r in self.results],
                "disclaimer": DISCLAIMER}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.results:
            out[r.outcome] = out.get(r.outcome, 0) + 1
        return out

    def to_markdown(self) -> str:
        L = [f"# Rule check: {self.board_id}", "", f"> {DISCLAIMER}", "",
             (f"Configuration: arc rule threshold {self.config.arc_threshold_a:g} A, "
             f"{'inclusive (>=)' if self.config.arc_threshold_inclusive else 'exclusive (>)'}."),
             "", "| Rule | Outcome | Citation | Reason |", "|---|---|---|---|"]
        for r in self.results:
            L.append(f"| {r.id} | {r.outcome} | {r.citation} | {r.reason} |")
        L.append("")
        for r in self.results:
            L.append(f"## {r.id}: {r.title}")
            L.append("")
            L.append(f"Outcome: **{r.outcome}**. {r.reason}")
            L.append("")
            if r.answers:
                L.append("| Question (paraphrased) | Answer | From |")
                L.append("|---|---|---|")
                for a in r.answers:
                    L.append(f"| {a.question} | {a.answer} | {a.source} |")
                L.append("")
            if r.unverified:
                L.append("Unverified: " + "; ".join(r.unverified))
                L.append("")
            if r.sources:
                L.append("Sources: " + "; ".join(r.sources))
                L.append("")
        return "\n".join(L)


DISCLAIMER = (
    "Draft rule check produced by software. Not a signed design verification; the verifying "
    "engineer stays responsible. Rules are paraphrased from public secondary sources and must "
    "be checked against the purchased standards (AS/NZS 3000, AS/NZS 61439.1/.2:2026, "
    "IEC 60529)."
)

SRC_RISENTRIC = "Risentric, 'IEC 61439 vs AS/NZS 61439' (secondary)"
SRC_SPARKY = "SparkyCalc, 'Understanding switchboard form of separation AS/NZS 61439' (secondary)"
SRC_NVENT = "nVent HOFFMAN IEC 61439 guide (Table 13 logic, 2011 basis)"
SRC_ABB_EIH_T13 = "ABB Electrical installation handbook 1SDC010002D0206, pp. 241-242"
SRC_ABB_WB = "ABB workbook 2CPC000313B0201, pp. 87 and 135 (2011 basis)"
SRC_JM = "JM Switchboards blog on forms of segregation (secondary)"
SRC_CTC = "Clean Tech Controls, AS/NZS 61439.2 page (secondary)"


def _yn(v: bool | None) -> str:
    return "unknown" if v is None else ("yes" if v else "no")


# --- forms of separation ----------------------------------------------------

FORM_RE = re.compile(r"^\s*(?:form\s*)?([1-4])\s*([ab])?\s*([ih]{0,2})\s*$", re.IGNORECASE)

# Features of each form, in our own words, after the widely published
# descriptions of the IEC 61439-2 forms (cl. 8.101; check the clause number):
#   bus_fu: busbars separated from functional units
#   fu_fu: functional units separated from each other
#   term_bus: terminals for external conductors separated from the busbars
#   term_term: terminals of one functional unit separated from those of another
#   term_own_fu: terminals separated from their own functional unit
FORM_FEATURES: dict[str, frozenset[str]] = {
    "1": frozenset(),
    "2a": frozenset({"bus_fu"}),
    "2b": frozenset({"bus_fu", "term_bus"}),
    "3a": frozenset({"bus_fu", "fu_fu"}),
    "3b": frozenset({"bus_fu", "fu_fu", "term_bus"}),
    "4a": frozenset({"bus_fu", "fu_fu", "term_bus", "term_term"}),
    "4b": frozenset({"bus_fu", "fu_fu", "term_bus", "term_term", "term_own_fu"}),
}

SUFFIX_NOTE = ("The Australian suffixes 'i' and 'h' (as in Form 4aih) describe the construction "
               "method. Their definitions were not confirmed from a primary source; boardcheck "
               "only compares the letters.")


@dataclass(frozen=True)
class Form:
    base: str  # "1", "2a", ... "4b"
    suffix: str  # "", "i", "h", "ih"

    @property
    def features(self) -> frozenset[str]:
        return FORM_FEATURES[self.base]

    def __str__(self) -> str:
        return f"Form {self.base}{self.suffix}"


def parse_form(text: str | None) -> Form | None:
    if text is None:
        return None
    m = FORM_RE.match(str(text))
    if not m:
        raise ValueError(f"cannot read form of separation {text!r}; use e.g. 1, 2b, 3b, 4aih")
    num, letter, suffix = m.group(1), (m.group(2) or "").lower(), m.group(3).lower()
    if num == "1":
        if letter:
            raise ValueError("Form 1 has no a/b sub-form")
        base = "1"
    else:
        if not letter:
            raise ValueError(f"Form {num} needs a sub-form letter a or b")
        base = num + letter
    suffix = "".join(sorted(set(suffix)))  # "hi" -> "hi"; normalise to "ih" below
    suffix = "ih" if suffix == "hi" else suffix
    return Form(base, suffix)


def form_meets(provided: Form, required: Form) -> bool:
    """True when the provided form has every separation feature of the required form."""
    return required.features <= provided.features


# --- IP code ----------------------------------------------------------------

IP_RE = re.compile(r"^\s*IP\s*([0-6X])([0-9X])([A-D])?([HMSW])?\s*$", re.IGNORECASE)


def parse_ip(text: str) -> tuple[int | None, int | None]:
    m = IP_RE.match(str(text))
    if not m:
        raise ValueError(f"cannot read IP code {text!r}")
    a, b = m.group(1).upper(), m.group(2).upper()
    return (None if a == "X" else int(a)), (None if b == "X" else int(b))


def _water_meets(provided: int, required: int) -> bool:
    # IEC 60529 (as widely published): second numerals up to 6 are cumulative;
    # 7 and 8 (immersion) do not imply 5 or 6 (jets) unless both are marked.
    # boardcheck assumes 7 and 8 cover 1 to 4 (unverified).
    if required in (5, 6):
        return required <= provided <= 6
    return provided >= required


# --- the rules --------------------------------------------------------------


def rule_arc_255(board: Board, cfg: RuleConfig) -> RuleResult:
    rid = "ASNZS3000-2.5.5"
    title = "Extra protection against internal arcing faults"
    cite = "AS/NZS 3000:2018 cl. 2.5.5 (2.5.5.3 for automatic disconnection)"
    unv = [
        ("Threshold boundary: sources disagree on '800 A or more' (Risentric) versus 'more than "
        "800 A' (SparkyCalc); set by RuleConfig.arc_threshold_inclusive"),
        "Which forms satisfy the separation approach: secondary sources name Form 3b and Form 4",
        "AS/NZS 3000:2018 is the edition named in the notes; check for a later edition",
    ]
    srcs = [SRC_RISENTRIC, SRC_SPARKY]
    i = board.rated_current_a
    applies = i >= cfg.arc_threshold_a if cfg.arc_threshold_inclusive else i > cfg.arc_threshold_a
    op = ">=" if cfg.arc_threshold_inclusive else ">"
    answers = [Answer(f"Is the rated current per phase {op} {cfg.arc_threshold_a:g} A?",
                      f"{_yn(applies)} ({i:g} A)", "rated_current_a")]
    if not applies:
        return RuleResult(rid, title, cite, "not_applicable",
                          f"rated current {i:g} A is below the threshold", answers, unv, srcs)
    arc = board.design.arc
    form = parse_form(board.design.form)
    sep_form_ok = form is not None and form_meets(form, parse_form("3b"))
    answers.append(Answer("Does the form of separation reach at least Form 3b (Form 3b, 4a or "
                          "4b)?", f"{_yn(sep_form_ok if form else None)} ({form or 'not given'})",
                          "design.form"))
    answers.append(Answer("Has the designer confirmed that the separation design meets the "
                          "clause?", _yn(arc.separation_confirmed), "design.arc.separation_confirmed"))
    has_clear = bool(arc.clearing_time_evidence)
    answers.append(Answer("Is there a calculation showing that protection clears an internal arc "
                          "within the required time?", "yes" if has_clear else "unknown",
                          "design.arc.clearing_time_evidence"))
    if arc.approach in ("auto_disconnection", "both") and has_clear:
        return RuleResult(rid, title, cite, "pass",
                          "automatic disconnection approach with a clearing-time calculation "
                          f"on file ({arc.clearing_time_evidence})", answers, unv, srcs)
    if arc.approach in ("separation", "both") or (arc.approach is None and form is not None):
        if form is None:
            return RuleResult(rid, title, cite, "needs_evidence", "form of separation not given",
                              answers, unv, srcs)
        if not sep_form_ok:
            if arc.approach == "both":
                return RuleResult(rid, title, cite, "needs_evidence",
                                  f"{form} is below Form 3b; a clearing-time calculation is "
                                  "needed", answers, unv, srcs)
            return RuleResult(rid, title, cite, "fail",
                              f"{form} does not reach Form 3b and no automatic-disconnection "
                              "calculation is on file", answers, unv, srcs)
        if arc.separation_confirmed:
            return RuleResult(rid, title, cite, "pass",
                              f"{form} with the separation design confirmed", answers, unv, srcs)
        return RuleResult(rid, title, cite, "needs_evidence",
                          f"{form} is a candidate; confirm the separation design against the "
                          "clause", answers, unv, srcs)
    if arc.approach == "auto_disconnection":
        return RuleResult(rid, title, cite, "needs_evidence",
                          "automatic disconnection chosen but no clearing-time calculation is "
                          "referenced", answers, unv, srcs)
    if arc.approach == "none":
        return RuleResult(rid, title, cite, "fail",
                          "the board is in scope and no protection approach is declared",
                          answers, unv, srcs)
    return RuleResult(rid, title, cite, "needs_evidence",
                      "no form of separation and no arc protection approach given",
                      answers, unv, srcs)


def rule_form(board: Board, cfg: RuleConfig) -> RuleResult:
    rid = "FORM"
    title = "Form of internal separation meets the specification"
    cite = ("IEC 61439-2:2020 / AS/NZS 61439.2:2026 cl. 8.101 (forms of internal separation; "
            "clause number from secondary sources) and the AS/NZS national notes on suffixes")
    unv = [SUFFIX_NOTE, "Clause number 8.101 not checked against the purchased standard"]
    srcs = [SRC_SPARKY, SRC_JM]
    try:
        req = parse_form(board.requirements.form)
        got = parse_form(board.design.form)
    except ValueError as exc:
        return RuleResult(rid, title, cite, "needs_evidence", str(exc), [], unv, srcs)
    answers = [Answer("Which form does the specification require?", str(req or "not stated"),
                      "requirements.form"),
               Answer("Which form does the design provide?", str(got or "not stated"),
                      "design.form")]
    if req is None:
        return RuleResult(rid, title, cite, "not_applicable", "no form required", answers, unv,
                          srcs)
    if got is None:
        return RuleResult(rid, title, cite, "needs_evidence", "design form not stated", answers,
                          unv, srcs)
    missing = sorted(req.features - got.features)
    answers.append(Answer("Does the design have every separation feature of the required form?",
                          "yes" if not missing else f"no (missing: {', '.join(missing)})",
                          "derived"))
    if missing:
        return RuleResult(rid, title, cite, "fail", f"{got} does not provide {req}", answers,
                          unv, srcs)
    if req.suffix and not set(req.suffix) <= set(got.suffix):
        answers.append(Answer("Does the design carry the required construction suffix?", "no",
                              "derived"))
        return RuleResult(rid, title, cite, "fail",
                          f"required suffix '{req.suffix}' not declared ({SUFFIX_NOTE})",
                          answers, unv, srcs)
    if req.suffix:
        return RuleResult(rid, title, cite, "needs_evidence",
                          f"{got} meets {req} by letters; suffix definitions are unverified, so "
                          "a person must confirm the construction", answers, unv, srcs)
    return RuleResult(rid, title, cite, "pass", f"{got} meets {req}", answers, unv, srcs)


def rule_ip(board: Board, cfg: RuleConfig) -> RuleResult:
    rid = "IP"
    title = "Degree of protection of the assembly"
    cite = "AS/NZS 61439.1:2026 cl. 10.3 (verification of degree of protection); IEC 60529"
    unv = ["Rule that IPX7/IPX8 do not imply IPX5/IPX6: from common IEC 60529 summaries",
           "Assumption that IPX7/IPX8 cover IPX1 to IPX4",
           "Dual codes such as IP65/IP67 are not parsed; give the single code to check"]
    srcs = ["IEC 60529 public summaries", "LinkedIn article on type-tested boards (opinion)"]
    req_s, got_s = board.requirements.ip, board.design.ip
    answers = [Answer("Which IP code does the specification require?", req_s or "not stated",
                      "requirements.ip"),
               Answer("Which IP code does the design claim?", got_s or "not stated", "design.ip")]
    if not req_s:
        return RuleResult(rid, title, cite, "not_applicable", "no IP code required", answers,
                          unv, srcs)
    if not got_s:
        return RuleResult(rid, title, cite, "needs_evidence", "design IP code not stated",
                          answers, unv, srcs)
    try:
        r1, r2 = parse_ip(req_s)
        g1, g2 = parse_ip(got_s)
    except ValueError as exc:
        return RuleResult(rid, title, cite, "needs_evidence", str(exc), answers, unv, srcs)
    ok1 = r1 is None or (g1 is not None and g1 >= r1)
    ok2 = r2 is None or (g2 is not None and _water_meets(g2, r2))
    answers.append(Answer("Is the first numeral (solid objects) at least the required value?",
                          _yn(ok1), "derived"))
    answers.append(Answer("Does the second numeral (water) cover the required value?", _yn(ok2),
                          "derived"))
    answers.append(Answer("Is there evidence that the complete assembly (not only the empty "
                          "enclosure) was assessed?", "yes" if board.design.ip_evidence else
                          "unknown", "design.ip_evidence"))
    if not (ok1 and ok2):
        return RuleResult(rid, title, cite, "fail", f"{got_s} does not cover {req_s}", answers,
                          unv, srcs)
    if not board.design.ip_evidence:
        return RuleResult(rid, title, cite, "needs_evidence",
                          f"{got_s} covers {req_s}, but an enclosure maker's IP does not "
                          "transfer to the finished assembly by itself; reference the assessment",
                          answers, unv, srcs)
    return RuleResult(rid, title, cite, "pass", f"{got_s} covers {req_s}; evidence: "
                      f"{board.design.ip_evidence}", answers, unv, srcs)


def rule_zd(board: Board, cfg: RuleConfig) -> RuleResult:
    rid = "ZD"
    title = "Internal arc-fault test (Appendix ZD) when specified"
    cite = "AS/NZS 61439.1:2026 Appendix ZD (normative when specified)"
    unv = [("Appendix ZD content is known only from secondary sources; boardcheck does not "
           "assess arc-fault performance")]
    srcs = [SRC_RISENTRIC, SRC_CTC]
    req = board.requirements
    answers = [Answer("Does the specification call for an Appendix ZD arc-fault test?",
                      _yn(req.zd_required), "requirements.zd_required")]
    if req.zd_required is None:
        return RuleResult(rid, title, cite, "needs_evidence",
                          "the specification has not been checked for a ZD requirement",
                          answers, unv, srcs)
    if not req.zd_required:
        return RuleResult(rid, title, cite, "not_applicable", "ZD test not specified", answers,
                          unv, srcs)
    zd = board.design.zd_test
    answers.append(Answer("Is a ZD test report for this design referenced?",
                          "yes" if zd and zd.report else "no", "design.zd_test.report"))
    if not zd or not zd.report:
        return RuleResult(rid, title, cite, "needs_evidence", "no ZD test report referenced",
                          answers, unv, srcs)
    problems = []
    if req.zd_current_ka is not None:
        ok = zd.current_ka is not None and zd.current_ka >= req.zd_current_ka
        answers.append(Answer("Is the tested arcing current at least the specified value?",
                              f"{_yn(ok if zd.current_ka is not None else None)} "
                              f"({zd.current_ka} kA vs {req.zd_current_ka} kA)",
                              "design.zd_test.current_ka"))
        if zd.current_ka is None:
            return RuleResult(rid, title, cite, "needs_evidence", "tested current not stated",
                              answers, unv, srcs)
        if not ok:
            problems.append("tested current below specified")
    if req.zd_duration_s is not None:
        ok = zd.duration_s is not None and zd.duration_s >= req.zd_duration_s
        answers.append(Answer("Is the tested arc duration at least the specified value?",
                              f"{_yn(ok if zd.duration_s is not None else None)} "
                              f"({zd.duration_s} s vs {req.zd_duration_s} s)",
                              "design.zd_test.duration_s"))
        if zd.duration_s is None:
            return RuleResult(rid, title, cite, "needs_evidence", "tested duration not stated",
                              answers, unv, srcs)
        if not ok:
            problems.append("tested duration below specified")
    if problems:
        return RuleResult(rid, title, cite, "fail", "; ".join(problems), answers, unv, srcs)
    return RuleResult(rid, title, cite, "pass",
                      f"ZD report referenced ({zd.report}); content not checked by boardcheck",
                      answers, unv, srcs)


# Table 13 style checklist. Questions are our own wording of the topics listed
# in public guides (nVent, ABB). Item numbering follows those guides and may
# differ from the 2020/2026 table.
CHECKLIST: list[tuple[str, str]] = [
    ("1", ("Is the short-circuit withstand rating asked of each circuit no higher than the rating "
          "of the matching circuit in the reference design?")),
    ("2", "Are the busbar and connection cross-sections at least those of the reference design?"),
    ("3", ("Is the spacing between busbars and between connections at least that of the reference "
          "design?")),
    ("4", ("Are the busbar supports of the same type, shape and material, and no further apart, "
          "than in the reference design?")),
    ("5", "Are the conductor material and its properties the same as in the reference design?"),
    ("6", ("Are the short-circuit protective devices equivalent (same maker and series, or a "
          "series the maker declares equal or better in breaking capacity and let-through) and "
          "arranged the same way?")),
    ("7", ("Is the length of live conductors not protected by a device no longer than in the "
          "reference design?")),
    ("8", "If the assembly has an enclosure, was the reference design tested in an enclosure?"),
    ("9", ("Is the enclosure of the same design and type, and at least as large, as in the "
          "reference design?")),
    ("10", ("Are the compartments of the same mechanical design and at least as large as in the "
           "reference design?")),
]


def rule_sc_reference(board: Board, cfg: RuleConfig) -> RuleResult:
    rid = "SC-REF"
    title = "Short-circuit withstand by comparison with a reference design (checklist)"
    cite = ("AS/NZS 61439.1:2026 / IEC 61439-1:2020 cl. 10.11.3 and Table 13 (checklist "
            "paraphrased; item numbers per public guides)")
    unv = ["Checklist wording and numbering paraphrased from nVent and ABB guides (2011 basis)"]
    srcs = [SRC_NVENT, SRC_ABB_EIH_T13]
    sc = board.design.short_circuit
    if sc.basis != "reference_design":
        return RuleResult(rid, title, cite, "not_applicable",
                          f"short-circuit basis is '{sc.basis}', not comparison with a reference "
                          "design", [], unv, srcs)
    answers = []
    ref = sc.reference_design
    answers.append(Answer("Is the reference design identified, with its test report?",
                          "yes" if ref and ref.report else "no",
                          "design.short_circuit.reference_design"))
    vals = []
    for key, q in CHECKLIST:
        v = sc.checklist.get(key)
        vals.append(v)
        answers.append(Answer(q, _yn(v), f"design.short_circuit.checklist['{key}']"))
    req = board.requirements
    rating_problems = []
    if ref:
        for name, need in (("icw_ka", req.icw_ka), ("ipk_ka", req.ipk_ka)):
            have = getattr(ref, name)
            if need is not None:
                ok = have is not None and have >= need
                answers.append(Answer(f"Does the reference design's {name} cover the specified "
                                      f"{need} kA?", f"{_yn(ok if have is not None else None)} "
                                      f"({have})", f"reference_design.{name}"))
                if have is not None and not ok:
                    rating_problems.append(f"reference {name} {have} kA below {need} kA")
        if req.icw_s is not None and ref.icw_s is not None and ref.icw_s < req.icw_s:
            rating_problems.append(f"reference duration {ref.icw_s} s below {req.icw_s} s")
    if any(v is False for v in vals) or rating_problems:
        bad = [k for (k, _), v in zip(CHECKLIST, vals) if v is False]
        reason = "deviation from the reference design"
        if bad:
            reason += f" on item(s) {', '.join(bad)}"
        if rating_problems:
            reason += "; " + "; ".join(rating_problems)
        reason += ": verify by calculation (cl. 10.11.4) or by test (cl. 10.11.5)"
        return RuleResult(rid, title, cite, "fail", reason, answers, unv, srcs)
    if not ref or not ref.report or any(v is None for v in vals):
        return RuleResult(rid, title, cite, "needs_evidence",
                          "checklist incomplete or reference report missing", answers, unv, srcs)
    return RuleResult(rid, title, cite, "pass",
                      f"every checklist item answered yes against {ref.id}", answers, unv, srcs)


def rule_sc_basis(board: Board, cfg: RuleConfig) -> RuleResult:
    rid = "SC-BASIS"
    title = "Assembly short-circuit ratings are not taken from device breaking capacity"
    cite = "AS/NZS 61439.1:2026 cl. 10.11 (Icw, Ipk and device Icu are separate ratings)"
    unv = []
    srcs = [SRC_RISENTRIC + " (an MCCB's Icu does not establish the assembly's Icw)"]
    sc = board.design.short_circuit
    answers = [Answer("What is the basis of the assembly's Icw and Ipk?", sc.basis,
                      "design.short_circuit.basis")]
    if sc.basis == "device_icu":
        return RuleResult(rid, title, cite, "fail",
                          "assembly ratings based on a device's breaking capacity (Icu); that "
                          "does not establish the assembly Icw or Ipk", answers, unv, srcs)
    if sc.basis == "unknown":
        return RuleResult(rid, title, cite, "needs_evidence", "basis of the ratings not stated",
                          answers, unv, srcs)
    req = board.requirements
    problems = []
    for name, need in (("icw_ka", req.icw_ka), ("ipk_ka", req.ipk_ka), ("icw_s", req.icw_s)):
        have = getattr(sc, name)
        if need is None:
            continue
        answers.append(Answer(f"Does the design {name} cover the specified {need}?",
                              f"{_yn(None if have is None else have >= need)} ({have})",
                              f"design.short_circuit.{name}"))
        if have is None:
            return RuleResult(rid, title, cite, "needs_evidence", f"design {name} not stated",
                              answers, unv, srcs)
        if have < need:
            problems.append(f"{name} {have} below {need}")
    if problems:
        return RuleResult(rid, title, cite, "fail", "; ".join(problems), answers, unv, srcs)
    return RuleResult(rid, title, cite, "pass", f"basis '{sc.basis}' and ratings cover the "
                      "specification", answers, unv, srcs)


# Clause 10.11.2 exemption limits as stated in ABB's 2011-edition workbook.
# Not checked against IEC 61439-1:2020 or AS/NZS 61439.1:2026: UNVERIFIED.
EXEMPTION_LIMITS = {
    "icw_or_icc_ka": 10.0,  # rated short-time withstand or conditional current
    "cutoff_ka": 17.0,  # cut-off current of a current-limiting device
    "source": SRC_ABB_WB,
    "verified_against_standard": False,
}


def rule_sc_exemption(board: Board, cfg: RuleConfig) -> RuleResult:
    rid = "SC-EXEMPT"
    title = "Possible exemption from short-circuit verification"
    cite = "AS/NZS 61439.1:2026 / IEC 61439-1:2020 cl. 10.11.2"
    unv = [(f"Exemption limits {EXEMPTION_LIMITS['icw_or_icc_ka']:g} kA and "
           f"{EXEMPTION_LIMITS['cutoff_ka']:g} kA come from {SRC_ABB_WB}; unverified against the "
           "2020/2026 text. The auxiliary-transformer exemption is not encoded.")]
    srcs = [SRC_ABB_WB]
    sc = board.design.short_circuit
    answers = [Answer("Prospective short-circuit current at the incoming terminals (kA)",
                      str(sc.prospective_ka), "design.short_circuit.prospective_ka"),
               Answer("Cut-off current of the upstream current-limiting device (kA)",
                      str(sc.cutoff_current_ka), "design.short_circuit.cutoff_current_ka")]
    if sc.prospective_ka is None and sc.cutoff_current_ka is None:
        return RuleResult(rid, title, cite, "not_applicable", "no exemption data given", answers,
                          unv, srcs)
    low_i = sc.prospective_ka is not None and \
        sc.prospective_ka <= EXEMPTION_LIMITS["icw_or_icc_ka"]
    low_cut = sc.cutoff_current_ka is not None and \
        sc.cutoff_current_ka <= EXEMPTION_LIMITS["cutoff_ka"]
    if low_i or low_cut:
        return RuleResult(rid, title, cite, "needs_evidence",
                          "the values are within the unverified exemption limits; the circuit may "
                          "be exempt. Confirm against the purchased standard before relying on it",
                          answers, unv, srcs)
    return RuleResult(rid, title, cite, "not_applicable",
                      "above the (unverified) exemption limits; verification is needed",
                      answers, unv, srcs)


ALL_RULES: list[Callable[[Board, RuleConfig], RuleResult]] = [
    rule_arc_255, rule_form, rule_ip, rule_zd, rule_sc_basis, rule_sc_reference,
    rule_sc_exemption,
]


def run_rules(board: Board, config: RuleConfig | None = None) -> RulesReport:
    cfg = config or RuleConfig()
    return RulesReport(board.id, cfg, [rule(board, cfg) for rule in ALL_RULES])
