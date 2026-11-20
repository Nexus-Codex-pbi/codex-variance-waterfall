#!/usr/bin/env python3
"""Small multiples 1 px ladders (fix round 8 A5, review 8): one pixel larger never shows less.

Review 8 found a card one pixel larger hiding panel headings (three panels x five drivers, Columns 3: Bars against
baseline 480 wide, 229 -> 230 high: wholly visible headings 3 -> 2; Vertical bridge 150 -> 151: 3 -> 1; Horizontal
ranked 350 high, 93 -> 94 wide: 2 -> 1). The column search ranked candidates by value labels only. Ladders, each
style, in Chrome WITH real scrollbars (no --hide-scrollbars), a fresh mount at every size:
  W  widths 90..1280 every 1 px at height 350
  H  heights 60..720 every 1 px at width 480
Five counts per render (all five dip counts are printed for information):
  plots     svg.wf-sm-plot drawn
  values    value labels drawn and wholly inside the viewport (the card) and the grid's scroll box
  names     step names served to drawn panels (as tests/sm_density.py counts them)
  headings  panel headings (.wf-sm-head) in the DOM and displayed
  visible   panel headings wholly inside the viewport and the scroll box
VERDICT (coordinator ruling A5, 2026-11-20, for the owner's review): an ORDER, not five bars. Along a ladder the
tuple (plots, visible, values, names) never falls lexicographically against the running maximum (a lower count may
fall only where a higher one rises), and `headings` (in the DOM) never falls on its own.
  python3 tests/sm_ladder.py [--quick] [--bundle PATH] [--ladders W,H] [--styles ...] [--json PATH] [--plant N]
Prints "SM_LADDER: N renders; order falls F; headings falls G; dips plots a values b names c headings d visible e"
and "SM_LADDER_EXIT n" (0 none, 1 a fall, 2 harness). --plant 1 removes every heading at every other size;
--plant 2 moves one wholly visible heading out of view at every other size (nothing above it rises): both must fail.
"""
import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

DRIVERS = ('Price', 'Volume', 'Mix', 'Freight', 'Rebates')
ROWS = [{'panel': p, 'category': c, 'start': s, 'variance': v}
        for p, s, steps in (('North', 1200, (180, -95, 42, -30, 66)), ('South', 940, (-60, 120, -15, 38, -22)),
                            ('West', 1510, (75, -140, 20, 55, -48)))
        for c, v in zip(DRIVERS, steps)]
STYLES = ('baselineBars', 'verticalBridge', 'horizontalRanked')
KEYS = ('plots', 'values', 'names', 'headings', 'visible')

COUNT_JS = """(plant) => {
  const root = document.querySelector('.wf-sm'); if (!root) return null;
  if (plant === 1) root.querySelectorAll('.wf-sm-head').forEach(t => t.remove());
  if (plant === 2) { const h = root.querySelector('.wf-sm-head'); if (h) h.style.transform = 'translateY(-100000px)'; }
  const shown = el => { for (let e = el; e && e !== root; e = e.parentElement) { if (getComputedStyle(e).display === 'none') return false; } return true; };
  const sc = root.querySelector('.wf-sm-scroll'); const v = sc ? sc.getBoundingClientRect() : null;
  const W = document.documentElement.clientWidth, H = document.documentElement.clientHeight;
  const whole = t => { const b = t.getBoundingClientRect(); if (b.width <= 0 || b.height <= 0) return false;
    if (b.left < -0.5 || b.top < -0.5 || b.right > W + 0.5 || b.bottom > H + 0.5) return false;
    return !v || (b.top >= v.top - 0.5 && b.bottom <= v.bottom + 0.5 && b.left >= v.left - 0.5 && b.right <= v.right + 0.5); };
  const values = Array.from(root.querySelectorAll('text.wf-sm-value')).filter(t => t.textContent.trim() && shown(t) && whole(t)).length;
  const panels = Array.from(root.querySelectorAll('.wf-sm-panel')).filter(p => p.querySelector('svg.wf-sm-plot'));
  const own = p => Array.from(p.querySelectorAll('text.wf-sm-name')).filter(t => t.textContent.trim() && shown(t)).length;
  const gutters = Array.from(root.querySelectorAll('.wf-sm-names')).map(c => ({top: c.getBoundingClientRect().top,
    n: Array.from(c.querySelectorAll('text.wf-sm-name')).filter(t => t.textContent.trim()).length}));
  let names = 0;
  panels.forEach(p => { const b = p.getBoundingClientRect(); let n = own(p);
    if (!n) n = Math.max(0, ...panels.filter(q => Math.abs(q.getBoundingClientRect().left - b.left) < 1).map(own));
    if (!n) n = Math.max(0, ...gutters.filter(g => Math.abs(g.top - b.top) < 1).map(g => g.n));
    names += n; });
  const heads = Array.from(root.querySelectorAll('.wf-sm-head')).filter(shown);
  return {plots: root.querySelectorAll('svg.wf-sm-plot').length, values, names, headings: heads.length,
          visible: heads.filter(whole).length, columns: getComputedStyle(root.querySelector('.wf-sm-grid') || root).gridTemplateColumns.split(' ').length};
}"""


