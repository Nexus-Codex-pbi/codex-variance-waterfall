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
| `python3 tests/sm_tests.py` | Small multiples named groups G3-G15 plus the styles matrix (S9); arithmetic checked against `sm_reference.py` (exact fractions: net, partial flags, Other step order), identities, caps, HC inks, the 36-case responsive matrix, events. Fix round 1 adds literal groups independent of the reference: C1-C9 (net from deltas, Other aggregate and order, narrow labels, waterfall controls, owned tooltips, partial in accessible names, wording, subnormal tooltip), T2 (step colour by direction, every style and theme) and D1-D9 (LED bars, Style A key, HC Style A, word wrap, distinct endpoint labels, fill the window, gridlines, names and tiny spans, label room). Fix round 2 adds F1-F5 (own-scale tag and footer exception, small remainder kept in Other, partial in the panel summary, precision-state oracle at configured precision, cached number formatter equal to the shared formatter). Fix round 3 adds R1-R8 (tooltip and aria values against the reference, summed notice follows Other, omitted rows behind drawn totals, Escape order, one partial form, negative zero, the key yields to the grid on a short card, alike panel names typed). Fix round 4 adds V1-V3 (Small multiples text from resources: key existence, fallback equals resource, a literal guard over the source and a pseudo-locale render; the rows-omitted notice as a sentence; a blank driver keeps its slot so panels line up). Fix round 5 adds X1-X5 (a blank row stated once, by the grid notice, and a summed Other lacking a step names that cause; the blank slot is its own hollow dashed mark in the Vertical bridge and the Horizontal grid, with the connector unbroken; Bars against baseline gives the closing its own last slot when the last driver is blank; narrow step columns turn their names, and below that the key says the names are in the tooltips). G16 is Desktop-only and prints NOT RUN. | `SM_TESTS: 54/54 groups pass` |
| `bash tests/sm_mutations.sh` | The SM tests can fail: thirty-five plausible product defects (including net from rounded endpoints, swapped step colours, first-seen Other order, a dropped subnormal remainder, a cached-formatter key collision, a running total read from the wrong end, a -0 cache collision, an Escape that never clears, a notice built from a literal, a blank driver dropping its slot, the blank-row footer back, a blank slot drawn as a connector-like line, a connector broken at the blank row, a closing that never takes its own slot, narrow names that never turn), each must make its named group fail; the groups must pass first on clean source. | `SM_MUTATIONS_EXIT 0` |
| `python3 tests/sm_overlap_check.py` | No overlapping or clipped text, and no value label crossing another mark's bar, in any Small multiples fixture at any theme/viewport (text scrolled out of the grid is clipped first). | `SM_LAYOUT: N/N cases clean` |
| `python3 tests/sm_timing.py` | Update cost at the 36 x 30 bound per style (repeating and distinct values; first update and 7 re-renders with medians) and the 30000-row case. Informational, no pass line. | `TIMING ...` |
| `node tests/schema_check.cjs` | `capabilities.json` changes are additive (roles, mappings, objects) and schema-valid. | `SCHEMA: 15/15 checks pass` |
| `python3 tests/sm_reference.py` | The independent reference's own literal self-checks. | `8/8 pass` |

Exit codes: 0 pass, 1 a check failed, 2 a build or harness error (never treated as a pass).

Never re-record `baselines/`, `segment_baseline/` or `segment_after/` to make a run pass: a difference there
is a finding about the product, not about the baseline.
