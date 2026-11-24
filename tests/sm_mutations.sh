#!/usr/bin/env bash
# Can the Small multiples tests fail? Each line below (one hundred and fifty-six run (fix round 7 adds S135-S146; fix round 8 adds S147-S164 and retires S17, S18 and S143, code removed; fix round 9 retires S64, code removed, runs S159 re-anchored, re-anchors S1, S9, S135 and the type self-checks to V1's code); S68, S116, S118 and S154 kept as comments, not run) injects ONE plausible defect into the product source
# and requires the named group of tests/sm_tests.py to FAIL (exit 1). First, every named group must PASS
# on the clean source (the control). A build error, a harness error (exit 2), an anchor that does not match
# exactly once (a HARNESS ERROR, counted), or a group that still passes is a FAILURE of this script. Each file is restored with
# `git checkout -- <file>`; src must be clean before and after.
#   bash tests/sm_mutations.sh        exit 0 = every mutation caught, 1 = a mutation survived, 2 = setup or harness error
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
cd "$REPO"
export VW_OUT="${VW_OUT:-/tmp/vw-multiples-harness/sm-mutations}"
mkdir -p "$VW_OUT"
[ -z "$(git status --porcelain -- src)" ] || { echo "SM_MUTATIONS: REFUSE src is not clean"; exit 2; }
fail=0
harness=0
build() { node "$HERE/build.cjs" > "$VW_OUT/build.log" 2>&1 || { tail -5 "$VW_OUT/build.log"; return 1; }; }
mutate() {  # file anchor replacement
  # occurrences counted by python, so an anchor may span lines (grep -cF would count each line as a pattern)
  local n; n=$(python3 -c 'import sys; print(open(sys.argv[1]).read().count(sys.argv[2]))' "$1" "$2")
  if [ "$n" != "1" ]; then echo "  anchor matched $n times in $1 (need exactly 1): $2"; return 1; fi
  python3 - "$1" "$2" "$3" <<'PY'
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1
open(p, 'w').write(s.replace(a, r))
PY
  # Fix round 4 (review 4 item 5): the harness build emits through type errors (build.cjs fails on syntax only), so a
  # mutant that does not typecheck would be scored on a bundle no release could ship. It is typechecked here and a
  # type failure is returned as 2: a HARNESS ERROR in run(), never caught.
  if ! (npx tsc --noEmit -p tsconfig.json > "$VW_OUT/tsc.log" 2>&1); then
    echo "  mutant does not typecheck: $(grep -m1 'error TS' "$VW_OUT/tsc.log" | cut -c1-160)"; return 2
  fi
}
SM_GROUPS="G6 G7 G8 G10 G11 G12 G15 S9 C1 C3 T2 F1 F2 F3 F4 F5 R1 R2 R3 R6 R5 R8 R7 R4 V1 V2 V3 X1 X2 X3 X4 X5 N1 N2 N3 N4 N5 N9 N8 E1 E2 E3 E4 E5 P1 P2 P3 P4 P5 P6 P7 K1 B1 B2 B3 B4 L1 L2 PA1 W1 W2 W3 W4 W6 Y1 Y2 Y3 Y4 Y5 Y6 Y7 Y8 Y9 H1 H2 H3 H4 H5 H6 H8 H9 H10 H11 H12 H14 H15 H16"
# Fix round 7: a targeted run. SM_ONLY="S1,S16,..." runs only those mutants (by the name before the first "-"; the
# self-checks always run) and SM_ONLY_GROUPS sets the control's groups. Unset: the whole catalogue.
SM_GROUPS="${SM_ONLY_GROUPS:-$SM_GROUPS}"
build || { echo "SM_MUTATIONS: control build failed"; exit 2; }
out=$(python3 "$HERE/sm_tests.py" --groups "${SM_GROUPS// /,}"); rc=$?
echo "$out" | grep -E "^GROUP|^SM_TESTS"
[ $rc -eq 0 ] || { echo "SM_MUTATIONS: CONTROL FAILED (exit $rc): the groups must pass on clean source"; exit 2; }
run() {  # name group file anchor replacement
  local name="$1" group="$2" file="$3"
  if [ -n "${SM_ONLY:-}" ] && [[ "$name" != SELFCHECK-* ]] && [[ ",$SM_ONLY," != *",${name%%-*},"* ]]; then return; fi
  # An anchor that does not match exactly once (0 = rotted by a later edit) injects nothing: a HARNESS ERROR, never
  # "not injected" and never caught (fix round 3).
  mutate "$file" "$4" "$5"; local m=$?
  if [ $m -eq 2 ]; then git checkout -- "$file"; echo "MUTATION $name: HARNESS ERROR (type error: tsc --noEmit failed)"; harness=$((harness+1)); fail=1; return; fi
  if [ $m -ne 0 ]; then echo "MUTATION $name: HARNESS ERROR (anchor did not match exactly once)"; harness=$((harness+1)); fail=1; return; fi
  # A mutant that does not build (build.cjs fails on a TypeScript syntax error) is a HARNESS ERROR, never caught.
  if ! build; then git checkout -- "$file"; echo "MUTATION $name: HARNESS ERROR (build failed)"; harness=$((harness+1)); fail=1; return; fi
  out=$(python3 "$HERE/sm_tests.py" --groups "$group"); rc=$?
  git checkout -- "$file"
  local line; line=$(echo "$out" | grep -E "^GROUP" | head -1)
  case $rc in
    1) echo "MUTATION $name: CAUGHT by $group ($line)"
       echo "$out" | grep -E "^  FAIL" | head -1 | cut -c1-200 ;;
    0) echo "MUTATION $name: SURVIVED $group ($line)"; fail=1 ;;
    *) echo "MUTATION $name: HARNESS ERROR (exit $rc)"; echo "$out" | tail -3; harness=$((harness+1)); fail=1 ;;
  esac
  [ -z "$(git status --porcelain -- src)" ] || { echo "MUTATION $name: src not clean after revert"; fail=1; }
}
# Fix round 7: compensatedRunning carries Shewchuk partials (review 7 item 1); S1 re-anchored: a plain running sum.
run S1-no-compensation G6 src/multiples.ts \
  'value = partials ? roundPartials(partials) : exactSum(flat as number[]);' 'value = (out.length ? out[out.length - 1] : startTerms[0]) + (Array.isArray(step) ? step[0] : step);'
run S2-typed-key G12 src/multiples.ts \
  'if (typeof value === "number") return `n:${' 'if (typeof value === "number") return `s:${'
run S3-locale-order S9 src/multiples.ts \
  'return a < b ? -1 : a > b ? 1 : 0;' 'return a.localeCompare(b);'
