# Synthetic specification corpus

Twelve short switchboard specifications written by the boardcheck author for
testing the extractor. They are synthetic. No real project, client or
consultant document was used or copied, and every project name is fictitious.
Brand names appear only as the kind of "preferred manufacturer" list a public
tender might contain.

* `specs/spec01.md` to `specs/spec08.md`: development set. The extractor rules
  were written and tuned while looking at these.
* `specs/spec09.md` to `specs/spec12.md`: held-out set. Written together with
  the development set and labelled before the extractor existed. They were not
  opened again until the first evaluation run. Results on this set are
  reported separately in `docs/validation.md`.
* `gold.yaml`: the labels.

## Labelling decisions

* Voltage: "230/400 V" and "400/230 V" are labelled 400 (line to line).
* "Tinned copper" and "electro-tinned copper" are labelled `copper`. The plating is not a field.
* Ambiguous material statements are left unlabelled: spec04 ("aluminium is
  acceptable subject to approval; copper preferred") and spec11 ("aluminium or
  copper, contractor to nominate"). An extracted value there counts as a false
  positive.
* spec06 says the enclosure is aluminium and the busbars copper; the label is `copper`.
* spec08 names "Clipsal by Schneider Electric"; the label is `Clipsal`.
* spec09 asks for the ZD test "at the full rated short-time current", which is
  50 kA in the same document. The label is 50 kA. A sentence-level extractor
  cannot get this, so it is a known miss.
* spec12 metering ("tenant revenue meters by the retailer, no other metering")
  is left unlabelled.
* Fault ratings given as "fault level ... for 1 s" or "withstand ... for 1 s"
  are labelled as Icw. A prospective fault current that is not a rating (spec10,
  6 kA) is not labelled.

## Scoring

Each labelled field is one item. A prediction equal to the label is a true
positive. A wrong prediction counts as one false positive and one false
negative. A prediction for an unlabelled field is a false positive. A missing
prediction for a labelled field is a false negative. Brand lists are compared
as sets; one list is one item. Numbers are equal when within 1e-6 relative.
