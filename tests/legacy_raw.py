#!/usr/bin/env python3
"""Legacy parity WITHOUT normalisation: main's bundle vs this branch's bundle, same browser, same mock host.

tests/control.sh compares against recorded baselines through tests/normalize.js, which rounds decimal attribute
values to 2 dp and never mounts a fixture carrying metadata.segment. This check closes both gaps (fix round 2,
reviewer's legacy_diff.py made a proper case): for each fixture below x light/dark x narrow/wide + high contrast
wide (28 fixtures, 140 renders per variant) it renders main 75cda48 (git archive main, built by
tests/pane_check.py's main_bundle) and the branch, and compares
  dom    the host's raw innerHTML, byte for byte
  png    the screenshot bytes
  rec    the host receipts after a scripted interaction (hover, click, ctrl+click, context menu on a bar and on the
         root corner, keyboard Enter / Space / ArrowRight / ContextMenu / Escape on the first focusable)
  pane   getFormattingModel() with the declared added surface removed from both (the Small multiples and Content
         padding cards, codexTheme.keepReportColours, background.show)
  css    (fix round 6) the root svg's computed display and box, and the host's scroll metrics. ONE registered
         difference: the root svg is display:block on the branch (inline on main), so the host no longer scrolls:
         in a standards-mode document main's host is 4 px taller than its box (review 6 item 1, a real scrollbar);
         in quirks mode both are equal. The svg's box and the host's widths must still be identical, and the branch
         host's scrollHeight must be <= its clientHeight and <= main's. Anything else is a difference.
Variants (overlay deep-merged over each fixture's objects): a saved report with any of these set must still draw
exactly as main.
  none             nothing new saved
  bgshow-true      background.show = true (the default, saved explicitly)
  keep-false       codexTheme.keepReportColours = false (a saved property of the removed toggle, fix round 9 V4)
  keep-true        codexTheme.keepReportColours = true (likewise: read by nothing, no page error)
  sm-false         smallMultiples.enabled = false
  sm-true-nopanel  smallMultiples.enabled = true with no Panel field bound (single chart, as with the toggle off)
  pad-zero         contentPadding 0 on every side (equal to no padding)

  python3 tests/legacy_raw.py [--variants a,b] [--fixtures substr,...] [--out DIR]
Prints "LEGACY_RAW <variant>: N/M identical (dom raw, png, receipts, pane filtered)" per variant and
"LEGACY_RAW_EXIT n". Exit 0 all identical, 1 any difference, 2 harness error (never reported as identical).
Needs node tests/build.cjs first. Differing cases write main/branch html, png, receipts and model under --out.
"""
import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import pane_check  # noqa: E402
import registered_deltas as RD  # noqa: E402


def rows(cats, start, var):
    return [{'category': c, 'start': s, 'variance': v} for c, s, v in zip(cats, start, var)]


C6 = ['Price', 'Volume', 'Mix', 'FX', 'Freight', 'Rebates']
STEPS = [180, -95, 42, -30, 66, -12]
FX = {}
FX['nulls'] = {'rows': rows(C6, [1200] * 6, [180, None, 42, '@@undef', '@@NaN', -12]), 'objects': {}}
FX['text'] = {'rows': rows(C6, [1200] * 6, [180, 'abc', '12', ' ', '1e2', -12]), 'objects': {}}
FX['negatives'] = {'rows': rows(C6, [-500] * 6, [-180, -95, -42, -30, -66, -12]), 'objects': {}}
FX['negatives-h'] = {'rows': rows(C6, [-500] * 6, [-180, -95, -42, -30, -66, -12]),
                     'objects': {'waterfallSettings': {'orientation': 'horizontal'}}}