run S4-panel-dropped-from-id G8 src/visual.ts \
  ': builder.withCategory(catCol, row).withCategory(panelCol, row).createSelectionId();' ': builder.withCategory(catCol, row).createSelectionId();'
run S5-sumother-no-slot G10 src/multiples.ts \
  'const keep = Math.max(0, settings.maxPanels - 1);' 'const keep = Math.max(0, settings.maxPanels);'
run S6-escape-always-consumed G15 src/visual.ts \
  'const onEscape = (e: KeyboardEvent) => {' 'const onEscape = (e: KeyboardEvent) => { if (e.key === "Escape") e.preventDefault();'
run S7-shared-domain-ignored G7 src/multiplesRenderers.ts \
  'const domain = own ? pm.domain : model.sharedDomain;' 'const domain = pm.domain;'
run S8-sm-segment-notice-removed G11 src/visual.ts \
  'notices.push(this.smText("Segment_Notice_Panels",' 'void (this.smText("Segment_Notice_Panels",'
# Round 1 (Codex T2): net change, step colour direction and the Other step order each need their own catch.
run S9-net-from-endpoints C1 src/multiples.ts \
  'const net = exactSum(flatTerms(usable));' 'const net = closing - opening;'
run S10-colour-swap T2 src/multiplesRenderers.ts \
  'return p.stepColor(step.kind, step.rowIndex);' 'return p.stepColor(step.kind === "positive" ? "negative" : "positive", step.rowIndex);'
run S11-order-first-seen-union C3 src/multiples.ts \
  'const keys = mergeOrders(sequences, k => (sums.get(k) as { first: number }).first);' 'const keys: string[] | null = Array.from(sums.keys());'
# Round 2 (Codex re-review): each new case has a mutation it catches.
run S12-rescale-flushes-small-terms F2 src/multiples.ts \
  'for (const t of terms) (Math.abs(t) >= SCALE_EXACT_MIN ? large : small).push(t);' 'for (const t of terms) (Math.abs(t) >= 0 ? large : small).push(t);'
run S13-own-scale-tag-needs-subline F1 src/multiplesRenderers.ts \
  'const toks = subTokens(pm), tag = independent(pm) && pm.status === "ok" ? ctx.text.independentMarker : "";' 'const toks = subTokens(pm), tag = "";'
run S14-footer-unqualified F1 src/visual.ts \
  'keyLines.push(model.panels.some(p => p.isOther && p.status === "ok")' 'keyLines.push(false'
run S15-summary-ignores-blank-measure F3 src/multiplesRenderers.ts \
  'return pm.status === "ok" && (hostTruncated || pm.unusable > 0 || pm.otherPartial);' 'return pm.status === "ok" && hostTruncated;'
run S16-precision-state-fixed-threshold F4 src/multiplesRenderers.ts \
  '.every(v => !showsNonZero(format(v)));' '.every(v => Math.abs(v) < 1e-12);'
# Retired fix round 8 (code removed in d48ba79: Small multiples prints the shared formatModelNumber):
# run S17-cached-formatter-key-ignores-max-digits F5 src/visual.ts \
#   '${min}|${max}' '${min}|${min}'
# Retired fix round 8 (code removed in d48ba79: Small multiples prints the shared formatModelNumber):
# run S18-cached-currency-drops-sign F5 src/visual.ts \
#   'const sign = n < 0 && /[1-9]/.test(body) ? "-" : "";' 'const sign = "";'
run S19-running-total-from-cumstart R1 src/visual.ts \
  'n(s.cumEnd)' 'n(s.cumStart)'
run S20-level-change-shows-level R1 src/visual.ts \
  'sgn(l.delta)' 'sgn(l.level)'
run S21-summed-notice-ignores-other-state R2 src/visual.ts \
  'const summed = model.panels.some(p => p.isOther && p.status === "ok");' 'const summed = true;'
run S22-omitted-rows-count-hidden-panels R3 src/multiples.ts \
  'panels.filter(p => p.status === "ok").reduce((s, p) => s + p.unusable, 0)' 'all.reduce((s, p) => s + p.unusable, 0)'
run S23-negative-zero-shares-cache-entry R6 src/visual.ts \
  'if (v === 0) v = 0;' 'if (v === 0) v = v;'
run S24-header-marker-only-for-host-truncation R5 src/multiplesRenderers.ts \
  'format(pm.closing)) + (isPartial(pm) ? PARTIAL : "")' 'format(pm.closing)) + (ctx.partialTotals ? PARTIAL : "")'
run S25-alike-names-not-typed R8 src/multiples.ts \
  'count(first, n) > 1' 'count(first, n) > 99'
run S26-key-never-collapses R7 src/multiplesRenderers.ts \
  'const KEY_MAX_SHARE = 0.25;' 'const KEY_MAX_SHARE = 9;'
run S27-escape-never-clears-selection R4 src/visual.ts \
  '} else if (this.host.allowInteractions !== false && this.selectionManager.hasSelection()) {' '} else if (false) {'
run S28-notice-from-literal V1 src/visual.ts \
  'notices.push(this.smFill("SM_Note_NotShown", "{0} of {1} panels not shown (Max panels {2}).", model.omittedPanels, model.totalPanels, settings.maxPanels));' 'notices.push(`${model.omittedPanels} of ${model.totalPanels} panels not shown (Max panels ${settings.maxPanels}).`);'
run S29-omitted-rows-singular-for-zero V2 src/visual.ts \
  'notices.push(n === 1 ? this.smText("SM_Note_Omitted_One"' 'notices.push(n === 0 ? this.smText("SM_Note_Omitted_One"'
run S30-blank-driver-drops-its-slot V3 src/multiples.ts \
  'bridge.push({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, kind: "gap",' 'void ({ key: `${raw.key}|r${s.rowIndex}`, label: s.label, rowIndex: s.rowIndex, kind: "gap",'
run S31-panel-footer-repeats-blank-rows X1 src/multiplesRenderers.ts \
  'if (pm.otherCoverage) feet.push(ctx.text.partialCoverage);' 'if (pm.otherCoverage || pm.unusable > 0) feet.push(ctx.text.partialCoverage);'
run S32-blank-slot-drawn-as-a-line X2 src/multiplesRenderers.ts \
  'rect.attr("x", from).attr("y", inside(level - len / 2)).attr("width", Math.max(2, thickness)).attr("height", len);' 'rect.attr("x", from).attr("y", level - 0.75).attr("width", Math.max(2, thickness)).attr("height", 1.5);'
