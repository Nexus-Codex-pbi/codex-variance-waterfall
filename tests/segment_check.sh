#!/usr/bin/env bash
# metadata.segment disclosure (the ONE intended single-chart difference). Renders tests/fixtures_segment.json
# (every case carries metadata.segment) from the current source and checks, case by case:
#   1. it DIFFERS from tests/segment_baseline (main, before the disclosure) - the expected-difference list
#      is every case in tests/segment_expected.json, nothing else may be listed there;
#   2. its DOM carries the disclosure ("Partial data:") and, where an end total is drawn, "(partial)";
#   3. when tests/segment_after exists, it is IDENTICAL to it (the disclosure's own baseline).
# Usage: bash tests/segment_check.sh [--record]   (--record writes tests/segment_after once; refuses to
# overwrite an existing one). Exit 1 on any failed check, 2 on a build or harness error.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export VW_OUT="${VW_OUT:-/tmp/vw-multiples-harness}"
node "$HERE/build.cjs" > "$VW_OUT/build.log" 2>&1 || { cat "$VW_OUT/build.log"; echo "SEGMENT: build failed"; exit 2; }
OUT="$VW_OUT/segment-run"
rm -rf "$OUT"
python3 "$HERE/render.py" --out "$OUT" --fixture-file fixtures_segment.json > "$VW_OUT/segment-run.log" 2>&1 \
  || { cat "$VW_OUT/segment-run.log"; echo "SEGMENT: render harness failed"; exit 2; }
if [ "${1:-}" = "--record" ]; then
  [ -e "$HERE/segment_after" ] && { echo "SEGMENT: tests/segment_after exists; refusing to overwrite"; exit 2; }
  mkdir -p "$HERE/segment_after" && cp -r "$OUT/dom" "$OUT/png" "$HERE/segment_after/"
  python3 "$HERE/make_manifest.py" "$HERE/segment_after" true segment-after-disclosure
fi
python3 - "$HERE" "$OUT" <<'PY'
import json, sys
from pathlib import Path
here, run = Path(sys.argv[1]), Path(sys.argv[2])
before = here / 'segment_baseline'
after = here / 'segment_after'
expected = json.loads((here / 'segment_expected.json').read_text())
names = sorted(p.stem for p in (before / 'dom').glob('*.txt'))
results = {r['case']: r for r in json.loads((run / 'results.json').read_text())}
if not names or sorted(results) != names:
    print(f'SEGMENT: HARNESS ERROR {len(names)} baseline cases vs {len(results)} rendered'); sys.exit(2)
if sorted(expected['differ']) != names:
    print('SEGMENT: expected-difference list does not name exactly the segment cases'); sys.exit(1)
fail = 0
differ = same_after = disclosed = 0
for n in names:
    dom = (run / 'dom' / f'{n}.txt').read_text()
    r = results[n]
    if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed') or r['started'] != r['finished']:
        print('  FINDING', n); fail = 1
    if dom != (before / 'dom' / f'{n}.txt').read_text(): differ += 1
    else: print('  SAME AS BEFORE (disclosure missing)', n); fail = 1
    ok = 'Partial data:' in dom and (n.startswith('segment-noend') or '(partial)' in dom)
    if ok: disclosed += 1
    else: print('  NO DISCLOSURE', n); fail = 1
    if after.exists():
        if dom == (after / 'dom' / f'{n}.txt').read_text(): same_after += 1
        else: print('  DIFFERS FROM segment_after', n); fail = 1
print(f'SEGMENT: {differ}/{len(names)} differ from main (expected {len(expected["differ"])}); '
      f'{disclosed}/{len(names)} carry the disclosure; '
      + (f'{same_after}/{len(names)} identical to segment_after' if after.exists() else 'segment_after not recorded'))
sys.exit(fail)
PY
