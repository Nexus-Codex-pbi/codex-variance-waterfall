# Tests: Small multiples and legacy parity

Everything here runs the BUILT bundle (`node tests/build.cjs`) in headless Chromium through a mock host
(`host.js`). Nothing in this folder ships: it is not part of `src/`, the bundle or the `.pbiviz`.

Output goes to `$VW_OUT` (default `/tmp/vw-multiples-harness`). Needs Python 3 with Playwright and a
Chrome binary (`$VW_CHROME`, default `/usr/bin/google-chrome`).

| Script | What it proves | Pass line |
|---|---|---|
| `bash tests/control.sh` | Legacy parity: with Small multiples absent, off, carrying bogus saved values, or hidden, every one of the 215 single-chart cases draws byte-identically (DOM + PNG) to `baselines/` (recorded from main 75cda48), and the format pane is identical apart from the two new cards (Small multiples, Content padding) and the property suite roll 261116-fxb added to an existing card (`background.show` as the Background card's top-level toggle; `codexTheme.keepReportColours` was removed in fix round 9), which `pane_check.py` removes from both models before comparing and counts (a `PANE added properties` line). No legacy fixture saves a padding, so the 215 cases are also the proof that an unsaved padding changes nothing. Fix round 2 adds `npx tsc --noEmit` after the build (exit 2 on a type error; a `CONTROL tsc --noEmit: rc 0` line) and runs `legacy_raw.py` (below) as part of the default run. | `CONTROL_EXIT 0` |
| `python3 tests/legacy_raw.py` | Legacy parity against main's LIVE bundle (built from `git archive 75cda48`), not a normalised baseline: 29 fixtures (the single-chart fixtures plus `segment` and `segment-nulls-h`, which carry `metadata.segment`) x 5 theme/viewport combinations = 145 cases per variant, each compared by raw `innerHTML`, PNG bytes, host receipts after a scripted interaction, and the format pane with the added properties filtered. Variants: none (no new property), `bgshow-true`, `keep-false` and `keep-true` (the removed toggle saved: read by nothing), `sm-false`, `sm-true-nopanel` (Small multiples on with no Panel field draws the single chart) and `pad-zero` (a saved 0 on every side adds no layer). `--variants`, `--fixtures`, `--out`. | `LEGACY_RAW <variant>: 145/145 identical` per variant, `LEGACY_RAW_EXIT 0` |
| `bash tests/mutation_check.sh` | The control can fail: a formatting-object positive control and four one-line legacy mutations must each change cases. | `MUTATION_EXIT 0` |
| `bash tests/segment_check.sh` | `metadata.segment` makes NO single-chart difference (fix round 2; the certified release ignores it there, and the partial-data disclosure lives in the Small multiples path only): every case in `fixtures_segment.json` is identical (DOM normalised + PNG) to `segment_baseline` (recorded from main) and carries no "Partial data:" line. `segment_after/` is retired. | `SEGMENT: 25/25 identical to main (dom + png); 25/25 without a single-chart disclosure` |
| `python3 tests/sm_tests.py` | Small multiples named groups G3-G15 plus the styles matrix (S9); arithmetic checked against `sm_reference.py` (exact fractions: net, partial flags, Other step order), identities, caps, HC inks, the 36-case responsive matrix, events. Fix round 1 adds literal groups independent of the reference: C1-C9 (net from deltas, Other aggregate and order, narrow labels, waterfall controls, owned tooltips, partial in accessible names, wording, subnormal tooltip), T2 (step colour by direction, every style and theme) and D1-D9 (LED bars, Style A key, HC Style A, word wrap, distinct endpoint labels, fill the window, gridlines, names and tiny spans, label room). Fix round 2 adds F1-F5 (own-scale tag and footer exception, small remainder kept in Other, partial in the panel summary, precision-state oracle at configured precision, cached number formatter equal to the shared formatter). Fix round 3 adds R1-R8 (tooltip and aria values against the reference, summed notice follows Other, omitted rows behind drawn totals, Escape order, one partial form, negative zero, the key yields to the grid on a short card, alike panel names typed). Fix round 4 adds V1-V3 (Small multiples text from resources: key existence, fallback equals resource, a literal guard over the source and a pseudo-locale render; the rows-omitted notice as a sentence; a blank driver keeps its slot so panels line up). Fix round 5 adds X1-X5 (a blank row stated once, by the grid notice, and a summed Other lacking a step names that cause; the blank slot is its own hollow dashed mark in the Vertical bridge and the Horizontal grid, with the connector unbroken; Bars against baseline gives the closing its own last slot when the last driver is blank; narrow step columns turn their names, and below that the key says the names are in the tooltips). Fix round 6 adds N1-N5, N8 and N9 (the grid's content height equals its box whenever it is meant to fit, and every column's names sit inside it; a fitted opening/closing label is never less precise than the header; a panel with hidden steps gets the closing slot in Bars against baseline; the baseline blank slot uses the dashed box; the Other panel keeps its closing number before the "(partial)" suffix; flat names that would be ellipsized turn when the grid still fits; a card too small for the grid scrolls by whole panel rows with a cue). Fix round 7 adds E1-E5 (every drawn panel shows its opening and closing: a sub-line that does not fit wraps for the whole grid, never dropped; a scrolling row is never taller than its box, the panel footer clamped to its two lines with its whole text in the title; Bars against baseline under a 40 px plot goes compact with a key line instead of drawing slivers; one value-label mode per grid; the baseline blank mark keeps its dash near the top of the plot). Content padding adds P1-P6 (no padding saved changes nothing, and a saved padding equal to the mode's spacing draws the same layout, title included; a saved padding insets every drawn element in both modes, three themes and two sizes, the Small multiples grid laid out for the padded box, the root unpadded; values rounded and clamped to 0..64, a non-number counts as not saved; the starvation rule keeps a 132 x 96 px content box; a right-click in the padding still opens the context menu; the pane shows the padding in force; fix round 2's P7: with a padding saved the omitted-categories notice ends inside the padded box, ellipsised, full text in its title). Suite roll 261116-fxb adds K1 (explicit colours: every forcedInk/forcedChrome site paints a set colour, named or hex, under forced Dark/Neon/Light; untouched defaults, Automatic and high contrast unchanged; since fix round 9 with no toggle, a saved keepReportColours read by nothing and the Codex Theme card main's six properties), B1 (Background > Show Background off paints no fill in any mode; every mode's ink from the host palette, as Automatic; on identical to today), B2 (Show Background off measured: pages #e8f0e0 and #101020 x Automatic/Light/Dark/Neon x five display modes, text >= 4.5:1 and chrome >= 1.3:1 against the page; under a forced mode a set net colour reads at 4.5:1 with its hue kept, the bar as set, desk19), L1 (Small multiples compact rows fit their box, shedding key, then names, then footers, only while needed), L2 (a lone panel uses the height up to a 720 px plot / 72 px rows), B3 (fix round 2: Show Background off, default semantic marks >= 3:1 against pages #e8f0e0 / #101020 / #8c96a0 in every mode and display mode, Bars against baseline's levels excepted; a set colour and an fx rule painted as set; high contrast unchanged by the toggle), B4 (fix round 2: the Small multiples zero axis / zero lines >= 1.3:1 and Bars against baseline's earlier levels >= 3:1 on the surface, fill off on three pages and fill on in every mode, each axis check requiring a line; the baseline blank dash never under the opening line) and PA1 (padding measured from inside the border and signature strokes: at 0 no text or mark box meets a stroke; with it, P1 saves the padding the pane shows, P3/P6 expect the stroke-measured defaults). G12 (fix round 2) checks that Small multiples on with no Panel field draws the single chart exactly as with the toggle off, pane controls included; G15 (fix round 2) adds Meta+click and Meta+Enter multi-select on a mark. A `--groups` list naming an unknown group exits 2 (`SM_TESTS: HARNESS ERROR unknown group(s) [...]`). G16 is Desktop-only and prints NOT RUN.  Fix round 7 adds H1-H6 and H8-H11 (review 7: exact running totals as a property test, measure-mode marks, scroller width, plots kept on a taller card, small-card state, baseline label and dash collisions, subnormal values, huge percents, unique captions, quoted percent suffix). | `SM_TESTS: 105/105 groups pass` |
| `bash tests/sm_mutations.sh` | The SM tests can fail: one hundred and fifty-six plausible product defects run (fix round 4 adds S103-S115, fix round 5 S117-S125, fix round 6 S126-S134, fix round 7 S135-S146, fix round 8 S147-S164, fix round 9 retires S64, runs S159 and keeps S154 as a comment, below; `SM_ONLY=S1,S135,...` runs only the listed ids) (S68 retired as equivalent after the B amendment; fix round 2 adds S92-S102: Meta dropped from click and Enter multi-select, a no-Panel state or hidden single-chart pane controls, a saved 0 padding wrapping the chart, Show Background off default marks not stepped, SM axis on the raw track, baseline levels on the raw muted fill, the blank dash ignoring the opening line, the padded notice not fitted) (including net from rounded endpoints, swapped step colours, first-seen Other order, a dropped subnormal remainder, a cached-formatter key collision, a running total read from the wrong end, a -0 cache collision, an Escape that never clears, a notice built from a literal, a blank driver dropping its slot, the blank-row footer back, a blank slot drawn as a connector-like line, a connector broken at the blank row, a closing that never takes its own slot, narrow names that never turn, one names row budgeted for a 3+1 grid, a label shortened to a coarser number, hidden steps keeping the last level as the closing, the baseline blank mark back on the axis, the partial suffix pushing the number out, a scrolling box not cut to whole rows, scrolling rows left at the minimum height under an empty band, ellipsized flat names that never turn, bridge rows reserving a footer they never draw, a sub-line dropped from every panel when one does not fit, an unclamped panel footer, scrolling rows without the footer room, baseline slivers instead of the compact state, a label mode chosen per panel, the blank dash dropped when there is no room above; and for Content padding a single chart not moved into the padding, a panel grid sized without the padding (height or width), no 64 px cap, a padding that never yields, only panel bars opening the context menu, a pane showing 0 for unsaved sides, a padded layer without a saved padding, a Small multiples title off the grid edge; and for suite roll 261116-fxb (S60-S91) Keep report colours ignored, applied in Automatic, applied to untouched defaults or always shown in the pane, Show Background off still painting, judging ink against the saved colour, ignoring the palette foreground, or not top-level, compact chrome never shed (key, names, footers), shed ignoring the cue line or when the rows already fit, a status panel's 48 px box back, a lone panel keeping 360/36 or the 4 px slack or uncapped, stroke edges ignoring the signature or the Accent Bar, a title inset from the host edge, left under a top stroke or overhanging, the layer left at the border, the pane showing host-edge defaults, Show Background off taking palette ink in Automatic only or judging against the Codex surface, an unguarded chrome default, a raw bar-colour net figure, Keep report colours ignored on the net figure), each must make its named group fail; the groups must pass first on clean source. A mutant whose build fails is a HARNESS ERROR, never caught (counted: `SM_MUTATIONS harness errors: N`), and a final self-check appends `const broken: = 5;` and requires the build to fail (`tests/build.cjs` fails on any TypeScript syntax error; TypeScript would otherwise emit through it). | `SM_MUTATIONS_EXIT 0`, `harness errors: 0` |
| `python3 tests/sm_overlap_check.py` | No overlapping or clipped text, and no value label crossing another mark's bar, in any Small multiples fixture at any theme/viewport (text scrolled out of the grid is clipped first). Every fixture also runs at 300x200 in light, dark and HC. A grid meant to fit must not scroll (unless its plots are at the minimum height) and must show each column's names inside the box; a grid that scrolls must show the scroll cue and cut no panel row at the box edge. Fix round 7 adds a 1024x150 case for every fixture and the guide writer's cases (`fixtures_sm_round7.json`) at 480x360, 1024x560 and 1024x150, with checks E1 (every drawn panel shows its opening and closing, unclipped), E2 (no scrolling row taller than its box), E3 (no Bars against baseline bar shorter than 16 px) and E4 (driver and total labels each all-or-none across the grid). Fix round 3: `sm-no-panel` (Small multiples on, no Panel field) is held to the single chart, its host innerHTML and screenshot byte-identical to Small multiples off; every fixture also runs at 200x150 in light, dark and HC, and at 200x150 and 300x200 padded 16 px, padded 64 px with border and signature, and padded 0 with border and signature (light); and every case asserts G0, nothing extends past the root box at glyph level (every line fragment of every text node, so a nowrap line cut by CSS ellipsis or a clamped line counts at its laid-out size; text scrolled out of the grid is clipped first). | `SM_LAYOUT: N/N cases clean` |
| `python3 tests/scroll_check.py` | Fix round 6: real scrollbars. Chrome without `--hide-scrollbars`; the host and every ancestor up to html never overflow, and inside the host only the grid's `.wf-sm-scroll` may scroll or paint a scrollbar: 21 sizes 120x80-1280x720 x quirks and standards x content padding 0/16/32 x single chart (plain; title and axis titles) and the three Small multiples styles (630 cases). Planted controls (a 4000 px child in the host, one in body, an inner scroller, and the root svg back to inline in standards) must all be reported (each variant at 300x200 and 1280x720 with padding 16: 70 plants). Fix round 7 adds the scroller's `sideways` check (scrollWidth <= clientWidth) and `outside` (every panel text inside its panel), with two plants per Small multiples variant: the first panel 200 px wider than the scroller's client width, and the first visible panel text moved 400 px out (94 plants). | `SCROLL_CHECK: 630/630 cases clean (standards 315/315, quirks 315/315); ...; planted caught 94/94`, `SCROLL_CHECK_EXIT 0` |
| `python3 tests/sm_density.py` | Fix round 6: a larger card never shows fewer labels. Width 200-1280 every 10 px at height 300, and height 200-1280 every 10 px at width 480, three styles x review 6's neg3, lease and shops9 data (18 sweeps, 1,962 renders): value labels shown (inside the grid's scroll box) and step names serving each drawn panel are each non-decreasing along every sweep. `--plant` removes every value label and name at every other size of a sweep and must report dips in both counts. | `SM_DENSITY: 1962 renders in 18 sweeps; values dips 0; names dips 0; plots dips 0; registered open dips 0`, `SM_DENSITY_EXIT 0` (fix round 7 adds the plots count and resolves the six registered dips) |
| `python3 tests/sm_timing.py` | Update cost at the 36 x 30 bound per style (repeating and distinct values; first update and 7 re-renders with medians) and the 30000-row case. Informational, no pass line. | `TIMING ...` |
| `node tests/schema_check.cjs` | `capabilities.json` changes are additive (roles, mappings, objects: exactly `smallMultiples` and `contentPadding` added, the latter four numeric sides; and exactly one property added to a pre-existing object, `background.show`, bool (`codexTheme.keepReportColours` removed in fix round 9 V4), with every pre-existing object otherwise identical including key order) and schema-valid. | `SCHEMA: 18/18 checks pass` |
| `bash tests/package_check.sh` | `pbiviz package` in scratch copies of HEAD and main only (never the working tree): the HEAD package carries Small multiples and no harness file, the working-tree `dist/` is untouched, and (fix round 3) the package's `content.css` is non-empty and holds every class selector of `style/visual.less`. Negative control: a copy of HEAD built without `import "./../style/visual.less"` (the gap a sibling visual shipped) must FAIL that css check. Needs a clean tracked tree. | `PACKAGE_CHECK ALL OK` |
| `python3 tests/sm_reference.py` | The independent reference's own literal self-checks. | `8/8 pass` |

Fix round 4 (review 4):

- Document mode. `render.make_page` writes `<!doctype html>` (standards mode, as Power BI's iframe is) unless
  `VW_DOCMODE=quirks`; every page was quirks mode before this round, where an inline svg sits on no text baseline and
  unitless lengths pass. Every existing suite was run once in each mode before the switch.
- `sm_tests.py` adds W1 (a Bars against baseline blank-step dash never meets a label, dropped when it would; the blank step's dashed box gives way 2 px to a value label it would meet or touch, labels keeping their place),
  W2 (the Horizontal grid's shared names cell is exactly its svg's height in both document modes, so the grid does not
  scroll), W3 (nothing half-drawn at the box edge: Horizontal 300x200 keeps both panels and both closings; floor
  cases snap the box to whole lines), W4 (text fitting named cases: the 20-panel edit-mode warning at 200x150 padding
  16 keeps "16 of 20 panels not shown (Max panels 4)." and sheds the hint first; a configuration state sheds its hint
  and shortens its message to the box height; a folded key ends inside its box) and W6 (Small multiples tooltips print
  each value as the single chart does; Sum into Other keeps Max panels at least 2, and the pane says so).
- `sm_overlap_check.py` adds the `fixtures_sm_fix4.json` cases (two-panel and 12-store data, three styles, seven sizes,
  three themes, plus a light size sweep) and two checks: W1 (a visible blank-step dash meets no other text; a blank-step box meets or touches none) and W3 (no
  text fragment partly cut by a clipping ancestor).
- `sm_mutations.sh` typechecks every mutant (`npx tsc --noEmit`) after injecting it; a mutant that does not typecheck is
  a HARNESS ERROR (type error), never caught or survived, because the harness build emits through type errors. Two
  self-checks require it: a type-only mutant and a type error that also changes behaviour.

Fix round 5 (review 5):

- `sm_tests.py` adds Y1 (a tooltip and a mark's accessible name are never coarser than the mark's label: each labelled
  mark's tooltip and aria number parse to the label's value in all three styles, with the Vertical bridge literals
  "Running Total: 1.03K" and "Actual: 1.02K" (305b0a9 printed "1K" for both); a zero change reads "0", never "+0"),
  Y2 (Horizontal ranked header sub-lines with the shared names gutter: review 5's two-panel currency data at 360x520,
  300x200, 480x260 and 640x360, light, dark and HC, standards and quirks: each sub-line inside its panel, none meeting
  another), Y3 (a grid that scrolls by whole rows leaves at most half a row pitch unused, cuts no row and shows the
  cue: 12 stores, Horizontal 480x260 / 360x520 / 300x200 / 640x360, Bars against baseline and Vertical 480x260 and
  360x520, both document modes; and the two-panel currency data, Horizontal 200x350 / 280x310 / 280x350, whose rows
  fit at the minimum plot height but not at one text line per step, so the grid scrolled without reserving its cue
  line and left 110 px under one row), Y4 (review 5's surviving mutants: R5M4, a blank step's dashed box with a value
  label just below is trimmed, top kept, bottom 2 px clear of the label, never moved up whole: two-panel currency
  data, Bars against baseline 360x520; R5M2, every drawn dash stands at least 1 px from every label: the tail and
  brief data at 422x360, 418x520, 278x260 and 550x260, where a dash would otherwise stand -0.5 to 0.7 px from a
  "(partial)" label) and Y5 (Bars against baseline goes compact when its scale cannot draw a 16 px bar: the 40 px
  plot floor counted the plot, not the span left for bars after the value-label room, and the two-panel currency data
  at 280x190 drew 11.3 px slivers on a 50 px plot; at 640x360 and 1024x560 the plots stay).
- `sm_overlap_check.py` adds the `fixtures_sm_fix5.json` cases (review 5's two-panel currency data and its 12-store
  data, three styles, review 4's seven sizes in every theme, plus the light sweep for the two-panel data) and check Y3
  (the unused band under a scrolling, non-compact grid is at most half a row pitch). N1's "meant to fit" rule now
  covers the Horizontal grid too (a row's minimum is its chrome plus one text line per step).
- `sm_mutations.sh` adds review 5's R5M2-R5M5 with the reviewer's anchors (S117 R5M2 caught by Y4, S118 R5M3
  NOT RUN (below), S119 R5M4 caught by Y4, S120 R5M5 caught by Y1), S121 (the tooltip back at the configured places, Y1),
  S122 (sub-lines measured before the gutter, Y2), S123 and S124 (a scrolling Horizontal grid at the minimum pitch;
  the unplanned scroll, Y3) and S125 (baseline slivers kept, Y5).
- R5M1 (the Vertical bridge's `clearGapDashes(svg)` call removed) is listed as S116 and NOT RUN, as an equivalent
  mutant. By reading `drawVertical`: a Vertical bridge blank step draws its dash centred in its own step slot, above its box at the running
  level; value labels sit centred over their own bars, and the only label wider than its slot (an opening or closing
  total borrowing up to 12 px of its neighbour) stands at its own bar's level, while a blank step's dash is only ever
  next to it when that step is first or last. Measured (the reading is not a proof; these runs are the evidence): the fix-round-5 differential sweep (five two-panel data
  sets including a blank first step and a blank last step, widths 150-818 px every 4 px at heights 150, 200, 260, 360
  and 520) drew 4,200 Vertical cases with the clean bundle and with R5M1: 0 differ in any dash; 0 dashes come within
  1 px of a label in either. Three targeted searches with R5M1 (one-panel blank-first, blank-middle and blank-last
  data, 8- and 9-step panels with a blank first or last step and alternating signs; widths 90-420 px, heights 150-400)
  found 0 dashes within 1 px of a label. The call stays as a guard: should a later layout let a label reach a dash,
  W1/Y4's checks fail with the call removed.
- R5M3 (the scroll box's snap loop limited to one pass) is listed as S118 and NOT RUN: no case was found where a
  second pass moves the box edge, so no named case could be written. A second pass matters only when a text line
  later in DOM order starts inside an earlier line and ends below it (side-by-side columns whose lines are offset by
  less than a line height); one column's lines are in top order, and one pass settles them. Measured, clean vs R5M3,
  scroller height compared: four sweeps (12-store, two-panel currency, tail, long-name, status-panel and reversed
  long-name data; three styles; widths 160-500; heights 80-240 every 1-3 px; padding 0-64) drew 29,559 cases and 0
  differ. A probe bundle that pins the no-whole-row branch's box to 1 px shows the branch was entered in
  at least 2,523 of them (1,963 + 560; the long-name sweep was not probed, the status-panel sweep never entered it). The loop stays: it is the exact rule, and one pass is
  only correct while that ordering holds. This is an open gap, not a proof.

Fix round 6 (review 6):

- Real scrollbars. The root `svg.variance-waterfall` was display:inline, so in a standards-mode document the host was
  4 px taller than its box (scrollHeight 84 > clientHeight 80 at 120 x 80) and Chrome painted a real scrollbar on every
  card; the suites hid it (`--hide-scrollbars`, Playwright's default). The root svg is now display:block.
  `scroll_check.py` keeps the scrollbars real; `sm_tests.py` Y8 checks the host box in the standard runs.
- `legacy_raw.py` adds a css comparison (root svg computed display and box, host scroll metrics) with ONE registered
  difference: display inline (main) -> block (branch), which removes main's 4 px host overflow in standards mode; the
  svg box, host widths and the PNG stay identical, and the branch host never scrolls.
- `sm_tests.py` adds Y6 (Bars against baseline measures its tallest drawable bar from the levels it draws, not from the
  domain that also holds the opening and running totals: review 6's neg3 data drew 7.5 px bars at 300x200; compact
  or 16 px at 300x200, 340x210, 640x360 and 1280x720 in both document modes, and 12 stores at 1024x560 keep their
  plots), Y7 (under a percent format at Decimal Places 0 a step that rounds to zero prints the model format raised to a
  nonzero digit in its tooltip and accessible name, "-0.45%" / "+0.08%" / "-0.31%", never the raw fraction; the label
  sign rule is symmetric: a label carries a sign only when its printed number is nonzero, so "0%" both ways and
  "+1%" kept), Y8 (above) and Y9 (spot pairs from review 6's label-density drops; the full sweep is `sm_density.py`).
  Y1 adds the reviewer's RM1 kill case (Decimal Places 1, 1000 -> 1004 -> 1002: the opening labelled "1.000K" reads
  "Forecast: 1.000K" in its tooltip and accessible name, and the panel title's "Opening: 1.0K" keeps the configured
  place, never "1K") and its Forecast literals become "1.00K" / "1.20K": a total (opening, closing, baseline level) that draws
  its own value label states its reading at the label's precision (review 6 item 5 supersedes fix round 5's "1K");
  drivers' changes (W6's "+1K"), running totals and unlabelled marks keep the single chart's trimmed reading.
- Label density (review 6 item 4): when the first layout does not draw every label, every column count from 1 up to
  the Columns setting that the card can hold is laid out and the one SHOWING the most labels is kept (value labels
  inside the scroll box, plus step names; ties: the first layout's count, then the nearer); a grid that fits is never
  traded for one that scrolls. Columns is a maximum (pane text "Most panels per row; narrow cards use fewer", default
  2, 0 = no cap): the drops review 6 measured were under the default 2, one column at 250 px and two at 300.
  Measured at dca1b5c, labels in view: neg3 Vertical 6 -> 4 and Horizontal 6 -> 0 (both grids scroll: real drops,
  fixed); lease Horizontal 8 -> 12 and shops9 Horizontal 5 -> 12 (the drawn-label drops, 16 -> 12 and 45 -> 27, were a
  1-column grid that scrolls against a 2-column grid that shows more on screen: not a loss). Three earlier checks
  that assumed the Columns count is always drawn now read the layout drawn: X5 (Vertical 300 px draws one column,
  its names flat; turned names are checked where two columns are drawn), N1 (the last panel in each drawn column
  carries the names; 480x360 draws two) and L1 (r2-sumother-coverage 300x200: both layouts scroll, and one full chart
  per row with 6 labels in view replaces six compact rows with none; key, footers and row fit still required). Names are counted per panel served: aligned names drawn
  once under a column count for each panel in it, so review 6's name drops at the 1-to-2-column step (45 -> 10 and
  so on) were de-duplication, not lost information; its value-label drops were real and are fixed.
- `sm_mutations.sh` adds S126-S134: the root svg back to inline (Y8), the baseline tallest from the domain (Y6), the
  raw-fraction fallback, the fallback raised from the configured places, a sign on a zero reading (Y7), no column
  search (Y9), a labelled mark read in the trimmed form, the labelled flag never set, and the reviewer's RM1 (Y1).
- The first full mutation run after the column search found 7 earlier mutants surviving (S37, S40, S45, S46, S74,
  S75, S122): the search moved their fixtures off the layout that exercised them (360x520 now one column, the guide
  fixtures at 480x360 in fewer columns, 300x200 no longer compact), or, for S40, the search itself traded the
  mutant's lost label for a layout with room. Each group now carries a case where the path still runs in the layout
  the search picks: Y2 360x320 / 380x240 / 340x240; N2 cards 140-180 px wide; N5 pins three per row at 1024x560
  with the suffix given way; E1/E2 `E_WRAPPED_SUB` (160-200 px and 300x400); L1 240x140 and sm-long-labels 640x150
  (compact rows that fit shed nothing). The shorter L1 sizes 300x140, 480x120 and 640x110 were tried and dropped:
  there sm-extreme, sm-edit-overflow and r2-sumother-coverage are below the floor in dca1b5c as well (the same 8
  failures), the case `sm_overlap_check.py` reports as informational.
- RESOLVED in fix round 7 (item 4; KNOWN is now empty). Was OPEN, registered in `sm_density.py` (KNOWN): Bars against baseline, neg3 data, 480 px wide: at 260-350 px high the
  grid scrolls by whole rows and its plots draw bars of 16 px and more; at 360-390 px the 2 x 2 grid fits at a
  smaller plot height where the tallest bar is under 16 px, so item 2's rule draws it compact (0 labels); from 400 px
  the plots return. dca1b5c drew slivers there (about 7.5 px). Every column count up to the default Columns 2 goes
  compact at those heights, so the label search cannot help. Proposed fix: when a fitting Bars against baseline grid
  would go compact for slivers only, lay it out as a scrolling grid at the plot height that draws a 16 px bar when
  one row of that height fits the box, before falling back to compact. That changes fix round 7's compact threshold
  (E3), so it is left for its own round.
- S118 (R5M3): kept as documented defensive code, not simplified. A one-pass loop with an assertion would turn the
  unproven ordering assumption into a runtime throw in a customer's report if it ever broke; the loop costs nothing
  when one pass settles it (it exits after the second, no-op pass). S118 stays NOT RUN for the reason above.

Fix round 7 (review 7):

- Exact running totals (item 1). `compensatedRunning` carries Shewchuk partials from step to step, so every
  running total, the closing and each level is the correctly rounded exact sum, and closing = opening + net holds
  in what is drawn and announced (review 7's 2^120, 2^54, 1, -2^120, -2^54 now closes at $1). H1 is a property test
  over random exactly representable sequences against exact fractions, plus the reviewer's case in all three styles.
- Speed (item 2). The label column search lays every candidate out in a measure mode: empty plots, value texts
  only for panels near the view, rows past the box cut, and a candidate that can show no label returned at once;
  only the winner is drawn in full. Formatted numbers are memoised per render, label mode fitting is lazy, and plot
  boxes are read before any write. Plots carry `content-visibility: auto` (with `overflow-clip-margin: 64px`, since
  paint containment otherwise cut text drawn up to 2 px past a plot). A scratch comparison drew every candidate in
  full as well and found no measured count that differed from the full count. H2 counts the marks created during a
  dense resize.
- Panel content fits the scroller's client width (item 3): the layout subtracts the scrollbar's width when the grid
  scrolls. `scroll_check.py` adds `sideways` (the scroller's scrollWidth over its clientWidth) and `outside` (a panel
  text past its panel) and a planted 200 px wider plot; H3 has the reviewer's sizes.
- More height never removes plots (item 4): a grid that would fit with no plots is laid out scrolling with plots
  instead. `sm_density.py` counts plots too (`plots dips`), and its old registered open dips are resolved (KNOWN is
  empty); H4 has review 7's 350-400 px heights and, where no column count scrolls (Columns 1, or 2 on a 240 px
  card), eight sizes that drew 0 plots without the scrolling-plots retry. H3 and H4 run in a second Chromium with
  real scrollbars (`real_scrollbars`): the shared browser hides them, where a scrollbar takes no width and S137
  survived.
- Small cards (item 5): below a usable viewport the grid shows the compact state with a whole message
  (`SM_State_NoRoom`), never a zero-height scroller or a cut instruction (H5).
- Baseline labels and blank-step dashes (item 6): a baseline label that meets another bar moves above (or below)
  the bars it hits, or is dropped when it would leave the plot; a dash gives way to labels, to other marks' bars and
  to dashes already kept. `sm_overlap_check.py` adds 48 `r7-matNN` cases from review 7's matrix; H6 has the
  reviewer's three inputs and a dash check (a dash meets no dash, value label or other mark's bar) over 36 panels
  in three styles at three sizes. H11 also requires that a step printing zero carries no sign (the literal's digits
  are not the number's).
- Subnormal values (item 8) draw or show the precision state and always finish the render (H8); huge finite
  percents (item 9) are formatted without overflowing the product (BigInt), never "Infinity%" (H9; F5's
  cached-formatter oracle now expects finite digits where the shared formatter overflows to "∞%", the single chart's
  path unchanged); captions are
  unique and never empty, whitespace-only text included (item 10, H10); a quoted percent suffix is kept (item 11,
  H11). All local, no `src/shared` edit.
- `sm_mutations.sh` adds S135-S146, one or more per item, re-anchors S1, S16, S117, S130 and S131 and the self-check
  anchors to the code this round rewrote, and takes `SM_ONLY` (a comma list of mutant ids) for a targeted run.

Intended, not a gap (fix round 2, item 9): a Small multiples panel's Opening and Actual total marks carry no selection
id. A total is not a data row, so a click on one leaves the selection as it is (`smIdFor` returns null and the click
handler neither selects nor clears) and its context menu opens with an empty selector (no row actions). No test treats
this as a defect, and none should.

Fix round 8 (review 8 and shared round 2):

- **A5 ruling (made under delegation by the coordinator; it goes to the owner for review).** "A larger card never
  shows less" is held as ONE lexicographic order, not five independent counts: (plots, panel headings wholly in view,
  value labels wholly in view, served step names) never falls against the running maximum as the card grows by 1 px,
  and headings in the DOM never fall at all. Layout candidates cross (a candidate with more plots can show fewer whole
  headings), so independent counts cannot all be monotonic; the order says which wins. The column search ranks
  candidates by whole headings in view, then labels, then the column count nearer the automatic one. No hysteresis.
  **Its cost (review 6 item 4's label trade):** ranking headings above labels lets a layout that brings more panels
  into view drop value labels a labels-first ranking would have kept (on the 1 px ladders, 108 value-label dips remain,
  every one with plots and whole headings held or rising). A single layout that lost whole rows as the card narrowed
  (the key stayed open on a narrower card and took the space) is fixed as geometry: a scrolling grid folds the key
  when folding shows more whole rows. Gate: `python3 tests/sm_ladder.py` (1 px ladders, widths 90-1280 at height 350
  and heights 60-720 at width 480, three styles, real scrollbars, a fresh mount per size): `order falls 0; headings
  falls 0` at head, a fall at bfba6a0 (control), and two plants (`--plant 1` removes headings, `--plant 2` moves one
  out of view) that must fail.
- **H12 ruling:** Horizontal ranked keeps panels by the net it displays, ties in data order.
- A6: a blank step's hollow box stays inside its plot along the value axis (it crossed the header's "own scale" tag).
  A7: Bars against baseline's grid-wide total-label choice runs the same placement the drawing runs, so a panel can no
  longer drop its total after the grid chose totals on. `sm_overlap_check.py` adds review 8's 72-case matrix
  (`r8-matNN`) and its A6/A7 cases in all three styles (`r8-xNN-<style>`), and checks every "own scale" tag against
  every plot mark; N1 skips a whitespace-only step name, which draws no glyph.
- Finding 9 and an A5 follow-up: the chosen layout is built once. The final render starts from the scrollbar width
  the winner's measurement learned (it used to build every mark at the card's width, then lay out again narrower),
  and the round-7 early return for no-label candidates is gone (A5 had to redo it as a full render to count
  headings). H2 runs its nine cases in overlay and real-scrollbar Chromium (18 checks).
- H15 (A5 in `sm_tests.py`): short 1 px ladders in real scrollbars, the order verdict, including W Bars against
  baseline 200-262 at 350 (bfba6a0 falls from 256: (3, 2, 2, 15) to (3, 1, 1, 15)); the ranking itself (neg3 300 x 300
  shows 2 whole headings, bfba6a0 1) and its tie rule (labels decide where headings tie: lease Vertical bridge
  400 x 300 keeps 16 labels, neg3 300 x 420 keeps 17). Y9 now checks the same order (the ruling's cost is its old
  per-count check: neg3 at 300 gives up value labels 6 -> 4 / 6 -> 0 for a second whole heading). H16 (A6, A7):
  review 8 cases 33, 35, 69, 71 as drawn and in every style, the 2 x 7 repro and case 70 Vertical bridge (where an
  unclamped hollow box starts 4.6 px above its plot): no tag overlap, no mixed total labels, every hollow box inside
  its plot.
- H12's announced totals past 2^53 are Power BI's text since shared fa1de0ba (-144115188075855872 is announced
  "-$144,115,188,075,855,900.00", which does not parse back to the double): such a text is checked against the shared
  formatter's text for the exact value (`nf_rows.cjs --format`); the model's running totals stay exact.
- `legacy_raw.py` checks its own exact CSS validator before every run (planted scroll heights either side of the
  measured gap must be rejected; a loosened validator is a harness error, exit 2).
- `sm_mutations.sh`: S147-S162 cover A1 (Other terms), A2 (quoted percent token), A3/A8 (exponent section and
  affixes), A4 (NFC, invisible-only names), A5 (headings in the ranking, the key fold), A6 (clamp), A7 (placement in
  the fit), Finding 9 (learned scrollbar), the shared number path (`smModelNumber`) and B1 (unset never / always).
  Re-anchored to round 8's code: S1, S9, S25, S32, S131 (now caught by H15), S135, S144, S145 and the two type
  self-checks. Retired (code removed in d48ba79): S17, S18, S143. S159 (the `drawn` reuse) is kept as a comment: no
  case was found where the reuse fires (fix round 9 V5: dead, removed by V2; S159 re-anchored to the `kept` reuse).
- Gate follow-up (found by the full gate run at 5c819bd): A5 ranked headings above plots in two places. The Bars
  against baseline plots-on-scroll switch kept a compact fit (every heading whole, no plot) over scrolling plots, and
  the column search had no plots key, so H4 fell 3 -> 0 plots at 480 x 360..380 and L1's 300 x 200 Other case went
  compact (both pass at 9bcbffe, fail from f40820f). Now a compact fit never beats scrolling plots and the column
  search ranks plots, then headings, then labels (S163 caught by H4; S164 by L1, which H4 does not catch). `sm_density.py` reads the A5 order: a
  values or names dip counts as the ruling's trade ("A5 TRADE", printed) only where the larger card shows strictly
  more (plots, whole headings); a plots dip always fails. `segment_check.sh` counts a DOM-only difference that a
  registered delta explains (PNG identical) as registered, never as identical. C4 and R5 expected grouped text: since
  fa81ebf (owner ruling "no comma by default") a value with no format prints no separators.
- Open (Finding 9 residual, measured, not fixed): an inexact measurement (the box would end inside a row) is still
  redone as a full render per candidate. Three panels x five drivers at 120 x 200 -> 119: marks created / shown
  Vertical bridge 63 / 21 and Horizontal ranked 63 / 21 at head and at bfba6a0 (hidden scrollbars); Bars against
  baseline with Content padding 0 saved 45 / 15 at head against 30 / 15 at bfba6a0; Vertical bridge in real
  scrollbars 63 / 21 at head against 21 / 21 at bfba6a0 (round 7's early return, which A5 removed). Bounded by
  the candidate count; not in H2 since it fails at head. Fixed in round 9 (V2, below).
- S2 (shared round B2's accent ladder): the arm equals min(52, max(12, floor(shorter inner side / 3))) over a ladder
  down to 90x60, with and without an 8 px border, never above bfba6a0's 52, inside the card, no scrollbar.
- F5 now compares Small multiples' text with the shared `formatModelNumber` on every B3 row (`nf_rows.cjs`):
  `smModelNumber` calls the shared function directly; the cached Intl path is gone.
- **Registered certified-behaviour deltas** (`registered_deltas.py`, used by `legacy_raw.py` and `control.sh`): the
  only ways a legacy render may differ from main 75cda48 beyond the svg inline -> block CSS delta. Each has a
  condition read from the saved inputs before the output is looked at, and a mechanical mask of what may differ:
  `auto-follows-report-theme`, `corner-accent-scales`, `scaling-comma`, `literal-text-format`,
  `grouping-follows-pattern`, `negative-rounds-to-zero`, `no-format-general` (definitions in the module docstring;
  `explicit-colour-verbatim`, fix round 9, retired in desk19: the owner rule replaced the verbatim rule).
  A differing render no condition explains is UNREGISTERED; a delta that explains nothing in a run is STALE; both fail
  the gate. Pinned fixtures (`pin-grouping`, `pin-scaling-comma`, `pin-literal`, `pin-negzero`, `pin-general`,
  `pin-accent-small`) keep every delta exercised. `nf_before_after.cjs` (B3) ties every changed formatter output to
  Microsoft's recorded output; its named classes are `finite-not-infinity`, `lowercase-exponent-rounding`,
  `empty-negative-section`, `standard-format-string` and, on the legacy grid, `grouping-follows-pattern`.
- **G1: the new settings are new, not legacy changes** (`python3 tests/new_settings.py`, standards and quirks;
  absent = the role or property not saved, compared with main's live bundle by raw innerHTML, PNG bytes and the
  interaction receipts; present = saved, required to differ in innerHTML or PNG):

  | Behaviour | Absent (identical to main) | Present (differs from main) | Also |
  |---|---|---|---|
  | Panel role bound, Small multiples toggle off | 3/3 | 3/3 (the chart gives way to "Small multiples are turned off, so the Panel field is not drawn.") | toggle on with no Panel field: 3/3 identical; Panel field with the toggle on: 3/3 differ |
  | Content padding saved (16 px each side) | 3/3 | 3/3 | |
  | Background > Show Background off | 3/3 | 2/2 (light) | high contrast: 1/1 identical (by design) |

  Counts per document mode (light wide, light narrow, high contrast wide; the same in standards and quirks).

Fix round 9:

- V1, the 30,000-row update (two panels, 15,000 categories): profiled in page (CDP sampler, 5 warm-ups, 40 timed,
  interleaved), the cost against bfba6a0 sat in the data phase (132.2 against 34.9 ms per update), not in number
  formatting (0.33 against 0.29 ms; a per-update `smModelNumber` memo moved the median by +2.0 ms, so round 8's guess
  was wrong). The driver captions read every delivered category up to eight times. Each distinct caption is now read
  once, the captions come back unchanged when no two read alike, step names are rebuilt only when the category values
  change, and flat term arrays are built only when partial sums overflow. Text unchanged (DOM identity against
  11b6ca1 over round 8's set: different 0). `sm_timing.py` reports it; no pass line.
- V2, Finding 9's residual: an inexact measurement's full render is kept off the page (a fragment) and put back when
  its candidate wins, instead of being built again, and a candidate whose measurement already shows the card cannot
  hold its column count stops the search before any full render. Three panels x five drivers at 120 x 200 -> 119:
  marks created / shown 21 / 21 (Vertical bridge, Horizontal ranked) and 15 / 15 (Bars against baseline, Content
  padding 0) in both scrollbar modes, against 63 / 21 and 45 / 15 at 11b6ca1. H2 adds the five cases in both
  scrollbar modes (28 checks; 10 fail at 11b6ca1). Exactness: a fresh mount per size (widths 90-290 at heights
  120/200/350, heights 60-420 at widths 120/240/480, every 20 px; 3 x 5, neg3, lease, shops9; three styles; hidden and
  real scrollbars), 2,700 renders identical to the V1 commit 22fe536 (itself DOM-identical to 11b6ca1); a probe build counted 0 inexact measurements whose full render
  held a different column count, so stopping on the measurement never drops a candidate a full render would keep.
- V3, the five sm-extreme renders round 8's DOM identity left unexplained (light narrow and wide, dark narrow and
  wide, high contrast; bfba6a0 against head): two accessible names per render, the +-1.7976931348623157e308 steps,
  "+179,769,313,486,231,570,000,..." against "+1797693134862316000...". Commas follow the pattern
  (`grouping-follows-pattern`) and the digits past the 16th are General's reading (`no-format-general`, within one
  part in 1e15: 1.669e-16 of the value); dark adds `auto-follows-report-theme` (the background rect's colour). The
  proof read each number with float(), and the 309-digit text past the largest double read as inf, so the pair never
  matched. `registered_deltas.py` now reads the numbers as exact decimals. Not a defect in the visual.
- V4, Keep report colours removed (owner 2026-11-21). The toggle was added during this work (suite roll 261116-fxb)
  and never certified; main's Codex Theme card is mode, surfaceTransparency, neon, neonColor, neonScope and
  glowStrength, and the owner's rule is that a colour the author set survives every theme mode verbatim outside high
  contrast. `codexTheme.keepReportColours` is gone from capabilities.json (now additive against main: insertions
  only), the settings and every reader; the toggle's on state is the only behaviour (an untouched default still takes
  the mode's ink; Automatic and high contrast unchanged). A saved keepReportColours, true or false, is read by
  nothing (K1, `legacy_raw.py` variants `keep-false` and `keep-true`).
  **Certified-output change, registered (RETIRED desk19, superseded by the owner forcedInk rule):** main replaced a saved ink under 4.5:1 (chrome under 1.3:1) on a forced
  mode's surface with the mode's default; it is now drawn as saved. `explicit-colour-verbatim` in
  `registered_deltas.py` (condition: forced mode, not high contrast, a colour saved; proof: every differing colour is
  a saved colour, nothing else moves). Exercised by `legacy_raw.py`'s `user-dark`, `user-light` and `user-neon` (12
  renders per variant: value labels #202020, axis labels #101010, title #0a0a0a, axis line #f0f0f0, gridline
  #fafafa). G1's Keep report colours row is removed: the setting no longer exists.
- V5, S159 (the round-8 `drawn` reuse). A counter on the branch at 11b6ca1 read 0 over 2700 mounts (90 sizes x 15
  configurations x 2 scrollbar modes; 1904 inexact full renders), so it was dead; V2 removed it. Its successor, V2's
  `kept` reuse (the full render of an inexact winner kept and put back by finish()), fires in 473 of those cases.
  S159 is re-anchored to it and run (H2: a finish that draws the winner again makes more marks than it shows).
- Mutant anchors (found by the round-9 gate run). V1's rewrite of compensatedRunning and the net/Other sums left S1,
  S9, S135 and the two type self-checks matching nothing (a HARNESS ERROR, never a catch); re-anchored to the new
  lines and measured: S1 caught by G6 (2480/2495), S9 by C1 (4/10), S135 by H1 (3/9), the self-checks report the
  type error as required. A sweep of every `run` anchor against the source now finds none rotted except S154, whose
  anchor had stopped matching at 4843460 (round 8); re-anchored it survives H15, L1, H4 and sm_ladder --quick, so it
  is kept as a comment until a case is found. S63 survived the V4 rewrite of K1 (the toggle-free K1 lost "untouched
  defaults follow the mode"); K1 gains one check per site (nothing set: forced Dark and forced Light paint it
  differently) and catches S63 (96/102).

Pre-cert round (2026-11-23, abf05f1, test-only; the owner was Desktop-retesting the dev package):

- `currency-compact` registered (`registered_deltas.py`): a currency format under display units prints in-plot text
  without trailing zeros ("$20.00K" -> "$20K", "+$4.20K" -> "+$4.2K"; CHANGELOG Unreleased "Currency under display
  units"), and the unit sits inside a negative section's parentheses ("($9.50)K" -> "($9.5K)"). control.sh
  `model-format` (5 renders) and the new legacy_raw pin `pin-currency-compact`. A text delta that moves the layout may
  now also move the receipts' pointer coordinates (`explain_rec(..., layout_moved)`) and change a category label's
  truncation (`<delta>/fit`).
- `label-precision/led-fit`: the wider 3-significant-digit labels narrow the plot, so an LED bar may hold one segment
  fewer (control.sh `sort-asc-h` narrow, light and dark: Actual 24 -> 23 segments).
- Known browser class (d) `chrome-color-mix-serialisation` (`RD.KNOWN_BROWSER_CLASSES`, applied by control.sh to the
  branch render only): Chrome 157 writes `color-mix(in srgb, C 45%, transparent 55%)` where Chrome 152 (the
  baselines) wrote `transparent)`; source unchanged since main. control.sh `codex-retired-neon` (4 renders).
  Control absent: 204/215 -> 215/215.
- P7: since 24408b3 (3-significant-digit bar labels) the horizontal chart in a 172x72 content box (300x200, padding
  64) falls under its 32 px plot floor and draws the "Resize" state, as the vertical chart already did; the case now
  asserts that state (last drew with its notice at 1646f72).

Desk round 4 (2026-11-24, on 1a38abb). Coordinator rulings on the 1a38abb round, recorded:

- Y7 re-expected to the format's decimals (Decimal Places not saved: `0.00%` labels read "-0.45%", "+0.08%",
  "+1.25%"; were "0%", "+1%").
- `format-decimals` registered (`registered_deltas.py`): legacy_raw `pin-literal` and `pin-negzero` print the format's
  decimals where main printed 0 ("$1,200" -> "$1,200.00"; -0.004 in `$#,0.00;($#,0.00)` reads "($0.00)", the shared
  formatter's output, not a VW decision).
- label-precision renders 70 -> 75: accepted.
- DR6 (`desktop_round3.py`): a value label that does not fit at the format's decimals steps down to 0 before it is
  dropped (Small multiples: one precision per grid, totals with the steps; single chart: per label). DR7: a Small
  multiples tooltip is never coarser than the single chart's (W6). Mutants VM8-VM12.

## Owner decisions (open; behaviour unchanged until ruled)

Measured findings that are a design call, not a defect. Nothing here changes until the owner rules.

1. **Show Background off on a mid-tone page: marks read muddy.** With the fill off on a mid-grey page (#8c96a0),
   the default semantic marks reach the 3:1 floor (fix round 2, B3) only by stepping very dark: dark teal totals,
   olive increases, maroon decreases, in every Codex mode. They pass the measured floor and read muddy. Options: keep
   (contrast first), allow a lighter step that meets 3:1 with an outline, or advise in the pane that Show Background
   off suits light and dark pages. Sheet: `~/pbi-test-builds/2026-11-16/sheets/vw/vw-bgoff-after-852470d-mid.png`
   (before the step: `vw-bgoff-before-f1d42d8-mid.png`).
2. **Neon with Show Background off on a light page loses its glow.** Neon's look depends on its dark surface; with
   the fill off on a light page (#e8f0e0) its marks and ink are re-judged against the page and read as plain
   colours. Options: keep, keep Neon's surface when Neon is forced (Show Background off then means "no page fill"
   only in the other modes), or note in the pane that Neon needs its background. Sheet:
   `~/pbi-test-builds/2026-11-16/sheets/vw/vw-bgoff-after-852470d-light.png` (column Neon; before:
   `vw-bgoff-before-f1d42d8-light.png`).
3. **Show Background off on a page painted differently from the report theme (fix round 3, the reviewer's
   contrast probe, scenario "white").** Power BI gives a visual the theme's background (`colorPalette.background`),
   not the canvas colour a page paints over it, so with the fill off every ink is judged against a page the visual
   cannot see. Probe run (theme background #ffffff, pages #e8f0e0 / #101020 / #8c96a0, four modes, nine fixtures,
   720x400 and 360x260): 28860 items, 578 failing (group, kind, class, page, mode) keys, all with the fill off:
   Small multiples 80 on the light page (worst: the zero axis at 1.19:1 against a 1.3 floor; text 4.39:1 against
   4.5), 208 on the dark page and 208 on the mid page; the single chart 10 / 36 / 36. The dark and mid pages cannot
   be fixed without knowing the page (an ink that reads on white is the wrong ink on #101020); the light-page near
   misses could be covered by judging fill-off inks with a margin (about 1.2x the floor), which darkens every
   fill-off ink and deepens decision 1. The pane already says to turn the fill off only when the theme background
   matches the page (fix round 2). Options: keep, add the margin, or set the fill-off ink from a user-chosen page
   colour. No fill-on case is probed (the probe forces `background.show = false`), so the certified fill-on single
   chart is not implicated. Log: `~/pbi-test-builds/2026-11-16/sheets/vw/vw-contrast-white-r3.log`.

Exit codes: 0 pass, 1 a check failed, 2 a build or harness error (never treated as a pass).

Never re-record `baselines/` or `segment_baseline/` to make a run pass: a difference there
is a finding about the product, not about the baseline.

Desk round 10a (owner Desktop report on 59ae1bc, check 2; owner rule 2026-11-23):

- `sm_tests.py` adds Z1: under forced Dark / Light an explicit TEXT ink (title, axis labels, value labels; single
  chart and small multiples) is kept while it reads (>= 4.5:1 on the mode's surface) and flips to the mode's ink when
  it would be dark on dark or light on light (navy #101018 flips on Dark and stays on Light; orange #FF8C00 stays on
  Dark and flips on Light). Controls: an explicit connector and an Increase colour, and a CSS colour name (an fx rule
  result), are painted as set. K1's text sites now expect the same rule for hex inks; chrome sites and CSS names keep
  "painted as set". `sm_mutations.sh` adds S165 (text ink verbatim under a forced mode) and S166 (a CSS name guarded).

## desk15 (2026-11-24)

- `sm_tests.py` adds Z2 (ruling 2026-11-24): chrome (connector, gridline, axis line; single chart and small multiples)
  under a forced Dark / Light mode goes through the shared forcedChrome, explicit colours included: kept while it
  separates from the mode's surface (>= 1.3:1), else the mode's token (navy #101018 replaced on Dark, kept on Light;
  near-white #f4f4f4 replaced on Light, kept on Dark); Automatic paints the set colour. 30/40 at aad2ff9, 40/40 at
  305237c. Z1's chrome control (navy connector painted as set on Dark) moved to an orange connector that separates.
  `sm_mutations.sh` adds S167 (chrome verbatim under a forced mode).
- `sm_tests.py` adds Z3: the small multiples panel net figure is text in the Increase / Decrease bar colour; under a
  forced mode a set colour stays on the bar and the figure keeps its hue at a lightness that reads (hueKeptInk, ported
  from pbiForecastGap src/textInk.ts at 2a20da2; #2e7d32 on Dark paints #348e39 at 4.61:1) or, near-neutral, takes
  the shared forcedInk result (navy #101018 on Dark paints #ffffff). 10/12 at aad2ff9, 12/12 at 3e0eba3. S168.
- `desktop_round3.py` DR6 adds the single chart's TOTAL labels: "#,0.0 kg" at 360x520 draws "1,200 kg" and "1,351 kg"
  (hidden since 1a38abb; legacy_raw pin-literal narrow, 14 unregistered renders). VM13 plants the total exclusion.
- `legacy_raw.py` adds `pin-negzero-dp` (Decimal Places 2 saved): negative-rounds-to-zero was STALE since b83bb2e
  because format-decimals explains pin-negzero's zero readings first (a registry gap; no visual change).

## desk19 (2026-11-24)

- `registered_deltas.py` retires `explicit-colour-verbatim` (NAMES, conditions() and the comparison): under the
  owner rule forced Light/Dark text goes through the shared forcedInk, so the 2026-11-21 verbatim delta no longer
  exists and was reported STALE by `legacy_raw.py`.
- `sm_tests.py` B2's net-figure check is restated (ruling): forced Dark, page #e8f0e0, fill off, Increase #8aff2b:
  the figure reads (>= 4.5:1 on the page) and keeps the set hue (within 2 degrees), the same with a saved
  keepReportColours false, and the bar keeps the colour as set. `sm_mutations.sh` adds S169 (the figure back in the
  verbatim bar colour, caught by B2).
