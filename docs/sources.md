# Sources, paraphrased rules and unverified values

boardcheck contains no text, table or figure copied from AS/NZS 61439, IEC
61439, IEC TR 60890 or AS/NZS 3000. Each rule is written in our own words and
cites the clause number given by the public sources below. Clause numbers and
conditions must be checked against the purchased standards.

## Sources used

| Source | Public link | Used for |
|---|---|---|
| ABB SACE, *Electrical installation handbook*, 6th ed. (2010), 1SDC010002D0206, Annex B | <https://search.abb.com/library/Download.aspx?DocumentID=1SDC010002D0206> | All TR 60890 factor tables (surface factor b, d, x, k, c), the procedure, the conditions list, the worked example |
| ABB workbook "The standard IEC 61439 in practice", 2CPC000313B0201 (2011 basis) | <https://library.e.abb.com/public/32f98df19e5849e1b6b5d6172e00be73/2CPC000313B0201.pdf> | 630 A route description (even losses, no partitions, 0.8 derating), "test above 1600 A", cl. 10.11.2 exemption limits |
| ABB "Low Voltage Switchgear and IEC 61439" presentation | see the research notes | Clause numbers 10.10.2, 10.10.3, 10.10.4.2, 10.10.4.3 |
| ABB Technical Application Paper No. 11, 1SDC007110G0203 | <https://library.e.abb.com/public/851c5f31e1c142e89adc271788b45bbb/1SDC007110G0203.pdf> | The Inc <= 80 % In condition, outlet >= 1.1 x inlet |
| BEAMA guide to IEC 61439 | <https://www.beama.org.uk/static/uploaded/82198a67-754f-4cf4-85f93db1e3ecebef.pdf> | 80 % derating and 50 % open partitions for the 1600 A route |
| New India Electricals blog (secondary) | see the research notes | The conflicting claim about calculation above 1600 A |
| KEMA Labs white paper "IEC 61439-1:2020 What's new" | <https://cesi.it/app/uploads/2020/11/KEMA-Labs-LV-White-Paper-IEC-61439-1-2020-WHATS-NEW.pdf> | RDF = I_ng / I_nc |
| Siemens SIVACON S4 IEC 61439 DV deck (2022) | <https://corporate.kafkas.gr/wp-content/uploads/2023/11/sivacon-s4-iec-61439-design-verification-2.pdf> | Validation case; the temperature-rise route flowchart |
| Risentric, "IEC 61439 vs AS/NZS 61439" (secondary) | <https://risentric.com/iec-61439-vs-as-nzs-61439> | AS/NZS 3000 cl. 2.5.5 ("800 A or more"), Appendices ZC, ZD, ZF, Icu is not Icw |
| SparkyCalc on forms of separation (secondary) | <https://sparkycalc.com/understanding-switchboard-form-of-separation-as-nzs61439> | The "more than 800 A" reading; forms |
| nVent HOFFMAN IEC 61439 guide (2011 basis) | <https://www.nvent.com/sites/default/files/acquiadam/assets/IEC61439_nVent_HOFFMAN_2.pdf> | Topics of the Table 13 checklist and its pass logic |
| ABB EIH 1SDC010002D0206, pp. 241 to 242 | as above | Pass logic of the checklist ("yes" to all items, else further verification) |
| JM Switchboards, Clean Tech Controls (secondary) | see the research notes | Australian "i"/"h" suffixes exist; ZD is required only when specified |

## Unverified values (check against the purchased standards)

Every item below is used by boardcheck and is marked unverified in the code
and in each record.

1. **All TR 60890 factor tables** (b, d, x, k, c): transcribed from ABB's 2010
   handbook, which restates the TR 60890 edition current in 2010. IEC TR
   60890:2022 may differ. `boardcheck.tr60890.ALL_TABLES`.
2. **Air temperature profile**: linear from mid-height to top (to 0.75 h for
   enclosures with Ae <= 1.25 m2), and the mid-height value used below
   mid-height. This is boardcheck's reading of the method.
3. **Gate conditions**: 630 A single compartment; 1600 A; 80 % derating; 50 %
   open partitions; no more than three partitions; outlet >= 1.1 x inlet;
   section width about 1.5 m and Ae about 11.5 m2; no forced ventilation. All
   from public guides, none from the standard text.
4. **The 1600 A limit itself**, given the conflict between ABB (2011 edition,
   test above 1600 A) and New India Electricals (2020 edition, comparison plus
   calculation allowed above 1600 A). boardcheck refuses above 1600 A.
5. **AS/NZS 3000 cl. 2.5.5 boundary**: "800 A or more" (Risentric) or "more
   than 800 A" (SparkyCalc). Configurable; default inclusive.
6. **Forms that satisfy cl. 2.5.5 by separation**: Form 3b and Form 4, per
   secondary sources.
7. **Form suffixes "i" and "h"**: definitions not confirmed from a primary
   source. boardcheck compares the letters only and asks a person to confirm.
8. **Forms clause number** 8.101 of IEC 61439-2 / AS/NZS 61439.2.
9. **Table 13 checklist**: wording paraphrased and numbering taken from 2011-
   basis guides; the 2020/2026 table may differ.
10. **Clause 10.11.2 exemption limits**: 10 kA (Icw or Icc) and 17 kA (cut-off
    current) from ABB's 2011-basis workbook. The rule never passes on these
    alone; it returns needs_evidence. The auxiliary-transformer exemption is
    not encoded.
11. **IP code rules**: IPX7/IPX8 do not imply IPX5/IPX6 (common IEC 60529
    summaries); boardcheck assumes IPX7/IPX8 cover IPX1 to IPX4.
12. **Conductor data**: copper 1/58 ohm mm2/m (IEC 60028 value, widely
    published) and aluminium 61 % IACS, with temperature coefficients 0.00393
    and 0.00403 per K. The AC factor is a user input (default 1.0, which ignores
    skin and proximity effect and is flagged in the record).
13. **Appendix ZD** content is known only from secondary sources. boardcheck
    checks only that a report is referenced and that its current and duration
    cover the specification.
14. **Ambient**: the record uses the board's `ambient_c` (default 35 degC, as in
    the ABB example). The standard's service conditions were not read.