run S33-horizontal-connector-broken-at-blank X3 src/multiplesRenderers.ts \
  'svg.append("line").classed("wf-sm-connector", true).attr("x1", lx).attr("x2", lx).attr("y1", yOf(i)).attr("y2", yOf(i) + barH)' 'svg.append("line").classed("wf-sm-connector", true).attr("x1", lx).attr("x2", lx).attr("y1", yOf(i)).attr("y2", yOf(i))'
run S34-closing-never-gets-its-own-slot X4 src/multiplesRenderers.ts \
  'const ownClosing = (pm: PanelModel) => closingSlot && pm.status === "ok";' 'const ownClosing = (pm: PanelModel) => false && closingSlot && pm.status === "ok";'
run S35-narrow-names-never-turn X5 src/multiplesRenderers.ts \
  'const rotNames = !flatNames && bandStep >= Math.ceil(f.axisSize * ROT_NAME_MIN_SLOT);' 'const rotNames = false && bandStep >= Math.ceil(f.axisSize * ROT_NAME_MIN_SLOT);'
run S36-one-names-row-budgeted N1 src/multiplesRenderers.ts \
  'const nameRows = new Set(Array.from(lastChartInColumn.values()).map(i => Math.floor(i / grid.columns))).size;' 'const nameRows = 1;'
run S37-total-label-shortened-to-coarser-number N2 src/multiplesRenderers.ts \
  'if (measureText(text, size, ctx.fonts.family, weight) <= maxW) return text;' 'if (measureText(text, size, ctx.fonts.family, weight) <= maxW) return text; else if (text === number) return text.replace(/[.,][0-9]+/, "");'
run S38-hidden-steps-keep-last-level-as-closing N3 src/multiplesRenderers.ts \
  'const closingSlot = style === "baselineBars" && panels.some(pm => pm.status === "ok" && (pm.hiddenLevels > 0' 'const closingSlot = style === "baselineBars" && panels.some(pm => pm.status === "ok" && (pm.hiddenLevels < 0'
run S39-baseline-blank-mark-back-on-the-axis N4 src/multiplesRenderers.ts \
  'drawGapMark(ctx, g, "v", y(run), x(i), barW, { min: 0, max: plotH }, y(pm.opening));' 'drawGapMark(ctx, g, "v", zeroY, x(i), barW, { min: 0, max: plotH }, y(pm.opening));'
run S40-partial-suffix-pushes-the-number-out N5 src/multiplesRenderers.ts \
  'for (const text of suffix ? [number + suffix, number] : [number]) {' 'for (const text of [number + suffix]) {'
run S41-scrolling-box-not-cut-to-whole-rows N9 src/multiplesRenderers.ts \
  'scroller.style("flex", "0 0 auto").style("height", `${Math.floor(Math.max(...whole))}px`);' 'scroller.style("flex", "0 0 auto");'
run S42-cut-flat-names-never-turn N8 src/multiplesRenderers.ts \
  'const turnWhole = flatCut && longestTurned <= f.axisSize * ROT_NAME_BUDGET' 'const turnWhole = false && flatCut && longestTurned <= f.axisSize * ROT_NAME_BUDGET'
run S43-scrolling-rows-left-at-the-minimum-height N9 src/multiplesRenderers.ts \
  'grid = Object.assign({}, grid, { plotHeight: Math.max(MIN_SCROLL_PLOT_H, Math.min(maxPlotH, fill)) });' 'grid = Object.assign({}, grid, { plotHeight: Math.max(MIN_SCROLL_PLOT_H, Math.min(MIN_PLOT_H, fill)) });'
run S44-bridge-rows-reserve-a-hidden-steps-footer N8 src/multiplesRenderers.ts \
  '((style === "baselineBars" && pm.hiddenLevels > 0) || pm.otherCoverage)' '(pm.hiddenLevels > 0 || pm.otherCoverage)'
run S45-sub-line-dropped-when-it-does-not-fit E1 src/multiplesRenderers.ts \
  'const subRow = showSub || panels.some(pm => pm.status === "ok");' 'const subRow = showSub;'
run S46-panel-footer-not-clamped E2 src/multiplesRenderers.ts \
  '.style("overflow", "hidden").style("-webkit-line-clamp", String(footLines)).text(note);' '.text(note);'
run S47-scrolling-rows-without-footer-room E2 src/multiplesRenderers.ts \
  '} else if (footNeeded && grid.scrolls) {' '} else if (false) {'
run S48-baseline-draws-slivers E3 src/multiplesRenderers.ts \
  'const compact = (style === "baselineBars" && (grid.plotHeight < MIN_BASELINE_PLOT_H || slivers)) || minRowH > availH;' 'const compact = (false && slivers) || minRowH > availH;'
run S49-label-mode-per-panel E4 src/multiplesRenderers.ts \
  '.filter(l => l.total ? mode.totals : mode.drivers).map(l => [l.i, l]));' '.map(l => [l.i, l]));'
run S50-blank-dash-dropped-without-room-above E5 src/multiplesRenderers.ts \
  'let y = top - f.valueSize >= room.min ? top : under <= room.max ? under : null;' 'let y = top - f.valueSize >= room.min ? top : null;'
run S51-single-chart-not-moved-into-the-padding P2 src/visual.ts \
  '.attr("x", pad.left).attr("y", pad.top)' '.attr("x", 0).attr("y", 0)'
run S52-panel-grid-height-ignores-the-padding P2 src/visual.ts \
  'height: Math.max(0, height - pad.top - pad.bottom), model,' 'height: Math.max(0, height - 14), model,'
run S53-padding-not-capped-at-64 P3 src/visual.ts \
  'return Math.min(64, Math.max(0, Math.round(raw)));' 'return Math.max(0, Math.round(raw));'
run S54-padding-never-yields P4 src/visual.ts \
  'if (a + b <= allowed) return [a, b];' 'if (a + b <= allowed || a >= 0) return [a, b];'
run S55-only-panel-bars-open-the-context-menu P5 src/visual.ts \
  'this.selectionManager.showContextMenu(id || {}, { x: e.clientX, y: e.clientY });' 'if (id) this.selectionManager.showContextMenu(id, { x: e.clientX, y: e.clientY });'
run S56-pane-shows-zero-for-unsaved-sides P6 src/visual.ts \
  'if (!shown.savedSides[side]) cp[side].value = shown.shown ? shown.shown[side] : shown.defaults[side];' 'if (!shown.savedSides[side] && false) cp[side].value = shown.shown ? shown.shown[side] : shown.defaults[side];'
run S57-padded-layer-without-a-saved-padding P1 src/visual.ts \
  'this.placeContentLayer(!smMode && pad.saved && PAD_SIDES.some(side => pad[side] > 0) ? pad : null, width, height);' 'this.placeContentLayer(!smMode ? pad : null, width, height);'
