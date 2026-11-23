#!/usr/bin/env bash
# THE CONTROL. Rebuild from the current source, render the legacy cases (tests/fixtures.json x light/dark
# x narrow/wide + high contrast wide) once per variant and diff each against tests/baselines (DOM, and PNG
# when manifest.json says the PNGs are control). No fixture binds the Panel role.
#   absent   no smallMultiples object (every saved report from before Small multiples)
#   disabled smallMultiples.enabled = false
#   bogus    smallMultiples.enabled = "bogus"   (invalid persisted value must fall back to off)
#   hidden   enabled = false with EVERY hidden Small multiples setting at a non-default value
#   positive waterfallSettings.barWidth = 0.55 (POSITIVE CONTROL: must DIFFER, proves the diff can see a
#            formatting-object change; used by tests/mutation_check.sh, never part of the default run)
# Prints "CONTROL <variant>: N/M identical" and, on the default run, the pane check (tests/pane_check.py:
# formatting models vs main's, Small multiples card excluded) and the raw legacy check (tests/legacy_raw.py:
# raw innerHTML, PNG, receipts and pane vs main's bundle, including metadata.segment fixtures). Exits 1 on any difference, 2 on a build
# or harness error (a harness error is never reported as "identical").
# Usage: bash tests/control.sh [variant ...]   (default: absent disabled bogus hidden)
set -u
# Every exit (pass, a difference, a build or harness error) prints its code: the README's pass line is CONTROL_EXIT 0.
trap 'echo "CONTROL_EXIT $?"' EXIT
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export VW_OUT="${VW_OUT:-/tmp/vw-multiples-harness}"
mkdir -p "$VW_OUT"
VARIANTS=("$@"); [ ${#VARIANTS[@]} -eq 0 ] && VARIANTS=(absent disabled bogus hidden)
node "$HERE/build.cjs" > "$VW_OUT/build.log" 2>&1 || { cat "$VW_OUT/build.log"; echo "CONTROL: build failed"; exit 2; }
# Fix round 2: the harness build emits through type errors, so the control typechecks the source itself.
( cd "$HERE/.." && npx tsc --noEmit -p tsconfig.json ) > "$VW_OUT/tsc.log" 2>&1 || { cat "$VW_OUT/tsc.log"; echo "CONTROL: tsc --noEmit failed"; exit 2; }
echo "CONTROL tsc --noEmit: rc 0"
echo "CONTROL source: $(git -C "$HERE/.." rev-parse --short HEAD) worktree-dirty-src=$( [ -n "$(git -C "$HERE/.." status --porcelain -- src capabilities.json style)" ] && echo yes || echo no)"
status=0
for v in "${VARIANTS[@]}"; do
  case "$v" in
    absent)   overlay='{}' ;;
    disabled) overlay='{"smallMultiples":{"enabled":false}}' ;;
    bogus)    overlay='{"smallMultiples":{"enabled":"bogus"}}' ;;
    hidden)   overlay='{"smallMultiples":{"enabled":false,"style":"baselineBars","columns":5,"maxPanels":3,"independentScales":true,"panelSort":"alphabetical","panelOverflow":"sumOther"}}' ;;
    positive) overlay='{"waterfallSettings":{"barWidth":0.55}}' ;;
    *) echo "unknown variant $v"; exit 2 ;;
  esac
  rm -rf "$VW_OUT/control-$v"
  python3 "$HERE/render.py" --out "$VW_OUT/control-$v" --overlay "$overlay" > "$VW_OUT/control-$v.log" 2>&1 \
    || { cat "$VW_OUT/control-$v.log"; echo "CONTROL $v: render harness failed"; exit 2; }
  python3 - "$HERE/baselines" "$VW_OUT/control-$v" "$v" <<'PY'
