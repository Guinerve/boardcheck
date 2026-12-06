import json

import pytest

from boardcheck.extract import (
    SCHEMA,
    ExtractionResult,
    LLMBackend,
    evaluate_corpus,
    extract_file,
    extract_text,
    split_sentences,
)

from .conftest import CORPUS

DOC = """# Spec
The board shall have a rated current of 1600 A at 400 V, 50 Hz. Internal separation shall be Form 3b.
Short-time withstand: 50 kA for 1 s; peak 105 kA.
Arc fault testing to Appendix ZD is not required.
"""


def test_sentence_offsets_point_into_document():
    for s in split_sentences(DOC):
        assert DOC[s.start:s.start + len(s.text)] == s.text


def test_decimal_points_do_not_split_sentences():
    sents = split_sentences("Test at 65 kA for 0.5 s. Next sentence.")
    assert [s.text for s in sents] == ["Test at 65 kA for 0.5 s.", "Next sentence."]


def test_values_link_to_source_sentence():
    res = extract_text(DOC)
    v = res.values()
    assert v["rated_current_a"] == 1600 and v["voltage_v"] == 400 and v["form"] == "3b"
    assert v["icw_ka"] == 50 and v["icw_s"] == 1 and v["ipk_ka"] == 105
    assert v["zd_required"] is False
    for e in res.extractions:
        assert DOC[e.start:e.end] == e.source_sentence
        assert e.status == "unconfirmed"
        assert 0 < e.confidence <= 1
        assert e.line == DOC.count("\n", 0, e.start) + 1


@pytest.mark.parametrize("text,field,value", [
    ("Outgoing MCCBs range from 160 A to 400 A.", "rated_current_a", None),
    ("Provide metering on circuits rated 250 A and above.", "rated_current_a", None),
    ("Comply with clause 2.5.5 for switchboards rated 800 A or more per phase.",
     "rated_current_a", None),
    ("The enclosure shall achieve IP54. Internal escutcheons shall be IP2X.", "ip_rating", "IP54"),
    ("Form 4b ih separation is required.", "form", "4bih"),
    ("Form of internal separation: 3bih", "form", "3bih"),
    ("Supply: 230/400 volt, 50 hertz.", "voltage_v", 400),
    ("Fault rating: 36kA/1s.", "icw_ka", 36),
    ("Internal arc test to Appendix ZD at 65 kA for 0.5 s shall be provided.", "icw_ka", None),
    ("Internal arc test to Appendix ZD at 65 kA for 0.5 s shall be provided.", "zd_current_ka",
     65),
    ("Busbar material: aluminium is acceptable subject to approval.", "busbar_material", None),
    ("Busbars shall be copper.", "busbar_material", "copper"),
    ("Use breakers from Clipsal by Schneider Electric.", "preferred_brands", ["Clipsal"]),
    ("No metering is required.", "metering_required", False),
    ("Cables enter from below via the trench.", "cable_entry", "bottom"),
    ("Allow 15% spare space.", "spare_capacity_pct", 15),
    ("The rated diversity factor shall be 0.8.", "rdf", 0.8),
    ("Design ambient 45 degrees C.", "ambient_max_c", 45),
])
def test_rules_on_tricky_sentences(text, field, value):
    got = extract_text(text).values(threshold=0.5).get(field)
    assert got == value


def test_low_confidence_values_are_kept_for_review():
    res = extract_text("Busbar material: aluminium is acceptable subject to approval.")
    e = res.get("busbar_material")
    assert e is not None and e.confidence < 0.5


def test_confirmation_workflow_and_requirements():
    res = extract_text(DOC)
    assert res.to_requirements().model_dump()["icw_ka"] is None  # nothing confirmed yet
    changed = res.confirm(["icw_ka", "form"], by="AB")
    assert sorted(changed) == ["form", "icw_ka"]
    assert res.get("icw_ka").status == "confirmed" and res.get("icw_ka").confirmed_by == "AB"
    req = res.to_requirements()
    assert req.icw_ka == 50 and req.form == "3b" and req.rated_current_a is None
    res.confirm(["form"], by="AB", reject=True)
    assert res.to_requirements().form is None
    loose = res.to_requirements(require_confirmed=False)
    assert loose.rated_current_a == 1600


def test_json_round_trip():
    res = extract_text(DOC, source="doc.md")
    back = ExtractionResult.from_dict(json.loads(res.to_json()))
    assert back.values() == res.values()


# --- optional LLM backend (fake model, no network) ---------------------------


def test_llm_backend_with_fake_model_keeps_only_verbatim_quotes():
    seen = {}

    def fake_complete(prompt: str) -> str:
        seen["prompt"] = prompt
        return json.dumps([
            {"field": "rated_current_a", "value": "1,600", "confidence": 0.95,
             "quote": "rated current of 1600 A"},
            {"field": "ip_rating", "value": "IP54", "confidence": 0.9,
             "quote": "IP54 enclosure"},  # not in the text: dropped
            {"field": "not_a_field", "value": 1, "quote": "Form 3b"},  # unknown: dropped
            {"field": "zd_required", "value": "no", "quote": "Appendix ZD is not required"},
        ])

    be = LLMBackend(fake_complete, name="fake")
    res = extract_text(DOC, backend=be)
    v = res.values()
    assert v == {"rated_current_a": 1600.0, "zd_required": False}
    assert all(e.method == "llm:fake" and e.status == "unconfirmed" for e in res.extractions)
    e = res.get("rated_current_a")
    assert DOC[e.start:e.end] == "rated current of 1600 A"
    assert "rated_current_a" in seen["prompt"] and "1600 A" in seen["prompt"]


def test_llm_backend_handles_garbage():
    assert extract_text(DOC, backend=LLMBackend(lambda p: "sorry")).extractions == []
    assert extract_text(DOC, backend=LLMBackend(lambda p: "[not json")).extractions == []


# --- corpus -----------------------------------------------------------------------


def test_corpus_has_at_least_eight_specs_with_labels():
    import yaml

    gold = yaml.safe_load((CORPUS / "gold.yaml").read_text())
    assert len(gold) >= 8
    for doc_id, labels in gold.items():
        assert (CORPUS / "specs" / f"{doc_id}.md").exists()
        assert labels["split"] in ("dev", "held_out")
        assert set(labels) - {"split"} <= set(SCHEMA)


def test_corpus_scores_recorded_in_docs():
    # Floors match docs/validation.md. A drop means the extractor regressed.
    dev = evaluate_corpus(CORPUS, split="dev").total
    held = evaluate_corpus(CORPUS, split="held_out").total
    assert dev.precision >= 0.99 and dev.recall >= 0.99
    assert held.precision >= 0.98 and held.recall >= 0.98
    assert held.tp + held.fn == 59


def test_extract_file_records_source():
    res = extract_file(CORPUS / "specs" / "spec03.md")
    assert res.source.endswith("spec03.md") and res.backend == "regex"
    assert res.values()["form"] == "4bih"