run S58-small-multiples-title-off-the-grid-edge PA1 src/visual.ts \
  'const tl = smMode && pad.edge ? pad.edge.left + pad.left : 8, tr' 'const tl = smMode && pad.edge ? pad.edge.left + pad.left + 2 : 8, tr'
run S59-panel-grid-width-ignores-the-padding P2 src/visual.ts \
  'root, width: Math.max(0, width - pad.left - pad.right), height' 'root, width: Math.max(0, width - 16), height'
# Explicit colours under a forced mode (suite roll 261116-fxb item A; fix round 9 V4: the Keep report colours toggle is
# removed, its on state is the only behaviour). S64 retired (the slice and its visibility rule are gone).
run S60-explicit-ink-guarded-under-forced-mode K1 src/visual.ts \
  'if (!isDefault && this.forcedMode(codex)) return userHex;' 'void 0;'
run S61-explicit-chrome-guarded-under-forced-mode K1 src/visual.ts \
  'return !isDefault && this.forcedMode(codex) ? userHex : forcedChrome(' 'return false ? userHex : forcedChrome('
run S62-verbatim-in-automatic-only K1 src/visual.ts \
  'return !!codex && codex.mode !== "auto";' 'return !!codex && codex.mode === "auto";'
run S63-verbatim-takes-untouched-defaults K1 src/visual.ts \
  'if (!isDefault && this.forcedMode(codex)) return userHex;' 'if (this.forcedMode(codex)) return userHex;'
# Show Background (suite roll 261116-fxb, item B)
run S65-background-off-still-painted B1 src/visual.ts \
  'if (this.isHighContrast || backgroundOff) {' 'if (this.isHighContrast) {'
run S66-background-off-ink-from-saved-colour B1 src/visual.ts \
  'const autoSurfaceHex = backgroundOff ? paletteBg : compositeOver(' 'const autoSurfaceHex = false ? paletteBg : compositeOver('
run S67-background-off-ignores-palette-foreground B1 src/visual.ts \
  'this.surfaceInk = paletteInk && /^#[0-9a-f]{6}$/i.test(paletteFg)' 'this.surfaceInk = false && /^#[0-9a-f]{6}$/i.test(paletteFg)'
# S68 (background off applied in high contrast) RETIRED 2026-11-17 as an equivalent mutant: since the B amendment
# every ink and chrome colour under high contrast comes from the HC palette and the fill is never painted, so the
# guard has no observable effect (B1 67/67 with the mutant, dark and light HC palettes). Kept here, not run.
# run S68-background-off-applies-in-high-contrast B1 src/visual.ts \
#   'const backgroundOff = this.formattingSettings.background.show.value === false && !this.isHighContrast;' 'const backgroundOff = this.formattingSettings.background.show.value === false;'
run S69-background-toggle-not-top-level B1 src/settings.ts \
  '    topLevelSlice = this.show;' '    topLevelSlice = undefined;'
# Compact rows fit their box (follow-up 1)
run S70-compact-key-never-collapses L1 src/multiplesRenderers.ts \
  'if (rowChrome > box()) {' 'if (false) {'
run S71-compact-names-never-shed L1 src/multiplesRenderers.ts \
  'if (rowChrome > box() && titleLines > 1) {' 'if (false && titleLines > 1) {'
run S72-compact-footers-never-shed L1 src/multiplesRenderers.ts \
  'if (rowChrome > box() && footNeeded && footLines > 1) {' 'if (false && footNeeded && footLines > 1) {'
run S73-compact-shed-ignores-the-cue-line L1 src/multiplesRenderers.ts \
  'const box = (): number => grid.rows * rowChrome + GAP * (grid.rows - 1) > availH ? availH - (subLineH + 4) : availH;' 'const box = (): number => availH;'
run S74-compact-status-panel-draws-its-state-box L1 src/multiplesRenderers.ts \
  'if (!drawable(pm) && compact) {' 'if (false && compact) {'
run S75-compact-sheds-when-it-fits L1 src/multiplesRenderers.ts \
  'if (rowChrome > box()) {' 'if (true) {'
# A lone panel uses the height (follow-up 2)
run S76-lone-plot-keeps-the-360-cap L2 src/multiplesRenderers.ts \
  'const maxPlotH = lone ? LONE_MAX_PLOT_H : MAX_PLOT_H;' 'const maxPlotH = MAX_PLOT_H;'
run S77-lone-rows-keep-the-36-cap L2 src/multiplesRenderers.ts \
  'const maxRowH = lone ? LONE_MAX_ROW_H : MAX_ROW_H;' 'const maxRowH = MAX_ROW_H;'
run S78-lone-keeps-the-header-slack L2 src/multiplesRenderers.ts \
  'const headSlack = lone ? 0 : 4;' 'const headSlack = 4;'
run S79-lone-plot-uncapped L2 src/multiplesRenderers.ts \
  'const LONE_MAX_PLOT_H = 720;' 'const LONE_MAX_PLOT_H = 100000;'
# Padding measured from inside the strokes (follow-up 3, amendment PA1)
run S80-edges-ignore-the-signature PA1 src/visual.ts \
  '(this.cornerSignature?.elements || []).forEach(el => {' '([] as HTMLElement[]).forEach(el => {'
run S81-title-inset-from-the-host-edge PA1 src/visual.ts \
  'const tl = smMode && pad.edge ? pad.edge.left + pad.left : 8' 'const tl = smMode && pad.edge ? pad.left : 8'
run S82-title-left-under-a-top-stroke PA1 src/visual.ts \
  'if (shift) { this.titleEl.attr("y", titleFontSize + 4 + shift); titleShift = shift; }' 'void shift;'
run S83-layer-stays-at-the-border PA1 src/visual.ts \
  '? { left: pad.edge.left, top: Math.max(titleH + titleShift, pad.edge.top), right: pad.edge.right, bottom: pad.edge.bottom }' '? { left: bw, top: titleH, right: bw, bottom: bw }'
run S84-title-overhang-kept PA1 src/visual.ts \
  'if (over || under) this.titleEl.attr("x", x - over + under);' 'void under;'
run S85-accent-bar-not-counted PA1 src/visual.ts \
  'if (!bt && !bb && !bl && !br && !kids.length) add(l, t, rr, b);' 'void kids;'
run S86-pane-shows-edge-measured-defaults-not P6 src/visual.ts \
  'if (!shown.savedSides[side]) cp[side].value = shown.shown ? shown.shown[side] : shown.defaults[side];' 'if (!shown.savedSides[side]) cp[side].value = shown.defaults[side];'