FX['zero-total'] = {'rows': rows(C6, [0] * 6, [50, -50, 20, -20, 0, 0]), 'objects': {}}
FX['zero-all'] = {'rows': rows(C6, [0] * 6, [0] * 6), 'objects': {}}
FX['one-cat'] = {'rows': rows(['Only'], [100], [-25]), 'objects': {}}
CAT200 = rows([f'c{i:03d}' for i in range(200)], [1000] * 200, [((i * 37) % 21) - 10 for i in range(200)])
FX['cat200'] = {'rows': CAT200, 'objects': {'sortSettings': {'maxCategories': 50}}}
FX['cat200-default'] = {'rows': CAT200, 'objects': {}}
FX['null-category'] = {'rows': rows([None, 'B', '', 'D'], [10] * 4, [1, -2, 3, -4]), 'objects': {}}
FX['text-start'] = {'rows': rows(C6[:3], ['x', 'x', 'x'], [1, 2, 3]), 'objects': {}}
COND = {'categoryObjects': [
    {'waterfallSettings': {'positiveColor': {'solid': {'color': '#2266ff'}}}, 'labelSettings': {'valueFontColor': {'solid': {'color': '#aa5500'}}}},
    {'waterfallSettings': {'negativeColor': {'solid': {'color': '#ff8800'}}}}, None,
    {'waterfallSettings': {'negativeColor': {'solid': {'color': '#663399'}}}}]}
USER = {'waterfallSettings': {'positiveColor': {'solid': {'color': '#123456'}}, 'negativeColor': {'solid': {'color': '#fedcba'}},
                              'totalColor': {'solid': {'color': '#777700'}}, 'connectorColor': {'solid': {'color': '#ff00aa'}}},
        'labelSettings': {'valueFontColor': {'solid': {'color': '#202020'}}},
        'axisSettings': {'axisLabelColor': {'solid': {'color': '#101010'}}, 'gridlineColor': {'solid': {'color': '#fafafa'}},
                         'axisLineColor': {'solid': {'color': '#f0f0f0'}}},
        'titleSettings': {'showTitle': True, 'titleText': 'Bridge', 'titleColor': {'solid': {'color': '#0a0a0a'}}}}
for mode in ('auto', 'dark', 'light', 'neon'):
    FX[f'mode-{mode}'] = {'rows': rows(C6, [1200] * 6, STEPS), 'objects': {'codexTheme': {'mode': mode}}}
    FX[f'fx-{mode}'] = dict({'rows': rows(C6[:4], [1200] * 4, STEPS[:4]), 'objects': {'codexTheme': {'mode': mode}}}, **COND)
    FX[f'user-{mode}'] = {'rows': rows(C6, [1200] * 6, STEPS), 'objects': dict(copy.deepcopy(USER), codexTheme={'mode': mode})}
FX['chrome'] = {'rows': rows(C6, [1200] * 6, STEPS),
                'objects': {'visualBorder': {'show': True, 'width': 6, 'radius': 10}, 'cardSignature': {'show': True, 'style': 'glassTube'},
                            'titleSettings': {'showTitle': True, 'titleText': 'With chrome', 'titleAlign': 'right'},
                            'background': {'transparency': 0, 'backgroundColor': {'solid': {'color': '#334455'}}}}}
FX['flatbar'] = {'rows': rows(C6, [1200] * 6, STEPS), 'objects': {'cardSignature': {'show': True, 'style': 'flatBar'}, 'visualBorder': {'show': True}}}
FX['percent'] = {'rows': rows(C6, [0.5] * 6, [0.1, -0.05, 0.02, -0.01, 0.003, -0.2]),
                 'formats': {'variance': '0.0%;(0.0%)', 'start': '0.0%'}, 'objects': {}}
# metadata.segment: the host says more rows exist. Main ignores it in the single chart; so must the branch.
FX['segment'] = {'rows': rows(C6, [1200] * 6, STEPS), 'segment': True, 'objects': {}}
FX['segment-nulls-h'] = {'rows': rows(C6, [1200] * 6, [180, None, 42, -30, 66, -12]), 'segment': True,
                         'objects': {'waterfallSettings': {'orientation': 'horizontal'}}}
