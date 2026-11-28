---
description: Investigate and fix a wrong ✓/◐/✗ call in the application comparison
argument-hint: <posting title / employer> — <requirement line> — <expected status>
---
The owner reports a mismatched requirement in the Phase 6.3 comparison: $ARGUMENTS

1. Find the posting in Silver (under `JMIP_PIPELINE_DATA_DIR`) and the stored result in
   `data/private/comparisons/latest.json`. Read only the item for that requirement; do
   not paste resume text into the conversation beyond the matched words.
2. Explain why it was classified and scored that way (kind, concepts, named products,
   matched/missing terms, field match).
3. Fix it in config first, code only if config cannot express it. Line finding and
   posting vocabularies (requirement lines, boilerplate, concepts' posting phrases,
   synonyms, traits, fields of study, graduation) live in `config/requirements.yaml` and
   `processors/` (`requirements.py`, `requirement_vocabulary.py`); bump the
   `requirements.yaml` `version`. Resume evidence (concepts' `resume` terms, degree
   `fields`) and credit rules live in `config/comparison.yaml` and `comparison/`; bump the
   `comparison.yaml` `version`.
4. Add a regression test with the synthetic resume only: `tests/test_requirements.py` for
   a line-finding fix, `tests/test_comparison.py` for a match fix.
5. Run `/verify`, then `scripts/compare_applications.py`, and confirm the line now has
   the expected status. Commit and push to master.