# Show Background off reads on the page in every mode (amendment 2026-11-16)
run S87-background-off-palette-ink-automatic-only B2 src/visual.ts \
  'const paletteInk = backgroundOff;' 'const paletteInk = backgroundOff && codex.mode === "auto";'
run S88-background-off-judges-against-codex-surface B2 src/visual.ts \
  'this.surfaceHex = paletteInk ? paletteBg : codex.surfaceHex;' 'this.surfaceHex = codex.surfaceHex;'
run S89-background-off-chrome-default-unguarded B2 src/visual.ts \
  'if (!this.bgOff) return def;' 'return def;'
run S90-background-off-net-figure-raw-bar-colour B2 src/visual.ts \
  'netInk: this.bgOff ? (sign' 'netInk: false ? (sign'
run S91-set-net-colour-stepped-under-forced-mode B2 src/visual.ts \
  'return set && this.forcedMode(this.codex) ? c : this.pageDirectionInk(c);' 'return this.pageDirectionInk(c);'
# Fix round 2
run S92-sm-click-multiselect-drops-metaKey G15 src/visual.ts \
  'if (id) {
                this.selectionManager.select(id, e.ctrlKey || e.metaKey);' 'if (id) {
                this.selectionManager.select(id, e.ctrlKey);'
run S93-sm-enter-multiselect-drops-metaKey G15 src/visual.ts \
  'e.preventDefault();
                this.selectionManager.select(id, e.ctrlKey || e.metaKey);' 'e.preventDefault();
                this.selectionManager.select(id, e.ctrlKey);'
run S94-sm-on-without-panel-draws-a-state G12 src/visual.ts \
  'if (!panelCol) {' 'if (!panelCol && !enabled) {'
run S95-pane-hides-single-chart-controls-without-panel G12 src/visual.ts \
  'if (on && this.panelBound) {' 'if (on) {'
run S96-zero-padding-wraps-the-chart P1 src/visual.ts \
  'pad.saved && PAD_SIDES.some(side => pad[side] > 0) ? pad : null' 'pad.saved ? pad : null'
run S97-background-off-default-marks-not-stepped B3 src/visual.ts \
  'return this.bgOff ? this.reachOnSurface(def, 3) : def;' 'return def;'
run S98-reach-on-surface-returns-the-default B3 src/visual.ts \
  'private reachOnSurface(def: string, floor: number): string {' 'private reachOnSurface(def: string, floor: number): string { return def;'
run S99-sm-axis-raw-track B4 src/visual.ts \
  'axis: this.reachOnSurface(surfaceTokens(this.inkTheme).track, 1.3),' 'axis: surfaceTokens(this.inkTheme).track,'
run S100-baseline-earlier-levels-raw-muted B4 src/visual.ts \
  'driver: this.reachOnSurface(mix(mutedInk(this.surfaceInk, surface), surface, 0.55), 3),' 'driver: mix(mutedInk(this.surfaceInk, surface), surface, 0.55),'
run S101-baseline-blank-dash-ignores-the-opening-line B4 src/multiplesRenderers.ts \
  'barW, { min: 0, max: plotH }, y(pm.opening));' 'barW, { min: 0, max: plotH }, null);'
run S102-padded-omitted-notice-not-fitted P7 src/visual.ts \
  'if (this.contentG) this.fitText(notice.node() as SVGTextElement, width - 16);' 'if (false) this.fitText(notice.node() as SVGTextElement, width - 16);'
# Fix round 4 (review 4): each item's catch.
run S103-blank-dash-kept-under-a-label W1 src/multiplesRenderers.ts \
  'if (meets) d.remove();' 'if (false) d.remove();'
run S115-blank-box-not-moved-off-a-label-above W1 src/multiplesRenderers.ts \
  '                rect.setAttribute("y", String(y + cut));' '                void cut;'
run S104-names-svg-inline-in-standards-mode W2 style/visual.less \
  '.wf-sm-names svg {' '.wf-sm-names-x svg {'
run S105-names-gutter-adds-a-row W3 src/multiplesRenderers.ts \
  'if (withGutter.rows === grid.rows) grid = withGutter; else sharedNames = false;' 'grid = withGutter;'
run S106-below-floor-box-not-snapped-to-a-line W3 src/multiplesRenderers.ts \
  'if (end < room - 0.5) scroller' 'if (false) scroller'
# Review 4 M1-M5: the round-3 text fitting
run S107-notes-never-shed W4 src/multiplesRenderers.ts \
  'const NOTES_MAX_SHARE = 0.5;' 'const NOTES_MAX_SHARE = 5;'
run S108-folded-key-never-shortened W4 src/multiplesRenderers.ts \
  '        if (fits(joined)) { shown = joined; continue; }' '        if (true) { shown = joined; continue; }'
run S109-fit-text-ignores-height W4 src/multiplesRenderers.ts \
  'el.textContent = t; return el.scrollHeight <= el.clientHeight + 0.5 && el.scrollWidth <= el.clientWidth + 0.5; };' 'el.textContent = t; return el.scrollWidth <= el.clientWidth + 0.5; };'
run S110-config-hint-never-shed W4 src/multiplesRenderers.ts \
  '    if (hint && over()) {' '    if (false && hint && over()) {'
run S111-hint-not-marked-as-a-hint W4 src/visual.ts \
  '                hintNotices.push(hint);' '                void hint;'
# Review 4 item 6: tooltip numbers as the single chart prints them; Sum into Other keeps at least 2
run S112-tooltip-uses-header-precision W6 src/visual.ts \
  'const body = asSingle ? this.smTipBody(v) : this.smFormat(v);' 'const body = this.smFormat(v);'
# Fix round 5 (review 5 item 3): the reviewer's surviving mutants R5M1 to R5M5, with their exact anchors.
# S116 (R5M1, the vertical bridge's clearGapDashes call dropped) is NOT RUN as an equivalent mutant: a vertical bridge's
# dash sits inside its own step slot above the box, and no label reaches it: 0 of 4,200 vertical cases differ from
# the clean bundle in the fix-round-5 sweep, and 0 dashes meet a label in 3 targeted searches (README, fix round 5).
# The call is kept as a guard. Kept here, not run.
# run S116-vertical-dash-not-cleared Y4 src/multiplesRenderers.ts \
#   $'        drawNames(svg, items.map(b => rot ? [b.label] : nameParts(b.label, step, nameLines, ctx)), items.map((_, i) => x(i) + barW / 2), plotH + 2, step, nameLines, ctx, items.map(b => b.label), rot);\n    }\n    clearGapDashes(svg);' \
#   $'        drawNames(svg, items.map(b => rot ? [b.label] : nameParts(b.label, step, nameLines, ctx)), items.map((_, i) => x(i) + barW / 2), plotH + 2, step, nameLines, ctx, items.map(b => b.label), rot);\n    }'
run S117-dash-clearance-negative Y4 src/multiplesRenderers.ts \
  'const meets = labels.some(l => b.left < l.right + 1 && l.left < b.right + 1 && b.top < l.bottom + 1 && l.top < b.bottom + 1)' 'const meets = labels.some(l => b.left < l.right - 1 && l.left < b.right - 1 && b.top < l.bottom - 1 && l.top < b.bottom - 1)'
# S118 (R5M3, the box-edge snap loop limited to one pass) is NOT RUN: no case found where a second pass moves the edge.
# A second pass matters only when a text line later in DOM order starts inside an earlier line and ends below it
# (side-by-side columns whose lines are offset by less than a line height). Differential sweeps, clean vs R5M3,
# scroller box compared: 0 of 29,559 cases differ, at least 2,523 of them inside the no-whole-row branch (README, fix round 5).
# Kept here, not run.
# run S118-snap-loop-one-pass Y3 src/multiplesRenderers.ts \
#   $'            for (let moved = true; moved;) {\n                moved = false;' $'            for (let moved = true, once = true; moved && once; once = false) {\n                moved = false;'
run S119-gap-box-moved-not-trimmed Y4 src/multiplesRenderers.ts \
  'if (h - cut >= 4) rect.setAttribute("height", String(h - cut)); else rect.setAttribute("y", String(y - cut));' 'if (h - cut >= 4000) rect.setAttribute("height", String(h - cut)); else rect.setAttribute("y", String(y - cut));'
# Fix round 5 items 2 and 4, and the sliver floor found by the new overlap fixture
run S122-sub-lines-measured-before-the-gutter Y2 src/multiplesRenderers.ts \
  'f.family) <= subPanelW);' 'f.family) <= grid.panelWidth);'
run S123-scrolling-horizontal-keeps-min-pitch Y3 src/multiplesRenderers.ts \
  '    const rowH = grid.scrolls && style === "horizontalRanked"' '    const rowH = false && style === "horizontalRanked"'
run S124-unplanned-horizontal-scroll Y3 src/multiplesRenderers.ts \
  'if (style === "horizontalRanked" && !grid.scrolls && grid.rows * (rowChrome + cRows * rowH0)' 'if (false && !grid.scrolls && grid.rows * (rowChrome + cRows * rowH0)'
run S125-baseline-sliver-bars-kept Y5 src/multiplesRenderers.ts \
  '(grid.plotHeight < MIN_BASELINE_PLOT_H || slivers)) || minRowH > availH;' '(grid.plotHeight < MIN_BASELINE_PLOT_H || (false && slivers))) || minRowH > availH;'
# Fix round 5 (review 5): R5M5, and item 1's own catch (a tooltip coarser than the label, as 305b0a9 printed it)
run S120-zero-change-signed Y1 src/visual.ts \
  'const s = (signed && v > 0 ? "+" : "") + body;' 'const s = (signed && v >= 0 ? "+" : "") + body;'
run S121-tooltip-at-the-configured-places Y1 src/visual.ts \
  'const body = asSingle ? this.smTipBody(v) : this.smFormat(v);' 'const body = asSingle ? this.smFmt(v, this.currentDisplayUnits, this.currentDecimalPlaces) : this.smFormat(v);'
run S113-sum-other-max-panels-not-clamped W6 src/multiples.ts \
  'maxPanels: overflow === "sumOther" ? Math.max(2, maxPanels) : maxPanels,' 'maxPanels,'
run S114-pane-omits-the-other-minimum W6 src/settings.ts \
  'description: "Most panels drawn (1 to 36; at least 2 with Sum into Other, one panel and Other)",' 'description: "Most panels drawn (1 to 36)",'
# Fix round 6 (review 6): one or more catches per item; RM1 is the reviewer's surviving mutant, with its exact anchor.
run S126-root-svg-inline Y8 style/visual.less \
  $'    // BI\'s iframe) the descender under it made the host 4 px taller than its box (scrollHeight 84 > clientHeight 80\n    // at 120 x 80) and a real scrollbar was painted on every card. Block, like .wf-sm-plot and .wf-sm-names svg.\n    display: block;' \
  $'    // BI\'s iframe) the descender under it made the host 4 px taller than its box (scrollHeight 84 > clientHeight 80\n    // at 120 x 80) and a real scrollbar was painted on every card. Block, like .wf-sm-plot and .wf-sm-names svg.'
run S127-baseline-tallest-from-the-domain Y6 src/multiplesRenderers.ts \
  'const most = Math.max(0, ...levels.map(Math.abs));' 'const most = Math.max(Math.abs(d[0]), Math.abs(d[1]), 0 * levels.length);'
run S128-tooltip-raw-fraction Y7 src/visual.ts \
  '(signed && v > 0 ? "+" : "") + this.smNonZero(v) : s;' '(signed && v > 0 ? "+" : "") + String(v) : s;'
run S129-tooltip-raised-from-the-configured-places Y7 src/visual.ts \
  'const from = Math.max(this.currentDecimalPlaces + 1, fraction ? fraction[1].length : 0);' 'const from = this.currentDecimalPlaces + 1 + 0 * (fraction ? 1 : 0);'
run S130-label-sign-on-a-zero-reading Y7 src/multiplesRenderers.ts \
  'return (v > 0 && showsNonZero(body) ? "+" : "") + body;' 'return (v > 0 ? "+" : "") + body;'
run S131-no-column-search-for-labels H15 src/multiplesRenderers.ts \
  'if (first.full && (first.heads ?? 0) >= total) return finish(null);' 'if (first.full || first.labels >= 0) return finish(null);'
run S132-labelled-mark-reads-the-trimmed-form Y1 src/visual.ts \
  'const own = (v: number) => d.labelled ? this.smTipNumber(v, false)' 'const own = (v: number) => !d ? this.smTipNumber(v, false)'
run S133-labelled-flag-never-set Y1 src/multiplesRenderers.ts \
  '        d.labelled = true;' '        d.labelled = false;'
run S134-RM1-trim-below-the-configured-places Y1 src/visual.ts \
  'while (k > keep && digits.charAt(k - 1) === "0") k--;' 'while (k > 0 && digits.charAt(k - 1) === "0") k--;'
# Fix round 7 (review 7): one or more catches per item. S1, S16, S117, S130 and S131 above were re-anchored to the
# code this round rewrote (their old anchors matched 0 times).
run S135-running-partials-collapsed H1 src/multiples.ts \
  'partials = addPartial(partials, step);' 'partials = addPartial([roundPartials(partials)], step);'
run S136-every-candidate-drawn-in-full H2 src/multiplesRenderers.ts \
  'const m = renderMultiplesOnce(at(c, true));' 'const m = renderMultiplesOnce(at(c, false));'
run S137-layout-ignores-the-scrollbar H3 src/multiplesRenderers.ts \
  'const availW = Math.max(1, ctx.width - (ctx.scrollbar || 0));' 'const availW = Math.max(1, ctx.width - 0 * (ctx.scrollbar || 0));'
run S138-no-scrolling-plots-retry H4 src/multiplesRenderers.ts \
  'if (once.plotsOnScroll && !ctx.forceScroll) {' 'if (once.plotsOnScroll && !!ctx.forceScroll) {'
run S139-zero-height-scroller-kept H5 src/multiplesRenderers.ts \
  'if (sc.clientHeight < subLineH) {' 'if (sc.clientHeight < 0) {'
run S140-baseline-label-ignores-bars H6 src/multiplesRenderers.ts \
  'if (!hit.length) return { x: lx, y: ly, anchor };' 'if (hit.length >= 0) return { x: lx, y: ly, anchor };'
run S141-dashes-ignore-kept-dashes H6 src/multiplesRenderers.ts \
  'if (meets) d.remove(); else labels.push(b);' 'if (meets) d.remove();'
run S142-subnormal-tick-step-unguarded H8 src/multiplesRenderers.ts \
  'if (!Number.isFinite(inc) || inc === 0) return [];' 'if (inc === 0) return [];'
# Retired fix round 8 (code removed in d48ba79: Small multiples prints the shared formatModelNumber):
# run S143-percent-product-overflows H9 src/visual.ts \
#   'if (Number.isFinite(product)) {' 'if (!Number.isNaN(product)) {'
run S144-empty-text-caption-empty H10 src/multiples.ts \
  'const isEmpty = (p: PanelModel) => typeof p.label === "string" && visuallyEmpty(p.label);' 'const isEmpty = (p: PanelModel) => typeof p.label === "string" && p.label === "\u0001";'
run S145-ordinal-lands-on-a-shown-caption H10 src/multiples.ts \
  'do { k++; name = `${n} (${k})`; } while (used.has(reads(name)));' 'do { k++; name = `${n} (${k})`; } while (false);'
run S146-literal-digits-count-as-nonzero H11 src/multiplesRenderers.ts \
  'for (const l of literals) if (l) text = text.split(l).join("");' 'for (const l of literals) if (l && !l) text = text.split(l).join("");'
# Fix round 8 (review 8 A1-A8, shared round B1, Finding 9): touched code only.
run S147-other-opening-terms-dropped H12 src/multiples.ts \
  '        omitted.map(p => p.opening));' '        undefined);'
run S148-other-step-terms-dropped H12 src/multiples.ts \
  'terms: entry.terms.slice() });' '});'
run S149-quoted-percent-is-a-token H11 src/visual.ts \
  'return section.replace(/"[^"]*"?|'"'"'[^'"'"']*'"'"'?|\\./g, "").indexOf("%") >= 0;' 'return section.indexOf("%") >= 0;'
run S150-exponent-section-choice-skipped H11 src/visual.ts \
  'const section = (v < 0 && sections.length > 1 ? sections[1] : sections[0]) || "";' 'const section = sections[0] || "";'
run S151-exponent-affixes-dropped H11 src/visual.ts \
  'return Visual.smWithDigits(this.smFmt(v < 0 ? -1 : 1, this.currentDisplayUnits, this.currentDecimalPlaces), body, v < 0, this.smLiterals());' 'return (v < 0 ? "-" : "") + body;'
run S152-caption-normalisation-removed H10 src/multiples.ts \
  'const nfc = typeof text.normalize === "function" ? text.normalize("NFC") : text;' 'const nfc = text;'
run S153-invisible-only-name-not-empty H10 src/multiples.ts \
  'export function visuallyEmpty(text: string): boolean {' 'export function visuallyEmpty(text: string): boolean {
    if (text.length > 0) return text.trim() === "";'
# S154 kept as a comment, not run (fix round 9): its round-7 anchor stopped matching at 4843460 (round 8 put plots
# ahead of headings in `better`), so it injected nothing since. Re-anchored to the plots-first form below it survives
# H15 10/10, L1 247/247 and H4 6/6, and sm_ladder --quick reads the same as head (order falls 0, headings falls 0):
# no case found yet where a different heading count decides between two candidates with equal plots.
# run S154-headings-dropped-from-ranking H15 src/multiplesRenderers.ts \
#   'p > best.plots || (p === best.plots && (h > best.heads' 'p > best.plots || (p === best.plots && (h < 0'
run S155-key-never-folds-for-rows H15 src/multiplesRenderers.ts \
  'if (key && !key.classed("wf-sm-key-collapsed") && rowsIn(availH + keyH - subLineH) > rowsIn(availH)) {' 'if (key && !key.classed("wf-sm-key-collapsed") && rowsIn(availH + keyH - subLineH) < 0) {'
run S156-gap-box-not-clamped H16 src/multiplesRenderers.ts \
  'const inside = (v: number): number => Math.max(room.min, Math.min(room.max - len, v));' 'const inside = (v: number): number => v + 0 * room.min;'
run S157-total-fit-skips-placement H16 src/multiplesRenderers.ts \
  'return text !== null && baselineLabelAt(ctx, pm, text, i, v, width, plotH, y, x, barW, shown, ownClosing) !== null;' 'return text !== null || baselineLabelAt(ctx, pm, text as string, i, v, width, plotH, y, x, barW, shown, ownClosing) !== null;'
run S158-learned-scrollbar-unused H2 src/multiplesRenderers.ts \
  'if (!once.plotsOnScroll && !once.narrowBy) once.learned = scrollbar;' 'if (!once.plotsOnScroll && !once.narrowBy && scrollbar < 0) once.learned = scrollbar;'
# S159 re-anchored and run (fix round 9 V5): the round-8 `drawn` reuse never fired (a counter on it read 0 over 2700
# mounts at 11b6ca1) and was removed by V2; V2's `kept` reuse (a full render kept for the winner) fires in 473 of the
# sweep's cases, and H2's "marks created in the resize = marks shown" checks catch a finish that draws it again.
run S159-full-render-redrawn H2 src/multiplesRenderers.ts \
  'const done = kept.get(c);' 'const done = c === -1 ? kept.get(c) : undefined;'
run S160-sm-number-first-section-only F5 src/visual.ts \
  'private smModelNumber = (n: number, format: string | null | undefined, locale?: string): string => formatModelNumber(n, format, locale);' 'private smModelNumber = (n: number, format: string | null | undefined, locale?: string): string => formatModelNumber(n, format ? format.split(";")[0] : format, locale);'
run S161-auto-background-never-unset H14 src/visual.ts \
  'autoBgIsUnset: !backgroundOff && backgroundColorIsUnset(options.dataViews?.[0]?.metadata?.objects),' 'autoBgIsUnset: false && backgroundColorIsUnset(options.dataViews?.[0]?.metadata?.objects),'
run S162-auto-background-always-unset H14 src/visual.ts \
  'autoBgIsUnset: !backgroundOff && backgroundColorIsUnset(options.dataViews?.[0]?.metadata?.objects),' 'autoBgIsUnset: !backgroundOff || backgroundColorIsUnset(options.dataViews?.[0]?.metadata?.objects),'
# Fix round 8 gate follow-up: plots rank before headings (H4 fell 3 -> 0 at 480 x 360..380 under A5).
run S163-compact-fit-beats-scrolling-plots H4 src/multiplesRenderers.ts \
  'if (!scrolled.compact && (once.compact || (scrolled.heads ?? 0) >= (once.heads ?? 0))) return scrolled;' 'if (!scrolled.compact && ((scrolled.heads ?? 0) >= (once.heads ?? 0))) return scrolled;'
run S164-column-search-ignores-plots L1 src/multiplesRenderers.ts \
  'const p = tried.compact ? 0 : 1;' 'const p = 0;'
# desk10a (owner Desktop report on 59ae1bc, rule 2026-11-23): forced-mode text inks go through forcedInk.
run S165-text-ink-verbatim-under-forced-mode Z1 src/visual.ts \
  'if (!isDefault && !/^#[0-9a-f]{6}$/i.test(userHex)) return userHex;' 'if (!isDefault && this.forcedMode(codex)) return userHex;'
run S166-css-name-fx-result-guarded Z1 src/visual.ts \
  'if (!isDefault && !/^#[0-9a-f]{6}$/i.test(userHex)) return userHex;' 'if (!isDefault && userHex === "") return userHex;'
# desk15 (ruling 2026-11-24): forced-mode chrome goes through forcedChrome, explicit colours included.
run S167-chrome-verbatim-under-forced-mode Z2 src/visual.ts \
  'return keepName(userHex, forcedChrome(cssHex(userHex), modeTokenHex, codex, isDefault));' 'return !isDefault && this.forcedMode(codex) ? userHex : forcedChrome(userHex, modeTokenHex, codex, isDefault);'
# desk15 (ruling 2026-11-24): the panel net figure is text in the bar colour; forced modes keep its hue where it reads.
run S168-net-figure-in-bar-colour-under-forced-mode Z3 src/visual.ts \
  'if (set && this.codex && this.forcedMode(this.codex)) return this.netTextInk(c, this.codex, surface);' 'if (set && this.codex && this.forcedMode(this.codex)) return c;'
# desk19 (ruling): B2's restated net-figure check (fill off, forced Dark, #8aff2b) must see the verbatim figure too.
run S169-net-figure-verbatim-with-fill-off B2 src/visual.ts \
  'if (set && this.codex && this.forcedMode(this.codex)) return this.netTextInk(c, this.codex, surface);' 'if (set && this.codex && this.forcedMode(this.codex)) return c;'
# Harness self-check (fix round 2): a mutant that does not parse must be a HARNESS ERROR (the build fails), never a
# mutant the tests "caught". Not counted in the harness-error total above.
printf '\nconst broken: = 5;\n' >> src/visual.ts
if build; then echo "HARNESS-CHECK syntax mutant: BUILT, build.cjs passes a TypeScript syntax error"; fail=1
else echo "HARNESS-CHECK syntax mutant: HARNESS ERROR (build failed), as required"; fi
git checkout -- src/visual.ts
# Harness self-check (fix round 3): an anchor that matches 0 times must report a HARNESS ERROR (run in a subshell so it
# is not counted above).
zero=$(run SELFCHECK-zero-anchor G6 src/multiples.ts 'VW_NO_SUCH_ANCHOR_r3_9f2' 'x')
if echo "$zero" | grep -q "MUTATION SELFCHECK-zero-anchor: HARNESS ERROR (anchor did not match exactly once)" && echo "$zero" | grep -q "anchor matched 0 times"; then
  echo "HARNESS-CHECK zero-match anchor: HARNESS ERROR, as required"
else echo "HARNESS-CHECK zero-match anchor: NOT reported as a harness error: $zero"; fail=1; fi
# Harness self-checks (fix round 4, review 4 item 5): a type-only mutant (behaviour unchanged) and a type error that also
# changes behaviour (the G6 arithmetic) must each be a HARNESS ERROR (type error), never caught or survived. Run in
# subshells so they are not counted above.
t1=$(run SELFCHECK-type-only G6 src/multiples.ts 'value = partials ? roundPartials(partials) : exactSum(flat as number[]);' 'value = partials ? roundPartials(partials) as unknown as string : exactSum(flat as number[]);')
if echo "$t1" | grep -q "MUTATION SELFCHECK-type-only: HARNESS ERROR (type error: tsc --noEmit failed)"; then
  echo "HARNESS-CHECK type-only mutant: HARNESS ERROR (type error), as required"
else echo "HARNESS-CHECK type-only mutant: NOT reported as a type error: $t1"; fail=1; fi
t2=$(run SELFCHECK-type-and-behaviour G6 src/multiples.ts 'value = partials ? roundPartials(partials) : exactSum(flat as number[]);' 'value = partials ? partials.length as unknown as string : exactSum(flat as number[]);')
if echo "$t2" | grep -q "MUTATION SELFCHECK-type-and-behaviour: HARNESS ERROR (type error: tsc --noEmit failed)"; then
  echo "HARNESS-CHECK type-error-plus-behaviour mutant: HARNESS ERROR (type error), as required"
else echo "HARNESS-CHECK type-error-plus-behaviour mutant: NOT reported as a type error: $t2"; fail=1; fi
build || { echo "SM_MUTATIONS: final rebuild failed"; fail=1; }
[ -z "$(git status --porcelain -- src)" ] && echo "tree clean after mutations" || { echo "SM_MUTATIONS: src not clean"; fail=1; }
echo "SM_MUTATIONS harness errors: $harness"
# Exit 2 when any harness error occurred (README: 2 = a build or harness error), else 1 for a survivor, 0 all caught.
[ "$harness" -gt 0 ] && fail=2
echo "SM_MUTATIONS_EXIT $fail"
exit $fail