FX['noninteractive'] = {'rows': rows(C6, [1200] * 6, STEPS), 'allowInteractions': False, 'objects': {}}
# Fix round 8: one pinned fixture per registered number/accent delta (tests/registered_deltas.py), so each registration
# is exercised by a measured render (a delta that explains nothing is STALE). 'size' overrides the viewport.
BIG = [182000, -95000, 42000, -30000, 66000, -12000]
NOUNITS = {'labelSettings': {'displayUnits': 'none'}, 'axisSettings': {'displayUnits': 'none'}}
FX['pin-grouping'] = {'rows': rows(C6, [1200000] * 6, BIG), 'formats': {'variance': '0', 'start': '0'}, 'objects': copy.deepcopy(NOUNITS)}
FX['pin-scaling-comma'] = {'rows': rows(C6, [1200000] * 6, BIG), 'formats': {'variance': '#,0,', 'start': '#,0,'},
                           'objects': copy.deepcopy(NOUNITS)}
FX['pin-literal'] = {'rows': rows(C6, [1200] * 6, STEPS), 'formats': {'variance': '#,0.0" kg"', 'start': '#,0.0" kg"'},
                     'objects': copy.deepcopy(NOUNITS)}
FX['pin-negzero'] = {'rows': rows(C6, [1200] * 6, [180, -0.004, 42, -0.001, 66, -12]),
                     'formats': {'variance': '$#,0.00;($#,0.00)', 'start': '$#,0.00;($#,0.00)'},
                     'objects': copy.deepcopy(NOUNITS)}
# desk15: negative-rounds-to-zero had no render of its own once format-decimals (b83bb2e) explained pin-negzero's
# zero readings first (STALE since b83bb2e, a registry gap, no visual change). A saved Decimal Places keeps
# format-decimals' condition off, so this fixture's -0.004 / -0.001 readings are explained by negative-rounds-to-zero.
FX['pin-negzero-dp'] = {'rows': rows(C6, [1200] * 6, [180, -0.004, 42, -0.001, 66, -12]),
                        'formats': {'variance': '$#,0.00;($#,0.00)', 'start': '$#,0.00;($#,0.00)'},
                        'objects': {'labelSettings': {'displayUnits': 'none', 'decimalPlaces': 2},
                                    'axisSettings': {'displayUnits': 'none'}}}
FX['pin-general'] = {'rows': rows(C6, [1.5e15] * 6, [2.5e14, -1e14, 4.2e13, -3e13, 6.6e13, -1.2e13]), 'objects': copy.deepcopy(NOUNITS)}
# Pre-cert round (2026-11-23): currency-compact, a currency format under (Auto) display units.
FX['pin-currency-compact'] = {'rows': rows(C6, [125000] * 6, [18000.5, -9500.25, 4200, -3000, 6600, -1200]),
                              'formats': {'variance': '$#,0.00;($#,0.00)', 'start': '$#,0.00;($#,0.00)'},
                              'objects': {'labelSettings': {'decimalPlaces': 2}}}
FX['pin-accent-small'] = {'rows': rows(C6, [1200] * 6, STEPS), 'size': (150, 110),
                          'objects': {'cardSignature': {'show': True, 'style': 'glassTube'},
                                      'background': {'backgroundColor': {'solid': {'color': '#ffffff'}}}}}

VARIANTS = {
    'none': {},
    'bgshow-true': {'background': {'show': True}},
    'keep-false': {'codexTheme': {'keepReportColours': False}},
    'keep-true': {'codexTheme': {'keepReportColours': True}},
    'sm-false': {'smallMultiples': {'enabled': False}},
    'sm-true-nopanel': {'smallMultiples': {'enabled': True}},
    'pad-zero': {'contentPadding': {'top': 0, 'right': 0, 'bottom': 0, 'left': 0}},
}
CASES = [(t, vp) for t in ('light', 'dark') for vp in ('narrow', 'wide')] + [('hc', 'wide')]

