#!/usr/bin/env python3
"""Small multiples label density is monotonic (fix round 6, review 6 item 4): a larger card never shows fewer labels.

At dca1b5c the automatic column count followed the card's aspect only, so three panels growing from 250 to 300 px wide
went from one column to two and the narrower panels dropped their labels (Vertical bridge 17 value labels to 6,
Horizontal ranked 17 to 0). Sweeps, every style, three data sets (review 6's neg3, lease and shops9):
  width   200..1280 every 10 px at height 300
  height  200..1280 every 10 px at width 480
Two counts per render, each required to be non-decreasing along a sweep (checked against the running maximum, so a
dip anywhere below a larger size fails):
  values  value labels SHOWN: drawn (text.wf-sm-value with text, not display:none) and inside the grid's scroll box
          at its initial scroll position. A label in a row scrolled out of view is not shown: review 6's lease and
          shops9 "drops" (16 -> 12, 45 -> 27 drawn) were a 1-column grid that scrolls against a 2-column grid that
          shows more on screen (8 -> 12 and 5 -> 12 visible); its neg3 drops (6 -> 4 and 6 -> 0 visible, both
          scrolling) were real. Drawn counts are kept in --json as "drawn".
  names   step names SERVING each drawn panel: in its own names row, in its column's (aligned names drawn once under
          a column), or in the shared names column of its grid row (Horizontal ranked). A name drawn once for a column
          counts for every panel it serves, so de-duplicating names onto one row is not a loss; a panel left without
          names is.
  plots   (fix round 7, review 7 item 4) plots drawn (svg.wf-sm-plot): growing the card never removes a plot (Bars
          against baseline at 480 wide drew 3/3/3/0/3 plots at heights 350..400).
  python3 tests/sm_density.py [--quick] [--bundle PATH] [--docmode standards|quirks]
Prints "SM_DENSITY: N renders; values dips D1; names dips D2" and "SM_DENSITY_EXIT n" (0 none, 1 a dip, 2 harness).
A planted control (--plant) removes every value label, step name and plot at every other size of a sweep and must
report dips in all three counts.
"""
import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402


def P(panel, start, steps):
    return [{'panel': panel, 'category': c, 'start': start, 'variance': v} for c, v in steps]


def d_lease():
    st = (('Rent', 18.5), ('Rates', -6.25), ('Fitout', 3.75), ('Service', -2.5), ('Parking', 1.25), ('Signage', -0.75), ('Review', None))
    return P('Leeds', 1000, st) + P('Hull', 1013.25, st)


def d_neg3():
    return (P('Q1', -2400, (('Ops', 3100), ('Tax', -650), ('FX', 0), ('Misc', 75)))
            + P('Q2', -150, (('Ops', -900), ('Tax', 1220), ('FX', -15), ('Misc', None)))
            + P('Q3', 610, (('Ops', -1300), ('Tax', 40), ('FX', 22), ('Misc', -4))))


def d_shops9():
    out = []
    for i in range(9):
        s = 300 * (3 ** (i % 4)) + 17 * i
        out += P(f'Outlet {chr(65 + i)}', s, (('Walk-in', s * 0.08), ('Online', -s * 0.03), ('Returns', -s * 0.011)))
    return out


SETS = {'neg3': (d_neg3(), {'variance': '#,0.0;(#,0.0)', 'startValue': '#,0.0;(#,0.0)'}),
        'lease': (d_lease(), {'variance': '$#,0.00', 'startValue': '$#,0.00'}),
        'shops9': (d_shops9(), None)}
STYLES = ('baselineBars', 'verticalBridge', 'horizontalRanked')

# Registered, OPEN (README fix round 6): Bars against baseline, neg3 data, 480 px wide. At 260-350 px high the grid
# scrolls by whole rows (each plot near the box height, bars >= 16 px); at 360-390 px the 2 x 2 grid fits at a
# smaller plot height where the tallest bar is under 16 px, so item 2's rule draws it compact (dca1b5c drew ~7.5 px
# slivers there). Resolving it needs the compact threshold to prefer a scrolling grid at a sliver-free plot height.
# Each registered dip is printed and counted; any dip outside this list fails the sweep.
# Fix round 7 (review 7 item 4): RESOLVED. A layout that scrolls with plots now beats one that fits with none (the
# grid is laid out again as scrolling rows of plots tall enough for 16 px bars), and plots drawn are swept too: growing
# the card in either direction never removes a plot. No dip is registered.
KNOWN = set()

