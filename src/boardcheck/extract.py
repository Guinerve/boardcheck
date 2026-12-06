"""Specification extractor: consultant-style text to a typed requirement schema.

Every extracted value carries the sentence it came from, its character span in
the document, its line number, a confidence and a status. The status is
``unconfirmed`` until a person confirms it. Only confirmed values flow into
:class:`boardcheck.board.Requirements` by default.

The default backend is a deterministic rule/regex extractor. An optional LLM
backend takes any user-supplied ``complete(prompt) -> str`` function; boardcheck
never calls an external service itself, and the tests use a fake function.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from .board import Requirements

Status = Literal["unconfirmed", "confirmed", "rejected"]

# field name -> (type, description)
SCHEMA: dict[str, tuple[str, str]] = {
    "rated_current_a": ("number", "rated current of the assembly or main busbar, A"),
    "voltage_v": ("number", "nominal line-to-line voltage, V"),
    "frequency_hz": ("number", "frequency, Hz"),
    "icw_ka": ("number", "rated short-time withstand current Icw, kA rms"),
    "icw_s": ("number", "duration for Icw, s"),
    "ipk_ka": ("number", "rated peak withstand current Ipk, kA"),
    "form": ("string", "form of internal separation, e.g. 1, 2b, 3b, 4aih"),
    "ip_rating": ("string", "IP code of the assembly, e.g. IP54"),
    "zd_required": ("boolean", "internal arc-fault test to AS/NZS 61439.1 Appendix ZD required"),
    "zd_current_ka": ("number", "arc-fault test current, kA"),
    "zd_duration_s": ("number", "arc-fault test duration, s"),
    "ambient_max_c": ("number", "maximum ambient air temperature, degC"),
    "busbar_material": ("string", "copper or aluminium"),
    "preferred_brands": ("list", "preferred or approved switchgear makers"),
    "metering_required": ("boolean", "metering required on the board"),
    "cable_entry": ("string", "top, bottom, or top and bottom"),
    "installation": ("string", "indoor or outdoor"),
    "spare_capacity_pct": ("number", "spare space or capacity, percent"),
    "rdf": ("number", "rated diversity factor"),
}

# Public brand names that appear in tender documents. Aliases map to one name.
BRANDS = {
    "nhp": "NHP", "schneider electric": "Schneider Electric", "schneider": "Schneider Electric",
    "terasaki": "Terasaki", "abb": "ABB", "siemens": "Siemens", "eaton": "Eaton",
    "hager": "Hager", "clipsal": "Clipsal", "legrand": "Legrand", "mitsubishi": "Mitsubishi",
    "socomec": "Socomec", "noark": "Noark", "lovato": "Lovato", "ls electric": "LS Electric",
}
_BRAND_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(b) for b in BRANDS), key=len,
                                                 reverse=True)) + r")\b", re.IGNORECASE)

DEFAULT_THRESHOLD = 0.5


@dataclass
class Extraction:
    field: str
    value: Any
    source_sentence: str
    line: int
    start: int
    end: int
    confidence: float
    method: str
    status: Status = "unconfirmed"
    confirmed_by: str | None = None
    confirmed_at: str | None = None
    alternatives: list[dict] = field(default_factory=list)


@dataclass
class ExtractionResult:
    source: str
    backend: str
    extractions: list[Extraction]

    def get(self, name: str) -> Extraction | None:
        for e in self.extractions:
            if e.field == name:
                return e
        return None

    def values(self, threshold: float = 0.0, confirmed_only: bool = False) -> dict[str, Any]:
        out = {}
        for e in self.extractions:
            if e.status == "rejected" or e.confidence < threshold:
                continue
            if confirmed_only and e.status != "confirmed":
                continue
            out[e.field] = e.value
        return out

    def confirm(self, fields: list[str], by: str, reject: bool = False) -> list[str]:
        """Mark fields confirmed (or rejected) by a named person. Return the fields changed."""
        changed = []
        now = _dt.datetime.now().isoformat(timespec="seconds")
        for e in self.extractions:
            if e.field in fields:
                e.status = "rejected" if reject else "confirmed"
                e.confirmed_by = by
                e.confirmed_at = now
                changed.append(e.field)
        return changed

    def to_requirements(self, require_confirmed: bool = True) -> Requirements:
        vals = self.values(confirmed_only=require_confirmed)
        mapping = {"ip_rating": "ip"}
        data = {}
        for k, v in vals.items():
            key = mapping.get(k, k)
            if key in Requirements.model_fields:
                data[key] = v
        return Requirements.model_validate(data)

    def to_dict(self) -> dict:
        return {"source": self.source, "backend": self.backend,
                "note": "Every value is 'unconfirmed' until a person checks it against the "
                        "source sentence.",
                "extractions": [asdict(e) for e in self.extractions]}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> ExtractionResult:
        return cls(data["source"], data.get("backend", "?"),
                   [Extraction(**e) for e in data["extractions"]])

    def to_markdown(self) -> str:
        L = [f"# Extracted requirements: {self.source}", "",
             "Every value is unconfirmed until a person checks it against the quoted sentence.",
             "", "| Field | Value | Confidence | Status | Line | Source sentence |",
             "|---|---|---|---|---|---|"]
        for e in self.extractions:
            sent = e.source_sentence.replace("|", "\\|")
            L.append(f"| {e.field} | {e.value} | {e.confidence:.2f} | {e.status} | {e.line} | "
                     f"{sent} |")
        L.append("")
        return "\n".join(L)


# --- sentence splitting -----------------------------------------------------


@dataclass
class Sentence:
    text: str
    start: int
    line: int


_SPLIT_RE = re.compile(r"(?<=[.;!?])\s+(?=[\"'(*\[]*[A-Z0-9])")


def split_sentences(doc: str) -> list[Sentence]:
    out: list[Sentence] = []
    pos = 0
    for lineno, line in enumerate(doc.splitlines(keepends=True), start=1):
        body = line.rstrip("\n")
        cursor = 0
        for m in _SPLIT_RE.finditer(body):
            piece = body[cursor:m.start()]
            if piece.strip():
                lead = len(piece) - len(piece.lstrip())
                out.append(Sentence(piece.strip(), pos + cursor + lead, lineno))
            cursor = m.end()
        piece = body[cursor:]
        if piece.strip():
            lead = len(piece) - len(piece.lstrip())
            out.append(Sentence(piece.strip(), pos + cursor + lead, lineno))
        pos += len(line)
    return out


# --- regex backend ----------------------------------------------------------


@dataclass
class Candidate:
    field: str
    value: Any
    confidence: float
    rule: str


NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"


def _num(s: str) -> float:
    return float(s.replace(",", ""))


_ARC_WORDS = re.compile(r"\b(appendix\s+zd|annex\s+zd|arc[\s-]*fault|internal\s+arc(?:ing)?|"
                        r"arcing)\b", re.IGNORECASE)
_NEG_ARC = re.compile(r"\b(not\s+(?:be\s+)?required|no\s+arc|does\s+not\s+require|"
                      r"is\s+not\s+required|not\s+necessary)\b", re.IGNORECASE)


def _rated_current(s: str) -> list[Candidate]:
    out = []
    for m in re.finditer(NUM + r"\s*(?:A|amps?|amperes?)\b(?!\s*/)", s):
        if re.search(r"[kKmM]$", s[:m.start(1)]):
            continue
        before = s[max(0, m.start() - 60):m.start()].lower()
        after = s[m.end():m.end() + 25].lower()
        if re.search(r"\b(outgoing|mccbs?|circuits?\s+rated|range from|from\s*$|to\s*$)",
                     before):
            continue
        if re.search(r"^\s*(or more|and above|or greater|or less)", after):
            continue
        conf = 0.0
        if re.search(r"(rated current|nominal current|current rating|busbar rating|"
                     r"rated current:)", before):
            conf = 0.9
        elif re.search(r"\b(rated(?: at)?|designed for|rating)\b", before):
            conf = 0.75
        if conf:
            out.append(Candidate("rated_current_a", _num(m.group(1)), conf, "rated-current"))
    return out


def _voltage(s: str) -> list[Candidate]:
    out = []
    for m in re.finditer(r"(?<![\d.kK])(\d{3})(?:\s*/\s*(\d{3}))?\s*(?:V\b|volts?\b)", s):
        vals = [int(m.group(1))] + ([int(m.group(2))] if m.group(2) else [])
        v = max(vals)
        if v < 380 or v > 1000:
            continue
        conf = 0.9 if re.search(r"voltage|supply|system", s, re.IGNORECASE) else 0.8
        out.append(Candidate("voltage_v", float(v), conf, "voltage"))
    return out


def _frequency(s: str) -> list[Candidate]:
    m = re.search(r"\b(50|60)\s*(?:Hz|hertz)\b", s, re.IGNORECASE)
    return [Candidate("frequency_hz", float(m.group(1)), 0.9, "frequency")] if m else []


_SC_CONTEXT = re.compile(r"(withstand|icw|fault\s+(?:level|rating|current)|short[\s-]*circuit|"
                         r"short[\s-]*time|prospective fault|withstanding)", re.IGNORECASE)


def _short_circuit(s: str) -> list[Candidate]:
    out = []
    if _ARC_WORDS.search(s):
        return out
    for m in re.finditer(NUM + r"\s*kA\b(?:\s*r\.?m\.?s\.?)?\s*(?:,|for|/)?\s*" + NUM +
                         r"\s*(?:s|secs?|seconds?)\b", s, re.IGNORECASE):
        before = s[:m.start()]
        conf = 0.9 if _SC_CONTEXT.search(before) else 0.6
        out.append(Candidate("icw_ka", _num(m.group(1)), conf, "kA-for-s"))
        out.append(Candidate("icw_s", _num(m.group(2)), conf, "kA-for-s"))
    if not out:
        m = re.search(r"(icw|short[\s-]*time withstand[^.]{0,20})[^.]{0,30}?" + NUM + r"\s*kA",
                      s, re.IGNORECASE)
        if m:
            out.append(Candidate("icw_ka", _num(m.group(2)), 0.7, "icw-no-duration"))
    m = re.search(r"\b(peak|ipk)\b[^.]{0,60}?" + NUM + r"\s*kA", s, re.IGNORECASE)
    if m:
        out.append(Candidate("ipk_ka", _num(m.group(2)), 0.9, "peak"))
    else:
        m = re.search(NUM + r"\s*kA\s*(?:peak|pk)\b", s, re.IGNORECASE)
        if m:
            out.append(Candidate("ipk_ka", _num(m.group(1)), 0.85, "kA-peak"))
    return out


_FORM_RE = re.compile(r"\bform\b(?:\s+of\s+(?:internal\s+)?(?:separation|segregation))?\s*[:\-]?"
                      r"\s*([1-4])([ab])?(?:\s*\(?\s*(ih|hi|i|h)\b\)?)?", re.IGNORECASE)


def _form(s: str) -> list[Candidate]:
    m = _FORM_RE.search(s)
    if not m:
        return []
    num, letter, suffix = m.group(1), (m.group(2) or "").lower(), (m.group(3) or "").lower()
    if num != "1" and not letter:
        return [Candidate("form", num, 0.4, "form-no-letter")]
    suffix = "ih" if suffix == "hi" else suffix
    return [Candidate("form", f"{num}{letter}{suffix}", 0.9, "form")]


def _ip(s: str) -> list[Candidate]:
    out = []
    for m in re.finditer(r"\bIP\s*([0-6X])([0-9X])\b", s):
        code = f"IP{m.group(1)}{m.group(2)}".upper()
        before = s[max(0, m.start() - 40):m.start()].lower()
        if re.search(r"\b(internal|escutcheons?|finger|barriers?)\b", before):
            conf = 0.3
        elif re.search(r"degree of protection|enclosure|assembly|ip rating|protection", s.lower()):
            conf = 0.9
        else:
            conf = 0.7
        out.append(Candidate("ip_rating", code, conf, "ip"))
    return out


def _zd(s: str) -> list[Candidate]:
    if not _ARC_WORDS.search(s):
        return []
    if re.search(r"clause\s+2\.5\.5", s, re.IGNORECASE) and not re.search(r"zd|test", s,
                                                                          re.IGNORECASE):
        return []
    if _NEG_ARC.search(s):
        return [Candidate("zd_required", False, 0.9, "zd-negated")]
    if not re.search(r"\b(shall|required|must|tested|provided)\b", s, re.IGNORECASE):
        return []
    out = [Candidate("zd_required", True, 0.9 if re.search(r"zd", s, re.IGNORECASE) else 0.75,
                     "zd")]
    m = re.search(NUM + r"\s*kA\b[^.]{0,20}?" + NUM + r"\s*(?:s|secs?|seconds?)\b", s,
                  re.IGNORECASE)
    if m:
        out.append(Candidate("zd_current_ka", _num(m.group(1)), 0.85, "zd-kA-s"))
        out.append(Candidate("zd_duration_s", _num(m.group(2)), 0.85, "zd-kA-s"))
    else:
        m = re.search(r"duration of\s*" + NUM + r"\s*(?:s|secs?|seconds?)\b", s, re.IGNORECASE)
        if m:
            out.append(Candidate("zd_duration_s", _num(m.group(1)), 0.8, "zd-duration"))
    return out


def _ambient(s: str) -> list[Candidate]:
    m = re.search(r"ambient[^.;]{0,50}?(\d{2})\s*(?:°\s*C|degC|deg\.?\s*C|degrees?\s*(?:C|Celsius)"
                  r"\b)", s, re.IGNORECASE)
    return [Candidate("ambient_max_c", float(m.group(1)), 0.85, "ambient")] if m else []


def _busbar(s: str) -> list[Candidate]:
    out = []
    for clause in re.split(r";", s):
        if not re.search(r"\bbus[\s-]?bars?\b", clause, re.IGNORECASE):
            continue
        low = clause.lower()
        has_cu = "copper" in low
        has_al = bool(re.search(r"alumin(i)?um", low))
        hedge = re.search(r"\b(acceptable|preferred|nominate|or|subject to approval)\b", low)
        if has_cu and not has_al:
            out.append(Candidate("busbar_material", "copper", 0.9, "busbar-copper"))
        elif has_al and not has_cu:
            if re.search(r"not\s+(?:be\s+)?accept|not\s+permitted", low):
                continue
            conf = 0.3 if hedge else 0.85
            out.append(Candidate("busbar_material", "aluminium", conf, "busbar-aluminium"))
        elif has_cu and has_al:
            m = re.search(r"bus[\s-]?bars?\s+(?:shall|must)\s+be\s+(copper|alumin(?:i)?um)", low)
            if m:
                out.append(Candidate("busbar_material",
                                     "copper" if m.group(1) == "copper" else "aluminium", 0.85,
                                     "busbar-explicit"))
            else:
                out.append(Candidate("busbar_material", "copper", 0.3, "busbar-ambiguous"))
    return out


def _brands(s: str) -> list[Candidate]:
    if not re.search(r"(brand|manufacturer|switchgear|circuit breakers|approved|preferred|"
                     r"\buse\b|equipment)", s, re.IGNORECASE):
        return []
    found: list[str] = []
    # "X by Y": keep X only (a product brand of maker Y).
    s2 = re.sub(r"\b(\w+)\s+by\s+(" + _BRAND_RE.pattern[3:-3] + r")\b", r"\1", s,
                flags=re.IGNORECASE)
    for m in _BRAND_RE.finditer(s2):
        name = BRANDS[m.group(1).lower()]
        if name not in found:
            found.append(name)
    return [Candidate("preferred_brands", found, 0.8, "brands")] if found else []


def _metering(s: str) -> list[Candidate]:
    if not re.search(r"\bmeter(s|ing)?\b", s, re.IGNORECASE):
        return []
    if re.search(r"\bno metering\b|metering (?:is )?not required|\bno meters?\b", s,
                 re.IGNORECASE):
        return [Candidate("metering_required", False, 0.85, "metering-negated")]
    if re.search(r"\b(provide|provided|required|yes)\b", s, re.IGNORECASE):
        return [Candidate("metering_required", True, 0.85, "metering")]
    if re.search(r"\bon (each|the|all|both)\b|\bat (the )?main\b", s, re.IGNORECASE):
        return [Candidate("metering_required", True, 0.6, "metering-location")]
    return []


def _cable_entry(s: str) -> list[Candidate]:
    low = s.lower()
    if not re.search(r"cables?\b.*\b(entry|enter)|\b(entry|enter)\b.*cables?|cable entry", low):
        return []
    top = bool(re.search(r"\btop\b|\babove\b", low))
    bottom = bool(re.search(r"\bbottom\b|\bbelow\b", low))
    if top and bottom:
        return [Candidate("cable_entry", "top and bottom", 0.85, "cable-entry")]
    if top:
        return [Candidate("cable_entry", "top", 0.85, "cable-entry")]
    if bottom:
        return [Candidate("cable_entry", "bottom", 0.85, "cable-entry")]
    return []


def _installation(s: str) -> list[Candidate]:
    low = s.lower()
    if re.search(r"\boutdoors?\b", low):
        return [Candidate("installation", "outdoor", 0.85, "installation")]
    if re.search(r"\bindoors?\b|located internally|installed internally", low):
        return [Candidate("installation", "indoor", 0.85, "installation")]
    return []


def _spare(s: str) -> list[Candidate]:
    if "spare" not in s.lower():
        return []
    m = re.search(r"(\d{1,2})\s*(?:%|percent\b|per cent\b)", s, re.IGNORECASE)
    return [Candidate("spare_capacity_pct", float(m.group(1)), 0.85, "spare")] if m else []


def _rdf(s: str) -> list[Candidate]:
    m = re.search(r"(rated diversity factor|\bRDF\b)[^.;]{0,60}?\b(0\.\d+|1\.0)\b", s,
                  re.IGNORECASE)
    return [Candidate("rdf", float(m.group(2)), 0.85, "rdf")] if m else []


RULES = [_rated_current, _voltage, _frequency, _short_circuit, _form, _ip, _zd, _ambient,
         _busbar, _brands, _metering, _cable_entry, _installation, _spare, _rdf]


class Backend(Protocol):
    name: str

    def extract(self, text: str) -> list[Extraction]: ...


class RegexBackend:
    """Deterministic rule/regex extractor (the default)."""

    name = "regex"

    def extract(self, text: str) -> list[Extraction]:
        best: dict[str, Extraction] = {}
        alts: dict[str, list[dict]] = {}
        for sent in split_sentences(text):
            for rule in RULES:
                for c in rule(sent.text):
                    ex = Extraction(c.field, c.value, sent.text, sent.line, sent.start,
                                    sent.start + len(sent.text), c.confidence,
                                    f"regex:{c.rule}")
                    cur = best.get(c.field)
                    if cur is None or c.confidence > cur.confidence:
                        if cur is not None:
                            alts.setdefault(c.field, []).append(
                                {"value": cur.value, "line": cur.line,
                                 "confidence": cur.confidence})
                        best[c.field] = ex
                    elif c.value != cur.value:
                        alts.setdefault(c.field, []).append(
                            {"value": c.value, "line": sent.line, "confidence": c.confidence})
        out = []
        for name in SCHEMA:
            if name in best:
                ex = best[name]
                ex.alternatives = alts.get(name, [])
                out.append(ex)
        return out


# --- optional LLM backend ---------------------------------------------------

LLM_PROMPT = """You extract switchboard requirements from a specification.
Return only a JSON list. Each item is an object with keys "field", "value",
"quote" and "confidence". "quote" must be copied exactly from the text and must
contain the value. Use only these fields:
{fields}
Leave out any field the text does not state clearly.