def ladders(quick, which):
    step = 20 if quick else 1
    out = []
    for st in STYLES:
        if 'W' in which:
            out.append((f'W {st}', [(w, 350) for w in range(90, 1281, step)], st))
        if 'H' in which:
            out.append((f'H {st}', [(480, h) for h in range(60, 721, step)], st))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--plant', type=int, default=0)
    ap.add_argument('--bundle', default=str(render.OUT_ROOT / 'bundle' / 'visual.js'))
    ap.add_argument('--docmode', default=None)
    ap.add_argument('--ladders', default='W,H')
    ap.add_argument('--styles', default=','.join(STYLES))
    ap.add_argument('--json', default='')
    args = ap.parse_args()
    results, renders = {}, 0
    styles = args.styles.split(',')
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'],
                                   ignore_default_args=['--hide-scrollbars'])
            for name, sizes, st in [x for x in ladders(args.quick, args.ladders) if x[2] in styles]:
                ctx, page, errors = render.make_page(b, sizes[0][0], sizes[0][1], Path(args.bundle), args.docmode)
                series = []
                try:
                    for i, (w, h) in enumerate(sizes):
                        fixture = {'rows': ROWS, 'objects': {'smallMultiples': {'enabled': True, 'style': st, 'columns': 3}}}
                        cfg = render.mount_config(fixture, 'light', w, h, None)
                        page.set_viewport_size({'width': w, 'height': h})
                        page.evaluate("() => { const h = document.getElementById('host'); if (h) h.remove(); }")
                        page.evaluate('c => VW.mountVisual(c)', cfg)
                        page.evaluate('VW.settle()')
                        r = page.evaluate(COUNT_JS, args.plant if i % 2 == 1 else 0)
                        if r is None or errors:
                            raise RuntimeError(f'{name} {w}x{h}: no Small multiples layer or page errors {errors[:2]}')
                        renders += 1
                        series.append(((w, h), r))
                finally:
                    ctx.close()
                results[name] = series
            b.close()
    except Exception as error:
        print(f'SM_LADDER: HARNESS ERROR {type(error).__name__}: {error}')
        print('SM_LADDER_EXIT 2')
        sys.exit(2)
    dips = {k: [] for k in KEYS}
    for name, series in results.items():
        for key in KEYS:
            best, at = -1, None
            for size, r in series:
                if r[key] < best:
                    dips[key].append((name, at, best, size, r[key]))
                if r[key] > best:
                    best, at = r[key], size
    if args.json:
        Path(args.json).write_text(json.dumps({k: [[list(s), r] for s, r in v] for k, v in results.items()}))
    for key, ds in dips.items():
        firsts = {}
        for name, at, best, size, got in ds:
            firsts.setdefault(name, (at, best, size, got, 0))
            a = firsts[name]
            firsts[name] = a[:4] + (a[4] + 1,)
        for name, (at, best, size, got, n) in firsts.items():
            print(f'  DIP {key} {name}: {best} at {at[0]}x{at[1]} but {got} at {size[0]}x{size[1]} ({n} sizes below the running maximum)')
    ORDER = ('plots', 'visible', 'values', 'names')
    falls, hfalls = [], []
    for name, series in results.items():
        best, at, hbest, hat = None, None, -1, None
        for size, r in series:
            t = tuple(r[k] for k in ORDER)
            if best is not None and t < best:
                falls.append((name, at, best, size, t))
            if best is None or t > best:
                best, at = t, size
            if r['headings'] < hbest:
                hfalls.append((name, hat, hbest, size, r['headings']))
            if r['headings'] > hbest:
                hbest, hat = r['headings'], size
    for name, at, best, size, t in falls[:12]:
        print(f'  ORDER FALL {name}: (plots, visible, values, names) {best} at {at[0]}x{at[1]} but {t} at {size[0]}x{size[1]}')
    for name, at, best, size, got in hfalls[:6]:
        print(f'  HEADINGS FALL {name}: {best} at {at[0]}x{at[1]} but {got} at {size[0]}x{size[1]}')
    print(f'SM_LADDER: {renders} renders in {len(results)} ladders; order falls {len(falls)}; headings falls {len(hfalls)}; dips '
          + ' '.join(f'{k} {len(dips[k])}' for k in KEYS))
    rc = 1 if falls or hfalls else 0
    print(f'SM_LADDER_EXIT {rc}')
    sys.exit(rc)


if __name__ == '__main__':
    main()