COUNT_JS = """(plant) => {
  const root = document.querySelector('.wf-sm'); if (!root) return null;
  const shown = el => { for (let e = el; e && e !== root; e = e.parentElement) { if (getComputedStyle(e).display === 'none') return false; } return true; };
  if (plant) root.querySelectorAll('text.wf-sm-value, text.wf-sm-name, svg.wf-sm-plot').forEach(t => t.remove());
  const sc = root.querySelector('.wf-sm-scroll'); const v = sc ? sc.getBoundingClientRect() : null;
  const inBox = t => { if (!v) return true; const b = t.getBoundingClientRect(); return b.top >= v.top - 0.5 && b.bottom <= v.bottom + 0.5; };
  const all = Array.from(root.querySelectorAll('text.wf-sm-value')).filter(t => t.textContent.trim() && shown(t));
  const values = all.filter(inBox).length;
  const drawn = all.length;
  const panels = Array.from(root.querySelectorAll('.wf-sm-panel')).filter(p => p.querySelector('svg.wf-sm-plot'));
  const own = p => Array.from(p.querySelectorAll('text.wf-sm-name')).filter(t => t.textContent.trim() && shown(t)).length;
  const gutters = Array.from(root.querySelectorAll('.wf-sm-names')).map(c => ({top: c.getBoundingClientRect().top,
    n: Array.from(c.querySelectorAll('text.wf-sm-name')).filter(t => t.textContent.trim()).length}));
  let names = 0;
  panels.forEach(p => {
    const b = p.getBoundingClientRect(); let n = own(p);
    if (!n) n = Math.max(0, ...panels.filter(q => Math.abs(q.getBoundingClientRect().left - b.left) < 1).map(own));
    if (!n) n = Math.max(0, ...gutters.filter(g => Math.abs(g.top - b.top) < 1).map(g => g.n));
    names += n;
  });
  const heads = Array.from(root.querySelectorAll('.wf-sm-head')).filter(h => { const r = h.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && (!v || (r.top >= v.top - 0.5 && r.bottom <= v.bottom + 0.5)); }).length;
  return {values, drawn, names, heads, panels: panels.length, plots: root.querySelectorAll('svg.wf-sm-plot').length, scrolls: !!(sc && sc.scrollHeight > sc.clientHeight + 0.5), columns: getComputedStyle(root.querySelector('.wf-sm-grid') || root).gridTemplateColumns.split(' ').length};
}"""


def sweeps(quick):
    step = 40 if quick else 10
    out = []
    for dn in SETS:
        for st in STYLES:
            out.append((f'W {dn} {st}', [(w, 300) for w in range(200, 1281, step)], dn, st))
            out.append((f'H {dn} {st}', [(480, h) for h in range(200, 1281, step)], dn, st))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--plant', action='store_true')
    ap.add_argument('--bundle', default=str(render.OUT_ROOT / 'bundle' / 'visual.js'))
    ap.add_argument('--docmode', default=None)
    ap.add_argument('--json', default='')
    ap.add_argument('--sweeps', default='', help='only sweeps whose name contains one of these comma-separated strings')
    args = ap.parse_args()
    results = {}
    renders = 0
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
            only = [x for x in args.sweeps.split(',') if x]
            for name, sizes, dn, st in [sw for sw in sweeps(args.quick) if not only or any(x in sw[0] for x in only)]:
                rows, fmt = SETS[dn]
                series = []
                for i, (w, h) in enumerate(sizes):
                    fixture = {'rows': rows, 'objects': {'smallMultiples': {'enabled': True, 'style': st}}}
                    if fmt:
                        fixture['formats'] = fmt
                    cfg = render.mount_config(fixture, 'light', w, h, None)
                    ctx, page, errors = render.make_page(b, w, h, Path(args.bundle), args.docmode)
                    try:
                        page.evaluate('c => VW.mountVisual(c)', cfg)
                        page.evaluate('VW.settle()')
                        r = page.evaluate(COUNT_JS, bool(args.plant and i % 2 == 1))
                    finally:
                        ctx.close()
                    if r is None or errors:
                        raise RuntimeError(f'{name} {w}x{h}: no Small multiples layer or page errors {errors[:2]}')
                    renders += 1
                    series.append(((w, h), r))
                results[name] = series
            b.close()
    except Exception as error:
        print(f'SM_DENSITY: HARNESS ERROR {type(error).__name__}: {error}')
        print('SM_DENSITY_EXIT 2')
        sys.exit(2)
    dips = {'values': [], 'names': [], 'plots': []}
    known = []
    trades = []
    for name, series in results.items():
        for key in dips:
            best, at, best_r = -1, None, None
            for size, r in series:
                if r[key] < best:
                    # Fix round 8 (ruling A5): a larger card never shows less in the order plots, whole headings in
                    # view, value labels, step names. A values or names dip is the ruling's cost only where the larger
                    # card shows strictly more of a higher count, (plots, headings), than the size the best was at.
                    if key != 'plots' and (r['plots'], r['heads']) > (best_r['plots'], best_r['heads']):
                        trades.append((key, name, at, best, size, r[key], (best_r['plots'], best_r['heads']), (r['plots'], r['heads'])))
                    else:
                        (known if (name, tuple(size)) in KNOWN else dips[key]).append((key, name, at, best, size, r[key]))
                if r[key] > best:
                    best, at, best_r = r[key], size, r
    if args.json:
        Path(args.json).write_text(json.dumps({k: [[list(s), r] for s, r in v] for k, v in results.items()}))
    for key, ds in dips.items():
        for _k, name, at, best, size, got in ds[:10]:
            print(f'  DIP {key} {name}: {best} at {at[0]}x{at[1]} but {got} at {size[0]}x{size[1]}')
    for key, name, at, best, size, got in known:
        print(f'  REGISTERED OPEN DIP {key} {name}: {best} at {at[0]}x{at[1]} but {got} at {size[0]}x{size[1]}')
    for key, name, at, best, size, got, was, now in trades:
        print(f'  A5 TRADE {key} {name}: {best} at {at[0]}x{at[1]} but {got} at {size[0]}x{size[1]}; (plots, headings) {was} -> {now}')
    print(f'SM_DENSITY: {renders} renders in {len(results)} sweeps; values dips {len(dips["values"])}; names dips {len(dips["names"])}; plots dips {len(dips["plots"])}; '
          f'registered open dips {len(known)}; A5 trades {len(trades)}')
    rc = 1 if dips['values'] or dips['names'] or dips['plots'] else 0
    print(f'SM_DENSITY_EXIT {rc}')
    sys.exit(rc)


if __name__ == '__main__':
    main()
