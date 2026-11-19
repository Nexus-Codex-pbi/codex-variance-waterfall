#!/usr/bin/env python3
"""Real scrollbars (fix round 6, review 6 item 1). Chrome WITHOUT --hide-scrollbars, so an overflow paints a real 15 px
scrollbar as it does on a customer's screen. At dca1b5c (and in the shipped 1.0.0.19) the root svg was display:inline:
in a standards-mode document the line box under it made the host 4 px taller than its box (scrollHeight 84 >
clientHeight 80 at 120 x 80) and every card scrolled.

For every case: on the host element (options.element) and every ancestor up to html, scrollWidth <= clientWidth and
scrollHeight <= clientHeight; inside the host no element scrolls or paints a scrollbar except the Small multiples grid's
.wf-sm-scroll. Matrix: 21 sizes from 120x80 to 1280x720 x both document modes x content padding 0/16/32 x five
variants (single chart plain, single chart with title and axis titles, Small multiples Bars against baseline, Vertical
bridge and Horizontal ranked).
Fix round 7 (review 7 item 3): the Small multiples scroller's scrollWidth <= clientWidth (it scrolls vertically only; a
vertical scrollbar narrows its box) and every text in a panel lies inside the panel's box (1 px tolerance); planted:
the first panel made 200 px wider than the scroller's client width (content wider than its box: S137's defect) and
the first visible panel text (svg text or title) moved 400 px right, out of its panel (Small multiples variants). (A first plant that only widened a plot's svg
was caught in 2 of 12: the panel clips the svg and its texts did not move.)
Planted controls (each must be reported, or the check is blind): a 4000 px child in the host, a 4000 px child in
body, an inner element made to scroll, and the root svg put back to display:inline (the regression itself; standards
mode only, where it bites).
  python3 tests/scroll_check.py [--bundle PATH] [--quick]
Prints "SCROLL_CHECK: N/M cases clean; planted caught K/P" and "SCROLL_CHECK_EXIT n" (0 clean and every plant caught,
1 an overflow or a missed plant, 2 harness error).
"""
import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

SIZES = [(120, 80), (140, 100), (160, 90), (180, 120), (200, 150), (220, 160), (250, 180), (280, 190), (300, 200),
         (320, 240), (360, 520), (400, 300), (480, 260), (520, 400), (640, 360), (700, 400), (800, 450), (1024, 560),
         (1100, 300), (1200, 680), (1280, 720)]
SINGLE = [{'category': c, 'start': 5000, 'variance': v} for c, v in
          (('Gross margin', 742.5), ('Headcount', -310.25), ('Leases', 18), ('Hedging', -96.75), ('Cloud', 205), ('Travel', None))]


def P(panel, start, steps):
    return [{'panel': panel, 'category': c, 'start': start, 'variance': v} for c, v in steps]


NEG3 = (P('Q1', -2400, (('Ops', 3100), ('Tax', -650), ('FX', 0), ('Misc', 75))) + P('Q2', -150, (('Ops', -900), ('Tax', 1220), ('FX', -15), ('Misc', None)))
        + P('Q3', 610, (('Ops', -1300), ('Tax', 40), ('FX', 22), ('Misc', -4))))
SHOPS9 = [r for i in range(9) for r in P(f'Outlet {chr(65 + i)}', 300 * (3 ** (i % 4)) + 17 * i,
                                          (('Walk-in', (300 * (3 ** (i % 4)) + 17 * i) * 0.08), ('Online', -(300 * (3 ** (i % 4)) + 17 * i) * 0.03)))]
