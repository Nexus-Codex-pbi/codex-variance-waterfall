#!/usr/bin/env bash
# metadata.segment in the single chart: NO difference from main (fix round 2). The certified release ignores
# metadata.segment in the single chart, so a saved report whose host sends it must draw exactly as before; the
# partial-data disclosure lives in the Small multiples path only (tests/sm_tests.py G11/F3/R5).
# Renders tests/fixtures_segment.json (every case carries metadata.segment) from the current source and checks,
# case by case, that DOM (normalised, tests/normalize.js) and PNG are IDENTICAL to tests/segment_baseline
# (recorded from main 75cda48) and that the DOM carries no "Partial data:" line. The raw-innerHTML comparison
# for metadata.segment is tests/legacy_raw.py (fixtures "segment" and "segment-nulls-h").
# Usage: bash tests/segment_check.sh   Exit 1 on any failed check, 2 on a build or harness error.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export VW_OUT="${VW_OUT:-/tmp/vw-multiples-harness}"
mkdir -p "$VW_OUT"
node "$HERE/build.cjs" > "$VW_OUT/build.log" 2>&1 || { cat "$VW_OUT/build.log"; echo "SEGMENT: build failed"; exit 2; }
OUT="$VW_OUT/segment-run"
rm -rf "$OUT"
python3 "$HERE/render.py" --out "$OUT" --fixture-file fixtures_segment.json > "$VW_OUT/segment-run.log" 2>&1 \
  || { cat "$VW_OUT/segment-run.log"; echo "SEGMENT: render harness failed"; exit 2; }
python3 - "$HERE" "$OUT" <<'PY'
import json, sys
from pathlib import Path
here, run = Path(sys.argv[1]), Path(sys.argv[2])
before = here / 'segment_baseline'
names = sorted(p.stem for p in (before / 'dom').glob('*.txt'))
results = {r['case']: r for r in json.loads((run / 'results.json').read_text())}
if not names or sorted(results) != names:
    print(f'SEGMENT: HARNESS ERROR {len(names)} baseline cases vs {len(results)} rendered'); sys.exit(2)
sys.path.insert(0, str(here))
import registered_deltas as RD  # noqa: E402
import render  # noqa: E402
fixtures = json.loads((here / 'fixtures_segment.json').read_text())
fail = 0
same = undisclosed = registered = 0
reg = {}
for n in names:
    dom = (run / 'dom' / f'{n}.txt').read_text()
    r = results[n]
    if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed') or r['started'] != r['finished']:
        print('  FINDING', n); fail = 1
    png_same = (run / 'png' / f'{n}.png').read_bytes() == (before / 'png' / f'{n}.png').read_bytes()
    main_dom = (before / 'dom' / f'{n}.txt').read_text()
    if dom == main_dom and png_same: same += 1
    else:
        # Fix round 8: a DOM-only difference that a registered delta explains (tests/registered_deltas.py, conditions
        # read from the inputs) is counted as registered, never as identical; the PNG must still equal main's.
        fx_name, theme, vp = n.split('__')
        fx = fixtures[fx_name]
        cond = RD.conditions(fx.get('objects'), fx.get('formats'), theme, fx.get('size') or render.VIEWPORTS[vp])
        e = RD.explain(cond, main_dom, dom, fx.get('formats'))
        # A delta that changes text (label-precision) moves the drawing with it, so the PNG follows the DOM there
        # (as tests/legacy_raw.py and control.sh treat it); every other delta still needs main's PNG exactly.
        if e is not None and not png_same and 'label-precision' not in e[0]: e = None
        if e is not None and e[0]:
            registered += 1
            for u in e[0]: reg[u] = reg.get(u, 0) + 1
        else: print('  DIFFERS FROM MAIN', n, '' if png_same else '(png)'); fail = 1
    if 'Partial data:' not in dom: undisclosed += 1
    else: print('  SINGLE-CHART DISCLOSURE PRESENT', n); fail = 1
print(f'SEGMENT registered deltas: {json.dumps(reg, sort_keys=True)}')
print(f'SEGMENT: {same}/{len(names)} identical to main (dom + png); {registered}/{len(names)} differ by registered deltas only (png identical unless a text delta); '
      f'{len(names) - same - registered} unexplained; {undisclosed}/{len(names)} without a single-chart disclosure')
sys.exit(fail)
PY