import json, sys
from pathlib import Path
base, run, variant = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(base.parent))
import registered_deltas as RD  # fix round 8: the registered certified-behaviour deltas
import render
fixtures = render.load_fixtures()
manifest = json.loads((base / 'manifest.json').read_text())
png_control = manifest.get('pngsAreControl', False)
names = sorted(p.stem for p in (base / 'dom').glob('*.txt'))
if not names or sorted(manifest['cases']) != names:
    print(f'CONTROL {variant}: HARNESS ERROR baseline has {len(names)} dom files, manifest lists {len(manifest["cases"])}')
    sys.exit(2)
results = {r['case']: r for r in json.loads((run / 'results.json').read_text())}
missing = [n for n in names if n not in results]
if missing:
    print(f'CONTROL {variant}: HARNESS ERROR {len(missing)} baseline cases were not rendered, e.g. {missing[:3]}')
    sys.exit(2)
identical, different, findings = 0, [], []
registered, reg_nodes, fits = {}, 0, []
browser = {}   # pre-cert round 2026-11-23: RD.KNOWN_BROWSER_CLASSES (baselines recorded on Chrome 152), branch side only
for n in names:
    a = (base / 'dom' / f'{n}.txt')
    b = (run / 'dom' / f'{n}.txt')
    b_text = b.read_text() if b.exists() else None
    if b_text is not None:
        b_text, k = RD.chrome_color_mix(b_text)
        if k:
            browser['chrome-color-mix-serialisation'] = browser.get('chrome-color-mix-serialisation', 0) + 1
    dom_same = b_text is not None and a.read_text() == b_text
    ok = dom_same
    if ok and png_control:
        pa, pb = base / 'png' / f'{n}.png', run / 'png' / f'{n}.png'
        ok = pb.exists() and pa.read_bytes() == pb.read_bytes()
    if not dom_same and b_text is not None:
        fx, theme, vp = n.split('__')
        f = fixtures.get(fx, {})
        cond = RD.conditions(f.get('objects'), f.get('formats'), theme, render.VIEWPORTS[vp])
        e = RD.explain(cond, a.read_text(), b_text, f.get('formats'))
        if e is not None:
            for u in e[0]:
                registered[u] = registered.get(u, 0) + 1
            reg_nodes += e[1]
            if e[2]:
                fits.append((n, e[2]))
            ok = True   # differs from the baseline only by registered deltas (the png follows the dom)
    r = results.get(n, {})
    if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed'):
        findings.append(n)
    if ok: identical += 1
    else: different.append(n)
print(f'CONTROL {variant}: {identical}/{len(names)} identical up to the registered deltas (png compared: {png_control}; render findings: {len(findings)})')
print(f'CONTROL {variant} registered deltas (renders): {json.dumps(registered, sort_keys=True)}; grouping text nodes {reg_nodes}')
print(f'CONTROL {variant} known browser classes (renders, class d): {json.dumps(browser, sort_keys=True)}')
for k, fdet in fits[:10]: print(f'CONTROL {variant} fit change {k} {fdet}')
for n in different[:40]: print('  DIFFERS', n)
for n in findings: print('  FINDING', n)
sys.exit(0 if not different and not findings else 1)
PY
  rc=$?
  [ $rc -eq 2 ] && exit 2
  [ $rc -ne 0 ] && status=1
done
# Format pane vs main (default run only; the positive control is about rendering)
if [ "$#" -eq 0 ]; then
  python3 "$HERE/pane_check.py"; rc=$?
  [ $rc -eq 2 ] && exit 2
  [ $rc -ne 0 ] && status=1
  # Raw innerHTML + PNG + receipts + pane vs main's live bundle, incl. metadata.segment (fix round 2)
  python3 "$HERE/legacy_raw.py" > "$VW_OUT/legacy-raw.log" 2>&1; rc=$?
  grep -E '^LEGACY_RAW|^  DIFF' "$VW_OUT/legacy-raw.log" | head -40
  [ $rc -eq 2 ] && exit 2
  [ $rc -ne 0 ] && status=1
fi
exit $status