LEASE = [r for p, s in (('Leeds', 1000), ('Hull', 1013.25)) for r in P(p, s, (('Rent', 18.5), ('Rates', -6.25), ('Fitout', 3.75), ('Review', None)))]
VARIANTS = {
    'single': (SINGLE, {}),
    'single-titled': (SINGLE, {'titleSettings': {'showTitle': True, 'titleText': 'Revenue bridge FY25'},
                               'axisSettings': {'showAxisTitles': True, 'xAxisTitle': 'Driver', 'yAxisTitle': 'Revenue'}}),
    'sm-baseline': (NEG3, {'smallMultiples': {'enabled': True, 'style': 'baselineBars'}}),
    'sm-vertical': (SHOPS9, {'smallMultiples': {'enabled': True, 'style': 'verticalBridge'}}),
    'sm-horizontal': (LEASE, {'smallMultiples': {'enabled': True, 'style': 'horizontalRanked'}}),
}

CHECK_JS = """(plant) => {
  const host = VW.instances.host.root;
  if (plant === 'host') { const d = document.createElement('div'); d.style.cssText = 'width:4000px;height:10px'; host.appendChild(d); }
  if (plant === 'body') { const d = document.createElement('div'); d.style.cssText = 'width:4000px;height:4000px'; document.body.appendChild(d); }
  if (plant === 'inner') { const t = host.querySelector('svg') || host; const d = document.createElement('div');
    d.style.cssText = 'position:absolute;left:0;top:0;width:40px;height:40px;overflow:auto'; d.appendChild(Object.assign(document.createElement('div'), {style: 'width:400px;height:400px'}));
    host.appendChild(d); }
  if (plant === 'wide') { const p = host.querySelector('.wf-sm-panel'), g = host.querySelector('.wf-sm-scroll');
    if (p && g) { p.style.width = (g.clientWidth + 200) + 'px'; p.style.maxWidth = 'none'; } }
  if (plant === 'outside') { const t = Array.from(host.querySelectorAll('.wf-sm-panel text, .wf-sm-panel .wf-sm-title'))
      .find(e => e.getBoundingClientRect().width >= 0.5 && (e.textContent || '').trim());
    if (t instanceof SVGElement) t.setAttribute('transform', 'translate(400,0)'); else if (t) t.style.transform = 'translateX(400px)'; }
  if (plant === 'inline') { const s = document.createElement('style'); s.textContent = 'svg.variance-waterfall{display:inline !important}'; document.head.appendChild(s); }
  host.getBoundingClientRect();
  const over = [];
  for (let e = host; e; e = e.parentElement) {
    if (e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight) over.push([e.id || e.tagName, e.scrollWidth, e.clientWidth, e.scrollHeight, e.clientHeight]);
  }
  const inner = [];
  host.querySelectorAll('*').forEach(e => { if (!(e instanceof HTMLElement)) return; const cs = getComputedStyle(e);
    const can = /(auto|scroll)/.test(cs.overflowX + ' ' + cs.overflowY);
    const overflows = e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight;
    const bar = (e.offsetWidth - e.clientWidth - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth)) > 0.5
      || (e.offsetHeight - e.clientHeight - parseFloat(cs.borderTopWidth) - parseFloat(cs.borderBottomWidth)) > 0.5;
    if (((can && overflows) || bar) && !e.classList.contains('wf-sm-scroll')) inner.push([e.className || e.tagName, e.scrollWidth, e.clientWidth, e.scrollHeight, e.clientHeight, bar]); });
  const sm = host.querySelector('.wf-sm-scroll');
  // Fix round 7 (review 7 item 3): the grid's scroller scrolls only vertically, so its content must fit its client
  // width (a vertical scrollbar takes its width from the box), and every text stays inside its own panel.
  const sideways = sm && sm.scrollWidth > sm.clientWidth ? [[sm.scrollWidth, sm.clientWidth]] : [];
  const outside = [];
  host.querySelectorAll('.wf-sm-panel').forEach(panel => { const pr = panel.getBoundingClientRect();
    panel.querySelectorAll('text, .wf-sm-title, .wf-sm-sub-line, .wf-sm-foot, .wf-sm-net').forEach(t => { if (t.closest('title')) return;
      const r = t.getBoundingClientRect(); if (r.width < 0.5 || !(t.textContent || '').trim()) return;
      if (r.left < pr.left - 1 || r.right > pr.right + 1) outside.push([(t.textContent || '').slice(0, 24), Math.round(r.left - pr.left), Math.round(r.right - pr.right)]); }); });
  return {over, inner, sideways, outside, compat: document.compatMode, smScrolls: !!(sm && sm.scrollHeight > sm.clientHeight)};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', default=str(render.OUT_ROOT / 'bundle' / 'visual.js'))
    ap.add_argument('--quick', action='store_true')
    args = ap.parse_args()
    bundle = Path(args.bundle)
    sizes = SIZES[::5] if args.quick else SIZES
    real, plants = {}, {}
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'], ignore_default_args=['--hide-scrollbars'])
            for vname, (rows, objs) in VARIANTS.items():
                for (w, h) in sizes:
                    for pad in (0, 16, 32):
                        for mode in ('quirks', 'standards'):
                            todo = [None]
                            if (w, h) in ((300, 200), (1280, 720)) and pad == 16:
                                todo += ['host', 'body', 'inner'] + (['inline'] if mode == 'standards' else []) + (['wide', 'outside'] if vname.startswith('sm-') else [])
                            for plant in todo:
                                o = json.loads(json.dumps(objs))
                                o['contentPadding'] = {'top': pad, 'right': pad, 'bottom': pad, 'left': pad}
                                cfg = render.mount_config({'rows': rows, 'objects': o}, 'light', w, h, None)
                                ctx, page, errors = render.make_page(b, w, h, bundle, mode)
                                try:
                                    page.evaluate('c => VW.mountVisual(c)', cfg)
                                    page.evaluate('VW.settle()')
                                    r = page.evaluate(CHECK_JS, plant)
                                finally:
                                    ctx.close()
                                if errors:
                                    raise RuntimeError(f'page errors {vname} {w}x{h}: {errors[:2]}')
                                if r['compat'] != ('CSS1Compat' if mode == 'standards' else 'BackCompat'):
                                    raise RuntimeError(f'document mode {r["compat"]} for {mode}')
                                key = f'{vname}__{w}x{h}__p{pad}__{mode}'
                                if plant:
                                    plants[key + f'__PLANT-{plant}'] = bool(r['over'] or r['inner'] or r['sideways'] or r['outside'])
                                else:
                                    real[key] = r
            b.close()
    except Exception as error:
        print(f'SCROLL_CHECK: HARNESS ERROR {type(error).__name__}: {error}')
        print('SCROLL_CHECK_EXIT 2')
        sys.exit(2)
    bad = {k: v for k, v in real.items() if v['over'] or v['inner'] or v['sideways'] or v['outside']}
    sm_scrolled = sum(1 for v in real.values() if v['smScrolls'])
    for k, v in list(bad.items())[:12]:
        print(f'  OVERFLOW {k} {json.dumps(v["over"][:2] + v["inner"][:2] + v["sideways"] + v["outside"][:2])[:200]}')
    for k, caught in plants.items():
        if not caught:
            print(f'  PLANT MISSED {k}')
    print(f'SCROLL_CHECK: {len(real) - len(bad)}/{len(real)} cases clean (standards {sum(1 for k in real if k.endswith("standards") and k not in bad)}/'
          f'{sum(1 for k in real if k.endswith("standards"))}, quirks {sum(1 for k in real if k.endswith("quirks") and k not in bad)}/'
          f'{sum(1 for k in real if k.endswith("quirks"))}); the grid\'s own scroller in use in {sm_scrolled}; planted caught {sum(plants.values())}/{len(plants)}')
    rc = 0 if not bad and all(plants.values()) else 1
    print(f'SCROLL_CHECK_EXIT {rc}')
    sys.exit(rc)


if __name__ == '__main__':
    main()