Specification:
<<<
{text}
>>>
"""


class LLMBackend:
    """Pluggable LLM backend.

    ``complete`` is any function that takes a prompt string and returns the
    model's text. boardcheck does not ship an API client and never needs a key.
    Items whose quote does not appear verbatim in the document are dropped, so
    every kept value links to real source text. All values stay unconfirmed.
    """

    def __init__(self, complete: Callable[[str], str], name: str = "llm"):
        self.complete = complete
        self.name = name

    def build_prompt(self, text: str) -> str:
        fields = "\n".join(f"- {k} ({t}): {d}" for k, (t, d) in SCHEMA.items())
        return LLM_PROMPT.format(fields=fields, text=text)

    def extract(self, text: str) -> list[Extraction]:
        raw = self.complete(self.build_prompt(text))
        m = re.search(r"\[.*\]", raw, re.DOTALL)
        if not m:
            return []
        try:
            items = json.loads(m.group(0))
        except json.JSONDecodeError:
            return []
        sentences = split_sentences(text)
        out: dict[str, Extraction] = {}
        for it in items:
            if not isinstance(it, dict):
                continue
            name, quote = it.get("field"), it.get("quote")
            if name not in SCHEMA or not isinstance(quote, str) or not quote.strip():
                continue
            pos = text.find(quote)
            if pos < 0:
                continue
            value = _coerce(SCHEMA[name][0], it.get("value"))
            if value is None:
                continue
            sent = next((s for s in sentences if s.start <= pos < s.start + len(s.text)), None)
            line = text.count("\n", 0, pos) + 1
            conf = it.get("confidence", 0.5)
            conf = min(max(float(conf), 0.0), 1.0) if isinstance(conf, (int, float)) else 0.5
            ex = Extraction(name, value, sent.text if sent else quote, line, pos,
                            pos + len(quote), conf, f"llm:{self.name}")
            if name not in out or conf > out[name].confidence:
                out[name] = ex
        return [out[k] for k in SCHEMA if k in out]


def _coerce(kind: str, v: Any) -> Any:
    try:
        if kind == "number":
            return float(str(v).replace(",", ""))
        if kind == "boolean":
            if isinstance(v, bool):
                return v
            return {"true": True, "yes": True, "false": False, "no": False}.get(str(v).lower())
        if kind == "list":
            return [str(x) for x in v] if isinstance(v, list) else [str(v)]
        return None if v is None else str(v)
    except (TypeError, ValueError):
        return None


def extract_text(text: str, source: str = "<text>", backend: Backend | None = None
                 ) -> ExtractionResult:
    be = backend or RegexBackend()
    return ExtractionResult(source, be.name, be.extract(text))


def extract_file(path: str | Path, backend: Backend | None = None) -> ExtractionResult:
    p = Path(path)
    return extract_text(p.read_text(encoding="utf-8"), str(p), backend)


# --- evaluation on the corpus -----------------------------------------------


def _norm(v: Any) -> Any:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 6)
    if isinstance(v, list):
        return frozenset(str(x).strip().lower() for x in v)
    return str(v).strip().lower()


@dataclass
class FieldScore:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0


@dataclass
class EvalReport:
    threshold: float
    split: str
    documents: list[str]
    per_field: dict[str, FieldScore]
    errors: list[str]

    @property
    def total(self) -> FieldScore:
        t = FieldScore()
        for s in self.per_field.values():
            t.tp += s.tp
            t.fp += s.fp
            t.fn += s.fn
        return t

    def to_markdown(self) -> str:
        t = self.total
        L = [(f"Split: {self.split}; documents: {len(self.documents)}; confidence threshold "
             f"{self.threshold:g}"), "",
             (f"Micro precision {t.precision:.3f} ({t.tp}/{t.tp + t.fp}), recall {t.recall:.3f} "
             f"({t.tp}/{t.tp + t.fn})"), "", "| Field | TP | FP | FN | Precision | Recall |",
             "|---|---|---|---|---|---|"]
        for k, s in self.per_field.items():
            L.append(f"| {k} | {s.tp} | {s.fp} | {s.fn} | {s.precision:.2f} | {s.recall:.2f} |")
        if self.errors:
            L += ["", "Errors:", ""] + [f"* {e}" for e in self.errors]
        return "\n".join(L) + "\n"


def evaluate_corpus(corpus_dir: str | Path, split: str = "all",
                    threshold: float = DEFAULT_THRESHOLD,
                    backend: Backend | None = None) -> EvalReport:
    import yaml

    root = Path(corpus_dir)
    gold_all = yaml.safe_load((root / "gold.yaml").read_text(encoding="utf-8"))
    per_field = {k: FieldScore() for k in SCHEMA}
    errors: list[str] = []
    docs = []
    for doc_id, gold in gold_all.items():
        if split != "all" and gold.get("split") != split:
            continue
        docs.append(doc_id)
        res = extract_file(root / "specs" / f"{doc_id}.md", backend)
        pred = res.values(threshold=threshold)
        for name in SCHEMA:
            g = gold.get(name)
            p = pred.get(name)
            sc = per_field[name]
            if g is None and p is None:
                continue
            if g is None:
                sc.fp += 1
                errors.append(f"{doc_id}.{name}: predicted {p!r}, not labelled")
            elif p is None:
                sc.fn += 1
                errors.append(f"{doc_id}.{name}: missed {g!r}")
            elif _norm(g) == _norm(p):
                sc.tp += 1
            else:
                sc.fp += 1
                sc.fn += 1
                errors.append(f"{doc_id}.{name}: predicted {p!r}, gold {g!r}")
    return EvalReport(threshold, split, docs, per_field, errors)