INTERACT = r"""async () => {
  const inst = VW.instances.host; const r = inst.root; const box = r.getBoundingClientRect();
  const fire = (el, type, x, y, extra) => el.dispatchEvent(new MouseEvent(type, Object.assign({bubbles: true, cancelable: true, clientX: x, clientY: y, view: window}, extra || {})));
  const bars = Array.from(r.querySelectorAll('.wf-bar'));
  for (const b of bars.slice(0, 4)) { const bb = b.getBoundingClientRect(); const x = bb.x + bb.width / 2, y = bb.y + bb.height / 2;
    fire(document.elementFromPoint(x, y) || b, 'mousemove', x, y); }
  if (bars[0]) { const bb = bars[0].getBoundingClientRect(); const x = bb.x + bb.width / 2, y = bb.y + bb.height / 2;
    const el = document.elementFromPoint(x, y) || bars[0];
    fire(el, 'click', x, y); fire(el, 'click', x, y, {ctrlKey: true}); fire(el, 'contextmenu', x, y); }
  { const x = box.x + 2, y = box.y + 2; const el = document.elementFromPoint(x, y) || r;
    fire(el, 'contextmenu', x, y); fire(el, 'click', x, y); fire(el, 'mousemove', x, y); }
  const f = r.querySelector('[tabindex]');
  if (f) { f.focus(); for (const k of ['Enter', ' ', 'ArrowRight', 'ContextMenu', 'Escape'])
    f.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true, cancelable: true})); }
  await new Promise(res => setTimeout(res, 50));
  const rc = inst.receipts; const o = {};
  for (const k of Object.keys(rc)) if (k !== 'updateMs' && k !== 'licence') o[k] = rc[k];
  return JSON.stringify(o);
}"""

CSS_JS = r"""() => { const h = document.getElementById('host'); const s = h.querySelector('svg.variance-waterfall');
  const b = s ? s.getBoundingClientRect() : null;
  const scroll = [h.scrollWidth, h.clientWidth, h.scrollHeight, h.clientHeight];
  // Fix round 8 G1: the inline-descender gap, measured: the host's scroll height with the svg made a block, then the
  // inline style restored exactly (read after the html, png and model are taken).
  let blockScroll = null;
  if (s) { const was = s.getAttribute('style'); s.style.display = 'block'; blockScroll = h.scrollHeight;
    if (was === null) s.removeAttribute('style'); else s.setAttribute('style', was); }
  return {display: s ? getComputedStyle(s).display : null, box: b ? [b.x, b.y, b.width, b.height] : null, scroll, blockScroll}; }"""


def css_differs(m, r):
    """Fix round 6: the root svg display inline -> block is the only registered CSS/DOM difference (review 6 item 1).
    Fix round 8 G1: exact. The branch host's scroll height must equal main's MINUS main's measured inline-descender gap
    (main's scroll height with the svg as a block), nothing lower or higher. Returns None when main and branch agree up
    to that delta, else a short reason."""
    if m['box'] != r['box']:
        return f'svg box {m["box"]} != {r["box"]}'
    if (m['display'], r['display']) != ('inline', 'block'):
        return f'svg display {m["display"]} -> {r["display"]} (registered: inline -> block)'
    msw, mcw, msh, mch = m['scroll']
    rsw, rcw, rsh, rch = r['scroll']
    if (msw, mcw, mch) != (rsw, rcw, rch):
        return f'host widths/clientHeight {m["scroll"]} != {r["scroll"]}'
    gap = msh - m['blockScroll']
    if msh - rsh != gap:
        return f'host scrollHeight {rsh}: main {msh} less the measured inline-descender gap {gap} is {msh - gap}'
    return None


