# Tests: Small multiples and legacy parity

Everything here runs the BUILT bundle (`node tests/build.cjs`) in headless Chromium through a mock host
(`host.js`). Nothing in this folder ships: it is not part of `src/`, the bundle or the `.pbiviz`.

Output goes to `$VW_OUT` (default `/tmp/vw-multiples-harness`). Needs Python 3 with Playwright and a
Chrome binary (`$VW_CHROME`, default `/usr/bin/google-chrome`).

| Script | What it proves | Pass line |
|---|---|---|
| `bash tests/control.sh` | Legacy parity: with Small multiples absent, off, carrying bogus saved values, or hidden, every one of the 215 single-chart cases draws byte-identically (DOM + PNG) to `baselines/` (recorded from main 75cda48), and the format pane is identical apart from the new card. | `CONTROL_EXIT 0` |
| `bash tests/mutation_check.sh` | The control can fail: a formatting-object positive control and four one-line legacy mutations must each change cases. | `MUTATION_EXIT 0` |
| `bash tests/segment_check.sh` | The one intended single-chart difference: every `metadata.segment` case differs from `segment_baseline`, carries the disclosure, and matches `segment_after`. | `SEGMENT: 25/25 ...` |
| `python3 tests/sm_tests.py` | Small multiples named groups G3-G15 plus the styles matrix (S9); arithmetic checked against `sm_reference.py` (exact fractions), identities, caps, HC inks, the 36-case responsive matrix, events. G16 is Desktop-only and prints NOT RUN. | `SM_TESTS: 14/14 groups pass` |
| `bash tests/sm_mutations.sh` | The SM tests can fail: eight plausible product defects, each must make its named group fail; the groups must pass first on clean source. | `SM_MUTATIONS_EXIT 0` |
| `python3 tests/sm_overlap_check.py` | No overlapping or clipped text in any Small multiples fixture at any theme/viewport. | `SM_LAYOUT: N/N cases clean` |
| `node tests/schema_check.cjs` | `capabilities.json` changes are additive (roles, mappings, objects) and schema-valid. | `SCHEMA: 15/15 checks pass` |
| `python3 tests/sm_reference.py` | The independent reference's own literal self-checks. | `5/5 pass` |

Exit codes: 0 pass, 1 a check failed, 2 a build or harness error (never treated as a pass).

Never re-record `baselines/`, `segment_baseline/` or `segment_after/` to make a run pass: a difference there
is a finding about the product, not about the baseline.