def css_selfcheck():
    """G1's validator is exact (review 8 measured 215 vs 211 at 335x211): planted host scroll heights one either side of
    main's height less its measured gap are rejected, the exact one accepted, and any other display is rejected. Runs
    before every legacy_raw run; a failure is a harness error."""
    m = {'box': [0, 0, 335, 207], 'display': 'inline', 'scroll': [335, 335, 215, 211], 'blockScroll': 211}
    def r(sh, display='block'):
        return {'box': [0, 0, 335, 207], 'display': display, 'scroll': [335, 335, sh, 211]}
    bad = [x for x, want in ((r(211), None), (r(212), 'reject'), (r(210), 'reject'), (r(215), 'reject'),
                             (r(211, 'inline'), 'reject')) if (css_differs(m, x) is None) != (want is None)]
    return bad


def one(browser, bundle, fx, theme, vp, overlay):
    w, h = fx.get('size') or render.VIEWPORTS[vp]
    cfg = render.mount_config(fx, theme, w, h, overlay)
    ctx, page, errors = render.make_page(browser, w, h, bundle)
    try:
        page.evaluate('c => VW.mountVisual(c)', cfg)
        page.evaluate('VW.settle()')
        html = page.evaluate("document.getElementById('host').innerHTML")
        png = page.screenshot()
        model, _removed, _text = json.loads(page.evaluate(pane_check.MODEL_JS, [pane_check.ADDED + pane_check.NEW_CARD_PROPERTIES,
                                                                                  pane_check.REGISTERED_TEXT]))
        css = page.evaluate(CSS_JS)
        rec = page.evaluate(INTERACT)
        return {'html': html, 'png': png, 'model': json.dumps(model, sort_keys=True), 'rec': rec, 'css': css, 'errors': list(errors)}
    finally:
        ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--variants', default=','.join(VARIANTS))
    ap.add_argument('--fixtures', default='')
    ap.add_argument('--out', default=str(render.OUT_ROOT / 'legacy-raw'))
    args = ap.parse_args()
    variants = [v for v in args.variants.split(',') if v]
    planted = css_selfcheck()
    if planted:
        print(f'LEGACY_RAW: HARNESS ERROR the exact CSS validator accepted or rejected wrongly: {planted}')
        print('LEGACY_RAW_EXIT 2')
        sys.exit(2)
    unknown = [v for v in variants if v not in VARIANTS]
    if unknown:
        print(f'LEGACY_RAW: HARNESS ERROR unknown variants {unknown}')
        print('LEGACY_RAW_EXIT 2')
        sys.exit(2)
    filters = [f for f in args.fixtures.split(',') if f]
    names = [n for n in FX if not filters or any(f in n for f in filters)]
    out = Path(args.out)
    branch = render.OUT_ROOT / 'bundle' / 'visual.js'
    summary = {v: [0, 0] for v in variants}
    css_delta = {v: 0 for v in variants}
    reg = {v: {} for v in variants}
    nodes = {v: 0 for v in variants}
    fits, reg_cases = [], {}
    scroll_fixed = {v: 0 for v in variants}
    lines = []
    try:
        mb, sha = pane_check.main_bundle()
        if not branch.exists():
            raise RuntimeError(f'missing {branch}: run node tests/build.cjs first')
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
            print(f'LEGACY_RAW browser {b.version} {render.CHROME}; main {sha[:7]}; document {render.DOCMODE}')
            for name in names:
                fx = FX[name]
                for theme, vp in CASES:
                    m = one(b, mb, fx, theme, vp, {})
                    for v in variants:
                        r = one(b, branch, fx, theme, vp, VARIANTS[v])
                        d = [k for k in ('html', 'png', 'rec', 'model') if r[k] != m[k]]
                        # Fix round 8: registered deltas (tests/registered_deltas.py), conditions read from the inputs.
                        objects = render.deep_merge(fx.get('objects'), VARIANTS[v])
                        cond = RD.conditions(objects, fx.get('formats'), theme, fx.get('size') or render.VIEWPORTS[vp])
                        used = set()
                        for k in ('html', 'rec'):
                            if k in d:
                                # Pre-cert round 2026-11-23: an html difference explained by a text delta that moves the
                                # layout lets the receipts' pointer coordinates follow it (RD.explain_rec layout_moved).
                                moved = k == 'rec' and 'html' in [x for x in ('html', 'png', 'rec', 'model') if r[x] != m[x]] \
                                    and 'html' not in d and bool(used & {'label-precision', 'currency-compact', 'format-decimals'})
                                e = RD.explain(cond, m[k], r[k], fx.get('formats')) if k == 'html' else RD.explain_rec(cond, m[k], r[k], fx.get('formats'), moved)
                                if e is not None:
                                    d.remove(k)
                                    used |= set(e[0])
                                    if k == 'html':
                                        nodes[v] += e[1]
                                        if e[2]:
                                            fits.append((f'{name}__{theme}__{vp}__{v}', '+'.join(x for x in e[0] if x.endswith('/fit')), e[2]))
                        if 'png' in d and used and 'html' not in d and r['html'] != m['html']:
                            d.remove('png')   # the drawing follows the registered DOM change
                        for u in used:
                            reg[v][u] = reg[v].get(u, 0) + 1
                            reg_cases.setdefault(u, set()).add(name)
                        why = css_differs(m['css'], r['css'])
                        if why:
                            d.append('css:' + why)
                        else:
                            css_delta[v] += 1
                            if m['css']['scroll'][2] > m['css']['scroll'][3]:
                                scroll_fixed[v] += 1
                        if r['errors'] or m['errors']:
                            d.append('err:' + str(r['errors'] or m['errors'])[:120])
                        key = f'{name}__{theme}__{vp}__{v}'
                        summary[v][1] += 1
                        if not d:
                            summary[v][0] += 1
                            continue
                        lines.append(f'  DIFF {key} {d}')
                        dd = out / key
                        dd.mkdir(parents=True, exist_ok=True)
                        for who, res in (('main', m), ('branch', r)):
                            (dd / f'{who}.html').write_text(res['html'])
                            (dd / f'{who}.png').write_bytes(res['png'])
                            (dd / f'{who}.rec.json').write_text(res['rec'])
                            (dd / f'{who}.model.json').write_text(res['model'])
            b.close()
    except Exception as error:  # a harness failure is never "identical"
        print(f'LEGACY_RAW: HARNESS ERROR {error}')
        print('LEGACY_RAW_EXIT 2')
        sys.exit(2)
    if not any(t for _s, t in summary.values()):
        print('LEGACY_RAW: HARNESS ERROR nothing rendered')
        print('LEGACY_RAW_EXIT 2')
        sys.exit(2)
    for line in lines[:60]:
        print(line)
    if len(lines) > 60:
        print(f'  ... {len(lines) - 60} more differences')
    for v, (s, t) in summary.items():
        print(f'LEGACY_RAW {v}: {s}/{t} identical (dom raw, png, receipts, pane filtered, css up to the registered delta)')
        print(f'LEGACY_RAW {v} registered css delta (root svg inline -> block): {css_delta[v]}/{t}; main host scrolled and branch does not: {scroll_fixed[v]}/{t}')
    for v in variants:
        print(f'LEGACY_RAW {v} registered deltas (renders): {json.dumps(reg[v], sort_keys=True)}; grouping text nodes {nodes[v]}')
    print(f'LEGACY_RAW fit changes (the number text got narrower or wider, so a category label truncates differently): {len(fits)} renders')
    for k, which, f in fits[:8]:
        print(f'LEGACY_RAW fit change {which} {k} {f}')
    print(f'LEGACY_RAW registered fixtures: {json.dumps({k: sorted(x) for k, x in sorted(reg_cases.items())})}')
    stale = [n for n in RD.NAMES if not any(k.split('/')[0] == n for k in reg_cases)]
    print(f'LEGACY_RAW unregistered {len(lines)}; stale {len(stale)} {stale}')
    rc = 0 if not lines and not stale else 1
    print(f'LEGACY_RAW_EXIT {rc}')
    sys.exit(rc)


if __name__ == '__main__':
    main()
