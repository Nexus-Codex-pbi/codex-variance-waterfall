#!/usr/bin/env python3
"""Small multiples named test groups (scope section 3 groups 3-15, section 9 matrix). Every expected
number comes from tests/sm_reference.py (exact fractions) or a literal in this file, never from the
production module. Every numeric comparison checks cardinality, finiteness and relative tolerance.

  python3 tests/sm_tests.py [--groups G6,G8]      (needs node tests/build.cjs first)

Groups 1-2 (legacy parity) are tests/control.sh; group 11's single-chart half is tests/segment_check.sh;
group 16 (Desktop/PBIX acceptance) cannot run here and is reported NOT RUN.
Prints one line per group and "SM_TESTS: N/M groups pass". Exit 1 on a failed check, 2 on a harness error.
"""
import argparse
import json
import math
import re
from fractions import Fraction
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import sm_reference as ref  # noqa: E402
from sm_overlap_check import JS as LAYOUT_JS, MIN_PLOT_H, PADDED  # noqa: E402

FIX = render.load_fixtures('fixtures_sm.json')
WIDE = (1024, 560)

MODEL_JS = "() => { const m = VW.instances.host.visual.smModel; return m ? JSON.parse(JSON.stringify(m)) : null; }"
MARKS_JS = """() => Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => {
  const d = e.__data__, s = d.step, l = d.level, bar = e.querySelector('.wf-sm-bar');
  const num = a => bar && bar.getAttribute(a) !== null ? +bar.getAttribute(a) : null;
  return { panel: d.panel.key, isOther: d.panel.isOther, kind: s ? s.kind : 'level', row: s ? s.rowIndex : l.rowIndex,
    value: s ? s.value : l.level, cumStart: s ? s.cumStart : null, cumEnd: s ? s.cumEnd : l.level,
    role: e.getAttribute('role'), aria: e.getAttribute('aria-label'), tab: e.getAttribute('tabindex'),
    bar: bar ? { tag: bar.tagName, x: num('x'), y: num('y'), w: num('width'), h: num('height'), fill: bar.getAttribute('fill') } : null };
})"""
RECEIPTS_JS = "() => { const r = VW.instances.host.receipts; return JSON.parse(JSON.stringify(Object.assign({}, r, { licence: null }))); }"
TEXT_JS = "() => { const r = document.querySelector('.wf-sm'); return r ? r.textContent : ''; }"


def jskey(k):
    if k[0] == 'null':
        return 'null'
    if k[0] == 'n':
        v = k[1]
        return 'n:' + (str(int(v)) if float(v).is_integer() and abs(v) < 1e21 else repr(v))
    if k[0] == 'b':
        return f'boolean:{"true" if k[1] else "false"}'
    return 's:' + k[1]


class Case:
    def __init__(self, browser, rows, objects, theme='light', size=WIDE, extra=None, docmode=None):
        width, height = size
        fixture = {'rows': rows, 'objects': objects}
        fixture.update({k: v for k, v in (extra or {}).items() if k in render.PASSTHROUGH})
        self.config = render.mount_config(fixture, theme, width, height, None,
                                          {k: v for k, v in (extra or {}).items() if k not in render.PASSTHROUGH})
        self.ctx, self.page, self.errors = render.make_page(browser, width, height, render.OUT_ROOT / 'bundle' / 'visual.js', docmode)
        self.page.evaluate('c => VW.mountVisual(c)', self.config)
        self.page.evaluate('VW.settle()')

    def js(self, code, arg=None):
        return self.page.evaluate(code, arg) if arg is not None else self.page.evaluate(code)

    def update(self, change):
        self.page.evaluate('c => VW.updateVisual("host", c)', change)
        self.page.evaluate('VW.settle()')

    def model(self):
        return self.js(MODEL_JS)

    def marks(self):
        return self.js(MARKS_JS)

    def receipts(self):
        return self.js(RECEIPTS_JS)

    def text(self):
        return self.js(TEXT_JS)

    def close(self):
        self.ctx.close()


class Group:
    def __init__(self, name):
        self.name, self.results = name, []

    def check(self, case, ok, detail=''):
        self.results.append((case, bool(ok), detail))
        return ok


def fx(name, **objs):
    f = FIX[name]
    objects = json.loads(json.dumps(f['objects']))
    if objs:
        objects.setdefault('smallMultiples', {}).update(objs)
    extra = {k: v for k, v in f.items() if k not in ('rows', 'objects')}
    return f['rows'], objects, extra


def sm(**kw):
    return {'smallMultiples': dict({'enabled': True}, **kw)}


def num_eq(a, b):
    """a: production float (or None), b: reference Fraction (or None)."""
    if b is None or a is None:
        return a is None and b is None
    return ref.close(float(a), float(b))


def compare_model(g, case, model, expected, style):
    """Cardinality, order, status and every number of every displayed panel vs the reference."""
    exp = expected['panels'] + ([expected['other']] if expected['other'] else [])
    got = model['panels']
    if not g.check(f'{case} panel count', len(got) == len(exp), f'{len(got)} vs {len(exp)}'):
        return
    g.check(f'{case} totals', (model['totalPanels'], model['omittedPanels'], model['summedPanels'])
            == (expected['total'], expected['omitted'], expected['summed']),
            f"{(model['totalPanels'], model['omittedPanels'], model['summedPanels'])} vs {(expected['total'], expected['omitted'], expected['summed'])}")
    for gp, ep in zip(got, exp):
        is_other = ep is expected['other']
        name = f"{case} {'Other' if is_other else gp['key']}"
        if not is_other:
            g.check(f'{name} order/key', gp['key'] == jskey(ep['key']), f"{gp['key']} vs {jskey(ep['key'])}")
        g.check(f'{name} status', gp['status'] == ep['status'], f"{gp['status']} vs {ep['status']}")
        if ep['status'] != 'ok' or gp['status'] != 'ok':
            continue
        g.check(f'{name} opening', num_eq(gp['opening'], ep['opening']), f"{gp['opening']} vs {float(ep['opening'])}")
        g.check(f'{name} closing', num_eq(gp['closing'], ep['closing']), f"{gp['closing']} vs {float(ep['closing'])}")
        g.check(f'{name} net', num_eq(gp['net'], ep['net']), f"{gp['net']} vs {float(ep['net'])}")
        g.check(f'{name} partial steps', [bool(s.get('partial')) for s in gp['bridge']] == ep['bridge_partial'],
                f"{[bool(s.get('partial')) for s in gp['bridge']]} vs {ep['bridge_partial']}")
        g.check(f'{name} partial levels', [bool(s.get('partial')) for s in gp['levels']] == ep['level_partial'],
                f"{[bool(s.get('partial')) for s in gp['levels']]} vs {ep['level_partial']}")
        gb, eb = gp['bridge'], ep['bridge']
        if g.check(f'{name} bridge length', len(gb) == len(eb), f'{len(gb)} vs {len(eb)}'):
            bad = [i for i, (s, e) in enumerate(zip(gb, eb)) if s['kind'] != e[0] or not num_eq(s['value'], e[1])
                   or not num_eq(s['cumStart'], e[2]) or not num_eq(s['cumEnd'], e[3]) or (not is_other and s['rowIndex'] != e[4])]
            g.check(f'{name} bridge steps', not bad, f'first bad step {bad[:1]} {gb[bad[0]] if bad else ""} vs {eb[bad[0]] if bad else ""}')
        gl, el = gp['levels'], ep['levels']
        if g.check(f'{name} levels length', len(gl) == len(el), f'{len(gl)} vs {len(el)}'):
            bad = [i for i, (s, e) in enumerate(zip(gl, el)) if not num_eq(s['level'], e)]
            g.check(f'{name} levels (A = running totals)', not bad, f'bad {bad[:3]}')
        finite = all(math.isfinite(v) for s in gb for v in (s['value'], s['cumStart'], s['cumEnd']))
        g.check(f'{name} finite', finite)


STATES_JS = """() => Array.from(document.querySelectorAll('.wf-sm-panel')).filter(s => s.querySelector('.wf-sm-state'))
  .map(s => s.querySelector('.wf-sm-title').__data__.panel.key)"""


UNIT_DIVISOR = {'none': 1, 'auto': 1, 'thousands': 10 ** 3, 'millions': 10 ** 6, 'billions': 10 ** 9, 'trillions': 10 ** 12}


def expected_too_small(p, objects):
    """D7 oracle at the CONFIGURED precision (Codex round 2 #4: not a fixed 1e-12). A valid panel on its own
    scale (Independent scales, or the aggregate Other) whose values are not all zero but all print without
    a nonzero digit at the configured Decimal Places and Display Units. Exact arithmetic; strict < half a
    unit in the last place (a half rounds away from zero). Auto units never abbreviate below 1,000, and a
    value of 1,000 or more always prints a nonzero digit under Auto."""
    lbl = objects.get('labelSettings', {})
    places = max(0, min(6, int(lbl.get('decimalPlaces', 0) or 0)))
    units = str(lbl.get('displayUnits', 'auto') or 'auto')
    own = bool(objects.get('smallMultiples', {}).get('independentScales')) or bool(p.get('isOther'))
    values = [p['opening'], p['closing']] + [b['value'] for b in p['bridge']]
    if not own or all(b['value'] == 0 for b in p['bridge']):
        return False
    half = Fraction(1, 2) / Fraction(10) ** places * UNIT_DIVISOR.get(units, 1)
    if units == 'auto' and any(abs(v) >= 1000 for v in values):
        return False
    return all(abs(Fraction(v)) < half for v in values)


def compare_marks(g, case, model, marks, style, states=(), objects=None):
    """states: panels drawn as a stated message. A valid panel is one exactly when expected_too_small says
    so (D7 'too small' at the configured precision); then it draws no marks."""
    by_panel = {}
    for m in marks:
        by_panel.setdefault(m['panel'], []).append(m)
    closing_slot = style == 'baselineBars' and any(q['status'] == 'ok' and (q['hiddenLevels'] > 0 or (q['levels']
                                                   and q['levels'][-1]['level'] is None)) for q in model['panels'])
    for p in model['panels']:
        if p['status'] != 'ok':
            g.check(f'{case} {p["key"]} draws no marks', p['key'] not in by_panel)
            continue
        want_state = expected_too_small(p, objects or {})
        if want_state or p['key'] in states:
            g.check(f'{case} {p["key"]} too-small state exactly when values print as zero at the configured precision',
                    want_state == (p['key'] in states) and (not want_state or p['key'] not in by_panel), (want_state, p['key'] in states))
            continue
        got = by_panel.get(p['key'], [])
        want = p['levels'][:len(p['levels']) - p['hiddenLevels']] if style == 'baselineBars' else p['bridge']
        if closing_slot:   # X4/N3: the closing in its own last slot
            want = want + [{'level': p['closing']}]
        if not g.check(f'{case} {p["key"]} mark count', len(got) == len(want), f'{len(got)} vs {len(want)}'):
            continue
        key = 'level' if style == 'baselineBars' else 'value'
        bad = [i for i, (m, w) in enumerate(zip(got, want)) if (m['value'] is None) != (w[key] is None)
               or (w[key] is not None and not ref.close(m['value'], w[key]))]
        g.check(f'{case} {p["key"]} mark values', not bad, f'bad {bad[:3]}')


STYLES = ('baselineBars', 'verticalBridge', 'horizontalRanked')


def ref_for(rows, objects, style):
    s = objects.get('smallMultiples', {})
    steps = max(1, min(30, int((objects.get('sortSettings') or {}).get('maxCategories', 10))))
    mp = s.get('maxPanels', 12)
    mp = 12 if not isinstance(mp, (int, float)) else max(1, min(36, int(mp)))
    return ref.multiples(rows, steps=steps, sort=s.get('panelSort', 'data'), max_panels=mp,
                         overflow=s.get('panelOverflow', 'disclose'), style=style)


INLINE = {
    'reconstructed': ([{'category': 'm1', 'panel': 'P', 'start': 100, 'variance': 5},
                       {'category': 'm2', 'panel': 'P', 'start': 100, 'variance': -2},
                       {'category': 'm3', 'panel': 'P', 'start': 100, 'variance': 0},
                       {'category': 'm1', 'panel': 'Q', 'start': 40, 'variance': 1},
                       {'category': 'm2', 'panel': 'Q', 'start': 40, 'variance': 1},
                       {'category': 'm3', 'panel': 'Q', 'start': 40, 'variance': 1}], sm()),
    'cross-zero': ([{'category': c, 'panel': p, 'start': s, 'variance': v} for p, s, vals in
                    (('Up', 10, (-30, 50, -45)), ('Down', -20, (15, -40, 30))) for c, v in zip(('a', 'b', 'c'), vals)], sm()),
    'missing-middle': ([{'category': 'a', 'panel': 'P', 'start': 50, 'variance': 4},
                        {'category': 'b', 'panel': 'P', 'start': 50, 'variance': None},
                        {'category': 'c', 'panel': 'P', 'start': 50, 'variance': 6}], sm()),
}


def g3(browser, g):
    rows = [{'category': f'c{i}', 'panel': 'P', 'start': 100, 'variance': v}
            for i, v in enumerate([None, '@@undef', '', '  ', 'n/a', '@@NaN', '@@Inf', 0, 5, '7'])]
    rows += [{'category': 'c0', 'panel': 'Q', 'start': 10, 'variance': 1}]
    for style in ('baselineBars', 'verticalBridge'):
        c = Case(browser, rows, sm(style=style))
        try:
            m = c.model()
            p = m['panels'][0]
            g.check(f'{style} unusable counted (literal 7)', p['unusable'] == 7, p['unusable'])
            # Fix round 4 V3: each unusable reading keeps its slot as a gap; the zero is still a usable step.
            g.check(f'{style} zero is a usable step, unusable readings keep their slots',
                    [b['kind'] for b in p['bridge']] == ['start'] + ['gap'] * 7 + ['zero', 'positive', 'positive', 'end'],
                    [b['kind'] for b in p['bridge']])
            g.check(f'{style} numeric text policy: "7" is 7 (closing literal 112)', p['closing'] == 112, p['closing'])
            g.check(f'{style} notice', '7 rows omitted: no numeric value, so totals are partial.' in c.text())
            g.check(f'{style} levels: 7 gaps', sum(1 for lv in p['levels'] if lv['level'] is None) == 7)
            g.check(f'{style} later levels flagged partial', all(lv['partial'] for lv in p['levels'][1:]))
        finally:
            c.close()


def g4(browser, g):
    rows, objects, extra = fx('sm-nostart')
    c = Case(browser, rows, objects)
    try:
        compare_model(g, 'absent start', c.model(), ref_for(rows, objects, 'verticalBridge'), 'verticalBridge')
        g.check('absent start opens at 0 (literal)', all(p['opening'] == 0 for p in c.model()['panels']))
    finally:
        c.close()
    rows, objects, extra = fx('sm-invalid-opening')
    c = Case(browser, rows, objects)
    try:
        st = {p['label']: p['status'] for p in c.model()['panels']}
        g.check('bound blank opening -> no chart for that panel', st.get('Blank start') == 'noOpening', st)
        g.check('inconsistent opening rejected', st.get('Mixed start') == 'inconsistentOpening', st)
        t = c.text()
        g.check('states stated', 'No numeric opening balance for this panel.' in t and 'Start Value differs within this panel' in t)
    finally:
        c.close()
    rows, objects, _ = fx('sm-vertical')
    c = Case(browser, rows, objects)
    try:
        first = c.marks()
        bad_rows = [dict(r, start=None) for r in rows]
        c.update({'rows': bad_rows})
        g.check('valid -> invalid leaves no marks', len(c.marks()) == 0, len(c.marks()))
        c.update({'rows': rows})
        again = c.marks()
        g.check('invalid -> valid restores exactly (no stale marks)', [(m['panel'], m['kind'], m['value']) for m in again]
                == [(m['panel'], m['kind'], m['value']) for m in first], f'{len(again)} vs {len(first)}')
        r = c.receipts()
        g.check('one terminal event per update', r['started'] == r['finished'] + len(r['failed']) and not r['failed'], r)
    finally:
        c.close()


def g5(browser, g):
    rows, objects, _ = fx('sm-invalid-opening')
    c = Case(browser, rows, objects)
    try:
        m = c.model()
        compare_model(g, 'mixed panels', m, ref_for(rows, objects, 'verticalBridge'), 'verticalBridge')
    finally:
        c.close()
    solo = [r for r in rows if r['panel'] in ('North', 'South')]
    c = Case(browser, solo, objects)
    try:
        solo_m = {p['key']: p for p in c.model()['panels']}
        for p in m['panels']:
            if p['key'] in solo_m:
                strip = lambda b: [(s['kind'], s['value'], s['cumStart'], s['cumEnd']) for s in b]  # rowIndex is absolute
                g.check(f'{p["key"]} unaffected by the invalid panels', strip(p['bridge']) == strip(solo_m[p['key']]['bridge']),
                        f"{strip(p['bridge'])} vs {strip(solo_m[p['key']]['bridge'])}")
    finally:
        c.close()


def g6(browser, g):
    names = ['sm-vertical', 'sm-nostart', 'sm-steps-other', 'sm-extreme', 'sm-unusable', 'sm-typed-panels',
             'sm-sumother', 'sm-unaligned', 'sm-disclose', 'sm-alpha', 'sm-endtotal']
    cases = [(n,) + fx(n)[:2] for n in names] + [(n, r, o) for n, (r, o) in INLINE.items()]
    closings = {}
    for name, rows, objects in cases:
        for style in STYLES:
            objs = json.loads(json.dumps(objects))
            objs.setdefault('smallMultiples', {})['style'] = style
            c = Case(browser, rows, objs)
            try:
                m = c.model()
                compare_model(g, f'{name}/{style}', m, ref_for(rows, objs, style), style)
                compare_marks(g, f'{name}/{style}', m, c.marks(), style, c.js(STATES_JS), objs)
                closings.setdefault(name, {})[style] = {p['key']: p['closing'] for p in m['panels'] if p['status'] == 'ok' and not p.get('isOther')}
            finally:
                c.close()
    for name, per in closings.items():
        # C always ranks by net change, so under a panel cap it may show a different subset: compare the
        # panels every look shows (the intersection must not be empty).
        common = set(per['baselineBars']) & set(per['verticalBridge']) & set(per['horizontalRanked'])
        g.check(f'{name} endpoint parity across A/B/C ({len(common)} common panels)',
                common and all(per[s][k] == per['verticalBridge'][k] for s in STYLES for k in common))


def px_per_unit(marks, axis):
    out = {}
    for m in marks:
        b = m['bar']
        if m['kind'] in ('positive', 'negative', 'start', 'end') and b and b['tag'] in ('rect', 'g') and m['value']:
            size = b['h'] if axis == 'v' else b['w']
            if size > 1.01:
                out.setdefault(m['panel'], []).append(size / abs(m['value']))
    return out


def g7(browser, g):
    for name in ('sm-shared-mixed', 'cross-zero'):
        rows, objects = (fx(name)[:2] if name in FIX else INLINE[name])
        for style, axis in (('verticalBridge', 'v'), ('horizontalRanked', 'h')):
            objs = json.loads(json.dumps(objects))
            objs['smallMultiples'].update(style=style, independentScales=False)
            c = Case(browser, rows, objs)
            try:
                ratios = [r for rs in px_per_unit(c.marks(), axis).values() for r in rs]
                ok = len(ratios) >= 4 and all(ref.close(r, ratios[0], 1e-9) for r in ratios)
                g.check(f'{name}/{style} shared: equal px per unit across panels ({len(ratios)} bars)', ok,
                        f'min {min(ratios) if ratios else None} max {max(ratios) if ratios else None}')
            finally:
                c.close()
    rows, objects, _ = fx('sm-independent')
    for style, axis in (('verticalBridge', 'v'), ('horizontalRanked', 'h'), ('baselineBars', 'v')):
        objs = json.loads(json.dumps(objects))
        objs['smallMultiples']['style'] = style
        c = Case(browser, rows, objs)
        try:
            if style != 'baselineBars':
                per = {k: v[0] for k, v in px_per_unit(c.marks(), axis).items()}
                g.check(f'independent/{style}: panels use different px per unit', len(set(round(v, 9) for v in per.values())) == len(per) >= 3, per)
            n = c.js("() => document.querySelectorAll('.wf-sm-own-scale').length")
            g.check(f'independent/{style}: per-panel marker on every panel (literal 3)', n == 3, n)
            g.check(f'independent/{style}: stated in text', 'Independent scales:' in c.text())
            labels = c.js("() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => s.getAttribute('aria-label'))")
            g.check(f'independent/{style}: panels labelled groups', len(labels) == 3 and all(labels))
        finally:
            c.close()


CLICK_JS = """([sel, i, ctrl]) => { const el = document.querySelectorAll(sel)[i];
  el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: !!ctrl })); return true; }"""
EVENT_JS = """([sel, i, type]) => { const el = document.querySelectorAll(sel)[i]; const r = el.getBoundingClientRect();
  el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, clientX: r.x + 2, clientY: r.y + 2 })); return true; }"""
KEY_JS = """([sel, i, key, focus]) => { const el = sel ? document.querySelectorAll(sel)[i] : document.activeElement;
  if (focus) el.focus();
  const e = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, shiftKey: key === 'F10' });
  el.dispatchEvent(e); return e.defaultPrevented; }"""


def mark_index(marks, panel, kind=None, row=None):
    for i, m in enumerate(marks):
        if m['panel'] == panel and (kind is None or m['kind'] == kind) and (row is None or m['row'] == row):
            return i
    return -1


def g8(browser, g):
    rows, objects, _ = fx('sm-vertical')
    c = Case(browser, rows, objects)
    try:
        marks = c.marks()
        price_rows = {r['panel']: i for i, r in enumerate(rows) if r['category'] == 'Price'}
        iN = mark_index(marks, 's:North', row=price_rows['North'])
        iS = mark_index(marks, 's:South', row=price_rows['South'])
        c.js(CLICK_JS, ['.wf-sm-mark', iN, False])
        c.js(CLICK_JS, ['.wf-sm-mark', iS, True])
        sel = c.receipts()['selectCalls']
        kN, kS = (sel[0]['keys'][0], sel[1]['keys'][0]) if len(sel) == 2 else (None, None)
        g.check('two selections recorded', len(sel) == 2, sel)
        g.check('equal labels in two panels keep separate identities', kN and kS and kN != kS, f'{kN} | {kS}')
        g.check('North Price identity names category AND panel (literal)', kN == 't.category=s:Price&t.panel=s:North', kN)
        g.check('Ctrl-click is a multi-select', len(sel) == 2 and sel[0]['multi'] is False and sel[1]['multi'] is True)
        prevented = c.js(KEY_JS, ['.wf-sm-mark', iN, 'Enter', True])
        sel = c.receipts()['selectCalls']
        g.check('keyboard Enter selects the focused tuple', prevented and sel[-1]['keys'][0] == kN, sel[-1])
        c.js(EVENT_JS, ['.wf-sm-mark', iS, 'mousemove'])
        tip = c.receipts()['tooltipShows'][-1]
        g.check('tooltip targets the hovered tuple', tip['keys'] == [kS], tip['keys'])
        g.check('tooltip names the panel and running total', ['Panel', 'South'] in tip['items'] and any(i[0] == 'Running Total' for i in tip['items']), tip['items'])
        c.js(EVENT_JS, ['.wf-sm-mark', iS, 'contextmenu'])
        cm = c.receipts()['contextMenus'][-1]
        g.check('context menu targets the tuple', cm['keys'] == [kS], cm)
        c.js(KEY_JS, ['.wf-sm-mark', iN, 'F10', True])
        cm = c.receipts()['contextMenus'][-1]
        g.check('Shift+F10 opens the menu for the focused tuple', cm['keys'] == [kN], cm)
        c.js(CLICK_JS, ['.wf-sm-title', 0, False])
        sel = c.receipts()['selectCalls']
        g.check('panel title selects the panel identity (literal)', sel[-1]['keys'][0] == 't.panel=s:North', sel[-1])
        nested = c.js("() => document.querySelectorAll('button button, button [role=button]').length")
        g.check('no button inside a button', nested == 0, nested)
    finally:
        c.close()
    rows, objects, extra = fx('sm-panel-first')
    c = Case(browser, rows, objects, extra=extra)
    try:
        marks = c.marks()
        i = mark_index(marks, 's:East', kind='positive')
        c.js(CLICK_JS, ['.wf-sm-mark', i, False])
        k = c.receipts()['selectCalls'][-1]['keys'][0]
        g.check('Panel first in the payload: columns resolved by role', k.startswith('t.category=s:') and k.endswith('&t.panel=s:East'), k)
    finally:
        c.close()
    rows, objects, _ = fx('sm-alpha')
    c = Case(browser, rows, objects)
    try:
        marks = c.marks()
        first_panel = c.model()['panels'][0]['key']
        g.check('alphabetical: East first (literal)', first_panel == 's:East', first_panel)
        i = mark_index(marks, first_panel, kind='positive')
        c.js(CLICK_JS, ['.wf-sm-mark', i, False])
        k = c.receipts()['selectCalls'][-1]['keys'][0]
        row = marks[i]['row']
        g.check('sorted panels keep their own rows', k == f"t.category=s:{rows[row]['category']}&t.panel=s:{rows[row]['panel']}" and rows[row]['panel'] == 'East', k)
    finally:
        c.close()
    rows, objects, _ = fx('sm-baseline')
    c = Case(browser, rows, objects)
    try:
        marks = c.marks()
        i = mark_index(marks, 's:West')
        c.js(CLICK_JS, ['.wf-sm-mark', i, False])
        k = c.receipts()['selectCalls'][-1]['keys'][0]
        row = marks[i]['row']
        g.check('Style A level selects its own (category, panel) row', k == f"t.category=s:{rows[row]['category']}&t.panel=s:West", k)
    finally:
        c.close()


def g9(browser, g):
    rows, objects, _ = fx('sm-steps-other')
    c = Case(browser, rows, objects)
    try:
        marks = c.marks()
        synthetic = [i for i, m in enumerate(marks) if m['kind'] in ('start', 'end', 'other')]
        g.check('anchors and Other present', len(synthetic) == 6, len(synthetic))
        g.check('anchors/Other are not buttons', all(marks[i]['role'] == 'img' for i in synthetic))
        for i in synthetic:
            c.js(CLICK_JS, ['.wf-sm-mark', i, False])
        r = c.receipts()
        g.check('clicking anchors/Other selects nothing', len(r['selectCalls']) == 0, r['selectCalls'])
        c.js(EVENT_JS, ['.wf-sm-mark', synthetic[0], 'contextmenu'])
        g.check('context menu on an anchor carries no identity', c.receipts()['contextMenus'][-1]['empty'] is True)
        withcat = [w['index'] for w in c.receipts()['withCategoryCalls']]
        g.check('no identity built from a synthetic row', all(isinstance(i, int) and i >= 0 for i in withcat), withcat[:5])
    finally:
        c.close()
    rows, objects, _ = fx('sm-sumother')
    c = Case(browser, rows, objects)
    try:
        dis = c.js("() => { const t = document.querySelectorAll('.wf-sm-title'); const l = t[t.length - 1]; return [l.textContent, l.disabled]; }")
        g.check('Other panel title is not selectable', dis == ['Other (2 panels)', True], dis)
        other = [m for m in c.marks() if m['isOther']]
        g.check('Other panel marks are not buttons', other and all(m['role'] == 'img' for m in other), len(other))
    finally:
        c.close()


def g10(browser, g):
    for name, panels_drawn, notice, absent in (
            ('sm-at-limit', 12, None, 'not shown'),
            ('sm-disclose', 12, '1 of 13 panels not shown (Max panels 12).', 'summed into Other'),
            ('sm-sumother', 12, '2 panels summed into Other (additive values).', 'not shown'),
            ('sm-saved-out-of-range', 1, '3 of 4 panels not shown (Max panels 1).', 'summed')):
        rows, objects, _ = fx(name)
        c = Case(browser, rows, objects)
        try:
            n = c.js("() => document.querySelectorAll('.wf-sm-panel').length")
            g.check(f'{name}: panels drawn (literal {panels_drawn})', n == panels_drawn, n)
            t = c.text()
            if notice:
                g.check(f'{name}: notice', notice in t, t[:160])
            g.check(f'{name}: no wrong notice', absent not in t)
            compare_model(g, name, c.model(), ref_for(rows, objects, 'verticalBridge'), 'verticalBridge')
        finally:
            c.close()
    rows, objects, _ = fx('sm-steps-other')
    c = Case(browser, rows, objects)
    try:
        other = [b for p in c.model()['panels'] for b in p['bridge'] if b['kind'] == 'other']
        g.check('category cap: one Other step per panel folding 4 (literal)', len(other) == 2 and all(o['folded'] == 4 for o in other), other)
    finally:
        c.close()
    objs = json.loads(json.dumps(objects))
    objs['smallMultiples']['style'] = 'baselineBars'
    c = Case(browser, rows, objs)
    try:
        hidden = [p['hiddenLevels'] for p in c.model()['panels']]
        g.check('Style A: bounded prefix, hidden count (literal 4)', hidden == [4, 4], hidden)
        g.check('Style A: hidden steps stated', '4 more steps not drawn; the header shows the full change.' in c.text())
    finally:
        c.close()


def big_rows(n_panels, per_panel, start=1000):
    return [{'category': f'k{j}', 'panel': f'P{i}', 'start': start, 'variance': (j % 7) - 3}
            for i in range(n_panels) for j in range(per_panel)]


TIMINGS = []


def g11(browser, g):
    for name in ('sm-segment-vertical', 'sm-segment-baseline', 'sm-segment-horizontal'):
        rows, objects, extra = fx(name)
        c = Case(browser, rows, objects, extra=extra)
        try:
            t = c.text()
            g.check(f'{name}: disclosure notice', 'Partial data:' in t)
            g.check(f'{name}: closings marked (partial)', '(partial)' in t)
        finally:
            c.close()
    rows = big_rows(2, 15000)
    for seg in (False, True):
        c = Case(browser, rows, sm(maxPanels=2), extra={'segment': True} if seg else None)
        try:
            t = c.text()
            ms = c.receipts()['updateMs']
            TIMINGS.append((f'30000 rows, 2 panels, segment={seg}', ms))
            if seg:
                g.check('30000 rows WITH segment: disclosed', 'Partial data:' in t and '(partial)' in t)
            else:
                g.check('exactly 30000 rows, no segment: no truncation claim', 'Partial data:' not in t and '(partial)' not in t)
            p = c.model()['panels']
            want = 1000 + sum((j % 7) - 3 for j in range(15000))
            g.check(f'30000 rows segment={seg}: closing (literal {want})', all(x['closing'] == want for x in p), [x['closing'] for x in p])
        finally:
            c.close()
    c = Case(browser, big_rows(36, 40), dict(sm(maxPanels=36, columns=0), sortSettings={'maxCategories': 30}))
    try:
        TIMINGS.append(('36 panels x 30 steps (bound)', c.receipts()['updateMs']))
        g.check('36 panels at the bound all drawn', c.js("() => document.querySelectorAll('.wf-sm-panel').length") == 36)
    finally:
        c.close()


def g12(browser, g):
    def ok_events(c, label):
        r = c.receipts()
        g.check(f'{label}: one terminal event, none failed', r['started'] == r['finished'] and not r['failed'] and not c.errors, (r['started'], r['finished'], r['failed'], c.errors))

    c = Case(browser, [], sm(), extra={'noDataView': True})
    try:
        # No dataView = no objects, so the visual cannot see the mode: the legacy empty state is correct.
        t = c.js("() => document.getElementById('host').textContent")
        g.check('no bindings: legacy empty state, no SM layer', 'Add Category, Start Value, and Variance fields' in t
                and c.js("() => !document.querySelector('.wf-sm')"), t)
        ok_events(c, 'no bindings')
    finally:
        c.close()
    rows, objects, _ = fx('sm-vertical')
    c = Case(browser, rows, objects, extra={'zeroRows': True})
    try:
        g.check('zero rows: empty state', 'Add Category, Start Value, and Variance fields' in c.text(), c.text())
        ok_events(c, 'zero rows')
    finally:
        c.close()
    rows, objects, _ = fx('sm-novariance')
    c = Case(browser, rows, objects)
    try:
        g.check('missing variance: empty state', 'Add Category, Start Value, and Variance fields' in c.text())
        ok_events(c, 'missing variance')
    finally:
        c.close()
    dup = [dict(r, category2=r['category'] + '-2') for r in fx('sm-vertical')[0]]
    c = Case(browser, dup, sm())
    try:
        names = c.js("() => Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => e.__data__.step && e.__data__.step.label).filter(Boolean)")
        g.check('duplicate category columns: first Category field used', 'Price' in names and not any(n.endswith('-2') for n in names), names[:6])
        ok_events(c, 'duplicate category')
    finally:
        c.close()
    rows, objects, _ = fx('sm-typed-panels')
    c = Case(browser, rows, objects)
    try:
        titles = c.js("() => Array.from(document.querySelectorAll('.wf-sm-title')).map(t => t.textContent)")
        g.check('number 1, text "1", blank: three panels; blank labelled, alike names typed (R8 literals)', titles == ['1 (number)', '1 (text)', '(Blank)'], titles)
        keys = [p['key'] for p in c.model()['panels']]
        g.check('typed panel keys distinct (literals)', keys == ['n:1', 's:1', 'null'], keys)
        ok_events(c, 'typed panels')
    finally:
        c.close()
    rows, objects, _ = fx('sm-vertical')
    c = Case(browser, rows, objects)
    try:
        c.js("""() => { const inst = VW.instances.host; const v = inst.options.dataViews[0].categorical.values;
            v.forEach(col => { if (col.source.roles.variance) col.values.pop(); }); inst.visual.update(inst.options); }""")
        c.js('VW.settle()')
        m = c.model()
        g.check('mismatched array lengths: shortest length used', sum(len(p['rows']) for p in m['panels']) == len(rows) - 1)
        ok_events(c, 'mismatched lengths')
    finally:
        c.close()
    # Fix round 2 ruling: Small multiples on with no Panel field draws the single chart exactly as with the toggle off
    # (the legacy-raw control proves byte-identity to main for 29 fixtures); here, the same DOM as the toggle off, no
    # SM layer, no configuration state, and the single-chart Orientation and Sort By still in the pane.
    no_panel = fx('sm-no-panel')[0]
    html = {}
    for label, o in (('off', {}), ('on', sm())):
        c = Case(browser, no_panel, o)
        try:
            html[label] = c.js("() => document.getElementById('host').innerHTML")
            # a SLICE's descriptor (a card's revertToDefaultDescriptors names hidden properties too)
            pane = c.js("""() => { const found = new Set();
                const walk = x => { if (Array.isArray(x)) x.forEach(walk); else if (x && typeof x === 'object') {
                    const d = x.control && x.control.properties && x.control.properties.descriptor;
                    if (d && d.propertyName) found.add(d.propertyName);
                    for (const k in x) walk(x[k]); } };
                walk(VW.instances.host.visual.getFormattingModel());
                return ['orientation', 'sortBy'].filter(p => found.has(p)); }""")
            g.check(f'mode {label}, no Panel: no SM layer', c.js("() => !document.querySelector('.wf-sm')"))
            g.check(f'mode {label}, no Panel: Orientation and Sort By in the pane', pane == ['orientation', 'sortBy'], pane)
            ok_events(c, f'mode {label}, no Panel')
        finally:
            c.close()
    g.check('mode on, no Panel: same DOM as the toggle off', html['on'] == html['off'] and 'wf-bar' in html['on'], len(html['on']))


HC_JS = """([fg, bg]) => {
  const root = document.querySelector('.wf-sm'); const norm = c => { const d = document.createElement('div'); d.style.color = c; document.body.appendChild(d); const v = getComputedStyle(d).color; d.remove(); return v; };
  const F = norm(fg), B = norm(bg), bad = [];
  for (const e of root.querySelectorAll('p, span, button')) if (e.textContent.trim() && getComputedStyle(e).color !== F) bad.push('text ' + e.textContent.slice(0, 16));
  for (const e of root.querySelectorAll('text')) if (norm(e.getAttribute('fill')) !== F) bad.push('svg text ' + e.textContent.slice(0, 16));
  for (const e of root.querySelectorAll('.wf-sm-bar')) { const c = e.getAttribute('fill') || e.getAttribute('stroke'); if (![F, B].includes(norm(c))) bad.push('bar ' + c); }
  for (const e of root.querySelectorAll('line')) { if (norm(e.getAttribute('stroke')) !== F) bad.push('line ' + e.getAttribute('stroke')); if ((e.getAttribute('opacity') || '1') !== '1') bad.push('opacity'); }
  if (norm(getComputedStyle(root).getPropertyValue('--wf-sm-focus').trim()) !== F) bad.push('focus ink');
  return bad;
}"""


def g13(browser, g):
    for label, extra in (('HC dark', {'hcForeground': '#ffffff', 'hcBackground': '#000000'}),
                         ('HC light', {'hcForeground': '#000000', 'hcBackground': '#ffffff'}),
                         ('HC yellow', {'hcForeground': '#ffff00', 'hcBackground': '#000000'})):
        for name in ('sm-vertical', 'sm-baseline', 'sm-horizontal', 'sm-unusable', 'sm-disclose'):
            rows, objects, _ = fx(name)
            c = Case(browser, rows, objects, theme='hc', extra=extra)
            try:
                bad = c.js(HC_JS, [extra['hcForeground'], extra['hcBackground']])
                g.check(f'{label}/{name}: only system foreground/background', not bad, bad[:4])
            finally:
                c.close()


def g14(browser, g):
    themes = (('light', {}), ('dark', {}), ('hc', {'hcForeground': '#ffffff', 'hcBackground': '#000000'}),
              ('hc', {'hcForeground': '#000000', 'hcBackground': '#ffffff'}))
    rows, base, _ = fx('sm-vertical')
    for style in STYLES:
        for theme, extra in themes:
            for size in ((800, 500), (360, 480), (180, 120)):
                objs = json.loads(json.dumps(base))
                objs['smallMultiples']['style'] = style
                c = Case(browser, rows, objs, theme=theme, size=size, extra=extra)
                try:
                    out = c.js(LAYOUT_JS, MIN_PLOT_H)
                    n = c.js("() => document.querySelectorAll('.wf-sm-panel').length")
                    label = f"{style}/{theme}{'-' + extra.get('hcBackground', '') if extra else ''}/{size[0]}x{size[1]}"
                    g.check(f'{label}: layout clean', not out['problems'], out['problems'][:3])
                    g.check(f'{label}: no panel deleted (literal 4)', n == 4, n)
                finally:
                    c.close()


def g15(browser, g):
    rows, objects, _ = fx('sm-vertical')
    states = (('normal', rows, objects, None), ('panel off', rows, {}, None), ('mode on, no panel', fx('sm-no-panel')[0], sm(), None),
              ('empty', fx('sm-novariance')[0], sm(), None),
              ('licence blocked', rows, objects, {'licencePlans': {'isLicenseInfoAvailable': True, 'isLicenseUnsupportedEnv': False, 'plans': []}}))
    for label, r, o, extra in states:
        c = Case(browser, r, o, extra=extra)
        try:
            c.update({'width': 700})
            rc = c.receipts()
            g.check(f'{label}: exactly one terminal event per started update', rc['started'] >= 2 and rc['started'] == rc['finished'] and not rc['failed'],
                    (rc['started'], rc['finished'], rc['failed']))
            if label == 'licence blocked':
                hidden = c.js("() => document.getElementById('host').style.display")
                g.check('licence blocked: visual hidden (gate unchanged)', hidden == 'none', hidden)
        finally:
            c.close()
    # Fix round 2 (reviewer's M5 survived): macOS multi-select is Meta (Cmd), by click and by keyboard, on a mark.
    c = Case(browser, rows, objects)
    try:
        c.js("""([i]) => { const el = document.querySelectorAll('.wf-sm-mark')[i];
            el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
            el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, metaKey: true })); }""", [1])
        sel = c.receipts()['selectCalls']
        g.check('Meta+click is a multi-select (plain click is not)', [s_['multi'] for s_ in sel] == [False, True], sel)
        prevented = c.js("""([i]) => { const el = document.querySelectorAll('.wf-sm-mark')[i]; el.focus();
            const e = new KeyboardEvent('keydown', { key: 'Enter', metaKey: true, bubbles: true, cancelable: true });
            el.dispatchEvent(e); return e.defaultPrevented; }""", [2])
        sel = c.receipts()['selectCalls']
        g.check('Meta+Enter is a multi-select', prevented and len(sel) == 3 and sel[-1]['multi'] is True, sel[-1:])
    finally:
        c.close()
    c = Case(browser, rows, objects)
    try:
        i = 1
        before = c.receipts()['tooltipShows']
        prevented = c.js(KEY_JS, ['.wf-sm-mark', i, 'ArrowRight', True])
        after = c.receipts()
        g.check('keyboard focus shows a tooltip', len(after['tooltipShows']) > len(before))
        g.check('arrow keys move roving focus', prevented and c.js("() => document.activeElement.classList.contains('wf-sm-mark')"))
        esc1 = c.js(KEY_JS, [None, 0, 'Escape', False])
        esc2 = c.js(KEY_JS, [None, 0, 'Escape', False])
        g.check('Escape consumed when it dismisses the keyboard tooltip', esc1 is True)
        g.check('Escape NOT consumed with no local state to dismiss', esc2 is False)
        g.check('Escape does not clear the selection', c.receipts()['clearCalls'] == 0)
        c.js("() => VW.instances.host.visual.destroy()")
        gone = c.js("() => !document.querySelector('.wf-sm')")
        c.js("() => document.getElementById('host').dispatchEvent(new MouseEvent('click', { bubbles: true }))")
        g.check('destroy removes the layer and its listeners', gone and c.receipts()['clearCalls'] == 0)
    finally:
        c.close()


def s9(browser, g):
    labels = ['b', 'B', 'a', 'Ä', '\U0001F600', '�']
    nets = [5, 9, 9, -4, 1, 0]
    rows = [{'category': 'x', 'panel': p, 'start': 100 + i, 'variance': n} for i, (p, n) in enumerate(zip(labels, nets))]
    for sort in ('data', 'netChange', 'endTotal', 'alphabetical'):
        objs = sm(panelSort=sort, maxPanels=12)
        c = Case(browser, rows, objs)
        try:
            got = [p['key'] for p in c.model()['panels']]
            want = [jskey(p['key']) for p in ref.order(ref.panels(rows), sort)]
            g.check(f'panel order {sort} (UTF-16, ties by first row)', got == want, f'{got} vs {want}')
        finally:
            c.close()
    c = Case(browser, rows, sm(panelSort='alphabetical', style='horizontalRanked'))
    try:
        got = [p['key'] for p in c.model()['panels']]
        want = [jskey(p['key']) for p in ref.order(ref.panels(rows), 'netChange')]
        g.check('Horizontal ranked always ranks by net change', got == want, got)
    finally:
        c.close()
    for name, expect in (('sm-horizontal', True), ('sm-unaligned', False)):
        rows2, objects, _ = fx(name)
        c = Case(browser, rows2, objects)
        try:
            shared = c.js("() => document.querySelectorAll('.wf-sm-names').length > 0")
            g.check(f'{name}: shared step axis only when ordered steps match ({expect})', shared is expect)
        finally:
            c.close()
    rows2, objects, _ = fx('sm-vertical')
    c = Case(browser, rows2, objects)
    try:
        seen = {}
        for style in ('verticalBridge', 'baselineBars', 'horizontalRanked', 'verticalBridge'):
            c.update({'objects': sm(style=style)})
            m = c.model()
            want = sum(len(p['levels']) - p['hiddenLevels'] if style == 'baselineBars' else len(p['bridge']) for p in m['panels'])
            g.check(f'switch to {style}: no stale marks', len(c.marks()) == want, f'{len(c.marks())} vs {want}')
            seen.setdefault(style, sorted((p['key'], p['closing']) for p in m['panels']))
            g.check(f'switch to {style}: same closings', seen[style] == seen['verticalBridge'])
    finally:
        c.close()
    # Visible slices only: revertToDefaultDescriptors names every property whatever its visibility.
    pane = """() => { const m = VW.instances.host.visual.getFormattingModel();
        const props = uid => { const c = (m.cards || []).find(x => x.uid === uid) || { groups: [] };
            return c.groups.flatMap(g => g.slices || []).map(s => s.control.properties.descriptor.propertyName); };
        const card = (m.cards || []).find(x => x.uid === 'smallMultiples-card') || {};
        return { sm: props('smallMultiples-card'),
                 toggle: !!(card.topLevelToggle && card.topLevelToggle.control.properties.descriptor.propertyName === 'enabled'),
                 orientation: props('waterfallSettings-card').includes('orientation'),
                 sortBy: props('sortSettings-card').includes('sortBy') }; }"""
    for label, objs, want in (('mode off', {}, ([], True, True, True)),
                              ('mode on (B)', sm(), (['style', 'columns', 'maxPanels', 'independentScales', 'panelSort', 'panelOverflow'], True, False, False)),
                              ('mode on (C)', sm(style='horizontalRanked'), (['style', 'columns', 'maxPanels', 'independentScales', 'panelOverflow'], True, False, False))):
        c = Case(browser, rows2, objs)
        try:
            p = c.js(pane)
            g.check(f'pane {label}', (p['sm'], p['toggle'], p['orientation'], p['sortBy']) == want, p)
        finally:
            c.close()
    for name, hint in (('sm-panel-off', False), ('sm-panel-off-edit', True)):
        rows3, objects, extra = fx(name)
        c = Case(browser, rows3, objects, extra=extra)
        try:
            t = c.text()
            g.check(f'{name}: stated configuration state', 'Small multiples are turned off, so the Panel field is not drawn.' in t)
            g.check(f'{name}: author hint only in edit mode ({hint})', ('Turn on Small multiples in the format pane' in t) is hint)
        finally:
            c.close()


# ── Fix round 1 (Codex review + finish review). Every expectation is a literal in this file. ──────────

POS, NEG = '#00aa44', '#cc0077'   # explicit direction colours, so fills are checkable literals
COLOURS = {'waterfallSettings': {'positiveColor': {'solid': {'color': POS}}, 'negativeColor': {'solid': {'color': NEG}}}}


def row(cat, panel, start, var):
    return {'category': cat, 'panel': panel, 'start': start, 'variance': var}


def c1(browser, g):
    # Net change from the deltas: opening 1e16 + 1 rounds the closing back to 1e16, the net is still +1.
    rows = [row('a', 'Big', 1e16, 1), row('a', 'Half', 0, 0.5)]
    for style in STYLES:
        c = Case(browser, rows, sm(style=style, panelSort='netChange'))
        try:
            m = c.model()
            nets = {p['key']: p['net'] for p in m['panels']}
            g.check(f'{style}: Big net is literally 1', nets.get('s:Big') == 1, nets)
            g.check(f'{style}: Half net is literally 0.5', nets.get('s:Half') == 0.5, nets)
            g.check(f'{style}: ranked Big (+1) before Half (+0.5)', [p['key'] for p in m['panels']] == ['s:Big', 's:Half'], [p['key'] for p in m['panels']])
        finally:
            c.close()
    rows = [row('a', 'Down', 50, -3), row('a', 'Up', 10, 4), row('a', 'Flat', 7, 0), row('b', 'Up', 10, -1)]
    c = Case(browser, rows, sm(style='horizontalRanked'))
    try:
        got = [(p['key'], p['net']) for p in c.model()['panels']]
        g.check('Horizontal ranks by net change (literals Up +3, Flat 0, Down -3)', got == [('s:Up', 3), ('s:Flat', 0), ('s:Down', -3)], got)
    finally:
        c.close()


def c2(browser, g):
    # Fix round 4: with Sum into Other, Max panels is at least 2 (one panel and Other), so a leading panel L stays out
    # and Other sums A, B and C (the fixture used Max panels 1 to put every panel into Other).
    rows = [row('a', 'L', 1, 0), row('a', 'A', 1e308, 0), row('a', 'B', 1e308, 0), row('a', 'C', -1e308, 0)]
    c = Case(browser, rows, sm(maxPanels=2, panelOverflow='sumOther'))
    try:
        p = [x for x in c.model()['panels'] if x['isOther']]
        g.check('one Other panel (summing A, B, C)', len(p) == 1 and p[0]['otherCount'] == 3, [(x['isOther'], x.get('otherCount')) for x in c.model()['panels']])
        g.check('aggregate of 1e308+1e308-1e308 is drawn (status ok)', p and p[0]['status'] == 'ok', p and p[0]['status'])
        g.check('Other opening and closing literally 1e308', p and p[0]['opening'] == 1e308 and p[0]['closing'] == 1e308, p and (p[0]['opening'], p[0]['closing']))
        g.check('no "too large" state', 'too large' not in c.text(), c.text()[:200])
    finally:
        c.close()
    c = Case(browser, [row('a', 'L', 1, 0), row('a', 'A', 1e308, 0), row('a', 'B', 1e308, 0)], sm(maxPanels=2, panelOverflow='sumOther'))
    try:
        p = [x for x in c.model()['panels'] if x['isOther']]
        g.check('an unrepresentable aggregate (2e308) is the overflow state', p and p[0]['status'] == 'overflow', p and p[0]['status'])
    finally:
        c.close()


def f1(browser, g):
    """Codex round 2 #1 (exact fixture): A opens 10, B/C 10000, delta 1 each; Max panels 2, Sum Other, two
    columns, 360x300, six decimals. Other is on its own scale: its tag must render even when the endpoint
    sub-line does not fit, and the footer must not claim every panel is comparable."""
    rows = [row('s0', 'A', 10, 1), row('s0', 'B', 10000, 1), row('s0', 'C', 10000, 1)]
    for style in STYLES:
        objs = dict(sm(maxPanels=2, panelOverflow='sumOther', columns=2, style=style), labelSettings={'displayUnits': 'none', 'decimalPlaces': 6})
        c = Case(browser, rows, objs, size=(360, 300))
        try:
            tags = c.js("""() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => [s.querySelector('.wf-sm-title').__data__.panel.isOther,
                s.querySelectorAll('.wf-sm-own-scale').length])""")
            g.check(f'{style}: "own scale" tag on the Other panel (>= 1)', any(o and n >= 1 for o, n in tags), tags)
            g.check(f'{style}: no tag on the shared-scale panel', all(n == 0 for o, n in tags if not o), tags)
            key = c.js("() => { const k = document.querySelector('.wf-sm-key'); return k ? k.textContent : ''; }")
            g.check(f'{style}: footer excludes panels marked "own scale"', 'except panels marked "own scale"' in key, key)
            out = c.js(LAYOUT_JS, MIN_PLOT_H)
            g.check(f'{style}: layout clean', not out['problems'], out['problems'][:3])
        finally:
            c.close()
    # Complement: no panel on its own scale -> the footer stays unqualified.
    rows, objects, _ = fx('sm-shared-mixed')
    c = Case(browser, rows, objects)
    try:
        key = c.js("() => { const k = document.querySelector('.wf-sm-key'); return k ? k.textContent : ''; }")
        g.check('no own-scale panel: footer unqualified', 'comparable across panels.' in key and 'except' not in key, key)
    finally:
        c.close()


def f3(browser, g):
    """Codex round 2 #3: a panel with a blank measure (opening 100, deltas 5, blank, 7; no segment) must say
    partial in its group summary, with the marks' wording (" (partial)" on the affected totals)."""
    rows = [row('a', 'P', 100, 5), row('b', 'P', 100, None), row('c', 'P', 100, 7),
            row('a', 'Q', 100, 5), row('b', 'Q', 100, 1), row('c', 'Q', 100, 7)]
    for style in STYLES:
        c = Case(browser, rows, sm(style=style))
        try:
            groups = dict(c.js("""() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s =>
                [s.querySelector('.wf-sm-title').__data__.panel.key, s.getAttribute('aria-label')])"""))
            p, q = groups.get('s:P', ''), groups.get('s:Q', '')
            g.check(f'{style}: blank measure -> summary "100 to 112, +12, partial totals" (R5 wording)', p.endswith('100 to 112, +12, partial totals'), p)
            g.check(f'{style}: complete panel summary carries no partial mark', '(partial)' not in q and '100 to 113, +13' in q, q)
            marks = c.js("() => Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => e.getAttribute('aria-label')).filter(a => a.includes('(partial)'))")
            g.check(f'{style}: same " (partial)" wording as the marks', marks and all('(partial)' in m for m in marks), marks[:2])
        finally:
            c.close()


def f4(browser, g):
    """Codex round 2 #4: the precision notice follows configured precision. Independent scales, 0 -> 0.25 at
    zero decimals legitimately reads "too small"; complements: two decimals, or a shared scale, draw bars."""
    rows = [row('a', 'P', 0, 0.25), row('a', 'Q', 0, 0.25)]
    for label, objs, want in [
            ('independent, 0 decimals: notice', dict(sm(independentScales=True), labelSettings={'decimalPlaces': 0}), True),
            ('independent, 2 decimals: bars, no notice', dict(sm(independentScales=True), labelSettings={'decimalPlaces': 2}), False),
            ('shared scale, 0 decimals: bars, no notice', dict(sm(), labelSettings={'decimalPlaces': 0}), False)]:
        for style in STYLES:
            o = json.loads(json.dumps(objs)); o['smallMultiples']['style'] = style
            c = Case(browser, rows, o)
            try:
                m = c.model(); states = c.js(STATES_JS)
                g.check(f'{style} {label}', all(expected_too_small(p, o) == want for p in m['panels'])
                        and (('Values are too small to show at this precision.' in c.text()) == want), (states, c.text()[:120]))
                compare_marks(g, f'{style} {label}', m, c.marks(), style, states, o)
            finally:
                c.close()


def f2(browser, g):
    """Codex round 2 #2: the overflow fallback must keep a representable remainder. Five panels open at 0,
    one step each: 1e308, 1e308, -1e308, -1e308, 1e-310, all summed into Other."""
    vals = [1e308, 1e308, -1e308, -1e308, 1e-310]
    # Fix round 4: with Sum into Other, Max panels is at least 2 (one panel and Other), so a panel L stays out and Other
    # sums the five (the case used Max panels 1 to put every panel into Other). L is first in data order and, with the
    # largest net change (1.5e308), first in the Horizontal grid's ranked order too.
    rows = [row('s0', 'L', 0, 1.5e308)] + [row('s0', f'P{i}', 0, v) for i, v in enumerate(vals)]
    exact = float(sum((Fraction(v) for v in vals), Fraction(0)))   # literal reference, no production code
    want = ref.multiples(rows, max_panels=2, overflow='sumOther')['other']
    g.check('exact-fraction reference is the subnormal 1e-310 (not zero)', exact == 1e-310 and float(want['net']) == exact, (exact, float(want['net'])))
    for style in STYLES:
        c = Case(browser, rows, sm(maxPanels=2, panelOverflow='sumOther', style=style))
        try:
            p = [x for x in c.model()['panels'] if x['isOther']]
            other = p[0] if p else {}
            g.check(f'{style}: Other drawn as a valid aggregate', other.get('isOther') and other.get('status') == 'ok', other.get('status'))
            g.check(f'{style}: net and closing equal the reference 1e-310, not zero', other.get('net') == exact and other.get('closing') == exact
                    and other.get('net') != 0, (other.get('net'), other.get('closing')))
            aria = c.js("() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => s.getAttribute('aria-label')).join(' | ')")
            g.check(f'{style}: accessible panel summary carries the real value', '1e-310' in aria, aria)
        finally:
            c.close()
    # The earlier overflow case keeps passing: [1e308, 1e308, -1e308] -> 1e308.
    c = Case(browser, [row('a', 'L', 1, 0), row('a', 'A', 1e308, 0), row('a', 'B', 1e308, 0), row('a', 'C', -1e308, 0)], sm(maxPanels=2, panelOverflow='sumOther'))
    try:
        p = [x for x in c.model()['panels'] if x['isOther']]
        g.check('openings [1e308, 1e308, -1e308] still aggregate to 1e308', p and p[0]['status'] == 'ok' and p[0]['closing'] == 1e308, p and p[0]['closing'])
    finally:
        c.close()


F5_FORMATS = [None, '0', '0.00', '#,##0', '#,##0.##', '0.0#', 'General', '$#,##0', '$#,##0.00', '$0.00', '£#,##0.0',
              '€ #,##0', '¥#,##0', 'R$ #,##0.00', '#,##0 "kr"', '"$"#,##0.00', '0.00%', '0.##%', '#,0.00;(#,0.00)',
              '$#,##0;($#,##0)', '\\$#,0.00;(\\$#,0.00);\\$#,0.00', '0.0;-0.0;"zero"']
F5_LOCALES = [None, 'en-US', 'de-DE', 'fr-FR', 'en-IN', 'ja-JP', 'ar-EG', 'de-CH']
F5_VALUES = [0, -0.0, 0.004, -0.004, 0.5, -0.5, 1.005, 12.345, -12.345, 999.5, 999.9999, 1234.5, -1234.5, 999999.5,
             123456789.123, -9.87e9, 1e15, 1e-310, 5e-324, 1.7976931348623157e308, -1e308]
TLS_COUNT_JS = """() => { if (!window.__tls) { const orig = Number.prototype.toLocaleString; window.__tls = {n: 0};
    Number.prototype.toLocaleString = function (...a) { if (a.length > 1) window.__tls.n++; return orig.apply(this, a); }; }
  window.__tls.n = 0; VW.instances.host.visual.smFmtCache.clear(); }"""


def f5(browser, g):
    """Small multiples formats as the single chart does. (a) Every format/locale/units/places/value gives the same
    string as the shared formatter path the single chart uses; (b) fix round 8 (Step S): smModelNumber prints exactly
    formatModelNumber's text on every B3 row. Codex round 2 #5's cached Intl.NumberFormat path (no per-value
    toLocaleString on a cold draw) is retired; the cold-draw cost is held by tests/sm_timing.py."""
    c = Case(browser, [row('a', 'P', 100, 5), row('b', 'P', 100, -3)], sm())
    try:
        res = c.js("""([formats, locales, values]) => { const v = VW.instances.host.visual; const units = ['auto', 'none', 'thousands', 'millions', 'billions'];
            const saved = [v.modelFormat, v.hostLocale]; let n = 0, over = 0; const bad = [];
            for (const f of formats) for (const l of locales) for (const u of units) for (const d of [0, 1, 2, 4]) for (const x of values) {
              v.modelFormat = f; v.hostLocale = l === null ? undefined : l; n++;
              const want = v.formatMeasure(x, u, d), got = v.formatMeasure(x, u, d, v.smModelNumber);
              // Fix round 7 (review 7 item 9): where the shared formatter overflows a finite percent to "∞%" (x * 100
              // past the largest double), Small multiples prints the finite digits instead; there it must hold no
              // infinity and keep the shared formatter's text after the number. Everywhere else: equal.
              const overflow = Number.isFinite(x) && /∞|Infinity/.test(want);
              if (overflow) { over++; if ((/∞|Infinity/.test(got) || !/[0-9]%/.test(got)) && bad.length < 6) bad.push([f, l, u, d, x, want, got]); continue; }
              if (want !== got && bad.length < 6) bad.push([f, l, u, d, x, want, got]); }
            [v.modelFormat, v.hostLocale] = saved; return {n, over, bad}; }""", [F5_FORMATS, F5_LOCALES, F5_VALUES])
        g.check(f'cached formatter equals the shared formatter on {res["n"]} format/locale/units/places/value combinations ({res["over"]} finite percent overflows held to finite digits instead)',
                res['n'] == len(F5_FORMATS) * len(F5_LOCALES) * 5 * 4 * len(F5_VALUES) and not res['bad'], res['bad'])
        # Fix round 8 (Step S, shared fa1de0ba): Small multiples prints exactly the shared formatModelNumber's text
        # (the cached Intl path is retired). Every B3 row (this repo's oracle rows plus the shared placement rows),
        # en-US, through smModelNumber, against the shared formatter run in node (tests/nf_rows.cjs).
        import subprocess
        rows = json.loads(subprocess.run(['node', str(Path(__file__).resolve().parent / 'nf_rows.cjs')], capture_output=True, text=True, check=True).stdout)
        bad = c.js("""(rows) => { const v = VW.instances.host.visual; const dec = x => typeof x === 'string' ? Number(x) : x; const bad = [];
            for (const [x, f, want] of rows) { let got; try { got = String(v.smModelNumber(dec(x), f, 'en-US')); } catch (e) { got = 'THROW'; }
              if (got !== want && bad.length < 6) bad.push([x, f, want, got]); }
            return bad; }""", rows)
        g.check(f'Small multiples prints formatModelNumber\'s text on all {len(rows)} B3 rows', len(rows) > 3000 and not bad, bad)
    finally:
        c.close()


def r1_num(x, signed=False):
    """Literal "#,##0.00" en-US for values that are exact in binary at two places (multiples of 0.25)."""
    x = Fraction(x)
    body = f'{abs(float(x)):,.2f}'
    return ('+' if signed and x > 0 else '-' if x < 0 else '') + body


R1_ITEMS_JS = """() => Array.from(document.querySelectorAll('.wf-sm-mark')).map((el, i) => { const d = el.__data__;
  return {i, panel: d.panel.label, kind: d.step ? d.step.kind : d.level ? 'level' : 'panel',
          row: d.step ? d.step.rowIndex : d.level ? d.level.rowIndex : null, aria: el.getAttribute('aria-label')}; })"""
R1_SHOW_JS = """([i, how]) => { const el = document.querySelectorAll('.wf-sm-mark')[i]; const r = VW.instances.host.receipts;
  const n = r.tooltipShows.length;
  if (how === 'focus') el.focus(); else { const b = el.getBoundingClientRect();
    el.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, cancelable: true, clientX: b.x + b.width / 2, clientY: b.y + b.height / 2})); }
  const shown = r.tooltipShows.slice(n); if (how === 'focus') el.blur();
  return shown.length ? shown[shown.length - 1].items : null; }"""


def r1(browser, g):
    """Fix round 3 R1: tooltip and accessible-name VALUES. Every mark of two complete panels in all three styles:
    pointer tooltip, focus tooltip and aria label each equal the literal items built from the independent
    reference (Running Total = cumEnd, Change = the step's delta, Opening/Closing/Change on panel items)."""
    rows = [row('Price', 'North', 1000.5, 120.25), row('Volume', 'North', 1000.5, -80.5), row('Mix', 'North', 1000.5, 35.75),
            row('Price', 'South', 800.25, -12.5), row('Volume', 'South', 800.25, 42.25), row('Mix', 'South', 800.25, 7.75)]
    refp = {p['label']: p for p in ref.panels(rows)}
    names = {i: r['category'] for i, r in enumerate(rows)}
    for style in STYLES:
        c = Case(browser, rows, dict(sm(style=style), labelSettings={'displayUnits': 'none', 'decimalPlaces': 2}),
                 extra={'formats': {'variance': '#,##0.00', 'start': '#,##0.00'}})
        try:
            items = c.js(R1_ITEMS_JS)
            checked, bad = 0, []
            for m in items:
                rp = refp[m['panel']]
                want = [['Panel', m['panel']]]
                if m['kind'] == 'start':
                    want.append(['Forecast', r1_num(rp['opening'])])
                elif m['kind'] == 'end':
                    want.append(['Actual', r1_num(rp['closing'])])
                elif m['kind'] == 'level':
                    j = rp['rows'].index(m['row'])
                    want += [[names[m['row']], r1_num(rp['levels'][j])], ['Change', r1_num(ref.reading(rows[m['row']]['variance']), True)]]
                elif m['kind'] == 'panel':
                    want += [['Opening', r1_num(rp['opening'])], ['Closing', r1_num(rp['closing'])], ['Change', r1_num(rp['net'], True)]]
                else:
                    b = next(b for b in rp['bridge'] if b[4] == m['row'])
                    want += [[names[m['row']], r1_num(b[1], True)], ['Running Total', r1_num(b[3])]]
                aria = ', '.join(f'{k}: {v}' for k, v in want)
                pointer = c.js(R1_SHOW_JS, [m['i'], 'pointer'])
                focus = c.js(R1_SHOW_JS, [m['i'], 'focus'])
                checked += 1
                if m['aria'] != aria or pointer != want or focus != want:
                    bad.append((m['panel'], m['kind'], m['row'], aria, m['aria'], pointer, focus))
            kinds = sorted({m['kind'] for m in items})
            g.check(f'{style}: {checked} marks, pointer + focus tooltip + aria equal the reference ({kinds})',
                    checked >= 6 and not bad and {m['panel'] for m in items} == {'North', 'South'}, bad[:2])
        finally:
            c.close()


def r2(browser, g):
    """Fix round 3 R2: the notice says "summed into Other" only when Other is drawn as a sum. Three hidden-panel
    states that leave Other unsummed (step orders differ, no opening, total too large) say "could not be summed";
    the summed complement keeps the old sentence."""
    keep = [row('Jan', 'A', 10, 50), row('Feb', 'A', 10, 60)]   # the largest net: A stays drawn in every style
    cases = [
        ('summed', keep + [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, 2), row('Jan', 'C', 20, 3), row('Feb', 'C', 20, 4)],
         '2 panels summed into Other (additive values).', None),
        ('step orders differ', keep + [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, 2), row('Feb', 'C', 20, 3), row('Jan', 'C', 20, 4)],
         '2 panels over the limit could not be summed (see Other).', 'otherIncompatible'),
        ('no opening', keep + [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, 2), row('Jan', 'C', None, 3), row('Feb', 'C', None, 4)],
         '2 panels over the limit could not be summed (see Other).', 'otherIncomplete'),
        ('too large', keep + [row('Jan', 'B', 1e308, 1), row('Feb', 'B', 1e308, 2), row('Jan', 'C', 1e308, 3), row('Feb', 'C', 1e308, 4)],
         '2 panels over the limit could not be summed (see Other).', 'overflow'),
    ]
    for label, rows, want, status in cases:
        for style in STYLES:
            c = Case(browser, rows, sm(maxPanels=2, panelOverflow='sumOther', style=style))
            try:
                other = [p for p in c.model()['panels'] if p.get('isOther')]
                notes = c.js("() => Array.from(document.querySelectorAll('.wf-sm-note')).map(e => e.textContent)")
                ok_state = other and (other[0]['status'] == status if status else other[0]['status'] == 'ok')
                g.check(f'{style} {label}: notice "{want}"', ok_state and want in notes
                        and (status is None or not any('summed into Other' in n for n in notes)), (other and other[0]['status'], notes))
            finally:
                c.close()


def r3(browser, g):
    """Fix round 3 R3: "rows omitted" counts only rows behind a drawn total (displayed ok panels, an Other drawn
    as a sum). Decision: rows in hidden panels, panels with no totals or an unsummed Other stay silent; the
    hidden panels are already disclosed by "N of M panels not shown". Visible complete panels never read partial."""
    A = [row('Jan', 'A', 10, 20), row('Feb', 'A', 10, 30)]
    B = [row('Jan', 'B', 10, 15), row('Feb', 'B', 10, 25)]
    C_gap = [row('Jan', 'C', 10, 1), row('Feb', 'C', 10, None)]
    cases = [
        ('only a hidden panel has a blank: silent', A + B + C_gap, sm(maxPanels=2), None),
        ('a drawn panel has a blank: counted', A + [row('Jan', 'B', 10, 15), row('Feb', 'B', 10, None)], sm(maxPanels=2), '1 row omitted'),
        ('a summed panel has a blank, Other drawn: counted', A + B + C_gap + [row('Jan', 'D', 10, 2), row('Feb', 'D', 10, 3)],
         sm(maxPanels=2, panelOverflow='sumOther'), '1 row omitted'),
        ('summed blank but Other not summed (no opening): silent', A + B + C_gap + [row('Jan', 'D', None, 2), row('Feb', 'D', None, 3)],
         sm(maxPanels=2, panelOverflow='sumOther'), None),
        ('a drawn panel with no opening has a blank: silent', A + [row('Jan', 'B', None, 15), row('Feb', 'B', None, None)], sm(maxPanels=2), None),
    ]
    for label, rows, objs, want in cases:
        for style in STYLES:
            o = json.loads(json.dumps(objs)); o['smallMultiples']['style'] = style
            c = Case(browser, rows, o)
            try:
                notes = ' | '.join(c.js("() => Array.from(document.querySelectorAll('.wf-sm-note')).map(e => e.textContent)"))
                groups = c.js("""() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => [s.querySelector('.wf-sm-title').__data__.panel.key, s.getAttribute('aria-label')])""")
                a_sum = dict(groups).get('s:A', '')
                ok = (want in notes) if want else ('omitted' not in notes)
                g.check(f'{style} {label}', ok and a_sum and 'partial' not in a_sum, (notes, a_sum))
            finally:
                c.close()


def r6(browser, g):
    """Fix round 3 R6: negative zero. -0 and 0 must not share a cache entry's sign (a true 0 printed "-0.0%"),
    and a negative that rounds to zero prints as zero under a single-section format; a nonzero keeps its sign
    and a sectioned format keeps the shared formatter's rendering."""
    fmts = {'formats': {'variance': '0.0%', 'start': '0.0%'}}
    objs = dict(sm(), labelSettings={'decimalPlaces': 1})
    for order in (('A', '@@-0', 'B', 0), ('A', 0, 'B', '@@-0')):
        rows = [row('x', order[0], 0.5, order[1]), row('x', order[2], 0.5, order[3])]
        c = Case(browser, rows, objs, extra=fmts)
        try:
            drawn = c.js("""() => Array.from(document.querySelectorAll('section.wf-sm-panel')).map(s =>
                [s.querySelector('.wf-sm-net').textContent, s.querySelector('.wf-sm-sub').textContent, s.getAttribute('aria-label')])""")
            txt = json.dumps(drawn, ensure_ascii=False)
            g.check(f'panels {order}: no "-0" anywhere in header or summary', drawn and '-0' not in txt and '−0' not in txt, txt)
        finally:
            c.close()
    c = Case(browser, [row('x', 'A', 0.5, 0.001), row('x', 'B', 0.5, 0.002)], objs, extra=fmts)
    try:
        res = c.js("""() => { const v = VW.instances.host.visual; v.smFmtCache.clear();
            const negFirst = [v.smFmt(-0, 'auto', 1), v.smFmt(0, 'auto', 1)]; v.smFmtCache.clear();
            const posFirst = [v.smFmt(0, 'auto', 1), v.smFmt(-0, 'auto', 1)];
            const tiny = v.smFmt(-0.0001, 'auto', 1), real = v.smFmt(-0.002, 'auto', 1);
            const saved = v.modelFormat; v.modelFormat = '0.0%;(0.0%)'; v.smFmtCache.clear();
            const sectioned = [v.smFmt(-0.0001, 'auto', 1), v.formatMeasure(-0.0001, 'auto', 1)];
            v.modelFormat = saved; v.smFmtCache.clear();
            return {negFirst, posFirst, tiny, real, sectioned}; }""")
        g.check('-0 then 0 and 0 then -0 both print "0.0%"', res['negFirst'] == ['0.0%', '0.0%'] and res['posFirst'] == ['0.0%', '0.0%'], res)
        g.check('-0.0001 at 0.0% prints "0.0%" (rounds to zero, no minus)', res['tiny'] == '0.0%', res['tiny'])
        g.check('-0.002 at 0.0% keeps its sign "-0.2%"', res['real'] == '-0.2%', res['real'])
        g.check('sectioned format: the shared formatter decides', res['sectioned'][0] == res['sectioned'][1], res['sectioned'])
    finally:
        c.close()


R5_JS = """() => Array.from(document.querySelectorAll('section.wf-sm-panel')).map(s => {
  const pm = s.querySelector('.wf-sm-title').__data__.panel;
  const marks = Array.from(s.querySelectorAll('.wf-sm-mark')).map(e => [e.__data__.step ? e.__data__.step.kind : 'level',
      e.__data__.level ? e.__data__.level.partial : e.__data__.step ? e.__data__.step.partial : null, e.getAttribute('aria-label')]);
  return {key: pm.key, head: s.querySelector('.wf-sm-head').textContent, sub: s.querySelector('.wf-sm-sub') ? s.querySelector('.wf-sm-sub').textContent : null,
          net: s.querySelector('.wf-sm-net').textContent, summary: s.getAttribute('aria-label'),
          values: Array.from(s.querySelectorAll('.wf-sm-value')).map(e => e.textContent), marks}; })"""


def r5(browser, g):
    """Fix round 3 R5: one partial form. For a blank measure AND for host-truncated data: exactly one visible
    marker on the panel header (end of the sub-line, or alone in the sub-line row when the endpoints do not
    fit), none on the net; the summary ends ", partial totals" and carries no "(partial)"; the closing tooltip
    and any drawn closing label carry " (partial)"; a complete panel carries no mark at all."""
    rows = [row('a', 'P', 100, 5), row('b', 'P', 100, None), row('c', 'P', 100, 7),
            row('a', 'Q', 100, 5), row('b', 'Q', 100, 1), row('c', 'Q', 100, 7)]
    for cause, extra in [('blank measure', {}), ('host-truncated', {'segment': True})]:
        for style in STYLES:
            c = Case(browser, rows, sm(style=style), extra=extra)
            try:
                got = {x['key']: x for x in c.js(R5_JS)}
                P, Q = got['s:P'], got['s:Q']
                header = P['head'] + (P['sub'] or '')
                g.check(f'{style} {cause}: one header marker, at the end of the sub-line, none on the net',
                        header.count('partial') == 1 and (P['sub'] or '').endswith(' (partial)') and 'partial' not in P['net'], (P['head'], P['sub']))
                g.check(f'{style} {cause}: summary ends ", partial totals", no "(partial)"',
                        P['summary'].endswith(', partial totals') and '(partial)' not in P['summary'], P['summary'])
                closing = [m for m in P['marks'] if m[0] == 'end'] or [P['marks'][-1]]
                g.check(f'{style} {cause}: closing tooltip/aria marked " (partial)"', '(partial)' in closing[0][2], closing[0][2])
                labelled = [v for v in P['values'] if v.startswith('112')]
                g.check(f'{style} {cause}: a drawn closing label is marked', all(v.endswith(' (partial)') for v in labelled), P['values'])
                q = json.dumps(Q)
                want_q = 'partial' not in q if cause == 'blank measure' else Q['summary'].endswith(', partial totals')
                g.check(f'{style} {cause}: complete panel Q ' + ('unmarked' if cause == 'blank measure' else 'marked by the host rule'), want_q, Q['summary'])
            finally:
                c.close()
    # Endpoints that do not fit on one line: the sub-line wraps for the grid (fix round 7 E1 replaced the earlier
    # rule, which dropped the range from every panel and kept the marker alone); the single marker stays at its end.
    wide = [row('a', 'P', 123456789.25, 5.5), row('b', 'P', 123456789.25, None), row('a', 'Q', 223456789.25, 1.25)]
    c = Case(browser, wide, dict(sm(columns=2), labelSettings={'displayUnits': 'none', 'decimalPlaces': 2}), size=(300, 420))
    try:
        got = {x['key']: x for x in c.js(R5_JS)}
        P, Q = got['s:P']['sub'] or '', got['s:Q']['sub'] or ''
        g.check('endpoints do not fit: P and Q keep both endpoints (wrapped), one marker, at the end of P',
                '123456789.25' in P and P.endswith(' (partial)') and P.count('partial') == 1
                and '223456789.25' in Q and 'partial' not in Q, (P, Q))
    finally:
        c.close()


R8_JS = """() => Array.from(document.querySelectorAll('section.wf-sm-panel')).map(s => {
  const t = s.querySelector('.wf-sm-title'); const m = s.querySelector('.wf-sm-mark');
  return [t.__data__.panel.key, t.textContent, s.getAttribute('aria-label'), m ? m.getAttribute('aria-label') : null]; })"""


def r8(browser, g):
    """Fix round 3 R8: number 1 vs text "1", and blank vs text "(Blank)", are separate panels that read alike.
    Only on a collision: the non-blank colliders carry their value type in the title, the group label and the
    tooltip/aria Panel name; the blank keeps "(Blank)"; a non-colliding name is unchanged."""
    rows = [row('a', 1, 10, 6), row('a', '1', 20, 2), row('a', None, 30, 3), row('a', '(Blank)', 40, 4), row('a', 'North', 50, 5)]
    want = {'n:1': '1 (number)', 's:1': '1 (text)', 'null': '(Blank)', 's:(Blank)': '(Blank) (text)', 's:North': 'North'}
    for style in STYLES:
        c = Case(browser, rows, sm(style=style))
        try:
            got = {k: (title, group, mark) for k, title, group, mark in c.js(R8_JS)}
            bad = [(k, got.get(k)) for k, name in want.items() if not got.get(k) or got[k][0] != name
                   or not got[k][1].startswith(name + ': ') or not (got[k][2] or '').startswith(f'Panel: {name},')]
            g.check(f'{style}: titles, group labels and Panel names disambiguated only on collision', not bad and len(got) == 5, bad)
        finally:
            c.close()
    c = Case(browser, [row('a', 1, 10, 6), row('a', 'North', 50, 5)], sm())
    try:
        titles = sorted(t for _, t, _, _ in c.js(R8_JS))
        g.check('no collision: names unchanged ("1", "North")', titles == ['1', 'North'], titles)
    finally:
        c.close()


R7_JS = """() => { const h = s => { const e = document.querySelector(s); return e ? e.getBoundingClientRect().height : 0; };
  const p = Array.from(document.querySelectorAll('.wf-sm-key p'));
  return {root: h('.wf-sm'), key: h('.wf-sm-key'), grid: h('.wf-sm-scroll'), lines: p.length,
          label: p.map(e => e.getAttribute('aria-label')).join('|'), title: p.map(e => e.getAttribute('title')).join('|'),
          text: p.map(e => e.textContent).join(' '), lineH: p.length ? p[0].getBoundingClientRect().height : 0}; }"""


def r7(browser, g):
    """Fix round 3 R7: at 180 x 200 the Bars against baseline key took 104 px and the grid 72 px. Past a quarter
    of the height the key collapses to one line, its full text kept as the line's accessible name and title; the
    grid gets at least 60% of the height in every style. A roomy card keeps the wrapped key (no collapse)."""
    rows, objects, extra = fx('sm-vertical')
    key_full = None
    for style in STYLES:
        o = json.loads(json.dumps(objects)); o.setdefault('smallMultiples', {})['style'] = style
        c = Case(browser, rows, o, extra=extra, size=(180, 200))
        try:
            m = c.js(R7_JS)
            share = m['grid'] / m['root'] if m['root'] else 0
            g.check(f'{style} 180x200: grid {m["grid"]:.0f}/{m["root"]:.0f} px >= 60%', share >= 0.6, m)
            if style == 'baselineBars':
                g.check('baselineBars 180x200: key collapsed to one line, full text as aria-label and title',
                        m['lines'] == 1 and m['key'] <= m['lineH'] + 8 and m['label'].startswith('Bars show the running level')
                        and m['label'] == m['title'] and 'Shared scale' in m['label'], m)
                key_full = m['label']
        finally:
            c.close()
    o = json.loads(json.dumps(objects)); o.setdefault('smallMultiples', {})['style'] = 'baselineBars'
    c = Case(browser, rows, o, extra=extra, size=(600, 400))
    try:
        m = c.js(R7_JS)
        g.check('baselineBars 600x400: key not collapsed (wrapped lines, no aria-label), same words',
                m['lines'] >= 2 and m['label'].strip('|') == '' and key_full and m['text'] == key_full, m)
    finally:
        c.close()


R4_ESC_JS = """(target) => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  const el = target === 'body' ? document.body : document.getElementById('host');
  const e = new KeyboardEvent('keydown', {key: 'Escape', bubbles: true, cancelable: true}); el.dispatchEvent(e);
  const r = VW.instances.host.receipts; return [e.defaultPrevented, r.tooltipHides, r.clearCalls]; }"""


def r4(browser, g):
    """Fix round 3 R4: Escape in Small multiples, in order: owned tooltip first, then clear a selection, then left
    to the host (not consumed). A pointer tooltip is dismissed with focus outside the layer (page body, visual
    root). The single chart keeps its own Escape (always clears, consumed)."""
    rows, objects, extra = fx('sm-vertical')
    for where in ('body', 'host'):
        c = Case(browser, rows, objects, extra=extra)
        try:
            c.js(EVENT_JS, ['.wf-sm-mark', 2, 'click'])             # select a mark
            c.js(EVENT_JS, ['.wf-sm-mark', 2, 'mousemove'])         # pointer tooltip
            start = c.receipts()
            e1 = c.js(R4_ESC_JS, where)
            e2 = c.js(R4_ESC_JS, where)
            e3 = c.js(R4_ESC_JS, where)
            g.check(f'focus on {where}: 1st Escape dismisses the pointer tooltip only (consumed, no clear)',
                    e1[0] is True and e1[1] > start['tooltipHides'] and e1[2] == start['clearCalls'], (start['tooltipHides'], start['clearCalls'], e1))
            g.check(f'focus on {where}: 2nd Escape clears the selection (consumed)', e2[0] is True and e2[2] == e1[2] + 1, e2)
            g.check(f'focus on {where}: 3rd Escape is left to the host (not consumed, no clear)', e3[0] is False and e3[2] == e2[2], e3)
        finally:
            c.close()
    c = Case(browser, rows, objects, extra=extra)
    try:
        e = c.js(R4_ESC_JS, 'body')
        g.check('nothing shown, nothing selected: Escape not consumed', e[0] is False and e[2] == 0, e)
    finally:
        c.close()
    plain = [{'category': k, 'start': 100, 'variance': v} for k, v in [('a', 5), ('b', -3), ('c', 7)]]
    c = Case(browser, plain, {})
    try:
        bar = c.js("""() => { const b = document.querySelector('.wf-bar[tabindex]'); if (!b) return null; b.focus();
            const e = new KeyboardEvent('keydown', {key: 'Escape', bubbles: true, cancelable: true}); b.dispatchEvent(e);
            return [e.defaultPrevented, VW.instances.host.receipts.clearCalls]; }""")
        g.check('single chart: Escape on a bar still clears and is consumed (legacy unchanged)', bar and bar[0] is True and bar[1] == 1, bar)
    finally:
        c.close()


SRC = Path(__file__).resolve().parent.parent / 'src'
RES_PATH = Path(__file__).resolve().parent.parent / 'stringResources' / 'en-US' / 'resources.resjson'
TS_STR = r'"((?:[^"\\]|\\.)*)"'
# Literals the guard allows in Small multiples code, each with its reason.
V1_ALLOWED = {
    'Running Total': 'the single chart renders the same tooltip literal (shared wording, left as it is)',
    'Escape': 'a KeyboardEvent key name, never shown',
    'Segoe UI, Tahoma, Geneva, Verdana, sans-serif': 'the default font stack, never shown',
    'Forecast': 'the single chart\'s Start label default (format pane, shared by both modes)',
    'Actual': 'the single chart\'s End label default (format pane, shared by both modes)',
    'Other': 'the fallback of the shared Overflow_Other resource the single chart also reads',
}


def v1_sm_sources():
    """Small multiples code: multiples.ts and multiplesRenderers.ts whole, and visual.ts from renderSmallMultiples
    to smDatumFrom (the layer's text and tooltips), plus the smText/smFill helpers."""
    vis = (SRC / 'visual.ts').read_text()
    a, b = vis.index('    private renderSmallMultiples('), vis.index('    private smDatumFrom(')
    h0 = vis.index('    private smText(')
    h1 = vis.index('    private isEditMode(')
    return {'multiples.ts': (SRC / 'multiples.ts').read_text(), 'multiplesRenderers.ts': (SRC / 'multiplesRenderers.ts').read_text(),
            'visual.ts[sm]': vis[h0:h1] + vis[a:b]}


def v1_strip_comments(src):
    import re
    src = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
    return re.sub(r'(^|[^:"\'`\\])//[^\n]*', r'\1', src)


def v1_literals(src):
    """Visible-text literals left after removing every smText/smFill call's key and fallback."""
    import re
    code = v1_strip_comments(src)
    code = re.sub(r'\bsm(?:Text|Fill)\(\s*"[A-Za-z0-9_]+"\s*,\s*' + TS_STR, 'L10N(', code)
    found = []
    for m in re.finditer(TS_STR, code):
        s = m.group(1)
        if s in V1_ALLOWED:
            continue
        if re.fullmatch(r'[A-Z][a-z]+(?: [A-Za-z]+)*[.!?]?', s) or (re.search(r'[a-z]{2,} [a-z]{2,} [a-z]{2,}', s) and not re.search(r'[-.#]', s)):
            found.append(s)
    for m in re.finditer(r'`((?:[^`\\]|\\.)*)`', code):
        static = re.sub(r'\$\{[^}]*\}', '\u0000', m.group(1))
        if re.search(r'(^|[\s(\u0000])[A-Za-z]{3,}($|[\s).,;:\u0000])', static):
            found.append(m.group(1))
    return found


V1_PSEUDO_JS = """() => {
  const q = (s, f) => Array.from(document.querySelectorAll(s)).map(f);
  return { notes: q('.wf-sm-note', e => e.textContent), keys: q('.wf-sm-key p', e => e.textContent),
    feet: q('.wf-sm-foot p', e => e.textContent), titles: q('.wf-sm-title', e => [e.textContent, e.getAttribute('aria-label')]),
    groups: q('.wf-sm-panel', e => e.getAttribute('aria-label')), subs: q('.wf-sm-sub span:first-child', e => e.textContent),
    names: q('.wf-sm-name', e => e.textContent) }; }"""
V1_TIP_JS = """() => { const v = VW.instances.host.visual; const p = v.smModel.panels.find(x => x.status === 'ok' && !x.isOther);
  return v.smTooltipItems({ panel: p }).map(i => i.displayName); }"""


def v1(browser, g):
    """Fix round 4 V1: Small multiples text is localisable. (a) every key the Small multiples code reads exists in
    resources.resjson and its in-code fallback equals the resource; (b) no visible text is assembled from literals
    in Small multiples code (guard over the source, with a reasoned allow-list); (c) rendered with a pseudo-locale
    resource set (every value wrapped in brackets), every notice, key line, footer, title, group name, sub-line,
    closing caption and panel tooltip label comes out wrapped, so it came from resources."""
    import re
    res = json.loads(RES_PATH.read_text(encoding='utf-8'))
    srcs = v1_sm_sources()
    missing, drift, keys = [], [], set()
    for name, src in srcs.items():
        code = v1_strip_comments(src)
        for m in re.finditer(r'\b(?:sm(?:Text|Fill)|getDisplayName)\(\s*"([A-Za-z0-9_]+)"(?:\s*\)|\s*,\s*' + TS_STR + ')', code):
            key, fallback = m.group(1), m.group(2)
            keys.add(key)
            if key not in res:
                missing.append(f'{name}:{key}')
            elif fallback is not None and json.loads('"' + fallback + '"') != res[key]:
                drift.append((key, json.loads('"' + fallback + '"'), res[key]))
    g.check(f'every key read by Small multiples code exists in resources.resjson ({len(keys)} keys)', keys and not missing, missing)
    g.check('every in-code fallback equals its resource', not drift, drift[:3])
    lits = [(n, s) for n, src in srcs.items() for s in v1_literals(src)]
    g.check('no visible text assembled from literals in Small multiples code', not lits, lits[:6])

    W = lambda v: f'⟪{v}⟫'   # noqa: E731
    pseudo = {k: W(v) for k, v in res.items()}
    wrapped = lambda s: s.startswith('⟪')   # noqa: E731
    A = [row('Jan', 'A', 10, 50), row('Feb', 'A', 10, 60)]
    B = [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, 2)]
    C = [row('Jan', 'C', 20, 3), row('Feb', 'C', 20, 4)]
    C_rev = [row('Feb', 'C', 20, 3), row('Jan', 'C', 20, 4)]
    long = [row(f'S{i}', 'L', 100, i + 1) for i in range(6)] + [row(f'S{i}', 'M', 50, -(i + 1)) for i in range(6)]
    cases = [
        ('panels not shown', A + B + C, sm(maxPanels=2), 'notes', 1),
        ('summed into Other', A + B + C + [row('Jan', 'D', 5, 1), row('Feb', 'D', 5, 1)], sm(maxPanels=2, panelOverflow='sumOther'), 'notes', 1),
        ('not summed', A + B + C_rev, sm(maxPanels=2, panelOverflow='sumOther'), 'notes', 1),
        ('rows omitted (one)', A + [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, None)], sm(), 'notes', 1),
        ('rows omitted (two)', A + [row('Jan', 'B', 10, None), row('Feb', 'B', 10, None), row('Mar', 'B', 10, 3)], sm(), 'notes', 1),
        ('hidden steps', long, dict(sm(style='baselineBars'), sortSettings={'maxCategories': 3}), 'feet', 1),
    ]
    for label, rows_, objs, where, need in cases:
        for style in ([objs['smallMultiples']['style']] if 'style' in objs['smallMultiples'] else STYLES):
            o = json.loads(json.dumps(objs)); o['smallMultiples']['style'] = style
            c = Case(browser, rows_, o, extra={'strings': pseudo})
            try:
                t = c.js(V1_PSEUDO_JS)
                lines = [x for x in t[where] if x]
                g.check(f'{style} {label}: {where} from resources', len(lines) >= need and all(wrapped(x) and x.endswith('⟫') for x in lines), lines)
                g.check(f'{style} {label}: every notice and key line from resources',
                        all(wrapped(x) for x in t['notes'] + t['keys'] + t['feet'] if x), t['notes'] + t['keys'] + t['feet'])
                g.check(f'{style} {label}: group names, title names and sub-lines from resources',
                        t['groups'] and all(wrapped(x) for x in t['groups'])
                        and all(wrapped(a) for _, a in t['titles'] if a)
                        and all(wrapped(x) for x in t['subs'] if x),
                        (t['groups'][:2], t['titles'][:2], t['subs'][:2]))
                if label == 'summed into Other':
                    g.check(f'{style}: Other panel title from resources', any(x == W(W('Other') + ' (3 panels)') for x, _ in t['titles']), t['titles'])
                if style == 'baselineBars' and label == 'rows omitted (one)':   # X4: last driver blank, the closing has its own slot
                    g.check(f'{style} {label}: the closing slot is named by the End label, no caption',
                            not any('= ' in x for x in t['names']) and t['names'][-1].startswith('Actual'), t['names'][-4:])
                elif style == 'baselineBars' and label != 'hidden steps':   # hidden levels: the last bar is not the closing
                    cap = [x for x in t['names'] if '⟪= ' in x]
                    g.check(f'{style} {label}: closing caption from resources', cap, t['names'][-4:])
                tips = c.js(V1_TIP_JS)
                g.check(f'{style} {label}: panel tooltip labels from resources', tips and all(wrapped(x) for x in tips), tips)
            finally:
                c.close()


def v2(browser, g):
    """Fix round 4 V2: the rows-omitted notice is a sentence like the other notices (colon, comma, full stop), in
    its singular and plural forms, in every style. The single chart's own category notice is legacy and keeps its
    wording (checked so the change cannot bleed into it)."""
    A = [row('Jan', 'A', 10, 50), row('Feb', 'A', 10, 60)]
    cases = [
        ('one', A + [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, None)], '1 row omitted: no numeric value, so totals are partial.'),
        ('two', A + [row('Jan', 'B', 10, None), row('Feb', 'B', 10, None), row('Mar', 'B', 10, 3)],
         '2 rows omitted: no numeric value, so totals are partial.'),
    ]
    for label, rows_, want in cases:
        for style in STYLES:
            c = Case(browser, rows_, sm(style=style))
            try:
                notes = c.js("() => Array.from(document.querySelectorAll('.wf-sm-note')).map(e => e.textContent)")
                g.check(f'{style} {label}: notice is the sentence "{want}"', want in notes and not any(' - ' in n for n in notes), notes)
            finally:
                c.close()
    plain = [{'category': 'a', 'start': 100, 'variance': 5}, {'category': 'b', 'start': 100, 'variance': None},
             {'category': 'c', 'start': 100, 'variance': 7}]
    c = Case(browser, plain, {})
    try:
        t = c.js("() => document.body.textContent")
        g.check('single chart: legacy notice wording unchanged', '1 category omitted - no numeric value; totals are partial' in t, t[:200])
    finally:
        c.close()


V3_JS = """() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(sec => {
  const box = sec.getBoundingClientRect();
  const marks = Array.from(sec.querySelectorAll('.wf-sm-mark')).map(e => { const d = e.__data__, s = d.step, l = d.level;
    const r = e.querySelector('.wf-sm-hit').getBoundingClientRect();
    return { label: s ? s.label : l.label, kind: s ? s.kind : (l.level === null ? 'gap' : 'level'),
      cx: r.left + r.width / 2 - box.left, cy: r.top + r.height / 2 - box.top,
      gap: !!e.querySelector('.wf-sm-gap'), aria: e.getAttribute('aria-label') }; });
  return { panel: sec.querySelector('.wf-sm-title').textContent, marks, names: sec.querySelectorAll('.wf-sm-name').length }; })"""


def v3(browser, g):
    """Fix round 4 V3: a panel with a blank driver keeps that driver's slot (as in the guide screenshot
    partial-blank.png, North lacked Volume: one fewer slot, an empty slot at its right, its drivers out of line
    with the other panels' columns, and step names repeated on every row). Every driver sits at the same position
    in every panel; the blank one is a gap mark (dashed tick, "No numeric value") in its own slot; with the steps
    aligned the names are drawn once per column (B) and the panels line up (C)."""
    drivers = ['Price', 'Volume', 'Mix', 'FX']
    vals = {'North': [180, None, 42, -30], 'South': [-60, 120, -15, 25], 'East': [210, -180, 66, 12], 'West': [35, 48, -22, -9]}
    opening = {'North': 1200, 'South': 900, 'East': 1500, 'West': 640}
    rows_ = [row(d, pn, opening[pn], v) for pn, vs in vals.items() for d, v in zip(drivers, vs)]
    for style in STYLES:
        c = Case(browser, rows_, sm(style=style, columns=2))
        try:
            panels = c.js(V3_JS)
            axis = 'cy' if style == 'horizontalRanked' else 'cx'
            pos = {}
            for pm in panels:
                for mk in pm['marks']:
                    if mk['label'] in drivers:
                        pos.setdefault(mk['label'], []).append((pm['panel'], round(mk[axis], 1)))
            spread = {d: max(v for _, v in ps) - min(v for _, v in ps) for d, ps in pos.items()}
            g.check(f'{style}: every driver in every panel (4 x 4 marks)', all(len(pos.get(d, [])) == 4 for d in drivers),
                    {d: len(pos.get(d, [])) for d in drivers})
            g.check(f'{style}: equal driver slot positions across panels ({axis}, spread <= 0.5 px)',
                    spread and all(v <= 0.5 for v in spread.values()), pos)
            north = next(pm for pm in panels if pm['panel'] == 'North')
            vol = [mk for mk in north['marks'] if mk['label'] == 'Volume']
            g.check(f'{style}: North Volume is a gap mark in its own slot, "No numeric value" in its name',
                    len(vol) == 1 and vol[0]['kind'] == 'gap' and vol[0]['gap'] and 'No numeric value' in (vol[0]['aria'] or ''), vol)
            if style != 'horizontalRanked':
                drawn = [pm['names'] for pm in panels]
                g.check(f'{style}: steps aligned, names drawn once per column (2 of 4 panels)', sum(1 for n in drawn if n) == 2, drawn)
        finally:
            c.close()


X1_JS = """() => ({ notes: Array.from(document.querySelectorAll('.wf-sm-note')).map(e => e.textContent),
  panels: Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => ({ title: s.querySelector('.wf-sm-title').textContent,
    feet: Array.from(s.querySelectorAll('.wf-sm-foot p')).map(e => e.textContent),
    sub: (s.querySelector('.wf-sm-sub') || {}).textContent || '',
    values: Array.from(s.querySelectorAll('.wf-sm-value')).map(e => e.textContent) })) })"""
GUIDE_DRIVERS = ['Price', 'Volume', 'Mix', 'FX']
GUIDE_OPENING = {'North': 1200, 'South': 900, 'East': 1500, 'West': 640}
GUIDE_VALS = {'North': [180, -60, 42, -30], 'South': [-60, 120, -15, 25], 'East': [210, -180, 66, 12], 'West': [35, 48, -22, -9]}


def guide_rows(blank=None):
    """The guide's four-panel layout; blank = (panel, driver) whose variance is blank."""
    return [row(d, pn, GUIDE_OPENING[pn], None if blank == (pn, d) else v)
            for pn, vs in GUIDE_VALS.items() for d, v in zip(GUIDE_DRIVERS, vs)]


def x1(browser, g):
    """Fix round 5 X1: a blank row is stated once in words, by the grid notice (it carries the count), plus the
    "(partial)" marks on the header and the closing. The per-panel footer "Some rows have no numeric value; totals
    are partial." is gone: it only ever appeared together with the notice. An Other whose summed panels lack a step
    (no blank row, so no notice) keeps a footer, as a sentence that names that cause."""
    note1 = '1 row omitted: no numeric value, so totals are partial.'
    for style in STYLES:
        c = Case(browser, guide_rows(('North', 'Volume')), sm(style=style, columns=2))
        try:
            t = c.js(X1_JS)
            north = next(pm for pm in t['panels'] if pm['title'] == 'North')
            g.check(f'{style} one blank: the grid notice once, with its count', t['notes'].count(note1) == 1, t['notes'])
            g.check(f'{style} one blank: no panel footer repeats it', all(not pm['feet'] for pm in t['panels']), [pm['feet'] for pm in t['panels']])
            g.check(f'{style} one blank: header and closing keep "(partial)"',
                    north['sub'].endswith('(partial)') and any(v.endswith('(partial)') for v in north['values']), (north['sub'], north['values']))
        finally:
            c.close()
    A = [row('Jan', 'A', 10, 50), row('Feb', 'A', 10, 60)]
    summed_blank = A + [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, None), row('Jan', 'C', 20, 3), row('Feb', 'C', 20, 4)]
    coverage = A + [row('Jan', 'B', 10, 1), row('Feb', 'B', 10, 2), row('Jan', 'C', 20, 3)]
    cover_sentence = 'Not every summed panel has every step, so totals are partial.'
    for style in STYLES:
        c = Case(browser, summed_blank, sm(style=style, maxPanels=2, panelOverflow='sumOther'))
        try:
            t = c.js(X1_JS)
            g.check(f'{style} blank in a summed panel: notice once, no footer',
                    t['notes'].count(note1) == 1 and all(not pm['feet'] for pm in t['panels']), t)
        finally:
            c.close()
        c = Case(browser, coverage, sm(style=style, maxPanels=2, panelOverflow='sumOther'))
        try:
            t = c.js(X1_JS)
            other = [pm for pm in t['panels'] if pm['title'].startswith('Other')]
            g.check(f'{style} Other lacking a step, no blank: no rows-omitted notice, the footer names the cause',
                    not any('omitted' in n for n in t['notes']) and other and other[0]['feet'] == [cover_sentence], t)
        finally:
            c.close()


GAP_JS = """(orient) => { const sec = Array.from(document.querySelectorAll('.wf-sm-panel')).find(s => s.querySelector('.wf-sm-title').textContent === 'North');
  const svg = sec.querySelector('svg.wf-sm-plot');
  const marks = Array.from(svg.querySelectorAll('.wf-sm-mark'));
  const gm = marks.find(m => m.__data__.step && m.__data__.step.kind === 'gap');
  const r = gm && gm.querySelector('rect.wf-sm-gap'), line = gm && gm.querySelector('line.wf-sm-gap');
  const a = n => r ? +r.getAttribute(n) : null;
  const dash = gm && gm.querySelector('.wf-sm-gap-dash');
  const bars = marks.filter(m => m !== gm && m.__data__.step && m.__data__.step.kind !== 'start' && m.__data__.step.kind !== 'end')
    .map(m => m.querySelector('.wf-sm-bar')).filter(Boolean).map(b => orient === 'v' ? +b.getAttribute('width') : +b.getAttribute('height'));
  const conns = Array.from(svg.querySelectorAll('.wf-sm-connector')).map(l => ['x1', 'x2', 'y1', 'y2'].map(k => +l.getAttribute(k)));
  const i = marks.indexOf(gm);
  const neighbour = k => { const b = marks[k] && marks[k].querySelector('.wf-sm-bar'); if (!b) return null;
    return orient === 'v' ? [+b.getAttribute('x'), +b.getAttribute('x') + +b.getAttribute('width')] : [+b.getAttribute('y'), +b.getAttribute('y') + +b.getAttribute('height')]; };
  const fillInk = (marks.find(m => m.querySelector('.wf-sm-bar')) || {}).querySelector ? marks.find(m => m.querySelector('.wf-sm-bar')).querySelector('.wf-sm-bar').getAttribute('fill') : null;
  return { rect: r ? { x: a('x'), y: a('y'), w: a('width'), h: a('height'), fill: r.getAttribute('fill'), stroke: r.getAttribute('stroke'), dash: r.getAttribute('stroke-dasharray') } : null,
    line: !!line, dash: dash ? { text: dash.textContent, x: +dash.getAttribute('x'), y: +dash.getAttribute('y'), anchor: dash.getAttribute('text-anchor'),
      w: dash.getBBox().width } : null, bars, conns, prev: neighbour(i - 1), next: neighbour(i + 1), fillInk }; }"""


def gap_checks(g, label, t, orient, hc_ink=None):
    """Shared X2/X3 assertions on North's blank Volume slot."""
    r = t['rect']
    if not g.check(f'{label}: the blank slot is a hollow dashed outline, not a line', r and not t['line'] and r['fill'] == 'none' and r['dash'], t):
        return
    along, across = (r['h'], r['w']) if orient == 'v' else (r['w'], r['h'])
    level = r['y'] + r['h'] / 2 if orient == 'v' else r['x'] + r['w'] / 2
    g.check(f'{label}: outline spans the bar thickness ({across:.1f} vs bars {t["bars"][:3]}) and 6-12 px along the value axis ({along:.1f})',
            t['bars'] and all(abs(across - b) <= 0.5 for b in t['bars']) and 6 <= along <= 12, (r, t['bars']))
    if orient == 'v':
        segs = sorted((min(c[0], c[1]), max(c[0], c[1])) for c in t['conns'] if abs(c[2] - level) <= 0.5 and abs(c[3] - level) <= 0.5)
        lo, hi = t['prev'][1], t['next'][0]
    else:
        segs = sorted((min(c[2], c[3]), max(c[2], c[3])) for c in t['conns'] if abs(c[0] - level) <= 0.5 and abs(c[1] - level) <= 0.5)
        lo, hi = t['prev'][1], t['next'][0]
    reach, holes = lo, []
    for a0, a1 in segs:
        if a1 < lo or a0 > hi:
            continue
        if a0 > reach + 0.5:
            holes.append((reach, a0))
        reach = max(reach, a1)
    g.check(f'{label}: the connector at the running level passes the slot unbroken ({lo:.1f}..{hi:.1f})',
            segs and not holes and reach >= hi - 0.5, (segs, lo, hi, holes))
    d = t['dash']
    if orient == 'v':
        ok = d and d['text'] == '\u2013' and abs(d['x'] - (r['x'] + r['w'] / 2)) <= 0.5 and d['anchor'] == 'middle' and d['y'] < r['y']
    else:
        ok = d and d['text'] == '\u2013' and (d['x'] >= r['x'] + r['w'] or d['x'] + d['w'] <= r['x']) and abs(d['y'] - (r['y'] + r['h'] / 2)) <= 0.5
    g.check(f'{label}: an en dash at the value-label position', ok, (d, r))
    if hc_ink:
        g.check(f'{label}: high contrast ink on the outline and the dash', r['stroke'] == hc_ink, (r['stroke'], hc_ink))


def x2(browser, g):
    """Fix round 5 X2: in the Vertical bridge a blank slot was a 1.5 px dashed line collinear with the connectors
    (it read as a connector). It is now its own mark: a hollow dashed outline the bar's width and 6-12 px tall,
    centred on the running level, an en dash above it, and the connector carries on through the slot."""
    for theme in ('light', 'dark', 'hc'):
        c = Case(browser, guide_rows(('North', 'Volume')), sm(style='verticalBridge', columns=2), theme=theme)
        try:
            t = c.js(GAP_JS, 'v')
            gap_checks(g, f'verticalBridge {theme}', t, 'v', t['fillInk'] if theme == 'hc' else None)
        finally:
            c.close()


def x3(browser, g):
    """Fix round 5 X3: in the Horizontal ranked grid the blank tick lay on the vertical connector and was nearly
    invisible. Same mark as X2, rotated: an outline the bar's height and 6-12 px wide on the running level, the
    connector unbroken through it, and an en dash where the step's value label goes."""
    for theme in ('light', 'dark', 'hc'):
        c = Case(browser, guide_rows(('North', 'Volume')), sm(style='horizontalRanked', columns=2), theme=theme)
        try:
            t = c.js(GAP_JS, 'h')
            gap_checks(g, f'horizontalRanked {theme}', t, 'h', t['fillInk'] if theme == 'hc' else None)
        finally:
            c.close()


X4_JS = """() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => {
  const svg = s.querySelector('svg.wf-sm-plot');
  const marks = svg ? Array.from(svg.querySelectorAll('.wf-sm-mark')) : [];
  return { title: s.querySelector('.wf-sm-title').textContent,
    marks: marks.map(m => { const d = m.__data__, b = m.querySelector('.wf-sm-bar'), v = m.querySelector('.wf-sm-value');
      return { label: d.level ? d.level.label : d.step ? d.step.label : null, kind: d.step ? d.step.kind : 'level',
        cx: b ? +b.getAttribute('x') + +b.getAttribute('width') / 2 : null, fill: b ? b.getAttribute('fill') : null,
        value: v ? v.textContent : null, aria: m.getAttribute('aria-label') }; }),
    names: svg ? Array.from(svg.querySelectorAll('.wf-sm-name')).map(t => ({ text: Array.from(t.childNodes).filter(n => n.nodeName !== 'title').map(n => n.textContent).join(' '), title: (t.querySelector('title') || {}).textContent })) : [] }; })"""


def x4(browser, g):
    """Fix round 5 X4: in Bars against baseline the closing was the last DRAWN bar, so with the last driver blank
    the closing landed on the previous driver's slot (Mix captioned "= Actual") and the blank FX slot sat after it.
    When a panel's last shown driver is blank the closing gets its own last slot, in every panel so the slots stay
    aligned: drivers in order (the blank keeps its slot), then the closing, named by the End label."""
    rows_ = guide_rows(('North', 'FX'))
    c = Case(browser, rows_, sm(style='baselineBars', columns=4))
    try:
        panels = c.js(X4_JS)
        north = next(pm for pm in panels if pm['title'] == 'North')
        end = [mk for mk in north['marks'] if mk['kind'] == 'end']
        end_label = end[0]['label'] if end else None
        order = [mk['label'] for mk in north['marks']]
        g.check('North (FX blank): slots are Price, Volume, Mix, FX, then the closing',
                order == GUIDE_DRIVERS + [end_label] and end_label == 'Actual', order)
        g.check('North: the closing is the last slot and carries the value with "(partial)"',
                north['marks'][-1]['kind'] == 'end' and (north['marks'][-1]['value'] or '').endswith('(partial)'), north['marks'][-1])
        g.check('North: no driver is captioned with the closing name ("= Actual" not on Mix)',
                not any(n['text'].startswith('=') or '= ' in n['text'] for n in north['names']), north['names'])
        g.check('North: the names read the slots in order, the closing last',
                [n['title'] for n in north['names']] == GUIDE_DRIVERS + ['Actual'], north['names'])
        g.check('North: Mix is a neutral driver level, no value label of its own',
                any(mk['label'] == 'Mix' and mk['kind'] == 'level' and mk['value'] is None for mk in north['marks']), north['marks'])
        g.check('every panel: the same 5 slots, the closing last',
                all([mk['label'] for mk in pm['marks']] == GUIDE_DRIVERS + ['Actual'] for pm in panels), [[mk['label'] for mk in pm['marks']] for pm in panels])
        xs = [pm['marks'][-1]['cx'] - pm['marks'][0]['cx'] for pm in panels if len(pm['marks']) == 5]
        g.check('every panel: the closing slot sits at the same offset (spread <= 0.5 px)', len(xs) == 4 and max(xs) - min(xs) <= 0.5, xs)
    finally:
        c.close()
    c = Case(browser, guide_rows(('North', 'Volume')), sm(style='baselineBars', columns=4))
    try:
        north = next(pm for pm in c.js(X4_JS) if pm['title'] == 'North')
        g.check('blank in the middle: unchanged, 4 slots and the last driver captioned "= Actual"',
                [mk['label'] for mk in north['marks']] == GUIDE_DRIVERS and [n['text'] for n in north['names']] == ['Price', 'Volume', 'Mix', 'FX = Actual'], north)
    finally:
        c.close()


X5_JS = """() => { const out = [];
  document.querySelectorAll('svg.wf-sm-plot').forEach(svg => {
    const bars = Array.from(svg.querySelectorAll('.wf-sm-mark')).map(m => { const r = (m.querySelector('.wf-sm-bar') || m.querySelector('.wf-sm-gap') || m.querySelector('.wf-sm-hit')).getBoundingClientRect(); return r.left + r.width / 2; });
    const sr = svg.getBoundingClientRect();
    Array.from(svg.querySelectorAll('.wf-sm-name')).forEach((t, i) => { const r = t.getBoundingClientRect();
      out.push({ text: Array.from(t.childNodes).filter(n => n.nodeName !== 'title').map(n => n.textContent).join(' '), title: (t.querySelector('title') || {}).textContent,
        rot: t.classList.contains('wf-sm-name-rot'), size: parseFloat(t.getAttribute('font-size')), l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height,
        cx: r.left + r.width / 2, bar: bars[i], inside: r.left >= sr.left - 0.5 && r.right <= sr.right + 0.5 && r.bottom <= sr.bottom + 0.5 }); }); });
  return { names: out, key: Array.from(document.querySelectorAll('.wf-sm-key-names')).map(e => e.textContent) }; }"""


def x5(browser, g):
    """Fix round 5 X5: in the Vertical bridge (and Bars against baseline) the step names vanished once a column was
    under ~3.5 characters (all names gone at 420 px and below in a two-column grid). A column too narrow for a
    level name now takes it turned -90 degrees, one line, ellipsized to 7 font sizes, down to a column one and a
    half lines wide; narrower than that the key states that the names are in each bar's tooltip."""
    res = json.loads(RES_PATH.read_text())
    for style, w in (('verticalBridge', 420), ('verticalBridge', 360), ('verticalBridge', 300), ('baselineBars', 300)):
        c = Case(browser, guide_rows(('North', 'Volume')), sm(style=style, columns=2), size=(w, 520))
        try:
            t = c.js(X5_JS)
            n = t['names']
            # Fix round 6 (review 6 item 4): Columns 2 is a maximum; at 300 px the Vertical bridge now draws ONE column
            # (it shows more labels), whose names are flat. The turned-name rule is checked wherever two are drawn.
            cols = c.js("() => getComputedStyle(document.querySelector('.wf-sm-grid')).gridTemplateColumns.split(' ').length")
            want = (6 if style == 'verticalBridge' else 4) * cols   # columns x (6 bridge steps | 4 drivers, the last captioned)
            g.check(f'{style} {w}px: every column names its steps ({len(n)} of {want}, {cols} columns)', len(n) == want, [x['text'] for x in n])
            g.check(f'{style} {w}px: the names are {"turned, " if cols == 2 else ""}in full (short names not cut), inside the plot',
                    n and all((x['rot'] or cols == 1) and x['text'] in (x['title'], f"{x['title']} = Actual") and x['inside'] for x in n), n[:3])
            if style == 'verticalBridge' and w == 300:
                g.check('verticalBridge 300px: one column drawn (the label search, review 6 item 4)', cols == 1, cols)
            g.check(f'{style} {w}px: each name sits under its own bar (centre within 1 px) and reads within 7 font sizes',
                    n and all(abs(x['cx'] - x['bar']) <= 1 and x['h'] <= 7 * x['size'] + 1 for x in n), [(x['text'], round(x['cx'] - x['bar'], 1), x['h']) for x in n][:4])
            clash = [(a['text'], b['text']) for i, a in enumerate(n) for b in n[i + 1:]
                     if a['l'] < b['r'] - 0.5 and b['l'] < a['r'] - 0.5 and a['t'] < b['b'] - 0.5 and b['t'] < a['b'] - 0.5]
            g.check(f'{style} {w}px: no two names overlap', not clash, clash[:3])
            g.check(f'{style} {w}px: no tooltip key line while names are drawn', not t['key'], t['key'])
        finally:
            c.close()
    c = Case(browser, guide_rows(('North', 'Volume')), sm(style='verticalBridge', columns=2), size=(1024, 520))
    try:
        n = c.js(X5_JS)['names']
        g.check('verticalBridge 1024px: wide columns keep level names', n and not any(x['rot'] for x in n), n[:2])
    finally:
        c.close()
    many = [row(f'Step {j}', pn, 1000, (j * 7 % 11) - 5) for pn in ('A', 'B') for j in range(16)]
    for style in ('verticalBridge', 'baselineBars'):
        c = Case(browser, many, dict(sm(style=style, columns=2), sortSettings={'maxCategories': 20}), size=(240, 400))
        try:
            t = c.js(X5_JS)
            g.check(f'{style} 16 steps at 240px: no name fits, the key says once where they are (from resources)',
                    not t['names'] and t['key'] == [res['SM_Names_InTooltip']], t)
        finally:
            c.close()


N1_JS = """() => { const sc = document.querySelector('.wf-sm-scroll'), v = sc.getBoundingClientRect();
  return { sh: sc.scrollHeight, ch: sc.clientHeight, panels: Array.from(document.querySelectorAll('.wf-sm-panel')).map(p => {
    const names = Array.from(p.querySelectorAll('.wf-sm-name'));
    return { title: p.querySelector('.wf-sm-title').textContent, row: Math.round(p.getBoundingClientRect().top),
      left: Math.round(p.getBoundingClientRect().left), names: names.length, visible: names.filter(n => n.getBoundingClientRect().bottom <= v.bottom + 0.5).length }; }) }; }"""


def n1(browser, g):
    """Fix round 6 N1: with aligned steps the names go under the last chart in each column. Three panels over one
    put them under North's two neighbours (top row) AND under West (bottom row), but the height budget paid for one
    names row, so the grid was 15 px taller than its box (536 vs 521 at 1024x560) and West's names sat below the
    visible box. The budget now pays one names row per grid row that carries names; an empty notices block no
    longer keeps its 6 px gap the budget did not count."""
    for style in ('verticalBridge', 'baselineBars'):
        for size in ((1024, 560), (480, 360)):
            c = Case(browser, guide_rows(), sm(style=style, columns=3), size=size)
            try:
                t = c.js(N1_JS)
                west = next(p for p in t['panels'] if p['title'] == 'West')
                g.check(f'{style} 3+1 {size[0]}x{size[1]}: the grid is not taller than its box ({t["sh"]} vs {t["ch"]})', t['sh'] <= t['ch'], t)
                g.check(f'{style} 3+1 {size[0]}x{size[1]}: West (bottom row, column 1) shows its step names inside the box',
                        west['names'] > 0 and west['visible'] == west['names'], west)
                # Fix round 6 (review 6 item 4): Columns is a maximum and the label search may draw fewer columns
                # (480x360: two), so "last in its column" is read from the layout drawn, not from Columns 3.
                lefts = sorted({p['left'] for p in t['panels']})
                last = [max((p for p in t['panels'] if p['left'] == x), key=lambda p: p['row']) for x in lefts]
                g.check(f'{style} 3+1 {size[0]}x{size[1]}: the last panel in each of the {len(lefts)} columns drawn shows its names',
                        all(p['names'] > 0 and p['visible'] == p['names'] for p in last), last)
            finally:
                c.close()


N2_JS = """() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(p => {
  const sub = ((p.querySelector('.wf-sm-sub span') || {}).textContent || '').replace(' (partial)', '');
  const ends = sub.split(' \u2192 ');
  const labels = Array.from(p.querySelectorAll('.wf-sm-mark')).map(m => { const d = m.__data__, v = m.querySelector('.wf-sm-value');
    const kind = d.step ? d.step.kind : 'level'; return v ? { kind, text: v.textContent.replace(' (partial)', '') } : null; }).filter(Boolean);
  return { title: p.querySelector('.wf-sm-title').textContent, open: ends[0], close: ends[1],
    starts: labels.filter(l => l.kind === 'start').map(l => l.text),
    closes: labels.filter(l => l.kind === 'end' || l.kind === 'level').map(l => l.text) }; })"""
ALLPOS_VALS = {pn: [abs(v) for v in vs] for pn, vs in GUIDE_VALS.items()}


def allpos_rows():
    return [row(d, pn, GUIDE_OPENING[pn], v) for pn, vs in ALLPOS_VALS.items() for d, v in zip(GUIDE_DRIVERS, vs)]


def n2(browser, g):
    """Fix round 6 N2: a total's value label fell back to an abbreviated form with fewer places when the header's
    form did not fit, so at 300x200 North (1,200 to 1,547) printed "1K" and "2K" under a header reading
    "1.2K → 1.5K". A total's label is now the header's own form or nothing (the header carries it). Fix round 6: the
    label-density column search now gives 300x200 room for the header form, so narrow cards 140-180 px wide (where it
    still does not fit in the best layout) keep S37 caught."""
    for style in STYLES:
        for size in ((300, 200), (480, 360), (1024, 560), (150, 300), (160, 300), (160, 420), (170, 260), (180, 300), (140, 360)):
            c = Case(browser, allpos_rows(), sm(style=style), size=size)
            try:
                t = c.js(N2_JS)
                bad = [(p['title'], p['open'], p['close'], p['starts'], p['closes']) for p in t if p['open']
                       and (any(x != p['open'] for x in p['starts']) or any(x != p['close'] for x in p['closes']))]
                g.check(f'{style} {size[0]}x{size[1]}: every total label reads as its header does, or is not drawn', t and not bad, bad)
                north = next(p for p in t if p['title'] == 'North')
                g.check(f'{style} {size[0]}x{size[1]}: North never prints "1K" or "2K" (1,200 and 1,547)',
                        not set(north['starts'] + north['closes']) & {'1K', '2K'} and north['open'] == '1.2K' and north['close'] == '1.5K', north)
            finally:
                c.close()


def n3(browser, g):
    """Fix round 6 N3: in Bars against baseline a panel with steps not drawn (Max Categories) gave its last drawn
    level the bold closing-style value (West "701"; the closing is 692) while the key says "The last bar is the
    closing". When any panel hides steps every panel now draws the closing in its own last slot (as X4 does for a
    trailing blank): the last bar is the closing in every panel, its value the closing, and no level carries a
    value label."""
    for theme in ('light', 'hc'):
        c = Case(browser, guide_rows(), dict(sm(style='baselineBars', columns=2), sortSettings={'maxCategories': 3}), theme=theme)
        try:
            panels = c.js(X4_JS)
            key = c.js("() => Array.from(document.querySelectorAll('.wf-sm-key p')).map(e => e.textContent).join(' ')")
            west = next(pm for pm in panels if pm['title'] == 'West')
            g.check(f'{theme}: the key still says the last (or solid) bar is the closing',
                    'The last bar is the closing' in key or 'The solid bar is the closing' in key, key)
            g.check(f'{theme}: West draws Price, Volume, Mix, then the closing slot',
                    [mk['label'] for mk in west['marks']] == ['Price', 'Volume', 'Mix', 'Actual'] and west['marks'][-1]['kind'] == 'end', west['marks'])
            g.check(f'{theme}: West never prints "701" (the third level); the closing reads 692',
                    not any(mk['value'] == '701' for mk in west['marks']) and west['marks'][-1]['value'] == '692', [mk['value'] for mk in west['marks']])
            g.check(f'{theme}: in every panel the last bar is the closing and no level carries a value label',
                    all(pm['marks'][-1]['kind'] == 'end' and not any(mk['kind'] == 'level' and mk['value'] for mk in pm['marks']) for pm in panels),
                    [[(mk['kind'], mk['value']) for mk in pm['marks']] for pm in panels])
            if theme == 'hc':
                fills = {mk['fill'] for pm in panels for mk in pm['marks'] if mk['kind'] == 'end'}
                g.check('hc: every closing bar is solid ink', len(fills) == 1 and None not in fills and not any('url(' in f for f in fills), fills)
        finally:
            c.close()


N4_JS = """() => { const sec = Array.from(document.querySelectorAll('.wf-sm-panel')).find(s => s.querySelector('.wf-sm-title').textContent === 'North');
  const marks = Array.from(sec.querySelectorAll('svg.wf-sm-plot .wf-sm-mark'));
  const gm = marks.find(m => m.__data__.level && m.__data__.level.level === null);
  const r = gm && gm.querySelector('rect.wf-sm-gap'), dash = gm && gm.querySelector('.wf-sm-gap-dash');
  const bar = m => m.querySelector('.wf-sm-bar');
  const prev = marks.slice(0, marks.indexOf(gm)).reverse().find(m => bar(m));
  const a = n => +r.getAttribute(n);
  return { line: !!(gm && gm.querySelector('line.wf-sm-gap')), rect: r ? { x: a('x'), y: a('y'), w: a('width'), h: a('height'), fill: r.getAttribute('fill'),
      stroke: r.getAttribute('stroke'), dash: r.getAttribute('stroke-dasharray') } : null,
    dash: dash ? { text: dash.textContent, y: +dash.getAttribute('y') } : null,
    barW: prev ? +bar(prev).getAttribute('width') : null, prevTop: prev ? +bar(prev).getAttribute('y') : null,
    ink: (marks.find(m => bar(m)) && bar(marks.find(m => bar(m))).getAttribute('stroke')) || null,
    baseline: (() => { const b = sec.querySelector('.wf-sm-baseline'); return b ? +b.getAttribute('y1') : null; })() }; }"""


def n4(browser, g):
    """Fix round 6 N4: Bars against baseline still drew a blank driver as the old faint 1.5 px dashed line at the
    axis while the Vertical and Horizontal looks got the dashed box (X2/X3). It now draws the same mark: a hollow
    dashed outline the bar's width and 6-12 px tall at the running level (the previous drawn level; the opening
    when the blank is first), an en dash above it."""
    for theme in ('light', 'dark', 'hc'):
        for blank, where in (('Volume', 'middle'), ('Price', 'first'), ('FX', 'last')):
            c = Case(browser, guide_rows(('North', blank)), sm(style='baselineBars', columns=2), theme=theme)
            try:
                t = c.js(N4_JS)
                r = t['rect']
                g.check(f'{theme} blank {where}: a hollow dashed outline, not a line', r and not t['line'] and r['fill'] == 'none' and r['dash'], t)
                if not r:
                    continue
                g.check(f'{theme} blank {where}: the bar\'s width and 6-12 px tall', (t['barW'] is None or abs(r['w'] - t['barW']) <= 0.5) and 6 <= r['h'] <= 12, (r, t['barW']))
                level = t['prevTop'] if where != 'first' else t['baseline']
                g.check(f'{theme} blank {where}: centred on the running level ({level})', level is not None and abs(r['y'] + r['h'] / 2 - level) <= 0.5, (r, level))
                g.check(f'{theme} blank {where}: an en dash above it', t['dash'] and t['dash']['text'] == '\u2013' and t['dash']['y'] < r['y'], t['dash'])
                if theme == 'hc':
                    g.check(f'hc blank {where}: high-contrast ink on the outline', r['stroke'] == t['ink'], (r['stroke'], t['ink']))
            finally:
                c.close()


def other_rows():
    """Eight panels, four drivers; with maxPanels 6 the last three are summed into Other, and Hobart lacks FX, so
    Other's totals are partial (coverage)."""
    names = ['Sydney', 'Melbourne', 'Brisbane', 'Perth', 'Adelaide', 'Canberra', 'Darwin', 'Hobart']
    out = []
    for k, pn in enumerate(names):
        for j, d in enumerate(GUIDE_DRIVERS):
            if pn == 'Hobart' and d == 'FX':
                continue
            out.append(row(d, pn, 4200 - k * 380, (37 * (k + 1) * (j + 2)) % 290 - 120))
    return out


N5_JS = """() => { const p = Array.from(document.querySelectorAll('.wf-sm-panel')).find(s => /^Other/.test(s.querySelector('.wf-sm-title').textContent));
  if (!p) return null;
  const sub = ((p.querySelector('.wf-sm-sub span') || {}).textContent || '');
  const end = Array.from(p.querySelectorAll('.wf-sm-mark')).find(m => m.__data__.step && m.__data__.step.kind === 'end');
  const v = end && end.querySelector('.wf-sm-value');
  return { title: p.querySelector('.wf-sm-title').textContent, sub, label: v ? v.textContent : null }; }"""


def n5(browser, g):
    """Fix round 6 N5: the " (partial)" suffix could push a summed Other's closing label out entirely (in the
    Vertical bridge at every size the guide rendered). The number is kept: when the number with its suffix does
    not fit, the suffix is dropped first (the header's "(partial)" and the panel note already say so)."""
    for style in ('verticalBridge', 'horizontalRanked'):
        c = Case(browser, other_rows(), sm(style=style, maxPanels=6, columns=3, panelOverflow='sumOther'), size=(1024, 560))
        try:
            t = c.js(N5_JS)
            close = t and t['sub'].replace(' (partial)', '').split(' \u2192 ')[-1]
            g.check(f'{style} 1024x560: Other is summed with partial totals', t and t['title'].startswith('Other') and t['sub'].endswith('(partial)'), t)
            g.check(f'{style} 1024x560: Other keeps its closing number ({close})',
                    t and t['label'] in (close, close + ' (partial)'), t)
            # Fix round 6: the label-density column search can trade the grid for one where the suffix fits, which
            # hid S40 (suffix never given way: the number dropped, then the search chose a layout with room). In the
            # case as the guide renders it (three per row at 1024x560) the suffix gives way and the number stays.
            cols = c.js("() => new Set(Array.from(document.querySelectorAll('.wf-sm-panel')).map(p => Math.round(p.getBoundingClientRect().left))).size")
            g.check(f'{style} 1024x560: three per row, the suffix gives way and the label reads the number ({close})',
                    t and cols == 3 and t['label'] == close, (cols, t))
        finally:
            c.close()


N9_JS = """() => { const sc = document.querySelector('.wf-sm-scroll'), v = sc.getBoundingClientRect();
  const cue = document.querySelector('.wf-sm-scroll-cue');
  const ps = Array.from(sc.querySelectorAll('.wf-sm-panel')).map(p => { const r = p.getBoundingClientRect();
    const names = Array.from(p.querySelectorAll('.wf-sm-name'));
    return { title: p.querySelector('.wf-sm-title').textContent, top: r.top - v.top, bottom: r.bottom - v.top,
      names: names.length, namesIn: names.filter(n => n.getBoundingClientRect().bottom <= v.bottom + 0.5).length }; });
  return { scrolls: sc.scrollHeight > sc.clientHeight + 0.5, view: v.height, snap: getComputedStyle(sc).scrollSnapType,
    cue: cue ? cue.textContent : null, cueBottom: cue ? cue.getBoundingClientRect().bottom : null,
    card: document.querySelector('.wf-sm').getBoundingClientRect().bottom, panels: ps }; }"""


def n9(browser, g):
    """Fix round 6 N9: at 300x200 the second panel row was cut mid-panel under the key line with no cue. The grid is
    attempted whole while every row fits at the minimum plot height; below that the box ends at the last whole
    panel row, scrolling snaps to row tops, a cue under the box says "Scroll to see every panel." (resources), and
    with aligned steps every row carries its names (a row scrolled into view reads alone)."""
    res = json.loads(RES_PATH.read_text())
    for style in STYLES:
        c = Case(browser, allpos_rows(), sm(style=style), size=(300, 200))
        try:
            t = c.js(N9_JS)
            g.check(f'{style} 300x200: the grid scrolls (4 panels do not fit)', t['scrolls'], t)
            cut = [p['title'] for p in t['panels'] if p['top'] < t['view'] - 0.5 and p['bottom'] > t['view'] + 0.5]
            g.check(f'{style} 300x200: whole panels only, none cut by the box ({t["view"]:.0f} px)', not cut, (cut, t['panels']))
            g.check(f'{style} 300x200: the cue from resources, inside the card',
                    t['cue'] == res['SM_Scroll_Cue'] and t['cueBottom'] is not None and t['cueBottom'] <= t['card'] + 0.5, (t['cue'], t['cueBottom'], t['card']))
            g.check(f'{style} 300x200: scrolling snaps to panel rows', 'y' in (t['snap'] or '') and 'mandatory' in (t['snap'] or ''), t['snap'])
            if style != 'horizontalRanked':
                shown = [p for p in t['panels'] if p['bottom'] <= t['view'] + 0.5]
                g.check(f'{style} 300x200: every whole panel in view shows its step names in view',
                        shown and all(p['names'] > 0 and p['namesIn'] == p['names'] for p in shown), shown)
        finally:
            c.close()
        if style == 'baselineBars':
            # Whole rows fill the box: the plots share the room, so no empty band is left under the card's last line.
            objs = dict(sm(style=style), sortSettings={'maxCategories': 3})
            c = Case(browser, guide_rows(('North', 'Volume')), objs, size=(480, 360))
            try:
                t = c.js(N9_JS)
                band = c.js("""() => window.innerHeight - Math.max(...Array.from(document.querySelectorAll('p, .wf-sm-scroll'))
                  .filter(e => e.matches('.wf-sm-scroll') || !e.closest('.wf-sm-scroll')).map(e => e.getBoundingClientRect().bottom))""")
                g.check(f'{style} 480x360 Max Categories: the grid scrolls by whole rows', t['scrolls'] and t['cue'] is not None, t)
                g.check(f'{style} 480x360 Max Categories: no empty band under the last line ({band:.0f} px <= 24)', band <= 24, band)
            finally:
                c.close()
        c = Case(browser, allpos_rows(), sm(style=style), size=(1024, 560))
        try:
            t = c.js(N9_JS)
            g.check(f'{style} 1024x560: a grid that fits has no cue and no snap', not t['scrolls'] and t['cue'] is None and 'mandatory' not in (t['snap'] or ''), t)
        finally:
            c.close()


N8_JS = """() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => ({
    title: s.querySelector('.wf-sm-title').textContent,
    names: Array.from(s.querySelectorAll('.wf-sm-name')).map(t => ({
      text: Array.from(t.childNodes).filter(n => n.nodeType === 3 || n.nodeName === 'tspan').map(n => n.textContent).join(' '),
      full: (t.querySelector('title') || {}).textContent || '', turned: t.classList.contains('wf-sm-name-rot') })) }))"""


def n8(browser, g):
    """Fix round 6 N8: at 480x360 in a two-column grid the flat opening name read "Forec..." while turned names
    would show it whole. The X5 rule now also turns names when a flat name (the opening and closing included)
    would be ellipsized and every name fits whole turned; names that fit flat stay flat."""
    for style in ('verticalBridge', 'baselineBars'):
        c = Case(browser, guide_rows(('North', 'Volume')), sm(style=style, columns=2), size=(480, 360))
        try:
            t = c.js(N8_JS)
            names = [n for pm in t for n in pm['names']]
            g.check(f'{style} 480x360: step names are drawn', len(names) > 0, t)
            cut = [n for n in names if '\u2026' in n['text']]
            g.check(f'{style} 480x360: no name ellipsized (the opening "Forecast" whole)', not cut, cut)
            if style == 'verticalBridge':
                g.check(f'{style} 480x360: the names are turned (flat, "Forecast" did not fit)', names and all(n['turned'] for n in names), names[:3])
            else:
                g.check(f'{style} 480x360: every name fits flat here, so they stay flat', names and not any(n['turned'] for n in names), names[:3])
        finally:
            c.close()
        if style == 'verticalBridge':
            # Max Categories in the Vertical bridge draws no footer (only Bars against baseline states hidden steps):
            # its rows must not reserve footer lines, which left an empty band and kept "Forec..." flat.
            objs = dict(sm(style=style), sortSettings={'maxCategories': 3})
            c = Case(browser, guide_rows(('North', 'Volume')), objs, size=(480, 360))
            try:
                names = [n for pm in c.js(N8_JS) for n in pm['names']]
                band = c.js("""() => document.querySelector('.wf-sm-scroll').getBoundingClientRect().bottom
                  - document.querySelector('.wf-sm-grid').getBoundingClientRect().bottom""")
                g.check(f'{style} 480x360 Max Categories: no name ellipsized', names and not any('\u2026' in n['text'] for n in names), names[:3])
                g.check(f'{style} 480x360 Max Categories: no empty band under the grid ({band:.0f} px <= 24)', band <= 24, band)
            finally:
                c.close()
        c = Case(browser, guide_rows(('North', 'Volume')), sm(style=style, columns=2), size=(1024, 560))
        try:
            names = [n for pm in c.js(N8_JS) for n in pm['names']]
            g.check(f'{style} 1024x560: names that fit flat stay flat and whole',
                    names and not any(n['turned'] for n in names) and not any('\u2026' in n['text'] for n in names), names[:3])
        finally:
            c.close()


ROUND7 = json.loads((Path(__file__).resolve().parent / 'fixtures_sm_round7.json').read_text())


def layout_case(browser, g, rows, objects, size, theme, prefix, label):
    c = Case(browser, rows, objects, theme=theme, size=size)
    try:
        out = c.js(LAYOUT_JS, MIN_PLOT_H)
        mine = [x for x in out['problems'] if x.startswith(prefix)]
        g.check(f'{label} {theme} {size[0]}x{size[1]}: no {prefix} problem', not mine, mine[:3])
        return c.js(E_DUMP)
    finally:
        c.close()


E_DUMP = """() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(p => ({
    title: (p.querySelector('.wf-sm-title') || {}).textContent,
    sub: Array.from(p.querySelectorAll('.wf-sm-sub')).map(e => e.textContent).join(' | '),
    values: Array.from(p.querySelectorAll('.wf-sm-value')).map(e => e.textContent),
    plot: !!p.querySelector('svg.wf-sm-plot'), compact: p.classList.contains('wf-sm-compact'),
    foot: (p.querySelector('.wf-sm-foot') || {}).textContent || '',
    footTitle: (p.querySelector('.wf-sm-foot') || {getAttribute: () => null}).getAttribute('title') }))"""


def round7_case(name, **objs):
    f = ROUND7[name]
    o = json.loads(json.dumps(f['objects']))
    for k, v in objs.items():
        o.setdefault('smallMultiples', {})[k] = v
    return f['rows'], o


# Fix round 6: the label-density column search draws both guide fixtures at 480 x 360 in fewer columns, where every
# sub-line fits on one line and the footer in two, so E1 and E2 lost their wrapping cases (S45, S46 survived). These
# sizes wrap the sub-line (and clamp the footer) in the layout the search picks.
E_WRAPPED_SUB = ((160, 300), (180, 300), (200, 300), (300, 400))


def e1(browser, g):
    """Fix round 7 E1: one panel's too-wide sub-line no longer drops "opening -> closing" from every panel. The
    sub-line wraps onto a second line (the range at its arrow, then the own-scale tag) for the whole grid, so every
    drawn panel shows its opening and closing (Other, whose bars carry no total labels, included)."""
    for theme in ('light', 'dark', 'hc'):
        t = layout_case(browser, g, *round7_case('r2-sumother-coverage'), (480, 360), theme, 'E1', 'r2-sumother-coverage')
        other = next((pm for pm in t if (pm['title'] or '').startswith('Other')), None)
        g.check(f'{theme}: the Other panel states "2.03K" and "2.07K" in its header', other is not None and '2.03K' in other['sub'] and '2.07K' in other['sub'], other)
    layout_case(browser, g, *round7_case('p-long-c3'), (480, 360), 'light', 'E1', 'p-long Columns 3')
    for size in E_WRAPPED_SUB:
        layout_case(browser, g, *round7_case('r2-sumother-coverage'), size, 'light', 'E1', 'r2-sumother-coverage')
        layout_case(browser, g, *round7_case('p-long-c3'), size, 'light', 'E1', 'p-long Columns 3')


def e2(browser, g):
    """Fix round 7 E2: a scrolling row is never taller than the scroll box. The panel footer keeps its budgeted two
    lines (clamped, the full note in its title and accessible text), and a plot too short to draw goes compact (E3)."""
    for theme in ('light', 'dark', 'hc'):
        t = layout_case(browser, g, *round7_case('r2-sumother-coverage'), (480, 360), theme, 'E2', 'r2-sumother-coverage')
        other = next((pm for pm in t if (pm['title'] or '').startswith('Other')), None)
        g.check(f'{theme}: the Other footer keeps its whole text in its title', other is not None and other['footTitle'] and other['footTitle'] == other['foot'].strip(), other)
    rows, objects, _ = fx('sm-baseline')
    layout_case(browser, g, rows, objects, (1024, 150), 'light', 'E2', 'sm-baseline')
    for size in E_WRAPPED_SUB:
        layout_case(browser, g, *round7_case('r2-sumother-coverage'), size, 'light', 'E2', 'r2-sumother-coverage')
        layout_case(browser, g, *round7_case('p-long-c3'), size, 'light', 'E2', 'p-long Columns 3')


def e3(browser, g):
    """Fix round 7 E3: Bars against baseline under a 40 px plot (measured: 36 px draws 13.7 px bars whose levels
    differ by under 1 px) goes compact for the whole grid: header name, net and opening -> closing, no plot, and
    the key says why (resources)."""
    res = json.loads(RES_PATH.read_text())
    rows, objects, _ = fx('sm-baseline')
    for theme in ('light', 'dark', 'hc'):
        c = Case(browser, rows, objects, theme=theme, size=(1024, 150))
        try:
            out = c.js(LAYOUT_JS, MIN_PLOT_H)
            t = c.js(E_DUMP)
            key = c.js("() => Array.from(document.querySelectorAll('.wf-sm-key p')).map(e => e.textContent)")
            g.check(f'{theme} 1024x150: no E3 sliver problem', not [x for x in out['problems'] if x.startswith('E3')], out['problems'][:3])
            g.check(f'{theme} 1024x150: every panel compact, none with a plot', t and all(pm['compact'] and not pm['plot'] for pm in t), t)
            g.check(f'{theme} 1024x150: each compact panel keeps opening -> closing', all('\u2192' in pm['sub'] for pm in t), [pm['sub'] for pm in t])
            g.check(f'{theme} 1024x150: the key states it from resources', res.get('SM_Compact_Key', '<missing SM_Compact_Key>') in key, key)
        finally:
            c.close()
    # 1024x170: one row fits (no scrolling floor involved) but the plot would be 36 px, under the 40 px rule.
    c = Case(browser, rows, objects, size=(1024, 170))
    try:
        t = c.js(E_DUMP)
        g.check('1024x170: a 36 px plot goes compact (the 40 px rule, not only a row that cannot fit)', t and all(pm['compact'] and not pm['plot'] for pm in t), t)
    finally:
        c.close()
    c = Case(browser, rows, objects, size=(1024, 260))
    try:
        t = c.js(E_DUMP)
        g.check('1024x260: plots drawn (not compact) when they are legible', t and all(pm['plot'] and not pm['compact'] for pm in t), t)
    finally:
        c.close()


def e4(browser, g):
    """Fix round 7 E4: the label mode is chosen once per grid, the most detailed that fits every panel (driver and
    total labels, else drivers only, else totals only, else none), never per panel or per row."""
    for theme in ('light', 'dark', 'hc'):
        layout_case(browser, g, *round7_case('g-sumother'), (480, 360), theme, 'E4', 'g-sumother')
    layout_case(browser, g, *round7_case('p-12-c4'), (480, 360), 'light', 'E4', 'p-12-c4')
    for style in STYLES:
        layout_case(browser, g, *round7_case('p-12-c4', style=style), (480, 360), 'light', 'E4', f'p-12-c4 {style}')


E5_JS = """() => { const m = Array.from(document.querySelectorAll('.wf-sm-mark')).find(e => e.__data__ && e.__data__.panel && e.__data__.panel.label === 'North'
    && e.__data__.level && e.__data__.level.label === 'FX');
  if (!m) return null;
  const gap = m.querySelector('.wf-sm-gap'), dash = m.querySelector('.wf-sm-gap-dash'), svg = m.closest('svg').getBoundingClientRect();
  const d = dash && dash.getBoundingClientRect();
  return { gap: !!gap, dash: dash ? dash.textContent : null, inside: d ? d.top >= svg.top - 0.5 && d.bottom <= svg.bottom + 0.5 : null }; }"""


def e5(browser, g):
    """Fix round 7 E5: the Bars against baseline blank mark keeps its en dash near the top of the plot: the
    vertical room is the plot's height (it was given the panel's width), and with no room above the mark the dash
    goes under it."""
    rows, objects, _ = fx('sm-unusable')
    for theme in ('light', 'dark', 'hc'):
        c = Case(browser, rows, dict(objects, smallMultiples=dict(objects.get('smallMultiples', {}), style='baselineBars')), theme=theme, size=(1024, 560))
        try:
            t = c.js(E5_JS)
            g.check(f'{theme}: North FX has the blank mark', t is not None and t['gap'], t)
            g.check(f'{theme}: North FX blank mark keeps its en dash inside the plot', t is not None and t['dash'] == '\u2013' and t['inside'], t)
        finally:
            c.close()


LEGACY = render.load_fixtures('fixtures.json')
PAD_JS = """() => {
  // A mark inside the scrolling grid is seen only through the scroll box: it is clipped to it (rows scrolled out of
  // view are not drawn in the padding).
  const scroller = document.querySelector('.wf-sm-scroll');
  const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); if (!(r.width || r.height)) return null;
    let b = [r.left, r.top, r.right, r.bottom];
    if (scroller && e !== scroller && scroller.contains(e)) { const s = scroller.getBoundingClientRect();
      b = [Math.max(b[0], s.left), Math.max(b[1], s.top), Math.min(b[2], s.right), Math.min(b[3], s.bottom)];
      if (b[0] >= b[2] || b[1] >= b[3]) return null; }
    return b; };
  const layer = document.querySelector('svg.wf-content'), sm = document.querySelector('.wf-sm');
  const marks = Array.from(document.querySelectorAll('.wf-title, .chart-area .bar, .chart-area .tick text, .chart-area text, '
    + '.wf-unusable-notice, .empty-message, .wf-sm-scroll, .wf-sm-key, .wf-sm-notice, .wf-sm-panel, .wf-sm-title, .wf-sm-value, '
    + '.wf-sm-plot rect')).map(box).filter(Boolean);
  const host = document.querySelector('#host') || document.body.firstElementChild;
  const cs = sm ? getComputedStyle(sm) : null;
  return { layer: layer ? ['x', 'y', 'width', 'height'].map(k => +layer.getAttribute(k)) : null,
    smPadding: cs ? [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].map(parseFloat) : null,
    smInline: sm ? sm.style.padding : null, marks, grid: box(scroller),
    overflow: scroller ? [scroller.scrollWidth - scroller.clientWidth, scroller.scrollHeight - scroller.clientHeight] : null,
    rootPadding: (() => { const el = document.querySelector('svg.variance-waterfall').parentElement; const c = getComputedStyle(el);
      return [c.paddingTop, c.paddingRight, c.paddingBottom, c.paddingLeft].map(parseFloat); })() };
}"""
PANE_PAD_JS = """() => { const m = VW.instances.host.visual.getFormattingModel();
  const card = (m.cards || []).find(c => c.uid === 'contentPadding-card'); if (!card) return null;
  const out = { name: card.displayName, sides: {} };
  (card.groups || []).forEach(gr => (gr.slices || []).forEach(sl => { const d = sl.control && sl.control.properties;
    if (d) out.sides[d.descriptor.propertyName] = [sl.displayName, d.value]; }));
  return out; }"""


def pad(t, r=None, b=None, l=None):
    return {'top': t, 'right': t if r is None else r, 'bottom': t if b is None else b, 'left': t if l is None else l}


def pad_case(browser, mode, padding, size=WIDE, theme='light', extra_objs=None):
    if mode == 'single':
        f = LEGACY['vertical']
        rows, objects = f['rows'], json.loads(json.dumps(f.get('objects', {})))
    else:
        rows, objects, _ = fx('sm-vertical')
    if padding is not None:
        objects['contentPadding'] = padding
    for k, v in (extra_objs or {}).items():
        objects.setdefault(k, {}).update(v)
    return Case(browser, rows, objects, theme=theme, size=size)


def inside(marks, box, tol=0.5):
    x0, y0, x1, y1 = box
    return [m for m in marks if m[0] < x0 - tol or m[1] < y0 - tol or m[2] > x1 + tol or m[3] > y1 + tol]


def p1(browser, g):
    """Content padding P1: with no padding saved, nothing changes. The single chart has no padded layer (its DOM is
    the pre-padding DOM; the legacy control proves byte-identity) and Small multiples' layer keeps the stylesheet's
    6px 8px 8px (no inline padding). Saving the padding the pane shows draws the same layout (PA1: Small multiples
    measures it from the inside of the strokes, so with the default 4 px corner brackets the pane shows 6/4/4/4 under
    a title, and saving 6/8/8/8 would move the content 4 px; before PA1 this case saved 6/8/8/8)."""
    c = pad_case(browser, 'single', None)
    try:
        d = c.js(PAD_JS)
        g.check('single, absent: no padded layer', d['layer'] is None, d['layer'])
        base = c.js(PAD_JS)['marks']
    finally:
        c.close()
    c = pad_case(browser, 'single', pad(0))
    try:
        d = c.js(PAD_JS)
        # Fix round 2: a saved 0 on every side is the unpadded chart, DOM included (no padded layer).
        g.check('single, saved 0/0/0/0: no padded layer', d['layer'] is None, d['layer'])
        g.check('single, saved 0/0/0/0: every mark where it was', d['marks'] == base, (len(d['marks']), len(base)))
    finally:
        c.close()
    for align in ('left', 'center', 'right'):
        title = {'titleSettings': {'showTitle': True, 'titleText': 'Bridge', 'titleAlign': align}}
        c = pad_case(browser, 'sm', None, extra_objs=title)
        try:
            d = c.js(PAD_JS)
            g.check(f'sm {align} title, absent: stylesheet padding 6/8/8/8, none inline', d['smPadding'] == [6, 8, 8, 8] and d['smInline'] == '', d)
            base = d['marks']
            m = c.js(PANE_PAD_JS)
            shown = [m['sides'][k][1] for k in ('top', 'right', 'bottom', 'left')]
            g.check(f'sm {align} title, absent: pane shows 6/4/4/4 (measured from inside the 4 px brackets)', shown == [6, 4, 4, 4], shown)
        finally:
            c.close()
        c = pad_case(browser, 'sm', pad(*shown), extra_objs=title)
        try:
            d = c.js(PAD_JS)
            g.check(f'sm {align} title, saved {shown}: same layout as absent (title included)', len(base) > 5 and d['marks'] == base,
                    (d['marks'][:2], base[:2]))
        finally:
            c.close()


def p2(browser, g):
    """Content padding P2: a saved padding insets every drawn element (title, chart, notices; Small multiples' grid
    and key) inside the padded box, in both modes, three themes and three sizes; the root stays edge-to-edge."""
    title = {'titleSettings': {'showTitle': True, 'titleText': 'Bridge'}}
    for mode in ('single', 'sm'):
        for theme in ('light', 'dark', 'hc'):
            for size in ((480, 360), WIDE):
                for value in (16, 32):
                    c = pad_case(browser, mode, pad(value), size=size, theme=theme, extra_objs=title)
                    try:
                        d = c.js(PAD_JS)
                        # Small multiples: Top is the gap under the title band (the layer's own 6 px by default),
                        # so the title band stays at the top edge and the grid starts Top below it.
                        box = (value, 0 if mode == 'sm' else value, size[0] - value, size[1] - value)
                        out = inside(d['marks'], box)
                        if mode == 'sm':
                            # At 1024x560 sm-vertical's four panels fit whole (no scrolling; at 480x360 with a title
                            # they scroll by whole rows), so a grid laid out for more room than the padded box (a stale
                            # size) shows as overflow the scroll box hides.
                            if size == WIDE:
                                g.check(f'{label}: the grid is laid out for the padded box (no overflow)',
                                        d['overflow'] is not None and max(d['overflow']) <= 1, d['overflow'])
                            g.check(f'{mode} {theme} {size[0]}x{size[1]} pad {value}: grid starts Top under the title band',
                                    d['grid'] and abs(d['grid'][1] - (14 + 12 + value)) < 0.6, d['grid'])
                        label = f'{mode} {theme} {size[0]}x{size[1]} pad {value}'
                        g.check(f'{label}: every mark inside the padded box', d['marks'] and not out, out[:3])
                        g.check(f'{label}: root has no padding', d['rootPadding'] == [0, 0, 0, 0], d['rootPadding'])
                        if mode == 'single':
                            g.check(f'{label}: layer is the padded box', d['layer'] == [value, value, size[0] - 2 * value, size[1] - 2 * value], d['layer'])
                    finally:
                        c.close()


def p3(browser, g):
    """Content padding P3: saved values are rounded and clamped to 0..64; a value that is not a finite number counts
    as not saved (that side takes its mode's spacing: Small multiples 8 px from the inside of the border, which is
    4 px inside the default corner brackets' 4 px stroke, so the layer's padding is 4; PA1. Before PA1: 8)."""
    for mode, dflt in (('single', 0), ('sm', 4)):
        for raw, want in ((100, 64), (-5, 0), (12.6, 13), ('bogus', dflt), (None, dflt)):
            padding = {'top': 0, 'right': 0, 'bottom': 0, 'left': raw}
            c = pad_case(browser, mode, padding)
            try:
                d = c.js(PAD_JS)
                # Fix round 2: the single chart has no padded layer while every side is 0 (it draws unpadded)
                got = (d['layer'][0] if d['layer'] else 0) if mode == 'single' else d['smPadding'][3]
                g.check(f'{mode}: left {raw!r} -> {want}', got == want, d['layer'] if mode == 'single' else d['smPadding'])
                if mode == 'single':
                    g.check(f'single: left {raw!r}: padded layer only while a side is non-zero', (d['layer'] is None) == (want == 0), d['layer'])
            finally:
                c.close()


def p4(browser, g):
    """Content padding P4, the starvation rule: a saved padding never squeezes the content box below 132 x 96 px
    (or the whole room, if smaller); that axis's padding yields first, scaled toward 0."""
    for mode in ('single', 'sm'):
        for size in ((200, 150), (140, 100), (480, 360)):
            c = pad_case(browser, mode, pad(64), size=size)
            try:
                d = c.js(PAD_JS)
                if mode == 'single':
                    w, h, left, top = d['layer'][2], d['layer'][3], d['layer'][0], d['layer'][1]
                    room_w, room_h = size
                else:
                    pt, pr, pb, pl = d['smPadding']
                    room_w, room_h = size
                    w, h, left, top = room_w - pl - pr, room_h - pt - pb, pl, pt
                need_w, need_h = min(132, room_w), min(96, room_h)
                g.check(f'{mode} {size[0]}x{size[1]}: content box {w}x{h} >= {need_w}x{need_h}', w >= need_w and h >= need_h, d)
                if size == (480, 360):
                    g.check(f'{mode} {size[0]}x{size[1]}: room to spare, padding kept at 64', left == 64 and top == 64, d)
                else:
                    g.check(f'{mode} {size[0]}x{size[1]}: padding yielded, still >= 0', 0 <= left < 64 and 0 <= top < 64, d)
            finally:
                c.close()


def p5(browser, g):
    """Content padding P5: a right-click in the padding area still opens the host context menu (no dead zone:
    Policy 1180.2.5), in both modes."""
    for mode in ('single', 'sm'):
        c = pad_case(browser, mode, pad(32))
        try:
            before = len(c.receipts()['contextMenus'])
            c.page.mouse.click(10, 300, button='right')
            c.page.mouse.click(WIDE[0] - 10, WIDE[1] - 10, button='right')
            after = c.receipts()['contextMenus']
            g.check(f'{mode}: two right-clicks in the padding open two context menus', len(after) - before == 2, after[before:])
        finally:
            c.close()


def p6(browser, g):
    """Content padding P6: the pane shows the padding in force, named from resources: unsaved sides show their mode's
    spacing (single 0; Small multiples today's 6/8/8/8 measured from the inside of the strokes, PA1: the default
    4 px corner brackets make it 2/4/4/4 with no title; before PA1 6/8/8/8); saved sides show the saved value."""
    for mode, padding, want in (('single', None, [0, 0, 0, 0]), ('sm', None, [2, 4, 4, 4]),
                                ('single', {'left': 20}, [0, 0, 0, 20]), ('sm', {'top': 2}, [2, 4, 4, 4])):
        c = pad_case(browser, mode, padding)
        try:
            m = c.js(PANE_PAD_JS)
            got = [m['sides'].get(k, [None, None])[1] for k in ('top', 'right', 'bottom', 'left')] if m else None
            g.check(f'{mode} {padding}: pane shows {want}', got == want, m)
            g.check(f'{mode} {padding}: card and sides named', m and m['name'] == 'Content padding'
                    and [m['sides'][k][0] for k in ('top', 'right', 'bottom', 'left')] == ['Top', 'Right', 'Bottom', 'Left'], m)
        finally:
            c.close()


def c3(browser, g):
    keep = [row('Jan', 'Shown', 1000, 5), row('Feb', 'Shown', 1000, 5)]
    incompatible = keep + [row('Jan', 'A', 10, 1), row('Feb', 'A', 10, 2), row('Feb', 'B', 100, 30), row('Jan', 'B', 100, 40)]
    c = Case(browser, incompatible, sm(maxPanels=2, panelOverflow='sumOther'))
    try:
        other = c.model()['panels'][-1]
        g.check('incompatible step orders: Other is a state, not a bridge', other['isOther'] and other['status'] == 'otherIncompatible' and not other['bridge'], other['status'])
        t = c.text()
        g.check('state says why', 'list their steps in different orders' in t, t[:240])
        g.check('disclosure count kept, not called summed (R2 wording)', '2 panels over the limit could not be summed (see Other).' in t and 'summed into Other' not in t)
        g.check('no Other bars drawn', not [m for m in c.marks() if m['isOther']])
    finally:
        c.close()
    union = keep + [row('Jan', 'A', 10, 1), row('Mar', 'A', 10, 3), row('Jan', 'B', 100, 40), row('Feb', 'B', 100, 20), row('Mar', 'B', 100, 30)]
    c = Case(browser, union, sm(maxPanels=2, panelOverflow='sumOther'))
    try:
        other = c.model()['panels'][-1]
        steps = [(b['label'], b['value'], b.get('partial')) for b in other['bridge'][1:-1]]
        g.check('compatible orders merge in order (literal Jan 41, Feb 20, Mar 33)', [s[:2] for s in steps] == [('Jan', 41), ('Feb', 20), ('Mar', 33)], steps)
        g.check('a step a folded panel lacks is flagged partial (Feb only)', [s[2] for s in steps] == [False, True, False], steps)
        lv = [(lv['label'], lv['partial']) for lv in other['levels']]
        g.check('Style A level flagged at the affected step only', lv == [('Jan', False), ('Feb', True), ('Mar', False)], lv)
        g.check('Other closing literal 110 + 94 = 204', other['closing'] == 204, other['closing'])
    finally:
        c.close()


COLOUR_JS = """() => Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => {
  const d = e.__data__, bar = e.querySelector('.wf-sm-bar'), val = e.querySelector('.wf-sm-value');
  const norm = c => { if (!c) return null; const x = document.createElement('div'); x.style.color = c; document.body.appendChild(x); const v = getComputedStyle(x).color; x.remove(); return v; };
  return { kind: d.step ? d.step.kind : 'level', isLast: !!e.closest('svg') && e === Array.from(e.closest('svg').querySelectorAll('.wf-sm-mark')).filter(m => m.__data__.level && m.__data__.level.level !== null).pop(),
    level: d.level ? d.level.level : null, opening: d.panel.opening, value: d.step ? d.step.value : null,
    fill: bar ? norm(bar.getAttribute('fill')) : null, label: val ? val.textContent : null, labelFill: val ? norm(val.getAttribute('fill')) : null };
})"""


def rgb(hexstr):
    h = hexstr.lstrip('#')
    return f'rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})'


def chan(css):
    return [int(v) for v in css[css.index('(') + 1:css.index(')')].split(',')[:3]]


def t2(browser, g):
    rows, base, _ = fx('sm-vertical')
    for theme in ('light', 'dark'):
        for style in STYLES:
            objs = dict(json.loads(json.dumps(COLOURS)), smallMultiples=dict(base['smallMultiples'], style=style))
            c = Case(browser, rows, objs, theme=theme)
            try:
                ms = c.js(COLOUR_JS)
                if style == 'baselineBars':
                    last = [m for m in ms if m['isLast']]
                    ok = last and all(m['fill'] == rgb(POS if m['level'] > m['opening'] else NEG) for m in last)
                    g.check(f'{theme}/{style}: closing bar coloured by direction from the opening', ok, [(m['level'], m['opening'], m['fill']) for m in last][:4])
                    others = [m for m in ms if m['kind'] == 'level' and not m['isLast'] and m['fill']]
                    g.check(f'{theme}/{style}: earlier levels neutral (neither direction colour)', others and all(m['fill'] not in (rgb(POS), rgb(NEG)) for m in others), [m['fill'] for m in others][:4])
                    continue
                pos = [m for m in ms if m['kind'] == 'positive']
                neg = [m for m in ms if m['kind'] == 'negative']
                g.check(f'{theme}/{style}: every increase drawn in the positive colour ({len(pos)})', pos and all(m['fill'] == rgb(POS) for m in pos), [m['fill'] for m in pos][:3])
                g.check(f'{theme}/{style}: every decrease drawn in the negative colour ({len(neg)})', neg and all(m['fill'] == rgb(NEG) for m in neg), [m['fill'] for m in neg][:3])
                lp = [m for m in pos if m['labelFill']]
                ln = [m for m in neg if m['labelFill']]
                g.check(f'{theme}/{style}: increase labels lean green, decrease labels lean magenta',
                        lp and ln and all(chan(m['labelFill'])[1] > chan(m['labelFill'])[0] for m in lp)
                        and all(chan(m['labelFill'])[0] > chan(m['labelFill'])[1] for m in ln),
                        ([m['labelFill'] for m in lp][:2], [m['labelFill'] for m in ln][:2]))
                g.check(f'{theme}/{style}: signed labels (+ for increases)', all(m['label'].startswith('+') for m in lp) and all(not m['label'].startswith('+') for m in ln))
            finally:
                c.close()
    for style in ('verticalBridge', 'horizontalRanked'):
        objs = sm(style=style)
        c = Case(browser, rows, objs, theme='hc', extra={'hcForeground': '#ffffff', 'hcBackground': '#000000'})
        try:
            ms = c.js(COLOUR_JS)
            steps = [m for m in ms if m['kind'] in ('positive', 'negative') and m['label']]
            g.check(f'hc/{style}: direction carried by the sign on every labelled step ({len(steps)})', steps and all(m['label'].startswith('+') == (m['value'] > 0) for m in steps))
        finally:
            c.close()


def c4(browser, g):
    rows = [row('Step', 'P', 123456789012345, 1), row('Step', 'Q', 123456789012345, 1)]
    objs = dict(sm(columns=1), labelSettings={'displayUnits': 'none', 'decimalPlaces': 6, 'fontSize': 30})
    for style in ('baselineBars', 'horizontalRanked', 'verticalBridge'):
        objs['smallMultiples']['style'] = style
        c = Case(browser, rows, objs, size=(180, 200))
        try:
            out = c.js(LAYOUT_JS, MIN_PLOT_H)
            g.check(f'{style} 180x200 font 30: nothing clipped or overlapping', not out['problems'], out['problems'][:3])
            # A compact grid (fix round 7: the card is too short for a row) has no marks: the panel's accessible
            # name carries the full closing value instead.
            aria = c.js("() => Array.from(document.querySelectorAll('.wf-sm-mark, .wf-sm-compact')).map(e => e.getAttribute('aria-label')).join(' | ')")
            g.check(f'{style}: full closing value in the accessible name/tooltip', '123456789012346.000000' in aria, aria[:200])
        finally:
            c.close()
        if style == 'horizontalRanked':
            # 180x200 at font 30 is too short for a row since fix round 7 (compact, no track): the track is measured
            # at the same width on a card tall enough to draw it.
            c = Case(browser, rows, objs, size=(180, 600))
            try:
                track = c.js("""() => { const s = document.querySelector('svg.wf-sm-plot'); if (!s) return [0, 0]; const bars = Array.from(s.querySelectorAll('.wf-sm-bar'));
                    const xs = bars.map(b => [+b.getAttribute('x'), +b.getAttribute('x') + +b.getAttribute('width')]);
                    return [Math.max(...xs.map(v => v[1])) - Math.min(...xs.map(v => v[0])), +s.getAttribute('width')]; }""")
                g.check(f'{style} 180x600: the track keeps at least 40% of the panel ({track[0]:.0f}/{track[1]})', track[1] > 0 and track[0] >= 0.4 * track[1], track)
            finally:
                c.close()


def c5(browser, g):
    rows, base, _ = fx('sm-vertical')
    for style in ('verticalBridge', 'horizontalRanked'):
        for prop, sel, label in (('connectorLine', '.wf-sm-connector', 'Connector Line off: no connectors'),
                                 ('showEndTotal', None, 'Show End Total off: no end mark')):
            objs = dict(sm(style=style), waterfallSettings={prop: False})
            c = Case(browser, rows, objs)
            try:
                if sel:
                    n = c.js(f"() => document.querySelectorAll('{sel}').length")
                else:
                    n = sum(1 for m in c.marks() if m['kind'] == 'end')
                g.check(f'{style}: {label} (literal 0)', n == 0, n)
            finally:
                c.close()
        for q in (True, False):
            c = Case(browser, rows, dict(sm(style=style), waterfallSettings={'quantisedMode': q}))
            try:
                n = c.js("() => document.querySelectorAll('.wf-sm-led').length")
                g.check(f'{style}: Quantised Bars {q} -> LED blocks {"drawn" if q else "absent"}', (n > 0) is q, n)
            finally:
                c.close()
    pane = """() => { const m = VW.instances.host.visual.getFormattingModel(); const c = m.cards.find(x => x.uid === 'waterfallSettings-card');
        return c.groups.flatMap(g => g.slices || []).map(s => s.control.properties.descriptor.propertyName); }"""
    for style, hidden in (('baselineBars', ['connectorLine', 'connectorColor', 'showEndTotal']), ('verticalBridge', []), ('horizontalRanked', [])):
        c = Case(browser, rows, sm(style=style))
        try:
            props = c.js(pane)
            g.check(f'pane {style}: hides {hidden or "nothing"} of connectorLine/connectorColor/showEndTotal',
                    [p for p in ('connectorLine', 'connectorColor', 'showEndTotal') if p not in props] == hidden, props)
        finally:
            c.close()


def c6(browser, g):
    rows, objects, _ = fx('sm-vertical')
    c = Case(browser, rows, objects)
    try:
        c.js(EVENT_JS, ['.wf-sm-mark', 2, 'mousemove'])
        before = c.receipts()['tooltipHides']
        prevented = c.js(KEY_JS, ['.wf-sm-mark', 2, 'Escape', False])
        g.check('Escape dismisses a POINTER tooltip', c.receipts()['tooltipHides'] > before, (before, c.receipts()['tooltipHides']))
        g.check('...and is consumed because it dismissed something', prevented is True)
        again = c.js(KEY_JS, ['.wf-sm-mark', 2, 'Escape', False])
        g.check('a second Escape (nothing shown) is not consumed', again is False)
        c.js(EVENT_JS, ['.wf-sm-mark', 2, 'mousemove'])
        before = c.receipts()['tooltipHides']
        c.update({'objects': {}})
        g.check('switching back to the single chart dismisses the tooltip', c.receipts()['tooltipHides'] > before, (before, c.receipts()['tooltipHides']))
    finally:
        c.close()


def c7(browser, g):
    rows = [row('a', 'P', 100, 5), row('b', 'P', 100, None), row('c', 'P', 100, 7), row('a', 'Q', 50, 1)]
    for style in ('verticalBridge', 'horizontalRanked'):
        c = Case(browser, rows, sm(style=style), extra={'segment': True})
        try:
            aria = c.js("() => Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => e.getAttribute('aria-label')).filter(a => a.includes('Actual'))")
            p_end = [a for a in aria if 'Panel: P' in a]
            g.check(f'{style}: partial closing says so in its accessible name', p_end and '112 (partial)' in p_end[0], p_end)
            g.check(f'{style}: and names the reason', p_end and 'no numeric value' in p_end[0] and 'more rows exist' in p_end[0], p_end)
        finally:
            c.close()
    keep = [row('Jan', 'Shown', 1000, 5), row('Feb', 'Shown', 1000, 5)]
    union = keep + [row('Jan', 'A', 10, 1), row('Feb', 'A', 10, 2), row('Jan', 'B', 100, 40)]
    c = Case(browser, union, sm(maxPanels=2, panelOverflow='sumOther'))
    try:
        aria = c.js("() => Array.from(document.querySelectorAll('.wf-sm-mark')).filter(e => e.__data__.panel.isOther && e.__data__.step && e.__data__.step.label === 'Feb').map(e => e.getAttribute('aria-label'))")
        g.check('partially covered Other step says "1 of 2 summed panels"', aria and '1 of 2 summed panels' in aria[0], aria)
    finally:
        c.close()


def c8(browser, g):
    rows, objects, extra = fx('sm-segment-vertical')
    c = Case(browser, rows, objects, extra=extra)
    try:
        t = c.text()
        g.check('multiples disclosure says "rows received"', 'cover only the rows received' in t and 'rows shown' not in t, t[:200])
    finally:
        c.close()


def c9(browser, g):
    c = Case(browser, [row('a', 'Tiny', 0, 5e-324), row('a', 'Q', 0, 1)], sm())
    try:
        aria = c.js("() => Array.from(document.querySelectorAll('.wf-sm-mark')).filter(e => e.__data__.panel.label === 'Tiny' && e.__data__.step && e.__data__.step.kind === 'positive').map(e => e.getAttribute('aria-label'))")
        g.check('tooltip/accessible name carries the real nonzero value 5e-324', aria and '5e-324' in aria[0], aria)
    finally:
        c.close()


def d1(browser, g):
    rows, base, _ = fx('sm-vertical')
    for style in STYLES:
        c = Case(browser, rows, dict(json.loads(json.dumps(COLOURS)), smallMultiples=dict(base['smallMultiples'], style=style)))
        try:
            led = c.js("""(along) => Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => { const b = e.querySelector('.wf-sm-bar');
                if (!b) return null; const len = +b.getAttribute(along) || 0;
                const blocks = b.querySelectorAll('.wf-sm-led').length; return [len, blocks]; }).filter(Boolean)""",
                        'width' if style == 'horizontalRanked' else 'height')
            long_ = [v for v in led if v[0] >= 36]
            short = [v for v in led if v[0] < 30]
            g.check(f'{style}: bars >= 36 px draw LED blocks ({len(long_)})', long_ and all(b >= 3 for _, b in long_), long_[:4])
            g.check(f'{style}: short bars stay solid ({len(short)})', all(b == 0 for _, b in short), short[:4])
        finally:
            c.close()


def d2(browser, g):
    rows, objects, _ = fx('sm-baseline')
    c = Case(browser, rows, objects)
    try:
        key = c.js("() => { const k = document.querySelector('.wf-sm-key'); return k ? k.textContent : ''; }")
        g.check('Style A key line says what bars and line show', 'running level after each driver' in key and 'line is the opening' in key, key)
        caps = c.js("""() => Array.from(document.querySelectorAll('svg.wf-sm-plot')).map(s => { const n = s.querySelectorAll('.wf-sm-name');
            const last = n[n.length - 1]; return last ? Array.from(last.querySelectorAll('tspan')).map(t => t.textContent) : null; }).filter(Boolean)""")
        g.check(f'closing bar captioned "<driver>" over "= Actual" ({len(caps)} panels)', caps and all(len(x) == 2 and x[1] == '= Actual' for x in caps), caps[:2])
    finally:
        c.close()


def d3(browser, g):
    rows = [row('a', 'P', 100, 5), row('b', 'P', 100, -20), row('c', 'P', 100, 30), row('a', 'Q', 100, -5), row('b', 'Q', 100, -5), row('c', 'Q', 100, 1)]
    c = Case(browser, rows, sm(style='baselineBars'), theme='hc', extra={'hcForeground': '#ffffff', 'hcBackground': '#000000'})
    try:
        bars = c.js("""() => Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => { const b = e.querySelector('.wf-sm-bar'), l = e.__data__.level;
            const svg = e.closest('svg'); const lv = Array.from(svg.querySelectorAll('.wf-sm-mark')).filter(m => m.__data__.level.level !== null);
            return { last: e === lv[lv.length - 1], below: l.level < e.__data__.panel.opening, fill: b && b.getAttribute('fill'), stroke: b && b.getAttribute('stroke') }; })""")
        last = [b for b in bars if b['last']]
        steps = [b for b in bars if not b['last'] and not b['below']]
        below = [b for b in bars if not b['last'] and b['below']]
        g.check('HC: final bar solid foreground', last and all(b['fill'] == '#ffffff' for b in last), last)
        g.check('HC: step levels outlined (background fill, foreground stroke)', steps and all(b['fill'] == '#000000' and b['stroke'] == '#ffffff' for b in steps), steps)
        g.check('HC: below-opening levels hatched', below and all((b['fill'] or '').startswith('url(#') for b in below), below)
        heads = c.js("() => Array.from(document.querySelectorAll('.wf-sm-net')).map(e => e.textContent)")
        g.check('HC: no triangle glyph before the net change', heads and not any('▲' in h or '▼' in h for h in heads), heads)
        key = c.js("() => { const k = document.querySelector('.wf-sm-key'); return k ? k.textContent : ''; }")
        g.check('HC: the key names shapes, not a colour HC cannot show', 'solid bar is the closing' in key and 'colour' not in key, key)
    finally:
        c.close()


def d4(browser, g):
    drivers = ['Internationalisation', 'Price realisation', 'Mix', 'FX']
    rows = [row(d, p, 100, v) for p in ('North', 'South') for d, v in zip(drivers, (5, -3, 2, 1))]
    c = Case(browser, rows, sm(columns=1), size=(360, 480))
    try:
        names = c.js("""() => Array.from(document.querySelectorAll('.wf-sm-name')).map(t => [t.querySelector('title') ? t.querySelector('title').textContent : t.textContent,
            Array.from(t.querySelectorAll('tspan')).map(s => s.textContent)])""")
        bad = []
        for full, parts in names:
            if len(parts) == 2 and not parts[0].endswith('…'):
                if not (full.startswith(parts[0] + ' ') or full == parts[0]):
                    bad.append((full, parts))
        g.check(f'no word split mid-word without a hyphen ({len(names)} names)', names and not bad, bad[:3])
    finally:
        c.close()


LEFTOVER_JS = """() => { const root = document.querySelector('.wf-sm'), grid = document.querySelector('.wf-sm-grid'), sc = document.querySelector('.wf-sm-scroll');
  if (sc.scrollHeight > sc.clientHeight + 1) return { scrolls: true, leftover: 0 };
  const last = Array.from(grid.children).reduce((m, c) => Math.max(m, c.getBoundingClientRect().bottom), 0);
  const foot = document.querySelector('.wf-sm-key'); const bottom = foot ? foot.getBoundingClientRect().top : root.getBoundingClientRect().bottom - 8;
  const axis = document.querySelector('.wf-sm-axis'), hit = document.querySelector('.wf-sm-hit');
  return { scrolls: false, leftover: bottom - last, rowPitch: axis && hit ? +hit.getAttribute('height') : null }; }"""
# Horizontal rows stop growing at this pitch (brief D5: "min(about 36 px, available / rows)"); a short
# bridge may then leave room below, which is the stated cap, not unshared height.
MAX_ROW_PITCH = 36


ENDPOINTS_JS = """() => Array.from(document.querySelectorAll('svg.wf-sm-plot')).map(svg => {
  const marks = Array.from(svg.querySelectorAll('.wf-sm-mark')).filter(m => m.__data__.step && (m.__data__.step.kind === 'start' || m.__data__.step.kind === 'end'));
  return marks.map(m => { const t = m.querySelector('.wf-sm-value'); return [m.__data__.step.kind, m.__data__.step.value, t ? t.textContent : null]; }); })"""


def d9(browser, g):
    """Found by running round 1 (sm-long-labels narrow): the abbreviation fallback printed opening 1,200
    and closing 1,297 both as "1K" beside a +97 change. Two different endpoints must never read alike."""
    rows, objects, _ = fx('sm-long-labels')
    for style in ('verticalBridge', 'horizontalRanked'):
        for size in ((360, 520), (1024, 560)):
            objs = json.loads(json.dumps(objects))
            objs['smallMultiples']['style'] = style
            c = Case(browser, rows, objs, size=size)
            try:
                panels = c.js(ENDPOINTS_JS)
                bad = [pm for pm in panels if len(pm) == 2 and pm[0][2] and pm[1][2] and pm[0][1] != pm[1][1]
                       and pm[0][2].replace(' (partial)', '') == pm[1][2].replace(' (partial)', '')]
                g.check(f'{style} {size[0]}x{size[1]}: different endpoints never print alike ({len(panels)} panels)', panels and not bad, bad[:2])
            finally:
                c.close()


def d5(browser, g):
    for name in ('sm-horizontal', 'sm-unaligned', 'sm-sumother', 'sm-at-limit', 'sm-vertical'):
        rows, objects, _ = fx(name)
        for size in ((1024, 560), (360, 520)):
            c = Case(browser, rows, objects, size=size)
            try:
                r = c.js(LEFTOVER_JS)
                g.check(f'{name} {size[0]}x{size[1]}: leftover height <= 40 px (or scrolls, or rows at the {MAX_ROW_PITCH} px cap)',
                        r['scrolls'] or r['leftover'] <= 40 or r['rowPitch'] == MAX_ROW_PITCH, r)
            finally:
                c.close()


def d6(browser, g):
    rows, objects, _ = fx('sm-shared-mixed')
    c = Case(browser, rows, objects)
    try:
        grid = c.js("""() => Array.from(document.querySelectorAll('svg.wf-sm-plot')).map(s => Array.from(s.querySelectorAll('.wf-sm-gridline')).map(l => l.getAttribute('data-value')))""")
        g.check(f'shared scale: 1-2 gridlines per panel at the same values ({grid[:1]})', grid and all(1 <= len(x) <= 2 for x in grid) and all(x == grid[0] for x in grid), grid)
        key = c.js("() => { const k = document.querySelector('.wf-sm-key'); return k ? k.textContent : ''; }")
        g.check('shared-scale note reworded, in the quiet footer', 'Shared scale: bar lengths are comparable across panels.' in key, key)
        notes = c.js("() => document.querySelector('.wf-sm-notes').textContent")
        g.check('shared-scale note not in the top warning line', 'scale' not in notes.lower(), notes)
    finally:
        c.close()
    c = Case(browser, rows, dict(objects, axisSettings={'showGridlines': False}))
    try:
        n = c.js("() => document.querySelectorAll('.wf-sm-gridline').length")
        g.check('Show Gridlines off: none (literal 0)', n == 0, n)
    finally:
        c.close()
    big = [row(d, p, o, v) for p, o in (('A', 100), ('B', 120)) for d, v in (('x', 5), ('y', -2))]
    big += [row(d, f'H{i}', 90000, v) for i in range(3) for d, v in (('x', 9000), ('y', -100))]
    c = Case(browser, big, sm(maxPanels=3, panelOverflow='sumOther', panelSort='data'))
    try:
        m = c.model()
        other = m['panels'][-1]
        g.check('aggregate Other excluded from the shared domain', other['isOther'] and m['sharedDomain'][1] < 1000, m['sharedDomain'])
        tags = c.js("() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(s => !!s.querySelector('.wf-sm-own-scale'))")
        g.check('Other carries the "own scale" tag, real panels do not', tags == [False, False, True], tags)
    finally:
        c.close()


def d7(browser, g):
    rows, objects, _ = fx('sm-extreme')
    objs = json.loads(json.dumps(objects))
    objs['smallMultiples']['independentScales'] = False
    c = Case(browser, rows, objs)
    try:
        cols = c.js("""() => { const ps = Array.from(document.querySelectorAll('.wf-sm-panel')); const cols = {};
            ps.forEach(p => { const x = Math.round(p.getBoundingClientRect().left); cols[x] = (cols[x] || 0) + p.querySelectorAll('.wf-sm-name').length; }); return cols; }""")
        g.check(f'every column with a chart panel draws step names ({cols})', cols and all(v > 0 for v in cols.values()), cols)
    finally:
        c.close()
    c = Case(browser, rows, objects)
    try:
        t = c.text()
        g.check('independent scale: a span below display precision is stated, not drawn as +0 bars', 'Values are too small to show at this precision' in t, t[:300])
    finally:
        c.close()


BAR_OVERLAP_JS = """() => { const bad = [];
  for (const svg of document.querySelectorAll('svg.wf-sm-plot')) {
    const bars = Array.from(svg.querySelectorAll('.wf-sm-bar')).map(b => [b.closest('.wf-sm-mark'), b.getBoundingClientRect()]);
    for (const t of svg.querySelectorAll('.wf-sm-value')) { const r = t.getBoundingClientRect(), own = t.closest('.wf-sm-mark');
      for (const [m, b] of bars) { if (m === own) continue;
        const w = Math.min(r.right, b.right) - Math.max(r.left, b.left), h = Math.min(r.bottom, b.bottom) - Math.max(r.top, b.top);
        if (w > 1 && h > 1) bad.push(t.textContent); } } }
  return bad; }"""


def d8(browser, g):
    rows, objects, _ = fx('sm-long-labels')
    for style in ('verticalBridge', 'baselineBars'):
        objs = json.loads(json.dumps(objects))
        objs['smallMultiples']['style'] = style
        for size in ((360, 520), (1024, 560)):
            c = Case(browser, rows, objs, size=size)
            try:
                bad = c.js(BAR_OVERLAP_JS)
                g.check(f'{style} {size[0]}x{size[1]}: no value label crosses another mark bar', not bad, bad[:3])
            finally:
                c.close()


# ─── Explicit colours (K1) and Show Background (B1), suite roll 261116-fxb ─────────────────────────────────────────
# K1: a colour the author set is painted as set at every guarded site (forcedInk / forcedChrome call sites) in Dark,
# Neon and Light: a conditional-formatting rule result and a static swatch arrive on the same field, hex or CSS name.
# Untouched defaults follow the mode; high contrast and Automatic are unchanged. Fix round 9 (V4, owner 2026-11-21):
# the Keep report colours toggle that switched this on is removed (it was added during this work and never
# certified); its on state is the only behaviour, and a saved keepReportColours (true or false) is read by nothing.
K_COLOURS = {'Green': 'rgb(0, 128, 0)', 'Orange': 'rgb(255, 165, 0)', 'Red': 'rgb(255, 0, 0)',
             '#008000': 'rgb(0, 128, 0)', '#FFA500': 'rgb(255, 165, 0)', '#D13438': 'rgb(209, 52, 56)'}
K_MODES = {'dark': {'mode': 'dark'}, 'neon': {'mode': 'dark', 'neon': True}, 'light': {'mode': 'light'}}
# A selector starting with '+' picks the first match whose text starts with '+' (a positive driver's value label).
K_INK_JS = """([sel, prop]) => { const plus = sel[0] === '+';
  const e = plus ? Array.from(document.querySelectorAll(sel.slice(1))).find(x => x.textContent.startsWith('+')) : document.querySelector(sel);
  return e ? getComputedStyle(e)[prop] : null; }"""
K_TITLE = {'titleSettings': {'showTitle': True, 'titleText': 'Margin bridge'}}


def k_sites():
    """(site, mode, selector, computed property, objects carrying colour c). Every forcedInk / forcedChrome call site
    in src/visual.ts, in the mode that paints it (the title and the value-label resolver serve both modes)."""
    def col(obj, prop):
        return lambda c: {obj: {prop: {'solid': {'color': c}}}}
    outside = {'labelSettings': {'valuePosition': 'outside'}}
    return [
        ('title', 'single', '.wf-title', 'fill', col('titleSettings', 'titleColor')),
        ('value label (outside)', 'single', '.chart-area .bar-label', 'fill',
         lambda c: deep(outside, col('labelSettings', 'valueFontColor')(c))),
        ('axis label', 'single', '.chart-area .y-tick', 'fill', col('axisSettings', 'axisLabelColor')),
        ('connector', 'single', '.chart-area .connector', 'stroke', col('waterfallSettings', 'connectorColor')),
        ('gridline', 'single', '.chart-area .grid-line', 'stroke', col('axisSettings', 'gridlineColor')),
        ('axis line', 'single', '.chart-area .axis-line', 'stroke', col('axisSettings', 'axisLineColor')),
        ('title', 'sm-vertical', '.wf-title', 'fill', col('titleSettings', 'titleColor')),
        ('driver value label', 'sm-vertical', '+.wf-sm-value', 'fill', col('labelSettings', 'valueFontColor')),
        ('step value label', 'sm-horizontal', '+.wf-sm-step-value', 'fill', col('labelSettings', 'valueFontColor')),
        ('connector', 'sm-vertical', '.wf-sm-connector', 'stroke', col('waterfallSettings', 'connectorColor')),
        ('gridline', 'sm-vertical', '.wf-sm-gridline', 'stroke', col('axisSettings', 'gridlineColor')),
    ]


def deep(a, b):
    return render.deep_merge(a, b)


def k_case(browser, mode, objs, theme='light', size=WIDE):
    if mode == 'single':
        f = LEGACY['vertical']
        rows, objects = f['rows'], json.loads(json.dumps(f.get('objects', {})))
    else:
        rows, objects, _ = fx('sm-vertical' if mode == 'sm' else mode)
    return Case(browser, rows, deep(deep(objects, K_TITLE), objs), theme=theme, size=size)


def k1(browser, g):
    """K1: every guarded site paints the set colour (6 colours: names and hex) in Dark, Neon and Light with nothing else
    saved; a saved keepReportColours (true, false) changes nothing; untouched defaults follow the mode; Automatic and
    high contrast keep their behaviour; the Codex Theme card lists exactly main's six properties."""
    for site, mode, sel, prop, colour in k_sites():
        bad, n = [], 0
        for mname, codex in K_MODES.items():
            for c, want in K_COLOURS.items():
                cs = k_case(browser, mode, deep(colour(c), {'codexTheme': dict(codex)}))
                try:
                    got = cs.js(K_INK_JS, [sel, prop])
                    surf = cs.js(Z_SURFACE_JS)
                finally:
                    cs.close()
                n += 1
                # desk10a (owner rule 2026-11-23): a hex TEXT ink that would not read (< 4.5:1 on the mode's
                # surface) flips to an ink that does; a CSS name (an fx rule result) and chrome are painted as set.
                if site in Z_TEXT_SITES and c.startswith('#') and _rgb(surf) and _ratio(_rgb(c), _rgb(surf)) < 4.5:
                    if got == want or not _rgb(got) or _ratio(_rgb(got), _rgb(surf)) < 4.5:
                        bad.append(f'{mname} {c}: {got} (should flip on {surf})')
                elif got != want:
                    bad.append(f'{mname} {c}: {got}')
        g.check(f'{"single" if mode == "single" else "sm"} {site}: {n} renders (3 modes x 6 colours) paint the set colour '
                f'(text: hex that reads, or a name; else flipped to an ink that reads)', not bad, bad[:6])
        # untouched defaults follow the mode (fix round 9 V4 follow-up: S63 survived the rewrite): nothing set, the
        # site takes the mode's ink, so forced Dark and forced Light paint it differently; a guard that painted the
        # pane default verbatim would paint the same colour in both
        # the site's own objects (the value label's outside position) with the colour property left out
        untouched = {o: {k: v for k, v in ps.items() if not (isinstance(v, dict) and 'solid' in v)}
                     for o, ps in colour('Red').items()}
        inks = {}
        for mname in ('dark', 'light'):
            cs = k_case(browser, mode, deep(untouched, {'codexTheme': dict(K_MODES[mname])}))
            try:
                inks[mname] = cs.js(K_INK_JS, [sel, prop])
            finally:
                cs.close()
        g.check(f'{"single" if mode == "single" else "sm"} {site}: untouched default follows the mode (dark {inks["dark"]}, light {inks["light"]})',
                None not in inks.values() and inks['dark'] != inks['light'], inks)
        # a saved keepReportColours (from a report saved on the dev builds) is read by nothing: set colour and default
        for mname, codex in K_MODES.items():
            for label, objs in (('set Red', colour('Red')), ('untouched default', {})):
                doms, errs = [], []
                for keep in (None, False, True):
                    cx = dict(codex) if keep is None else dict(codex, keepReportColours=keep)
                    cs = k_case(browser, mode, deep(objs, {'codexTheme': cx}))
                    try:
                        doms.append(cs.js('vwSerialize()'))
                        errs += cs.errors
                    finally:
                        cs.close()
                g.check(f'{mode} {site} {mname} {label}: keepReportColours absent == false == true, no page error',
                        doms[0] == doms[1] == doms[2] and not errs, errs[:2])
    # Automatic and high contrast (forced mode): the set colours as before, a saved keepReportColours changes nothing
    for mode in ('single', 'sm'):
        objs = deep(k_sites()[0][4]('Red'), deep(k_sites()[3][4]('#D13438'), k_sites()[1][4]('Orange')))
        for theme, codex in (('light', {'mode': 'auto'}), ('dark', {'mode': 'auto'}), ('hc', {'mode': 'dark'}), ('hc', {'mode': 'light'})):
            doms = []
            for keep in (None, True):
                cx = dict(codex) if keep is None else dict(codex, keepReportColours=keep)
                cs = k_case(browser, mode, deep(objs, {'codexTheme': cx}), theme=theme)
                try:
                    doms.append(cs.js('vwSerialize()'))
                finally:
                    cs.close()
            g.check(f'{mode} {theme} {codex["mode"]}: set colours, keepReportColours saved true == absent', doms[0] == doms[1])
    # high contrast still takes its own inks: the set Red title is not painted
    cs = k_case(browser, 'single', deep(k_sites()[0][4]('Red'), {'codexTheme': {'mode': 'dark'}}), theme='hc')
    try:
        hc_title = cs.js(K_INK_JS, ['.wf-title', 'fill'])
    finally:
        cs.close()
    g.check(f'high contrast, forced Dark, title set Red: painted {hc_title}, not the set colour', hc_title not in (None, 'rgb(255, 0, 0)'), hc_title)
    # the owner's case: the value colour Green / Orange / Red under forced Dark, step value labels in panels
    owner = []
    for c in ('Green', 'Orange', 'Red'):
        cs = k_case(browser, 'sm', deep(k_sites()[7][4](c), {'codexTheme': {'mode': 'dark'}}))
        try:
            owner.append(cs.js(K_INK_JS, ['+.wf-sm-value', 'fill']))
        finally:
            cs.close()
    g.check('owner case: Green / Orange / Red on forced Dark', owner == ['rgb(0, 128, 0)', 'rgb(255, 165, 0)', 'rgb(255, 0, 0)'], owner)
    # the pane: the Codex Theme card is main's six properties in every mode (no Keep report colours slice)
    certified = ['mode', 'surfaceTransparency', 'neon', 'neonColor', 'neonScope', 'glowStrength']
    for codex in ({'mode': 'auto'}, {'mode': 'dark'}, {'mode': 'light'}, {'mode': 'dark', 'neon': True}):
        cs = k_case(browser, 'single', {'codexTheme': dict(codex, keepReportColours=True)})
        try:
            props = cs.js(K_PANE_PROPS_JS, 'codexTheme')
        finally:
            cs.close()
        g.check(f'pane, mode {codex["mode"]}{" + neon" if codex.get("neon") else ""}: Codex Theme properties {props} '
                f'within main six, no keepReportColours', props is not None and 'keepReportColours' not in props
                and set(props) <= set(certified) and props == [p for p in certified if p in props], props)


K_PANE_PROPS_JS = """(obj) => { const m = VW.instances.host.visual.getFormattingModel(); const out = [];
  (m.cards || []).filter(c => c.uid === obj + '-card').forEach(c => (c.groups || []).forEach(gr => (gr.slices || []).forEach(s => {
    const d = s.control && s.control.properties && s.control.properties.descriptor; if (d && d.objectName === obj) out.push(d.propertyName); })));
  return out; }"""


def _lum(rgb):
    def lin(c):
        v = c / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])


def _rgb(css):
    import re
    m = re.match(r'rgba?\((\d+),\s*(\d+),\s*(\d+)', css or '')
    if m:
        return tuple(int(x) for x in m.groups())
    m = re.match(r'#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})', css or '', re.I)
    return tuple(int(x, 16) for x in m.groups()) if m else None


def _ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


Z_SURFACE_JS = "() => { const b = document.querySelector('.wf-background'); return b ? b.getAttribute('fill') : null; }"
Z_TEXT_SITES = ('title', 'value label (outside)', 'axis label', 'driver value label', 'step value label')


def z1(browser, g):
    """Z1 (desk10a, owner Desktop report on 59ae1bc check 2): under a forced Codex mode an author TEXT ink (title,
    axis labels, value labels; single chart and small multiples) is kept while it reads (>= 4.5:1 on the mode's
    surface) and flips to the mode's ink when it would be dark on dark or light on light. Navy #101018: flips on Dark,
    kept on Light. Orange #FF8C00: kept on Dark, flips on Light. Chrome (connector) and data colours (Increase) are
    painted as set (controls)."""
    navy, orange = 'rgb(16, 16, 24)', 'rgb(255, 140, 0)'
    for site, mode, sel, prop, colour in k_sites():
        if site not in Z_TEXT_SITES:
            continue
        tag = 'single' if mode == 'single' else mode
        for c, want_css in (('#101018', navy), ('#FF8C00', orange)):
            for mname in ('dark', 'light'):
                cs = k_case(browser, mode, deep(colour(c), {'codexTheme': {'mode': mname}}))
                try:
                    got, surf = cs.js(K_INK_JS, [sel, prop]), cs.js(Z_SURFACE_JS)
                finally:
                    cs.close()
                sr, gr = _rgb(surf), _rgb(got)
                if not sr or not gr:
                    g.check(f'{tag} {site} {c} forced {mname}: painted {got} on {surf}', False, (got, surf))
                    continue
                reads = _ratio(_rgb(c), sr) >= 4.5
                ok = (got == want_css) if reads else (got != want_css and _ratio(gr, sr) >= 4.5)
                g.check(f'{tag} {site} {c} forced {mname} (set {_ratio(_rgb(c), sr):.2f}:1 on {surf}): painted {got} '
                        f'({_ratio(gr, sr):.2f}:1), {"kept" if reads else "flipped"}', ok, (got, surf))
    # controls: data colours are not text, painted as set under forced Dark. desk15: chrome (the connector this control
    # read) moved to Z2's forcedChrome rule by the 2026-11-24 ruling; a connector that separates is still painted as set.
    cs = k_case(browser, 'single', deep(k_sites()[3][4]('#FF8C00'), {'codexTheme': {'mode': 'dark'}}))
    try:
        conn = cs.js(K_INK_JS, ['.chart-area .connector', 'stroke'])
    finally:
        cs.close()
    g.check(f'control: connector #FF8C00 on forced Dark painted as set ({conn})', conn == orange, conn)
    # a CSS colour name is an fx rule result (data): painted as set on Dark and Light (the shared maths scores a name as black)
    for mname in ('dark', 'light'):
        cs = k_case(browser, 'single', deep(k_sites()[0][4]('Navy'), {'codexTheme': {'mode': mname}}))
        try:
            got = cs.js(K_INK_JS, ['.wf-title', 'fill'])
        finally:
            cs.close()
        g.check(f'control: title fx result "Navy" on forced {mname} painted as set ({got})', got == 'rgb(0, 0, 128)', got)
    cs = k_case(browser, 'sm', deep({'waterfallSettings': {'positiveColor': {'solid': {'color': '#101018'}}}},
                                    {'codexTheme': {'mode': 'dark'}}))
    try:
        fills = cs.js("() => Array.from(document.querySelectorAll('.wf-sm-bar, .wf-sm-step rect, rect')).map(e => getComputedStyle(e).fill)")
    finally:
        cs.close()
    g.check('control: Increase #101018 on forced Dark keeps a navy bar in small multiples', navy in fills, sorted(set(fills))[:6])


Z2_CHROME_SITES = ('connector', 'gridline', 'axis line')


def z2(browser, g):
    """Z2 (desk15, ruling 2026-11-24): chrome (connector, gridline, axis line; single chart and small multiples) under a
    forced Codex mode goes through the shared forcedChrome: an explicit colour is kept while it separates from the
    mode's surface (>= 1.3:1) and takes the mode's token when it does not. Navy #101018 is replaced on Dark and kept on
    Light; near-white #f4f4f4 is replaced on Light and kept on Dark. Automatic paints the set colour (light and dark
    report themes). Fails at aad2ff9 (guardChrome painted an explicit colour verbatim under a forced mode)."""
    cols = {'#101018': 'rgb(16, 16, 24)', '#f4f4f4': 'rgb(244, 244, 244)'}
    for site, mode, sel, prop, colour in k_sites():
        if site not in Z2_CHROME_SITES:
            continue
        tag = 'single' if mode == 'single' else mode
        for c, want_css in cols.items():
            for mname in ('dark', 'light'):
                cs = k_case(browser, mode, deep(colour(c), {'codexTheme': {'mode': mname}}))
                try:
                    got, surf = cs.js(K_INK_JS, [sel, prop]), cs.js(Z_SURFACE_JS)
                finally:
                    cs.close()
                sr = _rgb(surf)
                if not sr or not got:
                    g.check(f'{tag} {site} {c} forced {mname}: painted {got} on {surf}', False, (got, surf))
                    continue
                sep = _ratio(_rgb(c), sr)
                ok = (got == want_css) if sep >= 1.3 else (got != want_css)
                g.check(f'{tag} {site} {c} forced {mname} (set {sep:.2f}:1 on {surf}): painted {got}, '
                        f'{"kept" if sep >= 1.3 else "replaced by the mode token"}', ok, (got, surf))
            for theme in ('light', 'dark'):
                cs = k_case(browser, mode, deep(colour(c), {'codexTheme': {'mode': 'auto'}}), theme=theme)
                try:
                    got = cs.js(K_INK_JS, [sel, prop])
                finally:
                    cs.close()
                g.check(f'{tag} {site} {c} Automatic ({theme} report): painted as set ({got})', got == want_css, got)


Z3_NET_JS = """() => { const n = Array.from(document.querySelectorAll('.wf-sm-net')).find(x => x.textContent.trim().startsWith('+'));
  const bars = Array.from(document.querySelectorAll('.wf-sm-bar, .wf-sm-step rect, rect')).map(e => getComputedStyle(e).fill);
  return { net: n ? getComputedStyle(n).color : null, text: n ? n.textContent : null, bars }; }"""


def _hue(rgb):
    import colorsys
    h, l, s = colorsys.rgb_to_hls(*(x / 255 for x in rgb))
    return h * 360, s


def z3(browser, g):
    """Z3 (desk15, ruling 2026-11-24): the small multiples panel net figure is TEXT painted in the Increase / Decrease
    bar colour. Under a forced mode a report-set colour stays on the bar as set, and the figure reads (>= 4.5:1 on the
    surface): a hued colour keeps its hue (green #2e7d32 on Dark is lightened, hue within 2 degrees), a near-neutral one
    (navy #101018, HSL saturation 0.20) takes the mode's ink; a colour that already reads is kept (#2e7d32 and #101018
    on Light). Automatic paints the bar colour (control). Fails at aad2ff9 (the figure was painted in the bar colour)."""
    cases = (('#2e7d32', 'dark', 'hue'), ('#101018', 'dark', 'flip'), ('#2e7d32', 'light', 'kept'), ('#101018', 'light', 'kept'),
             ('#2e7d32', 'auto', 'kept'), ('#101018', 'auto', 'kept'))
    for c, mname, want in cases:
        set_rgb = _rgb(c)
        css = f'rgb({set_rgb[0]}, {set_rgb[1]}, {set_rgb[2]})'
        theme = 'dark' if mname == 'auto' and c == '#101018' else 'light'
        objs = {'waterfallSettings': {'positiveColor': {'solid': {'color': c}}}, 'codexTheme': {'mode': mname}}
        cs = k_case(browser, 'sm', objs, theme=theme)
        try:
            r, surf = cs.js(Z3_NET_JS), cs.js(Z_SURFACE_JS)
        finally:
            cs.close()
        got, sr = _rgb(r['net']), _rgb(surf)
        if not got or not sr:
            g.check(f'{c} {mname}: net figure {r["net"]} ({r["text"]}) on {surf}', False, r)
            continue
        ratio = _ratio(got, sr)
        g.check(f'{c} {mname}: the Increase bar keeps {css}', css in r['bars'], sorted(set(r['bars']))[:6])
        if want == 'kept':
            ok = r['net'] == css
        elif want == 'flip':
            ok = r['net'] != css and ratio >= 4.5 and _hue(got)[1] < 0.25
        else:
            ok = r['net'] != css and ratio >= 4.5 and abs(_hue(got)[0] - _hue(set_rgb)[0]) <= 2
        g.check(f'{c} {mname} ({theme} report): net figure "{r["text"]}" painted {r["net"]} ({ratio:.2f}:1 on {surf}), '
                f'want {want}', ok, (r['net'], surf))


K_PANE_JS = """(obj) => { const m = VW.instances.host.visual.getFormattingModel(); const out = [];
  (m.cards || []).filter(c => c.uid === obj + '-card').forEach(c => (c.groups || []).forEach(gr => (gr.slices || []).forEach(s => out.push(s.displayName))));
  return out; }"""


# B1: Background > Show Background (top-level toggle, default on). Off paints no fill in any mode; the border, corner
# brackets, glow, the edge-to-edge root and right-click on empty space are unchanged. Ink with the fill off (amended
# 2026-11-16): EVERY mode takes the host palette, as Automatic does (foreground, judged against the palette
# background), not the saved Background Colour and not the forced mode's own ink; a forced mode keeps only its accent
# and mark colours. High contrast is unchanged.
B_JS = """() => { const bg = document.querySelector('.wf-background'); const svg = document.querySelector('svg.variance-waterfall');
  const br = document.querySelector('.wf-border'); const sig = Array.from(document.querySelectorAll('.codex-card-signature'));
  const t = document.querySelector('.wf-title'); const r = svg.getBoundingClientRect();
  return { fill: bg.getAttribute('fill'), svgBg: svg.style.backgroundColor, title: t ? getComputedStyle(t).fill : null,
    border: br ? [br.getAttribute('stroke'), br.getAttribute('stroke-width'), br.style.display] : null,
    sig: sig.map(e => [e.style.display, e.style.borderTop, e.style.borderLeft, e.style.filter, e.style.opacity]),
    root: [r.left, r.top, r.width, r.height] }; }"""
B_SAVED = {'background': {'backgroundColor': {'solid': {'color': '#123456'}}, 'transparency': 0}}
B_CHROME = {'visualBorder': {'show': True, 'width': 2, 'color': {'solid': {'color': '#aa0000'}}}, 'cardSignature': {'show': True}}


def b1(browser, g):
    """B1 Show Background: off paints no fill (Automatic and every forced mode, both modes); inks follow the rule
    above; border, brackets, glow, root and right-click unchanged; high contrast unchanged; the pane's top-level
    toggle."""
    for mode in ('single', 'sm'):
        for theme in ('light', 'dark'):
            for codex in ({'mode': 'auto'}, {'mode': 'dark'}, {'mode': 'light'}, {'mode': 'dark', 'neon': True}):
                got = {}
                for show in (True, False):
                    cs = k_case(browser, mode, deep(deep(B_SAVED, B_CHROME), {'background': {'show': show}, 'codexTheme': codex}), theme=theme)
                    try:
                        got[show] = cs.js(B_JS)
                    finally:
                        cs.close()
                label = f'{mode} page {theme} {codex["mode"]}{" neon" if codex.get("neon") else ""}'
                g.check(f'{label}: off paints no fill (on: {got[True]["fill"]})', got[False]['fill'] == 'none' and got[False]['svgBg'] == '',
                        got[False])
                # Forced modes: brackets and glow identical. Automatic: the theme follows what is visible (here a
                # dark saved fill, gone, over the page), so the brackets keep their geometry and stay drawn while
                # their tint follows the theme.
                same_sig = got[False]['sig'] == got[True]['sig'] if codex['mode'] != 'auto' else (
                    [s[:3] if False else [s[0], s[1].split(' ')[0], s[2].split(' ')[0]] for s in got[False]['sig']]
                    == [[s[0], s[1].split(' ')[0], s[2].split(' ')[0]] for s in got[True]['sig']])
                g.check(f'{label}: border unchanged, brackets drawn ({"identical" if codex["mode"] != "auto" else "same geometry"}); root fills the tile',
                        got[False]['border'] == got[True]['border'] and same_sig and all(s[0] != 'none' for s in got[False]['sig'])
                        and got[False]['root'] == [0, 0, WIDE[0], WIDE[1]], (got[False], got[True]))
                # mock host palette: foreground #14141f; background = the page (#ffffff light, #07071a dark).
                # Light page: the foreground reads (>= 4.5:1), so it is the ink. Dark page: it does not, so the ink is
                # the one that reads on the palette background (white). The saved #123456 and the forced mode's own
                # ink are both ignored (amended: was "a forced mode keeps its ink").
                want = 'rgb(20, 20, 31)' if theme == 'light' else 'rgb(255, 255, 255)'
                g.check(f'{label}: ink from the host palette (every mode), not the saved Background Colour',
                        got[False]['title'] == want, (got[False]['title'], got[True]['title']))
        # a light saved fill on a dark page: on, the ink reads on the fill (dark); off, it reads on the page (white)
        inks = {}
        for show in (True, False):
            cs = k_case(browser, mode, {'background': {'backgroundColor': {'solid': {'color': '#f5f5f5'}}, 'transparency': 0, 'show': show}}, theme='dark')
            try:
                inks[show] = cs.js(B_JS)['title']
            finally:
                cs.close()
        g.check(f'{mode} page dark, saved #f5f5f5: ink on {inks[True]}, off {inks[False]} (white, from the palette)',
                inks[True] == 'rgb(0, 0, 0)' and inks[False] == 'rgb(255, 255, 255)', inks)
        # absent == on: identical DOM (the legacy control covers this at scale; here with a saved colour)
        doms = []
        for show in (None, True):
            objs = deep(B_SAVED, {} if show is None else {'background': {'show': show}})
            cs = k_case(browser, mode, objs)
            try:
                doms.append(cs.js('vwSerialize()'))
            finally:
                cs.close()
        g.check(f'{mode}: Show Background absent and on draw the same DOM', doms[0] == doms[1])
        # high contrast: on and off identical
        doms = []
        for show in (True, False):
            cs = k_case(browser, mode, deep(B_SAVED, {'background': {'show': show}}), theme='hc')
            try:
                doms.append(cs.js('vwSerialize()'))
            finally:
                cs.close()
        g.check(f'{mode} hc: on and off draw the same DOM', doms[0] == doms[1])
        # a light high-contrast palette (black on white) with a dark saved fill: still unchanged by the toggle
        doms = []
        for show in (True, False):
            if mode == 'single':
                rows, objects = LEGACY['vertical']['rows'], json.loads(json.dumps(LEGACY['vertical'].get('objects', {})))
            else:
                rows, objects, _ = fx('sm-vertical')
            cs = Case(browser, rows, deep(deep(objects, K_TITLE), deep(B_SAVED, {'background': {'show': show}})), theme='hc',
                      size=WIDE, extra={'hcForeground': '#000000', 'hcBackground': '#ffffff'})
            try:
                doms.append(cs.js('vwSerialize()'))
            finally:
                cs.close()
        g.check(f'{mode} hc light palette: on and off draw the same DOM', doms[0] == doms[1])
        # with the fill off the saved Background Colour has no effect at all (it is not painted and nothing is judged
        # against it): a dark and a white saved colour draw the same DOM, Automatic and forced, light and dark page
        for theme in ('light', 'dark'):
            for codex in ({'mode': 'auto'}, {'mode': 'dark'}):
                doms = []
                for colour in ('#123456', '#ffffff'):
                    cs = k_case(browser, mode, {'background': {'backgroundColor': {'solid': {'color': colour}}, 'transparency': 0,
                                                               'show': False}, 'codexTheme': codex}, theme=theme)
                    try:
                        doms.append(cs.js('vwSerialize()'))
                    finally:
                        cs.close()
                g.check(f'{mode} page {theme} {codex["mode"]} fill off: saved #123456 and #ffffff draw the same DOM', doms[0] == doms[1])
        # right-click on empty space with the fill off: each strip and a corner opens the context menu
        cs = k_case(browser, mode, deep(B_SAVED, {'background': {'show': False}}))
        try:
            before = len(cs.receipts()['contextMenus'])
            for x, y in ((3, 300), (WIDE[0] - 3, 300), (500, WIDE[1] - 3), (2, 2)):
                cs.page.mouse.click(x, y, button='right')
            after = len(cs.receipts()['contextMenus'])
        finally:
            cs.close()
        g.check(f'{mode} off: four right-clicks on empty space open four context menus', after - before == 4, after - before)
    # pane: the Background card's top-level toggle is Show Background
    cs = k_case(browser, 'single', {})
    try:
        tl = cs.js("""() => { const m = VW.instances.host.visual.getFormattingModel(); const c = (m.cards || []).find(c => c.uid === 'background-card');
          const t = c && c.topLevelToggle; const d = t && t.control && t.control.properties && t.control.properties.descriptor;
          return d ? [d.objectName, d.propertyName, t.control.properties.value, t.description || null] : null; }""")
    finally:
        cs.close()
    g.check('pane: Background top-level toggle is background.show, on by default', tl and tl[:3] == ['background', 'show', True], tl)
    # Fix round 2: the host gives no page colour, so the toggle's description says when to turn it off.
    g.check('pane: Show Background description says to turn it off only when the theme background matches the page',
            bool(tl) and 'Turn off only when the report theme background matches the page' in (tl[3] or ''), tl)


# B2 (amendment 2026-11-16): Show Background off, measured. Pages #e8f0e0 (light) and #101020 (dark), set as the page
# AND the host palette background, x Automatic / Light / Dark / Neon x five display modes (single vertical, single
# horizontal, Small multiples mini waterfalls, bars against baseline, horizontal ranked). Every visible text run reads
# against the page (>= 4.5:1) and every chrome stroke (connectors, gridlines, axis lines, border) separates from it
# (>= 1.3:1), translucent strokes judged as composited. Under a forced mode a report-set Increase colour on the panel
# net figure reads (>= 4.5:1) and keeps its hue; the bar keeps the colour as set (desk19 ruling, owner rule).
B2_MEASURE = """(pageHex) => {
  const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const page = hex(pageHex);
  const parse = s => { const m = String(s || '').match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(',').map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const alphaChain = (el, prop) => { let a = 1; const own = parseFloat(getComputedStyle(el)[prop]); if (!isNaN(own)) a *= own;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const o = parseFloat(getComputedStyle(e).opacity); if (!isNaN(o)) a *= o; } return a; };
  const visible = el => { const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') return false; } return true; };
  const over = (c, a) => c.slice(0, 3).map((v, i) => v * a + page[i] * (1 - a));
  const name = el => (el.getAttribute('class') || el.tagName).toString().split(' ')[0];
  const text = [], chrome = [];
  const all = Array.from(document.querySelectorAll('text, tspan, p, span, div, h1, h2, h3, button, li, label'));
  for (const el of all) {
    const own = Array.from(el.childNodes).filter(n => n.nodeType === 3 && n.textContent.trim()).length;
    if (!own || !visible(el)) continue;
    if (el.closest('.wf-bar') && (el.getAttribute('class') || '').includes('inside')) continue;
    const svg = el instanceof SVGElement; const c = parse(getComputedStyle(el)[svg ? 'fill' : 'color']); if (!c) continue;
    const a = c[3] * alphaChain(el, svg ? 'fillOpacity' : 'opacity');
    text.push([+ratio(over(c, a), page).toFixed(2), name(el), el.textContent.trim().slice(0, 16), getComputedStyle(el)[svg ? 'fill' : 'color']]);
  }
  const sel = '.connector, .grid-line, .axis-line, .wf-sm-connector, .wf-sm-gridline, .wf-sm-baseline, .wf-sm-axis, .wf-border';
  for (const el of document.querySelectorAll(sel)) {
    if (!visible(el) && !(el.getAttribute('class') || '').includes('line')) continue;
    if (getComputedStyle(el).display === 'none') continue;
    const s = parse(getComputedStyle(el).stroke) || parse(getComputedStyle(el).borderTopColor) || parse(getComputedStyle(el).backgroundColor);
    if (!s) continue;
    const a = s[3] * alphaChain(el, 'strokeOpacity');
    chrome.push([+ratio(over(s, a), page).toFixed(2), name(el), getComputedStyle(el).stroke]);
  }
  const bg = document.querySelector('.wf-background');
  return { text, chrome, fill: bg ? bg.getAttribute('fill') : null };
}"""
B2_PAGES = ('#e8f0e0', '#101020')
B2_DISPLAYS = (('single vertical', 'single', 'vertical'), ('single horizontal', 'single', 'horizontal'),
               ('sm waterfalls', 'sm', 'sm-vertical'), ('sm baseline', 'sm', 'sm-baseline'), ('sm ranked', 'sm', 'sm-horizontal'))
B2_MODES = (('auto', {'mode': 'auto'}), ('light', {'mode': 'light'}), ('dark', {'mode': 'dark'}), ('neon', {'mode': 'dark', 'neon': True}))
B2_OBJ = {'background': {'backgroundColor': {'solid': {'color': '#123456'}}, 'transparency': 0, 'show': False},
          'titleSettings': {'showTitle': True, 'titleText': 'Margin bridge'}, 'labelSettings': {'valuePosition': 'outside'},
          'axisSettings': {'showGridlines': True}, 'visualBorder': {'show': True, 'width': 1}}


def b2_case(browser, kind, name, objs, page):
    if kind == 'single':
        f = LEGACY[name]
        rows, objects = f['rows'], json.loads(json.dumps(f.get('objects', {})))
    else:
        rows, objects, _ = fx(name)
    return Case(browser, rows, deep(objects, objs), theme='light', size=WIDE, extra={'pageBackground': page})


def b2(browser, g):
    """B2 Show Background off: text >= 4.5:1 and chrome >= 1.3:1 against a light and a dark page, every mode and
    display mode; under a forced mode a set net colour reads at 4.5:1 with its hue kept, the bar as set (desk19)."""
    for page in B2_PAGES:
        for dlabel, kind, name in B2_DISPLAYS:
            for mlabel, codex in B2_MODES:
                cs = b2_case(browser, kind, name, deep(B2_OBJ, {'codexTheme': codex}), page)
                try:
                    r = cs.js(B2_MEASURE, page)
                finally:
                    cs.close()
                t = sorted(r['text']); c = sorted(r['chrome'])
                g.check(f'page {page} {dlabel} {mlabel}: no fill; {len(t)} text runs >= 4.5:1 (min {t[0][0] if t else None}), '
                        f'{len(c)} chrome strokes >= 1.3:1 (min {c[0][0] if c else None})',
                        r['fill'] == 'none' and len(t) > 5 and len(c) > 3 and t[0][0] >= 4.5 and c[0][0] >= 1.3,
                        (t[:2], c[:2]))
    # The net figure (desk19 ruling, owner rule): forced Dark, light page, fill off, Increase set to #8aff2b (1.09:1 on
    # the page). The figure is TEXT: it reads (>= 4.5:1 on the page) and keeps the set hue (within 2 degrees); a saved
    # keepReportColours false changes nothing; the bar colour stays as set. Fails on a figure restored to the verbatim
    # bar colour (rgb(138, 255, 43), 1.09:1).
    nets = {}
    for label, codex in (('dark', {'mode': 'dark'}), ('dark keep false', {'mode': 'dark', 'keepReportColours': False})):
        cs = b2_case(browser, 'sm', 'sm-vertical', deep(B2_OBJ, {'codexTheme': codex,
                     'waterfallSettings': {'positiveColor': {'solid': {'color': '#8aff2b'}}}}), '#e8f0e0')
        try:
            nets[label] = cs.js(Z3_NET_JS)
        finally:
            cs.close()
    page, set_rgb, set_css = _rgb('#e8f0e0'), _rgb('#8aff2b'), 'rgb(138, 255, 43)'
    for label, r in nets.items():
        got = _rgb(r['net']) if r['net'] else None
        ratio = _ratio(got, page) if got else 0
        dh = abs(_hue(got)[0] - _hue(set_rgb)[0]) if got else 999
        g.check(f'net figure, set #8aff2b, fill off, forced {label}: "{r["text"]}" painted {r["net"]} ({ratio:.2f}:1 on '
                f'#e8f0e0, hue off by {dh:.1f} deg), bar keeps {set_css}',
                bool(got) and ratio >= 4.5 and dh <= 2 and set_css in r['bars'], (r['net'], sorted(set(r['bars']))[:6]))
    g.check(f'net figure: keep false paints as plain forced Dark ({nets["dark"]["net"]} / {nets["dark keep false"]["net"]})',
            nets['dark']['net'] == nets['dark keep false']['net'], nets)


# ─── Follow-ups after the suite roll (Small multiples only; the single chart is untouched) ─────────────────────────
L_DUMP = """() => { const sc = document.querySelector('.wf-sm-scroll'); if (!sc) return null; const s = sc.getBoundingClientRect();
  const panels = Array.from(document.querySelectorAll('.wf-sm-panel')).map(p => { const r = p.getBoundingClientRect();
    const t = p.querySelector('.wf-sm-title'); const sub = p.querySelector('.wf-sm-sub');
    return { h: r.height, compact: p.classList.contains('wf-sm-compact'), clamp: t ? t.style.webkitLineClamp : null,
      sub: sub ? sub.textContent : '', footClamp: (p.querySelector('.wf-sm-foot p') || {style: {}}).style.webkitLineClamp || null }; });
  const key = document.querySelector('.wf-sm-key');
  return { box: s.height, panels, keyLines: key ? key.querySelectorAll('p').length : 0,
    keyCollapsed: !!(key && key.classList.contains('wf-sm-key-collapsed')), keyText: key ? (key.querySelector('p[aria-label]') || {}).ariaLabel || key.textContent : '' }; }"""


def l_fixtures():
    out = [(n, FIX[n]) for n in FIX if FIX[n]['objects'].get('smallMultiples', {}).get('enabled')]
    return out + [(n, ROUND7[n]) for n in ROUND7]


def l1(browser, g):
    """L1 compact rows fit their box: wherever the grid goes compact (every Small multiples fixture, the round 7 guide
    fixtures, at 300 x 200 and 240 x 200, light, dark and HC), no compact row is taller than the scroll box. To fit,
    chrome is shed in this order, each step only while a row is still taller than the box: (1) the key collapses to
    one line (its whole text kept as the line's accessible name and hover title), (2) panel names take one line
    (whole name kept in the hover title and the panel's accessible name), (3) panel footers take one line (whole text
    in the hover title). The opening and closing are never shed."""
    shed_seen = 0
    for name, f in l_fixtures():
        # Fix round 6: 240 x 140 added; the label-density column search draws fewer compact grids at 300 x 200 and
        # 240 x 200, and 240 x 140 keeps a compact status panel (sm-invalid-opening) in the suite (S74).
        for size in ((300, 200), (240, 200), (240, 140)):
            for theme in ('light', 'dark', 'hc'):
                extra = {k: v for k, v in f.items() if k not in ('rows', 'objects')}
                c = Case(browser, f['rows'], json.loads(json.dumps(f['objects'])), theme=theme, size=size, extra=extra)
                try:
                    d = c.js(L_DUMP)
                finally:
                    c.close()
                if not d or not any(p['compact'] for p in d['panels']):
                    continue
                tall = [round(p['h'], 1) for p in d['panels'] if p['h'] > d['box'] + 0.5]
                g.check(f'{name} {size[0]}x{size[1]} {theme}: compact rows <= box {d["box"]:.0f}', not tall, (tall[:3], d['box']))
                g.check(f'{name} {size[0]}x{size[1]} {theme}: every compact panel keeps its opening and closing',
                        all(p['sub'] for p in d['panels'] if p['compact']), [p['sub'] for p in d['panels']][:3])
                shed_seen += any(p['clamp'] == '1' for p in d['panels']) or d['keyCollapsed']
    g.check(f'the shedding ran somewhere ({shed_seen} renders shed chrome)', shed_seen > 0)
    # the orchestrator's case: sm-long-labels at 300 x 200 sheds (1) and stops there (its rows fit once the key is one
    # line, so names keep their two lines; predicted (1) and (2), falsified by the first green run)
    rows, objects, _ = fx('sm-long-labels')
    c = Case(browser, rows, objects, size=(300, 200))
    try:
        d = c.js(L_DUMP)
    finally:
        c.close()
    g.check('sm-long-labels 300x200: key collapsed to one line with its whole text', d['keyCollapsed'] and d['keyLines'] == 1
            and 'Shared scale' in d['keyText'] and 'Too short' in d['keyText'], d)
    g.check('sm-long-labels 300x200: names keep two lines (step 2 not needed)', all(p['clamp'] == '2' for p in d['panels']), [p['clamp'] for p in d['panels']])
    # step (2): sm-long-labels at 240 x 140 still does not fit with the key on one line, so names go to one line
    c = Case(browser, rows, objects, size=(240, 140))
    try:
        d = c.js(L_DUMP)
    finally:
        c.close()
    g.check('sm-long-labels 240x140: key collapsed, then names on one line, rows fit',
            d['keyCollapsed'] and all(p['clamp'] == '1' for p in d['panels']) and all(p['h'] <= d['box'] + 0.5 for p in d['panels']), d)
    # step (3): r2-sumother-coverage at 300 x 150 sheds the key, has one-line names already, then footers take one line
    f = ROUND7['r2-sumother-coverage']
    c = Case(browser, f['rows'], json.loads(json.dumps(f['objects'])), size=(300, 150))
    try:
        d = c.js(L_DUMP)
        foot_title = c.js("() => { const f = document.querySelector('.wf-sm-foot'); return f ? [f.title, f.textContent] : null; }")
    finally:
        c.close()
    g.check('r2-sumother-coverage 300x150: footers on one line, whole text in the hover title, rows fit',
            d['keyCollapsed'] and any(p['footClamp'] == '1' for p in d['panels']) and all(p['footClamp'] in (None, '1') for p in d['panels'])
            and foot_title and foot_title[0] == foot_title[1] and all(p['h'] <= d['box'] + 0.5 for p in d['panels']), (d, foot_title))
    # a compact grid that already fits keeps every line of its chrome (r2-sumother-coverage at 300 x 200: its rows fit)
    f = ROUND7['r2-sumother-coverage']
    c = Case(browser, f['rows'], json.loads(json.dumps(f['objects'])), size=(300, 200))
    try:
        d = c.js(L_DUMP)
    finally:
        c.close()
    # Fix round 6 (review 6 item 4): both layouts scroll here (the compact two-column grid 258 px in a 78 px box), and
    # the label search now draws one full chart per row (6 value labels in view, against 0 in the compact rows).
    # The chrome rule is unchanged: whichever grid is drawn keeps its key lines and footers, and no row is taller
    # than the box.
    g.check('r2-sumother-coverage 300x200: one full chart per row (label search), key and footers kept, rows fit the box',
            not any(p['compact'] for p in d['panels']) and not d['keyCollapsed']
            and all(p['footClamp'] in (None, '2') for p in d['panels']) and all(p['h'] <= d['box'] + 0.5 for p in d['panels']), d)
    # Fix round 6: the case above is no longer compact, so the "a compact grid that fits sheds nothing" rule (S75)
    # moves to sm-long-labels at 640 x 150: compact in the layout the search picks, rows fit with the key on two lines.
    rows, objects, _ = fx('sm-long-labels')
    c = Case(browser, rows, objects, size=(640, 150))
    try:
        d = c.js(L_DUMP)
    finally:
        c.close()
    g.check('sm-long-labels 640x150: compact rows that fit keep the key on two lines and names on two lines',
            any(p['compact'] for p in d['panels']) and not d['keyCollapsed'] and d['keyLines'] == 2
            and all(p['clamp'] == '2' for p in d['panels']) and all(p['h'] <= d['box'] + 0.5 for p in d['panels']), d)


L2_JS = """() => { const sc = document.querySelector('.wf-sm-scroll'), grid = document.querySelector('.wf-sm-grid');
  const s = sc.getBoundingClientRect(), gr = grid.getBoundingClientRect();
  const plot = document.querySelector('svg.wf-sm-plot'); const rows = document.querySelectorAll('.wf-sm-plot .wf-sm-bar').length;
  // the plot height is the tallest mark group (each mark's hit area spans the plot); the svg also holds the names
  const marks = Array.from(document.querySelectorAll('svg.wf-sm-plot g.wf-sm-mark')).map(e => e.getBoundingClientRect().height);
  return { box: s.height, band: s.bottom - gr.bottom, plot: plot ? (marks.length ? Math.max(...marks) : plot.getBoundingClientRect().height) : null,
    scrolls: sc.scrollHeight > sc.clientHeight + 0.5, rows }; }"""
LONE_MAX_PLOT_H, LONE_MAX_ROW_H = 720, 72


def lone_case(browser, style, size, theme='light'):
    rows, objects, _ = fx('sm-vertical', style=style)
    return Case(browser, [r for r in rows if r['panel'] == 'North'], objects, theme=theme, size=size)


def l2(browser, g):
    """L2 a lone panel uses the height: with one panel the plot (Vertical bridge, Bars against baseline) grows to the
    box, up to 720 px, and Horizontal ranked's row pitch grows up to 72 px; the band under the panel is under 1 px
    (Horizontal ranked: under one pixel per row, its pitch stays a whole pixel) unless that cap is reached. Two or more panels keep today's 360 px / 36 px caps (the legacy and new-mode controls
    prove their pixels unchanged)."""
    for style in STYLES:
        for size in ((1024, 560), (1024, 900), (480, 360), (300, 200), (1600, 1400)):
            for theme in ('light', 'dark', 'hc'):
                c = lone_case(browser, style, size, theme)
                try:
                    d = c.js(L2_JS)
                    if style == 'horizontalRanked':
                        pitch = c.js("() => { const b = Array.from(document.querySelectorAll('.wf-sm-plot .wf-sm-bar')).map(e => e.getBoundingClientRect().top); return b.length > 1 ? b[1] - b[0] : null; }")
                        capped = pitch is not None and pitch >= LONE_MAX_ROW_H - 0.5
                    else:
                        capped = d['plot'] is not None and d['plot'] >= LONE_MAX_PLOT_H - 0.5
                        g.check(f'{style} {size[0]}x{size[1]} {theme}: plot {d["plot"]} <= {LONE_MAX_PLOT_H}', d['plot'] <= LONE_MAX_PLOT_H + 0.5, d)
                    # Horizontal ranked keeps a whole-pixel row pitch (crisp bar edges), so up to one pixel per row is left
                    slack = d['rows'] if style == 'horizontalRanked' else 1
                    g.check(f'{style} {size[0]}x{size[1]} {theme}: no empty band under the lone panel (band {d["band"]:.1f}, under {slack}, capped {capped})',
                            not d['scrolls'] and (d['band'] < slack or capped), d)
                finally:
                    c.close()


PA1_JS = """() => {
  const host = document.body.firstElementChild; const H = host.getBoundingClientRect();
  const rel = r => [r.left - H.left, r.top - H.top, r.right - H.left, r.bottom - H.top];
  const strokes = [];
  const br = document.querySelector('.wf-border');
  if (br && br.style.display !== 'none') { const w = +br.getAttribute('stroke-width'); const W = H.width, Hh = H.height;
    strokes.push(['border', [0, 0, W, w]], ['border', [0, Hh - w, W, Hh]], ['border', [0, 0, w, Hh]], ['border', [W - w, 0, W, Hh]]); }
  document.querySelectorAll('.codex-card-signature').forEach(e => { if (getComputedStyle(e).display === 'none') return;
    const r = rel(e.getBoundingClientRect()), cs = getComputedStyle(e);
    const t = parseFloat(cs.borderTopWidth), l = parseFloat(cs.borderLeftWidth), b = parseFloat(cs.borderBottomWidth), rr = parseFloat(cs.borderRightWidth);
    if (t) strokes.push(['bracket', [r[0], r[1], r[2], r[1] + t]]); if (b) strokes.push(['bracket', [r[0], r[3] - b, r[2], r[3]]]);
    if (l) strokes.push(['bracket', [r[0], r[1], r[0] + l, r[3]]]); if (rr) strokes.push(['bracket', [r[2] - rr, r[1], r[2], r[3]]]);
    Array.from(e.children).forEach(a => strokes.push(['bracket', rel(a.getBoundingClientRect())]));
    if (!t && !l && !b && !rr && !e.children.length && r[2] > r[0]) strokes.push(['bracket', r]); });
  const boxes = [];
  const walker = document.createTreeWalker(document.querySelector('.wf-sm') || host, NodeFilter.SHOW_TEXT);
  const sc = document.querySelector('.wf-sm-scroll'); const S = sc ? rel(sc.getBoundingClientRect()) : null;
  const clip = b => S && sc.contains ? [Math.max(b[0], S[0]), Math.max(b[1], S[1]), Math.min(b[2], S[2]), Math.min(b[3], S[3])] : b;
  while (walker.nextNode()) { const n = walker.currentNode; if (!n.textContent.trim()) continue; const el = n.parentElement;
    if (el.closest('[aria-hidden="true"]') || getComputedStyle(el).visibility === 'hidden') continue;
    const range = document.createRange(); range.selectNodeContents(n);
    Array.from(range.getClientRects()).forEach(r => { if (r.width < 0.5) return; let b = rel(r); if (sc && sc.contains(el)) b = clip(b);
      if (b[0] < b[2] && b[1] < b[3]) boxes.push([n.textContent.trim().slice(0, 24), b]); }); }
  document.querySelectorAll('.wf-title, .wf-sm-plot rect, .wf-sm-plot text').forEach(e => { const r = e.getBoundingClientRect();
    if (!(r.width && r.height)) return; let b = rel(r); if (sc && sc.contains(e)) b = clip(b);
    if (b[0] < b[2] && b[1] < b[3]) boxes.push([(e.textContent || e.tagName).trim().slice(0, 24), b]); });
  const hit = [];
  boxes.forEach(([name, b]) => strokes.forEach(([kind, s]) => {
    if (b[0] < s[2] - 0.01 && s[0] < b[2] - 0.01 && b[1] < s[3] - 0.01 && s[1] < b[3] - 0.01) hit.push(`${name} x ${kind} ${s.map(Math.round)}`); }));
  return { strokes: strokes.length, boxes: boxes.length, hit }; }"""


PA1_TITLE_JS = """() => { const t = +document.querySelector('.wf-title').getAttribute('x');
  const p = Array.from(document.querySelectorAll('.wf-sm-panel')).map(e => e.getBoundingClientRect().left);
  return [t, Math.min(...p)]; }"""


def pa1(browser, g):
    """PA1 padding is measured from the inside of the strokes: at a saved padding of 0 (all four sides) with the
    border (2 and 8 px) and the corner signature on (Corner Brackets, Glass Tube, Accent Bar), no text or mark box
    of the Small multiples grid or its title intersects a border or bracket stroke box (light, dark, HC; title
    left/right; 1024 x 560 and 480 x 360; with and without a title). Absent padding stays today's pixels (the
    new-mode control)."""
    for bw in (2, 8):
        for style in ('cornerBracket', 'glassTube', 'flatBar'):
            for theme in ('light', 'dark', 'hc'):
                for title in (None, 'left', 'right'):
                    for size in (WIDE, (480, 360)):
                        objs = {'visualBorder': {'show': True, 'width': bw, 'color': {'solid': {'color': '#aa0000'}}},
                                'cardSignature': {'show': True, 'style': style}}
                        if title:
                            objs['titleSettings'] = {'showTitle': True, 'titleText': 'Margin bridge', 'titleAlign': title}
                        c = pad_case(browser, 'sm', pad(0), size=size, theme=theme, extra_objs=objs)
                        try:
                            d = c.js(PA1_JS)
                        finally:
                            c.close()
                        label = f'border {bw} {style} {theme} title {title} {size[0]}x{size[1]}'
                        g.check(f'{label}: {d["boxes"]} boxes, {d["strokes"]} strokes, none under a stroke',
                                d['strokes'] >= 5 and d['boxes'] > 10 and not d['hit'], d['hit'][:4])
    # The title's inset is measured from the stroke edge too: a left title starts exactly where the grid starts
    # (both = stroke edge + saved Left), so it follows a wider border and a larger padding by the same amount.
    for bw in (2, 8):
        for style in ('cornerBracket', 'flatBar'):
            for left in (10, 20):
                objs = {'visualBorder': {'show': True, 'width': bw, 'color': {'solid': {'color': '#aa0000'}}},
                        'cardSignature': {'show': True, 'style': style},
                        'titleSettings': {'showTitle': True, 'titleText': 'Margin bridge', 'titleAlign': 'left'}}
                c = pad_case(browser, 'sm', pad(0, 0, 0, left), extra_objs=objs)
                try:
                    d = c.js(PA1_TITLE_JS)
                finally:
                    c.close()
                g.check(f'border {bw} {style} Left {left}: title x {d[0]} == grid left {d[1]}', abs(d[0] - d[1]) < 0.5, d)




# B3 (fix round 2): Show Background off, default semantic marks. Pages #e8f0e0, #101020 and the mid tone #8c96a0 (set
# as page AND palette background) x Automatic / Light / Dark / Neon x the five display modes: every default bar / LED fill
# separates from the page as a graphic (>= 3:1; Bars against baseline's earlier levels are B4's); a report-set colour and an fx rule are painted as set; high contrast is
# unchanged by the toggle. B3_JS also reads the Small multiples axis lines, earlier-level fills and blank dashes (B4).
B3_JS = """() => {
  const parse = s => { const m = String(s || '').match(/rgba?\\(([^)]+)\\)/); if (!m) return null;
    const p = m[1].split(',').map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const shown = el => { const r = el.getBoundingClientRect(); if (r.width < 0.5 && r.height < 0.5) return false;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') return false; } return true; };
  const marks = [], axes = [], drivers = [], dashes = [];
  for (const el of document.querySelectorAll('.wf-bar rect, .wf-bar path, rect.wf-sm-bar, .wf-sm-led')) {
    const cls = el.getAttribute('class') || '';
    if (/wf-hit|wf-label-backing|quantised/.test(cls) || !shown(el)) continue;
    const mk = el.closest('.wf-sm-mark'); if (mk && mk.__data__ && mk.__data__.level) continue;   // baseline levels: B4
    const c = parse(getComputedStyle(el).fill); if (!c || c[3] === 0) continue;
    marks.push([c.slice(0, 3), cls.split(' ')[0] || el.tagName]);
  }
  for (const el of document.querySelectorAll('.wf-sm-axis, .wf-sm-zero')) {
    const c = parse(getComputedStyle(el).stroke); if (c) axes.push(c.slice(0, 3));
  }
  for (const el of document.querySelectorAll('.wf-sm-mark')) {
    const d = el.__data__; if (!d || !d.level || d.level.level === null) continue;
    const bar = el.querySelector('.wf-sm-bar'); if (!bar) continue;
    const c = parse(getComputedStyle(bar).fill); if (c) drivers.push(c.slice(0, 3));
  }
  for (const t of document.querySelectorAll('.wf-sm-gap-dash')) {
    const plot = t.closest('svg'); const line = plot && plot.querySelector('.wf-sm-baseline');
    if (!line) continue;
    const r = t.getBoundingClientRect(), l = line.getBoundingClientRect(); const ly = l.y + l.height / 2;
    dashes.push({ on: ly >= r.y - 1 && ly <= r.bottom + 1, dash: [r.y, r.bottom].map(Math.round), line: Math.round(ly) });
  }
  const bg = document.querySelector('.wf-background');
  const bc = bg ? parse(getComputedStyle(bg).fill) : null;
  return { marks, axes, drivers, dashes, bg: bc ? [bc, getComputedStyle(bg).fillOpacity, getComputedStyle(bg).opacity] : null };
}"""
B3_PAGES = ('#e8f0e0', '#101020', '#8c96a0')


def b3_lum(c):
    f = lambda v: (v / 255) / 12.92 if v / 255 <= 0.03928 else (((v / 255) + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def b3_ratio(a, b):
    x, y = b3_lum(a), b3_lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def b3_rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def b3_surface(r, page):
    """The colour marks sit on: the painted background (opaque, as B3's fill-on cases paint it) or the page."""
    if r['bg']:
        a = r['bg'][0][3] * float(r['bg'][1] or 1) * float(r['bg'][2] or 1)
        fill, pg = r['bg'][0][:3], b3_rgb(page)
        return [fill[i] * a + pg[i] * (1 - a) for i in range(3)]
    return b3_rgb(page)


def b3(browser, g):
    """B3 Show Background off: default marks >= 3:1 on the page (three pages, every mode and display mode); a set
    colour and an fx rule painted as set; high contrast unchanged by the toggle."""
    for page in B3_PAGES:
        for dlabel, kind, name in (d for d in B2_DISPLAYS if d[2] != 'sm-baseline'):   # baseline levels: B4
            for mlabel, codex in B2_MODES:
                cs = b2_case(browser, kind, name, deep(B2_OBJ, {'codexTheme': codex}), page)
                try:
                    r = cs.js(B3_JS)
                finally:
                    cs.close()
                pg = b3_rgb(page)
                m = sorted((round(b3_ratio(c, pg), 2), n, c) for c, n in r['marks'])
                g.check(f'fill off, page {page} {dlabel} {mlabel}: {len(m)} default marks >= 3:1 (min {m[0][0] if m else None})',
                        len(m) > 3 and m[0][0] >= 3, m[:2])
    # A report-set colour and an fx rule are painted as set with the fill off, forced Dark, light page.
    C6 = ['Price', 'Volume', 'Mix', 'FX']
    rows6 = [{'category': k, 'start': 1200, 'variance': v} for k, v in zip(C6, [180, -95, 42, -30])]
    for label, objs, extra, want in (
            ('set Increase #8aff2b', {'waterfallSettings': {'positiveColor': {'solid': {'color': '#8aff2b'}}}}, {}, [138, 255, 43]),
            ('fx rule #2266ff', {}, {'categoryObjects': [{'waterfallSettings': {'positiveColor': {'solid': {'color': '#2266ff'}}}}, None, None, None]}, [34, 102, 255])):
        c = Case(browser, rows6, deep(objs, {'background': {'show': False}, 'codexTheme': {'mode': 'dark'}}),
                 extra=dict(extra, pageBackground='#e8f0e0'))
        try:
            r = c.js(B3_JS)
        finally:
            c.close()
        fills = [m[0] for m in r['marks']]
        g.check(f'fill off, forced Dark: {label} painted as set', want in fills, fills[:6])
    # High contrast: the toggle changes nothing.
    html = {}
    for show in (True, False):
        c = Case(browser, rows6, {'background': {'show': show}}, theme='hc')
        try:
            html[show] = c.js("() => document.getElementById('host').innerHTML")
        finally:
            c.close()
    g.check('high contrast: Show Background off draws the same DOM as on', html[True] == html[False], (len(html[True]), len(html[False])))




def b4(browser, g):
    """B4 Small multiples chrome and glyphs (fix round 2): the zero axis / zero lines >= 1.3:1 and Bars against
    baseline's earlier levels >= 3:1 on the surface, fill off (three pages) and fill on (every mode); the blank-slot dash
    never sits on the opening line. Every axis check must see at least one line (no vacuous pass)."""
    for page in B3_PAGES:
        for mlabel, codex in B2_MODES:
            cs = b2_case(browser, 'sm', 'sm-horizontal', deep(B2_OBJ, {'codexTheme': codex}), page)
            try:
                r = cs.js(B3_JS)
            finally:
                cs.close()
            a = sorted(round(b3_ratio(c, b3_rgb(page)), 2) for c in r['axes'])
            g.check(f'fill off, page {page} sm ranked {mlabel}: {len(a)} axis lines >= 1.3:1 ({a[:1]})', a and a[0] >= 1.3, a)
            cs = b2_case(browser, 'sm', 'sm-baseline', deep(B2_OBJ, {'codexTheme': codex}), page)
            try:
                r = cs.js(B3_JS)
            finally:
                cs.close()
            d = sorted(round(b3_ratio(c, b3_rgb(page)), 2) for c in r['drivers'])
            g.check(f'fill off, page {page} sm baseline {mlabel}: {len(d)} level bars >= 3:1 (min {d[:1]})', len(d) > 3 and d[0] >= 3, d[:3])
    # Fill shown: the SM chrome and the earlier-level fill against the visual's own surface, every mode, white page.
    for name in ('sm-baseline', 'sm-horizontal', 'sm-vertical'):
        for mlabel, codex in B2_MODES:
            cs = b2_case(browser, 'sm', name, deep(B2_OBJ, {'codexTheme': codex, 'background': {'show': True, 'backgroundColor': {'solid': {'color': '#ffffff'}}}}), '#ffffff')
            try:
                r = cs.js(B3_JS)
            finally:
                cs.close()
            surf = b3_surface(r, '#ffffff')
            a = sorted(round(b3_ratio(c, surf), 2) for c in r['axes'])
            if name == 'sm-horizontal':
                g.check(f'fill on, {name} {mlabel}: {len(a)} axis lines >= 1.3:1 on the surface ({a[:1]})', a and a[0] >= 1.3, (a, surf))
            if name == 'sm-baseline':
                d = sorted(round(b3_ratio(c, surf), 2) for c in r['drivers'])
                g.check(f'fill on, sm-baseline {mlabel}: {len(d)} level bars >= 3:1 on the surface (min {d[:1]})', len(d) > 3 and d[0] >= 3, (d[:3], surf))
    # The blank-slot dash in Bars against baseline never sits on the opening line (it is drawn over the dash).
    rows, objects, _ = fx('sm-unusable')
    for size in ((360, 260), WIDE):
        for page in ('#101020', '#e8f0e0'):
            c = Case(browser, rows, deep(objects, {'smallMultiples': {'style': 'baselineBars'}, 'background': {'show': False}}),
                     size=size, extra={'pageBackground': page})
            try:
                r = c.js(B3_JS)
            finally:
                c.close()
            g.check(f'baseline blank dash off the opening line at {size[0]}x{size[1]} page {page} ({len(r["dashes"])} dashes)',
                    r['dashes'] and not any(d['on'] for d in r['dashes']), r['dashes'])



# P7 (fix round 2): with a padding saved, the single chart's "N categories omitted" notice ends inside the padded
# content box (ellipsised; the full text in its <title>). Unpadded it is drawn exactly as main (legacy_raw fixture
# segment-nulls-h and the control prove the bytes).
P7_JS = """() => { const n = document.querySelector('.wf-unusable-notice'); const l = document.querySelector('svg.wf-content');
  const root = document.querySelector('#host svg'); const o = root ? root.getBoundingClientRect().left : 0;
  if (!n) { const e = document.querySelector('#host .empty-message');
    return { notice: null, box: null, text: '', title: null, nodes: document.querySelectorAll('#host svg *').length, empty: e ? e.textContent : null }; }
  const r = n.getBoundingClientRect();
  const b = l ? [o + (+l.getAttribute('x')), o + (+l.getAttribute('x')) + (+l.getAttribute('width'))] : null;
  const t = n.querySelector('title');
  return { notice: [r.left, r.right], box: b, text: n.childNodes[0] ? n.childNodes[0].textContent : '',
           title: t ? t.textContent : null }; }"""


def p7(browser, g):
    """Content padding P7: the omitted-categories notice stays inside the padded box (single, both orientations)."""
    rows = [dict(r) for r in LEGACY['horizontal']['rows']]
    rows[2]['variance'] = None
    for orient in ('horizontal', 'vertical'):
        for size in ((300, 200), (480, 360)):
            for label, padding in (('64', pad(64)), ('8/64/8/40', pad(8, 64, 8, 40))):
                if orient == 'vertical' and size == (300, 200) and label == '64':
                    continue   # a 172x72 content box draws no vertical chart at all (no notice to measure)
                c = Case(browser, rows, {'waterfallSettings': {'orientation': orient}, 'contentPadding': padding}, size=size)
                try:
                    d = c.js(P7_JS)
                finally:
                    c.close()
                if orient == 'horizontal' and size == (300, 200) and label == '64':
                    # Pre-cert round (2026-11-23): since 24408b3 a bar label under K/M/B carries 3 significant digits
                    # (CHANGELOG Unreleased: "Under K/M/B a bar label carries at least 3 significant digits ..."), so
                    # the wider labels leave the 172x72 content box under the horizontal chart's 32 px plot floor and
                    # it draws the "Resize" state, as the vertical chart already did at this size (skipped above).
                    # Last passed with a notice at 1646f72. The state is asserted, so a chart that draws here again
                    # without its notice still fails.
                    g.check('horizontal 300x200 pad 64: the 172x72 content box draws the Resize state (no chart, so no notice)',
                            d.get('empty') == 'Resize' and not d['notice'], d)
                    continue
                ok = bool(d['notice'] and d['box']) and d['notice'][1] <= d['box'][1] + 0.5 and d['notice'][0] >= d['box'][0] - 0.5
                g.check(f'{orient} {size[0]}x{size[1]} pad {label}: notice inside the padded box', ok, d)
                if size == (300, 200):
                    g.check(f'{orient} 300x200 pad {label}: notice ellipsised, full text in its title',
                            d['text'].endswith('...') and (d['title'] or '').startswith('1 category omitted'), d)


FIX4 = render.load_fixtures('fixtures_sm_fix4.json')
W1_JS = """() => { const dash = Array.from(document.querySelectorAll('.wf-sm-gap-dash')).map(e => e.textContent);
  const items = Array.from(document.querySelectorAll('.wf-sm-mark')).map((el, i) => { const d = el.__data__;
    return { i, panel: d.panel.label, blank: d.level ? d.level.level === null : d.step ? d.step.kind === 'gap' : false,
             label: d.level ? d.level.label : d.step ? d.step.label : null, aria: el.getAttribute('aria-label') }; });
  const labels = Array.from(document.querySelectorAll('.wf-sm-value')).map(e => e.textContent);
  return { dash, items, labels }; }"""


def fx4(name):
    f = FIX4[name]
    return f['rows'], json.loads(json.dumps(f['objects']))


def w1(browser, g):
    """Fix round 4 W1 (review 4 F1): Bars against baseline with a blank last driver ("Other") gives the closing its
    own slot; the blank step's en dash sat under the closing label, so "1.28M" read "-1.28M" (300x200, 360x520,
    480x260). The dash never meets a label: where it would, it is left out, and the step stays reachable by its
    tooltip and accessible name. At 640x360 there is room and the dash stays."""
    rows, objects = fx4('r4-two-baseline')
    for theme in ('light', 'dark', 'hc'):
        for size in ((300, 200), (360, 520), (480, 260), (640, 360)):
            c = Case(browser, rows, objects, theme=theme, size=size)
            try:
                out = c.js(LAYOUT_JS, MIN_PLOT_H)
                mine = [x for x in out['problems'] if x.startswith('W1') or x.startswith('overlap')]
                g.check(f'{theme} {size[0]}x{size[1]}: the blank-step dash and box meet no label', not mine, mine[:3])
                t = c.js(W1_JS)
                g.check(f'{theme} {size[0]}x{size[1]}: both closing labels read without a leading dash',
                        all(not l.startswith('–') for l in t['labels']) and any(l.startswith('1.28M') for l in t['labels']), t['labels'])
                blanks = [m for m in t['items'] if m['blank']]
                g.check(f'{theme} {size[0]}x{size[1]}: each panel keeps its blank "Other" mark with an accessible name',
                        len(blanks) == 2 and all(m['label'] == 'Other' and 'Other' in (m['aria'] or '') for m in blanks), blanks)
                if blanks:
                    tip = c.js(R1_SHOW_JS, [blanks[0]['i'], 'pointer'])
                    g.check(f'{theme} {size[0]}x{size[1]}: the blank step still shows its tooltip', bool(tip) and any('Other' in str(v) for kv in tip for v in kv), tip)
                if size == (640, 360):
                    g.check(f'{theme} 640x360: with room the dash is drawn in both panels', t['dash'] == ['–', '–'], t['dash'])
            finally:
                c.close()


W2_JS = """() => ({ mode: document.compatMode, names: Array.from(document.querySelectorAll('.wf-sm-names')).map(e =>
  [e.getBoundingClientRect().height, e.querySelector('svg').getBoundingClientRect().height]) })"""


def w2(browser, g):
    """Fix round 4 W2 (review 4 F2): in a standards-mode document (Power BI's iframe) the Horizontal grid's shared
    names column (an inline svg in div.wf-sm-names) took a text-baseline gap under the svg (names 209 px against a
    205 px grid at 480x260), so the grid scrolled and cut its Actual row. In both document modes the names cell is
    exactly its svg's height and nothing is half-drawn or cut by the box."""
    cases = [('r4-two-horizontal', fx4('r4-two-horizontal')), ('r4-stores12-horizontal', fx4('r4-stores12-horizontal')),
             ('sm-horizontal', fx('sm-horizontal')[:2])]
    for docmode, compat in (('quirks', 'BackCompat'), ('standards', 'CSS1Compat')):
        for name, (rows, objects) in cases:
            for size in ((480, 260), (640, 360), (1024, 560)):
                c = Case(browser, rows, objects, size=size, docmode=docmode)
                try:
                    t = c.js(W2_JS)
                    out = c.js(LAYOUT_JS, MIN_PLOT_H)
                finally:
                    c.close()
                label = f'{docmode} {name} {size[0]}x{size[1]}'
                g.check(f'{label}: the page is in {docmode} mode', t['mode'] == compat, t['mode'])
                g.check(f'{label}: the shared names cell is the height of its svg', all(a <= b + 0.5 for a, b in t['names']), t['names'])
                mine = [x for x in out['problems'] if x.split()[0] in ('W3', 'N1', 'E2', 'N9', 'G0')]
                g.check(f'{label}: no row cut or half-drawn', not mine, mine[:3])


def w3(browser, g):
    """Fix round 4 W3 (review 4 F3): Horizontal ranked, two panels at 300x200: the shared names gutter pushed the
    second panel onto its own row after the row pitch was set for one row, so the grid scrolled with its Actual row
    cut ("1.28M" [248,153,278,165] under a box ending at 154). The columns now stay as laid out (each panel keeps
    its own names) and nothing is half-drawn; on a card below the floor, where no row fits whole, the scroll box
    ends at the last whole text line."""
    rows, objects = fx4('r4-two-horizontal')
    for docmode in ('quirks', 'standards'):
        for theme in ('light', 'dark', 'hc'):
            c = Case(browser, rows, objects, theme=theme, size=(300, 200), docmode=docmode)
            try:
                out = c.js(LAYOUT_JS, MIN_PLOT_H)
                labels = c.js("() => Array.from(document.querySelectorAll('.wf-sm-sub')).map(e => e.textContent)")
            finally:
                c.close()
            mine = [x for x in out['problems'] if x.split()[0] in ('W3', 'N1', 'E1', 'E2', 'N9', 'G0')]
            g.check(f'{docmode} {theme} 300x200: no row cut or half-drawn', not mine, mine[:3])
            g.check(f'{docmode} {theme} 300x200: both headers state opening and closing', any('1.28M' in l for l in labels) and any('1.34M' in l for l in labels), labels)
    for name, size, pad in (('sm-independent', (200, 150), 'pad16'), ('sm-unusable', (200, 150), 'pad64chrome'),
                            ('sm-disclose', (300, 200), 'pad64chrome'), ('sm-extreme', (300, 200), 'pad64chrome')):
        rows, objects, _ = fx(name)
        c = Case(browser, rows, render.deep_merge(objects, PADDED[pad]), size=size)
        try:
            out = c.js(LAYOUT_JS, MIN_PLOT_H)
        finally:
            c.close()
        mine = [x for x in out['problems'] if x.startswith('W3')]
        g.check(f'{name} {size[0]}x{size[1]} {pad} (below the floor): nothing half-drawn at the box edge', not mine, mine[:3])


W4_JS = """() => { const box = document.querySelector('.wf-sm-config'), notes = document.querySelector('.wf-sm-notes');
  const msg = box && box.querySelector('.wf-sm-config-msg'), hint = box && box.querySelector('.wf-sm-config-hint');
  const key = document.querySelector('.wf-sm-key.wf-sm-key-collapsed p');
  return { msg: msg ? msg.textContent : null, msgFits: msg ? msg.scrollHeight <= msg.clientHeight + 0.5 && msg.scrollWidth <= msg.clientWidth + 0.5 : null,
    msgTitle: msg ? msg.getAttribute('title') : null, hint: hint ? hint.textContent : null,
    boxTitle: box ? box.getAttribute('title') : null, boxDesc: box ? box.getAttribute('aria-description') : null,
    boxOver: box ? box.scrollHeight - box.clientHeight : null,
    notes: notes ? Array.from(notes.querySelectorAll('p')).map(p => ({ cls: p.className, text: p.textContent,
      fits: p.scrollWidth <= p.clientWidth + 0.5 && p.scrollHeight <= p.clientHeight + 0.5 })) : null,
    notesH: notes ? notes.getBoundingClientRect().height : null, notesDesc: notes ? notes.getAttribute('aria-description') : null,
    key: key ? { text: key.textContent, fits: key.scrollWidth <= key.clientWidth + 0.5, title: key.getAttribute('title') } : null }; }"""
W4_WARN = '16 of 20 panels not shown (Max panels 4).'
W4_HINT = 'Raise Max panels in the format pane, or sum the rest into Other when the values add up.'
W4_MSG = 'Small multiples are turned off, so the Panel field is not drawn.'
W4_CFG_HINT = 'Turn on Small multiples in the format pane to draw one bridge per Panel value, or remove the Panel field.'


def w4(browser, g):
    """Fix round 4 W4 (review 4 F4, mutants M1-M5): the round-3 text fitting, by named cases.
    M5/M1: at 200x150, padding 16, edit mode, 20 panels over Max panels 4, the author hint is shed first (its text kept
    as the notes' accessible description) and the warning keeps its whole sentence; at 300x200 both lines show.
    M4: a configuration state with its author hint at 200x150, padding 16: the hint is shed (kept as the box's title
    and accessible description) and the message shows whole. M3: at 140x80 the message is shortened at a word to the
    box's HEIGHT (it wraps, so a width-only fit never shortens it and its lower lines were clipped mid-line), the
    whole text in its title. M2: a key folded to one line ends inside its box."""
    rows, objects = fx4('r4-edit-overflow20')
    c = Case(browser, rows, objects, size=(200, 150), extra={'editMode': True})
    try:
        t = c.js(W4_JS)
        out = c.js(LAYOUT_JS, MIN_PLOT_H)
    finally:
        c.close()
    notes = t['notes'] or []
    g.check('edit-overflow 200x150 pad16: the warning keeps "16 of 20 panels not shown (Max panels 4)." whole',
            any(n['text'] == W4_WARN and n['fits'] for n in notes), notes)
    g.check('edit-overflow 200x150 pad16: the author hint is shed first (no hint line drawn)', not any('wf-sm-hint' in n['cls'] for n in notes), notes)
    g.check('edit-overflow 200x150 pad16: the shed hint stays as the notes\' accessible description', t['notesDesc'] == W4_HINT, t['notesDesc'])
    g.check('edit-overflow 200x150 pad16: the notes take at most half the card', t['notesH'] is not None and t['notesH'] <= 75, t['notesH'])
    mine = [x for x in out['problems'] if x.split()[0] in ('G0', 'W3', 'overlap')]
    g.check('edit-overflow 200x150 pad16: nothing past the visual or half-drawn', not mine, mine[:3])
    c = Case(browser, rows, objects, size=(300, 200), extra={'editMode': True})
    try:
        t = c.js(W4_JS)
    finally:
        c.close()
    texts = [n['text'] for n in (t['notes'] or [])]
    g.check('edit-overflow 300x200 pad16: room for both, warning then hint, both whole', texts == [W4_WARN, W4_HINT], texts)
    rows, objects, extra = fx('sm-panel-off-edit')
    c = Case(browser, rows, render.deep_merge(objects, PADDED['pad16']), size=(200, 150), extra=extra)
    try:
        t = c.js(W4_JS)
    finally:
        c.close()
    g.check('config state 200x150 pad16 (edit): the hint is shed', t['hint'] is None, t)
    g.check('config state 200x150 pad16 (edit): the hint is kept as the title and accessible description',
            t['boxTitle'] == f'{W4_MSG} {W4_CFG_HINT}' and t['boxDesc'] == W4_CFG_HINT, t)
    g.check('config state 200x150 pad16 (edit): the message shows whole and fits', t['msg'] == W4_MSG and t['msgFits'], t)
    rows, objects, extra = fx('sm-panel-off')
    c = Case(browser, rows, objects, size=(140, 80), extra=extra)
    try:
        t = c.js(W4_JS)
    finally:
        c.close()
    g.check('config state 140x80: the message is shortened at a word to the box height (ends "...", fits)',
            bool(t['msg']) and t['msg'].endswith('\u2026') and t['msg'] != W4_MSG and t['msgFits'], t)
    g.check('config state 140x80: the whole message is its title', t['msgTitle'] == W4_MSG, t)
    rows, objects, _ = fx('sm-baseline')
    for size in ((300, 200), (200, 150)):
        c = Case(browser, rows, objects, size=size)
        try:
            t = c.js(W4_JS)
        finally:
            c.close()
        g.check(f'sm-baseline {size[0]}x{size[1]}: the key folds to one line that ends inside its box',
                t['key'] is not None and t['key']['fits'] and bool(t['key']['title']), t['key'])


W6_SINGLE_JS = """() => Array.from(document.querySelectorAll('.wf-bar')).map(el => { const r = VW.instances.host.receipts, n = r.tooltipShows.length;
  const b = el.getBoundingClientRect();
  el.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, cancelable: true, clientX: b.x + b.width / 2, clientY: b.y + b.height / 2}));
  const s = r.tooltipShows.slice(n); return s.length ? s[s.length - 1].items : null; })"""
W6_PANELS_JS = "() => Array.from(document.querySelectorAll('.wf-sm-panel .wf-sm-title')).map(e => e.textContent)"


def w6(browser, g):
    """Fix round 4 W6 (review 4 item 6). (a) A Small multiples tooltip prints each value as the single chart's tooltip
    does for the same value: under Auto units the panel headers raise their precision so two endpoints never read
    alike ("1.2K -> 1.3K"), and the tooltips inherited it ("1.00K" where the single chart says "1K"). Each panel is
    compared with the single chart drawn from its own rows (no Panel field). (b) Max panels 1 with Sum into Other drew
    only "Other (20 panels)": with Sum into Other the limit is at least 2 (one panel and Other), and the pane says so."""
    rows = [row('Price', 'North', 1200, 1000), row('Volume', 'North', 1200, -903), row('Mix', 'North', 1200, 0.5),
            row('Price', 'South', 950, 1000), row('Volume', 'South', 950, -400), row('Mix', 'South', 950, 25)]
    for style in STYLES:
        c = Case(browser, rows, sm(style=style))
        try:
            items = c.js(R1_ITEMS_JS)
            tips = {}
            for it in items:
                if it['kind'] in ('positive', 'negative', 'level', 'start', 'end') and it['row'] is not None:
                    t = c.js(R1_SHOW_JS, [it['i'], 'pointer'])
                    if t:
                        tips[(it['panel'], it['kind'], it['row'])] = dict((k, v) for k, v in t)
        finally:
            c.close()
        for panel in ('North', 'South'):
            single_rows = [{'category': r['category'], 'start': r['start'], 'variance': r['variance']} for r in rows if r['panel'] == panel]
            c = Case(browser, single_rows, {})
            try:
                single = [dict((k, v) for k, v in t) for t in c.js(W6_SINGLE_JS) if t]
            finally:
                c.close()
            value, running = {}, {}
            for t in single:
                for k, v in t.items():
                    if k == 'Running Total':
                        continue
                    value[k] = v
                    if 'Running Total' in t:
                        running[k] = t['Running Total']
            plain = lambda v: v.replace(' (partial)', '').lstrip('+')

            # Fix round 5 (review 5 item 1): where the grid raised its precision so two endpoints read apart, the
            # tooltip keeps that precision (never coarser than the mark's label), dropping only the zero decimals the
            # raise added. So a value either prints as the single chart prints it, or carries no trailing zero decimal
            # and rounds to the single chart's number at the single chart's precision ("1.2K" beside "1K", never "1.0K").
            def same(v, s):
                if plain(v) == plain(s):
                    return True
                import re
                a, b = y_num(plain(v)), y_num(plain(s))
                m = re.search(r'\.([0-9]+)', plain(s))
                unit = {'K': 1e3, 'M': 1e6, 'bn': 1e9}.get(re.sub(r'[^A-Za-z]', '', plain(s)), 1)
                step = unit / (10 ** (len(m.group(1)) if m else 0))
                return (a is not None and b is not None and not re.search(r'\.[0-9]*0(?![0-9])', plain(v))
                        and abs(round(a / step) * step - b) < step / 1000)
            bad = []
            for (pn, kind, rw), t in tips.items():
                if pn != panel:
                    continue
                for k, v in t.items():
                    if k not in value:
                        continue
                    # Step values, opening and closing are order-free; running totals are not compared (the single
                    # chart may order its steps differently). Bars against baseline: a level item is a running
                    # total, so its step is compared through Change.
                    if style == 'baselineBars':
                        if 'Change' in t and k in running and not same(t['Change'], value[k]): bad.append(('Change', t['Change'], value[k]))
                    elif not same(v, value[k]):
                        bad.append((k, v, value[k]))
            g.check(f'{style} {panel}: every value in the tooltip prints as the single chart prints it, or at the grid\'s raised precision with no zero decimals', not bad and bool(tips), bad[:4] or tips)
        price = [t.get('Change' if style == 'baselineBars' else 'Price') for (pn, kind, rw), t in tips.items() if 'Price' in t]
        g.check(f'{style}: the Price step 1,000 reads "+1K" in the tooltip (never "+1.0K"/"+1.00K")',
                bool(price) and all(v == '+1K' for v in price), price)
    many = [row(c, f'P{i:02d}', 100 + i, v) for i in range(20) for c, v in (('A', 5), ('B', -2))]
    for mp, want_titles in ((1, ['P00', 'Other (19 panels)']), (2, ['P00', 'Other (19 panels)']), (3, ['P00', 'P01', 'Other (18 panels)'])):
        c = Case(browser, many, sm(maxPanels=mp, panelOverflow='sumOther', columns=0))
        try:
            titles = c.js(W6_PANELS_JS)
        finally:
            c.close()
        g.check(f'Sum into Other, Max panels {mp}: panels {want_titles}', titles == want_titles, titles)
    c = Case(browser, many, sm(maxPanels=1, panelOverflow='disclose', columns=0))
    try:
        titles = c.js(W6_PANELS_JS)
    finally:
        c.close()
    g.check('Show count, Max panels 1: one panel (the clamp applies to Sum into Other only)', titles == ['P00'], titles)
    pane = """() => { const m = VW.instances.host.visual.getFormattingModel(); const c = m.cards.find(x => x.uid === 'smallMultiples-card');
        const s = c.groups.flatMap(g => g.slices || []).find(s => s.control.properties.descriptor.propertyName === 'maxPanels');
        return s ? s.description : null; }"""
    c = Case(browser, many, sm())
    try:
        desc = c.js(pane)
    finally:
        c.close()
    g.check('pane: Max panels says Sum into Other keeps at least 2', bool(desc) and 'at least 2' in desc and 'Sum into Other' in desc, desc)


Y_MARKS_JS = """() => Array.from(document.querySelectorAll('.wf-sm-mark')).map(m => { const d = m.__data__;
  const lab = m.querySelector('text.wf-sm-value'); const r = VW.instances.host.receipts; const n = r.tooltipShows.length;
  const b = m.getBoundingClientRect();
  m.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, cancelable: true, clientX: b.x + b.width / 2, clientY: b.y + b.height / 2}));
  const s = r.tooltipShows.slice(n);
  return {panel: d.panel.label, kind: d.step ? d.step.kind : d.level ? 'level' : 'panel', name: d.step ? d.step.label : d.level ? d.level.label : null,
          label: lab ? lab.textContent : null, aria: m.getAttribute('aria-label'), tip: s.length ? s[s.length - 1].items : null}; })"""
Y_UNITS = {'': 1, 'K': 1e3, 'M': 1e6, 'bn': 1e9, 'B': 1e9, 'T': 1e12}


def y_num(text):
    """The number a label or tooltip value reads as ('1.02K' -> 1020.0, '+30' -> 30.0, '($875.0)K' -> -875000.0)."""
    import re
    t = (text or '').replace(' (partial)', '').replace('−', '-').strip()
    m = re.fullmatch(r'([+-]?)\(?\$?([+-]?)([0-9][0-9,]*(?:\.[0-9]+)?)\)?\s*(K|M|bn|B|T)?', t)
    if not m:
        return None
    neg = m.group(1) == '-' or m.group(2) == '-' or t.startswith('(') or t.startswith('-(') or t.startswith('($')
    return (-1 if neg else 1) * float(m.group(3).replace(',', '')) * Y_UNITS[m.group(4) or '']


def y1(browser, g):
    """Fix round 5 Y1 (review 5 item 1, and its R5M5). A tooltip and a mark's accessible name are never coarser than
    the mark's own label: at 305b0a9 the Vertical bridge's closing label read "1.02K" while its tooltip said "Actual:
    1K" (the configured places, below the grid's raised precision). The tooltip keeps the grid's precision and drops
    only the zero decimals the raise added ("1.00K" -> "1K"). A zero change reads "0", never "+0"."""
    rows = [row(c, p, s, v) for p, s in (('A', 1000), ('B', 1200)) for c, v in (('Up', 30), ('Down', -12))]
    for style in STYLES:
        c = Case(browser, rows, sm(style=style), size=(800, 400))
        try:
            marks = c.js(Y_MARKS_JS)
        finally:
            c.close()
        bad, n = [], 0
        for m in marks:
            if not m['label'] or not m['tip'] or len(m['tip']) < 2:
                continue
            n += 1
            want = y_num(m['label'])
            tip = y_num(m['tip'][1][1])
            aria = m['aria'].split(', ')[1].split(': ', 1)[1] if m['aria'] and ', ' in m['aria'] else None
            if want is None or tip is None or abs(tip - want) > 1e-9 or y_num(aria) is None or abs(y_num(aria) - want) > 1e-9:
                bad.append((m['panel'], m['kind'], m['label'], m['tip'][1], aria))
        g.check(f'{style} 800x400: {n} labelled marks, the tooltip and aria number of each equal its label',
                n >= (2 if style == 'baselineBars' else 4) and not bad, bad[:4])
        if style == 'verticalBridge':
            tips = {(m['panel'], m['kind']): dict((k, v) for k, v in m['tip']) for m in marks if m['tip']}
            # Fix round 6 (review 6 item 5): a labelled total states its reading as its label prints it ("1.00K"
            # beside the label "1.00K"; fix round 5 printed "1K"); the running totals (no label) keep the trimmed form.
            want = {('A', 'start'): ('Forecast', '1.00K'), ('A', 'positive'): ('Running Total', '1.03K'),
                    ('A', 'negative'): ('Running Total', '1.02K'), ('A', 'end'): ('Actual', '1.02K'),
                    ('B', 'start'): ('Forecast', '1.20K'), ('B', 'end'): ('Actual', '1.22K')}
            got = {k: tips.get(k, {}).get(v[0]) for k, v in want.items()}
            g.check('verticalBridge literals: Forecast 1.00K / 1.20K (as labelled), Running Total 1.03K / 1.02K, Actual 1.02K / 1.22K',
                    all(got[k] == v[1] for k, v in want.items()), got)
    flat = [row(c, p, 500, v) for p in ('A', 'B') for c, v in (('Flat', 0), ('Up', 20))]
    for style in STYLES:
        c = Case(browser, flat, sm(style=style), size=(800, 400))
        try:
            marks = c.js(Y_MARKS_JS)
        finally:
            c.close()
        key = 'Change' if style == 'baselineBars' else 'Flat'
        vals = [dict((k, v) for k, v in m['tip']).get(key) for m in marks if m['tip'] and m['name'] == 'Flat']
        arias = [m['aria'] for m in marks if m['name'] == 'Flat']
        g.check(f'{style}: a zero change reads "0" in the tooltip and the accessible name, never "+0"',
                len(vals) == 2 and all(v == '0' for v in vals) and arias and all(f'{key}: 0' in a and '+0' not in a for a in arias),
                (vals, arias))
    # Fix round 6 (review 6 item 5, the reviewer's RM1 kill case): Decimal Places 1, 1000 -> 1004 -> 1002. The opening's
    # label reads "1.000K" (the grid raised its precision so the endpoints read apart); its tooltip and accessible name
    # must read "1.000K" too (dca1b5c: "Forecast: 1.0K"). A running total back at 1,000 (1000 -> 1004 -> 1000 -> 1002)
    # has no label of its own: it keeps the single chart's reading trimmed to the configured place, "1.0K" (RM1, trim
    # below the configured places, printed "1K").
    for style in ('verticalBridge', 'horizontalRanked'):
        for steps, size in (((('Up', 4), ('Down', -2)), (800, 400)), ((('Up', 4), ('Down', -4), ('Back', 2)), (800, 400))):
            o = sm(style=style)
            o['labelSettings'] = {'decimalPlaces': 1}
            c = Case(browser, [row(cn, p, 1000, v) for p in ('A', 'B') for cn, v in steps], o, size=size)
            try:
                marks = c.js(Y_MARKS_JS)
            finally:
                c.close()
            tips = {(m['panel'], m['name']): dict((k, v) for k, v in m['tip']) if m['tip'] else {} for m in marks}
            starts = [(m['label'], tips[(m['panel'], m['name'])].get('Forecast'), m['aria']) for m in marks if m['kind'] == 'start']
            g.check(f'RM1 {style} {len(steps)} steps: the opening labelled "1.000K" reads "Forecast: 1.000K" in its tooltip and accessible name',
                    len(starts) == 2 and all(lab == '1.000K' and t == '1.000K' and 'Forecast: 1.000K' in (a or '') for lab, t, a in starts), starts)
            if len(steps) == 3:
                back = [tips.get((p, 'Down'), {}).get('Running Total') for p in ('A', 'B')]
                g.check(f'RM1 {style}: the unlabelled running total back at 1,000 reads "1.0K" (configured place kept, never "1K")',
                        back == ['1.0K', '1.0K'], back)


Y2_SUB_JS = """() => { const subs = Array.from(document.querySelectorAll('.wf-sm-panel')).map(p => {
    const pb = p.getBoundingClientRect(); const s = p.querySelector('.wf-sm-sub'); if (!s) return null;
    const rects = []; const w = document.createTreeWalker(s, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) { if (!n.textContent.trim()) continue; const r = document.createRange(); r.selectNodeContents(n);
      Array.from(r.getClientRects()).forEach(q => { if (q.width > 0.5) rects.push([q.left, q.top, q.right, q.bottom]); }); }
    return {text: s.textContent, panel: [pb.left, pb.right], rects, wrap: s.classList.contains('wf-sm-sub-wrap')}; });
  return subs; }"""


def y2(browser, g):
    """Fix round 5 Y2 (review 5 item 2). Horizontal ranked with aligned steps narrows its panels by the shared names
    gutter; the one-line sub-line test measured against the width before that gutter, so at 360x520 the two panels'
    "($875.0)K -> ($831.2)K (partial)" and "$2.0M -> $2.1M (partial)" overlapped. Every sub-line fragment ends inside
    its own panel and meets no other panel's, in light, dark and high contrast and in both document modes. Fix round 6:
    the label-density column search draws 360x520 in one column, so 360x320, 380x240 and 340x240 (still two columns,
    the narrow panels where the gutter matters) keep S122 caught."""
    steps = [('Freight', None), ('Rates', 61250.25), ('Promos', None), ('Returns', -18400), ('Fees', 990.5)]
    rows = [row(c, p, s, v) for p, s in (('Retail', -875000), ('Online', 2040000)) for c, v in steps]
    fmt = {'formats': {'variance': '$#,0.00;($#,0.00)', 'startValue': '$#,0.00;($#,0.00)'}}
    for docmode in ('standards', 'quirks'):
        for theme in ('light', 'dark', 'hc'):
            for size in ((360, 520), (300, 200), (480, 260), (640, 360), (360, 320), (380, 240), (340, 240)):
                c = Case(browser, rows, sm(style='horizontalRanked'), theme=theme, size=size, extra=fmt, docmode=docmode)
                try:
                    subs = [s for s in c.js(Y2_SUB_JS) if s]
                finally:
                    c.close()
                inside = all(s['panel'][0] - 0.5 <= r[0] and r[2] <= s['panel'][1] + 0.5 for s in subs for r in s['rects'])
                meet = [(a['text'], b['text']) for i, a in enumerate(subs) for b in subs[i + 1:]
                        if any(min(p[2], q[2]) - max(p[0], q[0]) > 0 and min(p[3], q[3]) - max(p[1], q[1]) > 0 for p in a['rects'] for q in b['rects'])]
                g.check(f'{docmode} {theme} {size[0]}x{size[1]}: two sub-lines, each inside its panel, none meeting another',
                        len(subs) == 2 and inside and not meet, (meet[:2], [(s['text'], s['panel'], s['rects'][:3]) for s in subs]))


Y3_BAND_JS = """() => { const root = document.querySelector('.wf-sm'); const sc = root.querySelector('.wf-sm-scroll');
  const card = root.getBoundingClientRect(); const cs = getComputedStyle(root);
  const contentBottom = card.bottom - parseFloat(cs.paddingBottom) - parseFloat(cs.borderBottomWidth);
  const lowest = Math.max(...Array.from(root.children).map(e => e.getBoundingClientRect().bottom + parseFloat(getComputedStyle(e).marginBottom)));
  const s = sc.getBoundingClientRect(); const ps = Array.from(sc.querySelectorAll('.wf-sm-panel')).map(p => p.getBoundingClientRect());
  const cue = root.querySelector('.wf-sm-scroll-cue');
  return {unused: contentBottom - lowest, rowH: ps[0].height, box: sc.clientHeight, scrolls: sc.scrollHeight > sc.clientHeight + 0.5,
          whole: ps.filter(r => r.top >= s.top - 0.5 && r.bottom <= s.bottom + 0.5).length,
          cut: ps.filter(r => r.top < s.bottom - 0.5 && r.bottom > s.bottom + 0.5).length, cue: !!(cue && cue.textContent.trim()),
          snap: sc.classList.contains('wf-sm-snap')}; }"""


def y3(browser, g):
    """Fix round 5 Y3 (review 5 item 4). A grid that scrolls by whole rows gives its spare height to the rows it shows:
    at 305b0a9 twelve stores at 480x260 Horizontal ranked drew one 108 px row in a 112 px box with 96 px empty under the
    key. Under every scrolling grid here: no more than half a row pitch unused, no row cut, the scroll cue shown."""
    stores = [row(c, f'Shop {i + 1}', 4000 + 211 * i, v) for i in range(12) for c, v in (('Footfall', 120 - 23 * i), ('Basket', -40 + 9 * (i % 4)), ('Shrink', -7 - i))]
    for style, size in (('horizontalRanked', (480, 260)), ('horizontalRanked', (360, 520)), ('horizontalRanked', (300, 200)),
                        ('horizontalRanked', (640, 360)), ('baselineBars', (480, 260)), ('verticalBridge', (480, 260)),
                        ('baselineBars', (360, 520)), ('verticalBridge', (360, 520))):
        for docmode in ('standards', 'quirks'):
            c = Case(browser, stores, sm(style=style), size=size, docmode=docmode)
            try:
                b = c.js(Y3_BAND_JS)
            finally:
                c.close()
            g.check(f'{style} {size[0]}x{size[1]} {docmode}: scrolls by whole rows with at most half a row pitch unused, none cut, cue shown',
                    b['scrolls'] and b['snap'] and b['whole'] >= 1 and b['cut'] == 0 and b['cue'] and b['unused'] <= (b['rowH'] + 12) / 2 + 0.5, b)
    # Two panels of seven Horizontal rows at 200x350 fit at the minimum plot height but not at one text line per row:
    # the grid scrolled without planning to (no cue reserved, 110 px unused under one 138 px row at 305b0a9).
    steps = [('Freight', None), ('Rates', 61250.25), ('Promos', None), ('Returns', -18400), ('Fees', 990.5)]
    duo = [row(c, p, s, v) for p, s in (('Retail', -875000), ('Online', 2040000)) for c, v in steps]
    for size in ((200, 350), (280, 310), (280, 350)):
        c = Case(browser, duo, sm(style='horizontalRanked'), size=size,
                 extra={'formats': {'variance': '$#,0.00;($#,0.00)', 'startValue': '$#,0.00;($#,0.00)'}})
        try:
            b = c.js(Y3_BAND_JS)
        finally:
            c.close()
        g.check(f'two-panel currency data, horizontalRanked {size[0]}x{size[1]}: at most half a row pitch unused, none cut, cue shown when it scrolls',
                b['cut'] == 0 and (not b['scrolls'] or (b['snap'] and b['cue'])) and b['unused'] <= (b['rowH'] + 12) / 2 + 0.5, b)



Y4_GAP_JS = """() => { const out = {dashes: [], boxes: []};
  document.querySelectorAll('svg.wf-sm-plot').forEach(svg => {
    const labs = Array.from(svg.querySelectorAll('text.wf-sm-value, text.wf-sm-name')).map(e => [e.textContent, e.getBoundingClientRect()]);
    const gapOf = (b, l) => Math.max(l.left - b.right, b.left - l.right, l.top - b.bottom, b.top - l.bottom);
    svg.querySelectorAll('text.wf-sm-gap-dash').forEach(d => { const b = d.getBoundingClientRect();
      const near = labs.map(([t, l]) => [t, +gapOf(b, l).toFixed(3)]).sort((x, y) => x[1] - y[1])[0] || null;
      out.dashes.push(near); });
    svg.querySelectorAll('rect.wf-sm-gap').forEach(r => { const b = r.getBoundingClientRect();
      const below = labs.filter(([t, l]) => l.left < b.right + 3 && b.left < l.right + 3 && l.top >= b.top && l.top - b.bottom < 3)
        .map(([t, l]) => [t, +(l.top - b.bottom).toFixed(3)]);
      out.boxes.push({h: +r.getAttribute('height'), below}); });
  });
  return out; }"""


def y4(browser, g):
    """Fix round 5 Y4 (review 5 item 3): named cases for the reviewer's surviving mutants of the blank-step marks.
    R5M4: a blank step's dashed box with a value label just below it is TRIMMED (its bottom comes up 2 px clear of
    the label, its top stays at the running level), never moved up whole: the two-panel currency data, Bars against
    baseline 360x520 ("($831.2)K (partial)" under Online's Promos box). R5M2: a dash keeps a 1 px clearance from every
    label: cases where, without it, the dash would stand 0.2 to 0.7 px from a label (Bars against baseline)."""
    steps = [('Freight', None), ('Rates', 61250.25), ('Promos', None), ('Returns', -18400), ('Fees', 990.5)]
    duo = [row(c, p, s, v) for p, s in (('Retail', -875000), ('Online', 2040000)) for c, v in steps]
    fmt = {'formats': {'variance': '$#,0.00;($#,0.00)', 'startValue': '$#,0.00;($#,0.00)'}}
    c = Case(browser, duo, sm(style='baselineBars'), size=(360, 520), extra=fmt)
    try:
        t = c.js(Y4_GAP_JS)
    finally:
        c.close()
    full = max([b['h'] for b in t['boxes']] or [0])
    trimmed = [b for b in t['boxes'] if b['below']]
    g.check('R5M4 baselineBars 360x520: a box with a label just below is trimmed (shorter than an untouched box, at least 4 px, 2 px clear)',
            len(t['boxes']) == 4 and len(trimmed) >= 1 and all(4 <= b['h'] < full and min(x[1] for x in b['below']) >= 2 - 0.01 for b in trimmed), t['boxes'])
    tail = [row(c, p, s, v) for p, s, vs in (('North', 98000, (4100, -2500, None)), ('South', 101500, (-3900, 2200, None)))
            for c, v in zip(('Price', 'Volume', 'Adj'), vs)]
    brief = [row(c, p, s, v) for p, s in (('FY24', 1.25e6), ('FY25', 1.31e6)) for c, v in (('Price', 52000.5), ('Volume', -31000), ('Mix', 7000), ('Other', None))]
    for name, rows, size in (('tail', tail, (422, 360)), ('tail', tail, (418, 520)), ('brief', brief, (278, 260)), ('brief', brief, (550, 260))):
        c = Case(browser, rows, sm(style='baselineBars'), size=size)
        try:
            t = c.js(Y4_GAP_JS)
        finally:
            c.close()
        near = [d for d in t['dashes'] if d and d[1] < 1]
        g.check(f'R5M2 {name} baselineBars {size[0]}x{size[1]}: every drawn dash stands at least 1 px from every label', not near, t['dashes'])
    # R5M1 (the vertical bridge's clearGapDashes call) has no named case: see tests/README.md, fix round 5, R5M1.


Y5_BARS_JS = """() => ({compact: document.querySelectorAll('.wf-sm-panel.wf-sm-compact').length,
  plots: document.querySelectorAll('svg.wf-sm-plot').length,
  tallest: Math.max(0, ...Array.from(document.querySelectorAll('.wf-sm-bar')).map(e => e.getBoundingClientRect().height))})"""


def y5(browser, g):
    """Fix round 5 Y5 (found by review 5's two-panel currency data in the overlap sweep). Bars against baseline's 40 px
    floor counted the plot, not the span left for its bars once the value-label room is taken: at 280x190 the shared
    scale (openings -875K and 2.04M) drew a 50 px plot whose tallest bar was 11.3 px. A scale that cannot draw a 16 px
    bar goes compact; one that can keeps its plot."""
    steps = [('Freight', None), ('Rates', 61250.25), ('Promos', None), ('Returns', -18400), ('Fees', 990.5)]
    rows = [row(c, p, s, v) for p, s in (('Retail', -875000), ('Online', 2040000)) for c, v in steps]
    fmt = {'formats': {'variance': '$#,0.00;($#,0.00)', 'startValue': '$#,0.00;($#,0.00)'}}
    for size in ((280, 190), (200, 190), (360, 230), (640, 360), (1024, 560)):
        c = Case(browser, rows, sm(style='baselineBars'), size=size, extra=fmt)
        try:
            t = c.js(Y5_BARS_JS)
        finally:
            c.close()
        g.check(f'baselineBars {size[0]}x{size[1]}: compact, or the tallest bar is at least 16 px', (t['compact'] > 0 and t['plots'] == 0) or (t['plots'] > 0 and t['tallest'] >= 16), t)
        if size in ((640, 360), (1024, 560)):
            g.check(f'baselineBars {size[0]}x{size[1]}: room for bars, so the plots are drawn', t['plots'] == 2 and t['compact'] == 0, t)


def y6(browser, g):
    """Fix round 6 Y6 (review 6 item 2). Bars against baseline measured its tallest bar from the domain, which holds the
    opening (-2,400) and the running totals, while it draws only the levels (about 1,050): review 6's neg3 data drew
    7.5 px bars at 300x200, 10.8 px at 340x210, 10.5 px at 640x360 and 11.95 px at 1280x720. Compact, or every plot's
    tallest bar at least 16 px; and a scale that can draw 16 px bars keeps its plots (the 12-store data)."""
    neg3 = ([row(c, 'Q1', -2400, v) for c, v in (('Ops', 3100), ('Tax', -650), ('FX', 0), ('Misc', 75))]
            + [row(c, 'Q2', -150, v) for c, v in (('Ops', -900), ('Tax', 1220), ('FX', -15), ('Misc', None))]
            + [row(c, 'Q3', 610, v) for c, v in (('Ops', -1300), ('Tax', 40), ('FX', 22), ('Misc', -4))])
    fmt = {'formats': {'variance': '#,0.0;(#,0.0)', 'startValue': '#,0.0;(#,0.0)'}}
    for size in ((300, 200), (340, 210), (640, 360), (1280, 720)):
        for docmode in ('standards', 'quirks'):
            c = Case(browser, neg3, sm(style='baselineBars'), size=size, extra=fmt, docmode=docmode)
            try:
                t = c.js(Y5_BARS_JS)
            finally:
                c.close()
            g.check(f'neg3 baselineBars {size[0]}x{size[1]} {docmode}: compact, or the tallest bar is at least 16 px',
                    (t['compact'] > 0 and t['plots'] == 0) or (t['plots'] > 0 and t['tallest'] >= 16), t)
    stores = [row(c, f'Shop {i + 1}', 4000 + 211 * i, v) for i in range(12) for c, v in (('Footfall', 120 - 23 * i), ('Basket', -40 + 9 * (i % 4)), ('Shrink', -7 - i))]
    c = Case(browser, stores, sm(style='baselineBars'), size=(1024, 560))
    try:
        t = c.js(Y5_BARS_JS)
    finally:
        c.close()
    g.check('12 stores baselineBars 1024x560: bars of 16 px and more can be drawn, so the plots stay', t['plots'] > 0 and t['compact'] == 0 and t['tallest'] >= 16, t)


def y7(browser, g):
    """Fix round 6 Y7 (review 6 item 3). Under a percent model format at Decimal Places 0 a nonzero step that rounds to
    zero printed its raw fraction in the tooltip and accessible name ("Mix: -0.0045", "Cost: +0.0008"), and its label
    read "0%" when negative but "+0%" when positive. Now the tooltip prints the model format at its own places or more,
    raised until a nonzero digit shows ("-0.45%", "+0.08%"), and the sign rule is symmetric: a label carries a sign
    only when its printed number is nonzero (both read "0%")."""
    rows = ([row(c, 'Margin', 0.3125, v) for c, v in (('Price', 0.0125), ('Mix', -0.0045), ('Cost', 0.0008))]
            + [row(c, 'Yield', 0.287, v) for c, v in (('Price', -0.0031), ('Mix', 0.0102), ('Cost', None))])
    fmt = {'formats': {'variance': '0.00%', 'startValue': '0.00%'}}
    for style in ('verticalBridge', 'horizontalRanked'):
        c = Case(browser, rows, sm(style=style), size=(800, 400), extra=fmt)
        try:
            marks = c.js(Y_MARKS_JS)
        finally:
            c.close()
        got = {(m['panel'], m['name']): (m['label'], dict((k, v) for k, v in m['tip']).get(m['name']) if m['tip'] else None, m['aria']) for m in marks}
        want = {('Margin', 'Mix'): '-0.45%', ('Margin', 'Cost'): '+0.08%', ('Yield', 'Price'): '-0.31%'}
        g.check(f'{style}: the tooltip and accessible name of a step that rounds to zero print the model format ("-0.45%", "+0.08%", "-0.31%")',
                all(got.get(k, (None, None, None))[1] == v and f'{k[1]}: {v}' in (got[k][2] or '') for k, v in want.items()), {k: got.get(k) for k in want})
        raw = [m['aria'] for m in marks if m['aria'] and any(t in m['aria'] for t in ('0.0045', '0.0008', '0.0031'))]
        g.check(f'{style}: no raw fraction in any accessible name', not raw, raw[:3])
        # Coordinator ruling (desk4, on 1a38abb): re-expected to the format's decimals. Decimal Places is not saved, so
        # the labels print "0.00%"'s two places (they read "0%" when Decimal Places 0 was written into every format).
        labels = [got.get(k, (None,))[0] for k in want]
        g.check(f'{style}: the labels of the three small steps print the format\'s decimals, signed ("-0.45%", "+0.08%", "-0.31%")',
                labels == ['-0.45%', '+0.08%', '-0.31%'], labels)
        g.check(f'{style}: a nonzero label keeps its sign ("+1.25%" for Price +1.25%)', got.get(('Margin', 'Price'), (None,))[0] == '+1.25%', got.get(('Margin', 'Price')))


HOST_OVERFLOW_JS = """() => { const h = VW.instances.host.root; const s = h.querySelector('svg.variance-waterfall');
  const out = []; for (let e = h; e; e = e.parentElement) if (e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight)
    out.push([e.id || e.tagName, e.scrollWidth, e.clientWidth, e.scrollHeight, e.clientHeight]);
  return {over: out, display: s ? getComputedStyle(s).display : null}; }"""


def y8(browser, g):
    """Fix round 6 Y8 (review 6 item 1). In a standards-mode document (Power BI's iframe) the inline root svg sat on
    the text baseline and the host was 4 px taller than its box (scrollHeight 84 > clientHeight 80 at 120x80), so a
    real scrollbar was painted on every card. The host and every ancestor up to html must never overflow, at the
    smallest and a large size, single chart and Small multiples, with and without content padding. (The full matrix
    with real scrollbars painted is tests/scroll_check.py.)"""
    single = [{'category': c, 'start': 5000, 'variance': v} for c, v in (('Margin', 742.5), ('Headcount', -310.25), ('Cloud', 205))]
    multi = [row(c, p, 1000 + 40 * i, v) for i, p in enumerate(('North', 'South', 'East')) for c, v in (('Price', 30), ('Cost', -12))]
    for label, rows, objs in (('single', single, {}), ('sm', multi, sm(style='verticalBridge'))):
        for size in ((120, 80), (640, 360)):
            for pad in (0, 16):
                o = json.loads(json.dumps(objs))
                o['contentPadding'] = {'top': pad, 'right': pad, 'bottom': pad, 'left': pad}
                c = Case(browser, rows, o, size=size, docmode='standards')
                try:
                    r = c.js(HOST_OVERFLOW_JS)
                finally:
                    c.close()
                g.check(f'{label} {size[0]}x{size[1]} padding {pad} standards: the host and its ancestors never overflow (root svg {r["display"]})',
                        not r['over'], r)


def y9(browser, g):
    """Fix round 6 Y9 (review 6 item 4). A larger card never shows fewer labels: at dca1b5c three panels going from
    250 to 300 px wide moved from one column to two and dropped their value labels (Vertical bridge 17 to 6,
    Horizontal ranked 17 to 0). Spot pairs from review 6's sweep; the full 10 px sweep is tests/sm_density.py.
    Fix round 8 (coordinator ruling A5, for the owner's review): the check is the ORDER (plots, panel headings wholly
    in view, value labels wholly in view, names served), never falling lexicographically, and headings in the DOM never
    falling. The ruling's stated cost is this group's old per-count check: neg3 at 300 px now takes the second column
    that brings more whole panels into view and gives up value labels (Vertical bridge 6 -> 4, Horizontal ranked
    6 -> 0, measured at d4c3a3e); the labels stay in the tooltips."""
    import sm_density
    import sm_ladder as lad
    for dn, st, sizes in (('neg3', 'verticalBridge', ((250, 300), (300, 300))), ('neg3', 'horizontalRanked', ((250, 300), (300, 300))),
                          ('lease', 'horizontalRanked', ((200, 300), (250, 300), (300, 300))), ('shops9', 'horizontalRanked', ((250, 300), (300, 300)))):
        rows, fmt = sm_density.SETS[dn]
        counts = []
        for size in sizes:
            c = Case(browser, rows, sm(style=st), size=size, extra={'formats': fmt} if fmt else None)
            try:
                counts.append((size, c.js(lad.COUNT_JS, 0)))
            finally:
                c.close()
        v = [(sz[0],) + tuple(r[k] for k in ('plots', 'visible', 'values', 'names')) for sz, r in counts]
        ok = all(max(t[1:] for t in v[:i + 1]) <= v[i + 1][1:] for i in range(len(v) - 1)) \
            and all(counts[i + 1][1]['headings'] >= counts[i][1]['headings'] for i in range(len(counts) - 1))
        g.check(f'{dn} {st}: (plots, visible, values, names) never falls as the card widens {v}', ok, counts)



# ---------------------------------------------------------------- fix round 7 (review 7, 2026-11-19): H1-H6, H8-H11
def r7_case(i):
    """Review 7 matrix case i (tests/sm_overlap_check.review7_case): (rows, objects, theme, size, extra, description)."""
    from sm_overlap_check import review7_case
    fixture, theme, size, desc = review7_case(i)
    return fixture['rows'], fixture['objects'], theme, size, {'formats': fixture['formats']}, desc


def r7_rows(n, k):
    from sm_overlap_check import review7_rows
    return review7_rows(n, k)


def r7_layout(browser, g, label, rows, objs, theme, size, extra, docmode='standards', want=None):
    """sm_overlap_check's layout problems (text overlap, clipping, label over a bar, sideways scroll, text outside
    its panel, scrolling rules) for one render; `want` filters the problems to the ones a check is about."""
    c = Case(browser, rows, objs, theme=theme, size=size, extra=extra, docmode=docmode)
    try:
        out = c.js(LAYOUT_JS, MIN_PLOT_H)
        probs = [q for q in out['problems'] if want is None or any(w in q for w in want)]
        g.check(f'{label}: {"no " + "/".join(want) if want else "clean layout"}', not probs and not c.errors, (probs[:4], c.errors[:2]))
    finally:
        c.close()


def real_scrollbars(browser):
    """A second Chromium of the same build WITHOUT --hide-scrollbars (Playwright's default hides them, so a
    scrollbar takes no width in the shared browser). Review 7 items 3 and 4 were measured with real scrollbars; H3
    and H4 run there. The caller closes it (one extra Chromium only while the group runs)."""
    return browser.browser_type.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'], ignore_default_args=['--hide-scrollbars'])


def h1(browser, g):
    """Fix round 7 H1 (review 7 item 1, High). Deltas 2^120, 2^54, 1, -2^120, -2^54 from opening 0 showed net +$1
    and closing $0 (the running totals were plain float sums). Every running total and the closing now carry the
    net's guarantee: each equals the exact rational prefix sum rounded once. The reviewer's input in all three
    styles (text, accessible names), then a property test over random exactly representable sequences (powers of
    two from 2^-60 to 2^120 mixed with small integers, openings likewise), checked against Fraction sums."""
    import random
    data = [row(f'Leg {j}', 'Dock', 0, float(v)) for j, v in enumerate([2. ** 120, 2. ** 54, 1, -2. ** 120, -2. ** 54])]
    for st in STYLES:
        c = Case(browser, data, sm(style=st), size=(1100, 620), extra={'formats': {'variance': '$#,0.00'}})
        try:
            m = c.model()['panels'][0]
            aria = [x['aria'] for x in c.marks()]
            g.check(f'reviewer input {st}: closing {m["closing"]} = opening 0 + net {m["net"]} = 1', m['closing'] == 1 and m['net'] == 1, m)
            g.check(f'reviewer input {st}: no mark announces a $0 closing', not any(a and ('Closing: $0' in a or 'Actual: $0' in a) for a in aria), aria[-2:])
        finally:
            c.close()
    rnd = random.Random(20261119)
    def term():
        return rnd.choice([1, -1]) * (2.0 ** rnd.randint(-60, 120) if rnd.random() < 0.7 else float(rnd.randint(1, 9)))
    for batch in range(3):
        seqs = [(term() if rnd.random() < 0.6 else 0.0, [term() for _ in range(rnd.randint(2, 7))]) for _ in range(30)]
        rows = [row(f'Leg {j}', f'P{batch}-{i:02d}', o, d) for i, (o, ds) in enumerate(seqs) for j, d in enumerate(ds)]
        c = Case(browser, rows, dict(sm(style='verticalBridge', maxPanels=36), sortSettings={'maxCategories': 30}), size=(1280, 720))
        try:
            panels = {p['key'] if not isinstance(p['key'], list) else p['key'][-1]: p for p in c.model()['panels']}
            bad = []
            for i, (o, ds) in enumerate(seqs):
                p = next((q for k, q in panels.items() if f'P{batch}-{i:02d}' in str(k)), None)
                if p is None: bad.append(('missing', i)); continue
                exact = [Fraction(o)]
                for d in ds: exact.append(exact[-1] + Fraction(d))
                # JSON prints a large double as its shortest integer digits, which Python reads as an int: compare as floats
                ends = [float(b['cumEnd']) for b in p['bridge'] if b['kind'] not in ('start', 'end', 'gap')]
                want = [float(x) for x in exact[1:]]
                if float(p['closing']) != float(exact[-1]) or float(p['net']) != float(exact[-1] - exact[0]) or ends != want:
                    bad.append((i, o, ds, p['closing'], float(exact[-1]), ends[:3], want[:3]))
            g.check(f'property batch {batch}: 30 random exact sequences, every running total and closing = the exact prefix sum rounded once',
                    not bad, bad[:2])
        finally:
            c.close()


H2_JS = """async () => { const made = new Set(); const fn = ms => { for (const m of ms) for (const a of m.addedNodes) {
  if (a.nodeType !== 1) continue; if (a.matches('g.wf-sm-mark')) made.add(a); a.querySelectorAll('g.wf-sm-mark').forEach(e => made.add(e)); } };
  const ob = new MutationObserver(fn); ob.observe(document.body, {childList: true, subtree: true}); window.__h2 = {ob, made, fn}; }"""


def h2(browser, g):
    """Fix round 7 H2 (review 7 item 2, High). The column search drew every candidate in full (marks, labels, names,
    accessible names): seven full renders per resize at 36 panels x 30 steps, 3.3 s against 0.4 s at dca1b5c.
    Candidates are now measured and only the chosen layout is drawn: the marks created during a resize equal the
    marks on screen (counted by a MutationObserver over the update, so a second full render shows as double).
    The timing itself is measured by tests/sm_timing.py and the review's fixture (informational).
    Fix round 8 (review 8 finding 9): the same cases also run in a Chromium with real scrollbars, where the final
    render built Horizontal ranked's marks twice (36 x 30 at 1279: 2,304 for 1,152) and A5 had made Vertical bridge
    build them four times (4,608)."""
    h2_cases(browser, g, '')
    real = real_scrollbars(browser)
    try:
        h2_cases(real, g, ' real scrollbars')
    finally:
        real.close()


def h2_cases(browser, g, tag):
    data = [row('step ' + str(j), 'Dock ' + str(i), 1000 + i * 11, ((j * 17 + i * 19) % 197) - 97 + i / 8) for i in range(36) for j in range(30)]
    shops = [row(f'Step {j}', f'Shop {i}', 100 + 5 * i, (j * 7 % 11) - 5) for i in range(12) for j in range(6)]
    for label, rows, size in (('36x30', data, (1280, 720)), ('12x6', shops, (640, 360)), ('12x6', shops, (300, 260))):
        for st in STYLES:
            c = Case(browser, rows, dict(sm(maxPanels=36, columns=6, style=st), sortSettings={'maxCategories': 30}), size=size)
            try:
                c.js(H2_JS)
                c.update({'width': size[0] - 1})
                made = c.js("() => { const h = window.__h2; h.fn(h.ob.takeRecords()); h.ob.disconnect(); return h.made.size; }")
                shown = c.js("() => document.querySelectorAll('g.wf-sm-mark').length")
                g.check(f'{label} {st} {size[0] - 1}x{size[1]}{tag}: marks created in the resize {made} = marks shown {shown} (one full render)',
                        shown > 0 and made == shown, (made, shown))
            finally:
                c.close()
    # Fix round 9 (Finding 9 residual): three panels x five drivers on a small card, 120 x 200 -> 119. Each candidate
    # measured inexact (the box ends inside a row) was drawn in full, thrown away by the next candidate and drawn again
    # when it won: 11b6ca1 created 63 marks for 21 (Vertical bridge, Horizontal ranked) and 45 for 15 (Bars against
    # baseline, Content padding 0), in both scrollbar modes. The kept render is put back, and a candidate the card
    # cannot hold is never drawn in full.
    from sm_ladder import ROWS as LADDER_ROWS
    for st, pad in (('baselineBars', 0), ('verticalBridge', None), ('verticalBridge', 0), ('horizontalRanked', None), ('horizontalRanked', 0)):
        o = sm(style=st)
        if pad is not None:
            o['contentPadding'] = dict.fromkeys(['top', 'left', 'right', 'bottom'], pad)
        c = Case(browser, LADDER_ROWS, o, size=(120, 200))
        try:
            c.js(H2_JS)
            c.update({'width': 119})
            made = c.js("() => { const h = window.__h2; h.fn(h.ob.takeRecords()); h.ob.disconnect(); return h.made.size; }")
            shown = c.js("() => document.querySelectorAll('g.wf-sm-mark').length")
            g.check(f'3x5 {st} padding {pad} 119x200{tag}: marks created in the resize {made} = marks shown {shown} (one full render)',
                    shown > 0 and made == shown, (made, shown))
        finally:
            c.close()


SCROLL_W_JS = """() => { const e = document.querySelector('.wf-sm-scroll'); if (!e) return null;
  const before = e.scrollLeft; e.scrollLeft = 500; const moved = e.scrollLeft; e.scrollLeft = before;
  return {cw: e.clientWidth, sw: e.scrollWidth, moved}; }"""


def h3(browser, g):
    """Fix round 7 H3 (review 7 item 3). A grid that scrolls painted a vertical scrollbar that took its width from the
    scroll box, and panels laid out at the card's width ran under it (211x154 Vertical bridge: 203 px of content in
    188; 480x350 Horizontal: 462 in 457; scrollLeft moved although overflow-x is hidden). The panels are laid out at
    the box's client width: scrollWidth <= clientWidth, scrollLeft cannot move, and every text is inside its panel.
    Review 7's failing matrix cases 1, 2, 3, 6, 10, 19, 27, 31, 34, 39, 45, 46, 47, then every style at four sizes.
    Runs in a Chromium with real scrollbars (real_scrollbars)."""
    real = real_scrollbars(browser)
    try:
        h3_cases(real, g)
    finally:
        real.close()


def h3_cases(browser, g):
    for i in (1, 2, 3, 6, 10, 19, 27, 31, 34, 39, 45, 46, 47):
        rows, o, theme, size, extra, desc = r7_case(i)
        c = Case(browser, rows, o, theme=theme, size=size, extra=extra, docmode='standards')
        try:
            r = c.js(SCROLL_W_JS)
            out = c.js(LAYOUT_JS, MIN_PLOT_H)
            probs = [q for q in out['problems'] if 'sideways' in q or 'leaves panel' in q]
            g.check(f'{desc}: content fits the box width {r} and no text leaves its panel', r is None or (r['sw'] <= r['cw'] and r['moved'] == 0) and not probs, (r, probs[:3]))
        finally:
            c.close()
    shops = [row(f'Step {j}', f'Shop {i}', 100 + 5 * i, (j * 7 % 11) - 5) for i in range(12) for j in range(6)]
    for st in STYLES:
        for size in ((211, 154), (300, 200), (480, 350), (640, 300)):
            c = Case(browser, shops, sm(style=st, maxPanels=12), size=size, docmode='standards')
            try:
                r = c.js(SCROLL_W_JS)
                g.check(f'12 shops {st} {size[0]}x{size[1]}: scrollWidth <= clientWidth {r}', r is None or (r['sw'] <= r['cw'] and r['moved'] == 0), r)
            finally:
                c.close()


PLOTS_JS = "() => document.querySelectorAll('.wf-sm-plot').length"

DASH_JS = """() => { const hits = []; let dashes = 0;
  const meet = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5;
  document.querySelectorAll('svg.wf-sm-plot').forEach(svg => {
    const ds = Array.from(svg.querySelectorAll('text.wf-sm-gap-dash'), d => [d.closest('.wf-sm-mark'), d.getBoundingClientRect()]);
    const labels = Array.from(svg.querySelectorAll('text.wf-sm-value'), t => [t.textContent, t.getBoundingClientRect()]);
    const bars = Array.from(svg.querySelectorAll('.wf-sm-bar'), e => [e.closest('.wf-sm-mark'), e.getBoundingClientRect()]);
    dashes += ds.length;
    ds.forEach(([own, b], i) => {
      ds.forEach(([_o, o], j) => { if (j > i && meet(b, o)) hits.push(['dash', 'dash']); });
      labels.forEach(([t, l]) => { if (meet(b, l)) hits.push(['dash', 'label ' + t]); });
      bars.forEach(([m, r]) => { if (m !== own && meet(b, r)) hits.push(['dash', 'bar']); });
    }); });
  return { dashes, hits }; }"""


def h4(browser, g):
    """Fix round 7 H4 (review 7 item 4). Bars against baseline, review 6's neg3 data, 480 wide: heights 350/360/375/
    390/400 drew 3/3/3/0/3 plots: at 390 the whole grid fitted at a plot too short for its bars and went compact,
    while a shorter card scrolled with every plot. A layout that scrolls with plots now beats one that fits with
    none, and growing the card never removes a plot: the reviewer's heights, then 10 px height sweeps at 420 and 560
    wide and a width sweep at 375 high (tests/sm_density.py holds the full rule). Real scrollbars, as measured."""
    real = real_scrollbars(browser)
    try:
        h4_cases(real, g)
    finally:
        real.close()


def h4_cases(browser, g):
    import sm_density
    rows, fmt = sm_density.SETS['neg3']
    def plots(size, cols=None):
        c = Case(browser, rows, sm(style='baselineBars', **({'columns': cols} if cols else {})), size=size, extra={'formats': fmt} if fmt else None)
        try:
            return c.js(PLOTS_JS)
        finally:
            c.close()
    got = [(h, plots((480, h))) for h in (350, 360, 375, 390, 400)]
    g.check(f'reviewer heights at 480 wide: plots {got} all 3', all(n == 3 for _, n in got), got)
    for label, sizes in (('height at 420', [(420, h) for h in range(300, 461, 10)]), ('height at 560', [(560, h) for h in range(300, 461, 10)]),
                         ('width at 375', [(w, 375) for w in range(380, 641, 20)])):
        got = [plots(sz) for sz in sizes]
        g.check(f'{label}: plots never fall as the card grows {got}', all(got[i + 1] >= got[i] for i in range(len(got) - 1)), list(zip(sizes, got)))
    # Where no column count scrolls (Columns 1, or 2 on a 240 px card), the column search has no scrolling
    # alternative and only the scrolling-plots retry keeps the plots: these drew 0 plots without it (measured).
    pinned = [(1, (240, 510)), (1, (240, 540)), (1, (300, 480)), (1, (480, 450)), (1, (480, 480)), (1, (640, 450)), (2, (240, 510)), (2, (240, 540))]
    got = [(cols, sz, plots(sz, cols)) for cols, sz in pinned]
    g.check(f'no scrolling column count: plots kept {[n for *_, n in got]} all 3', all(n == 3 for *_, n in got), got)
    sizes = [(480, h) for h in range(300, 631, 30)]
    got = [plots(sz, 1) for sz in sizes]
    g.check(f'Columns 1, height at 480: plots never fall as the card grows {got}', all(got[i + 1] >= got[i] for i in range(len(got) - 1)), list(zip(sizes, got)))


def h5(browser, g):
    """Fix round 7 H5 (review 7 item 5). At 90x60 and at 211x154 with 30 rows, padding 32 and 25 px type, notes,
    key and cue took the whole card: a scroll box with no height and the cue cut at the card's edge. Every
    instruction is now whole, shortened at a word or left out, and below one usable line the grid gives way to a
    single 'too small' message: never a scroller with no visible height. Review 7's cases 7, 8, 14, 21, 22, 28, 35,
    42, 43, then 90x60 / 120x80 / 160x100 at 25 px type in every style."""
    for i in (7, 8, 14, 21, 22, 28, 35, 42, 43):
        rows, o, theme, size, extra, desc = r7_case(i)
        c = Case(browser, rows, o, theme=theme, size=size, extra=extra, docmode='standards')
        try:
            sc = c.js("() => { const e = document.querySelector('.wf-sm-scroll'); return e ? e.clientHeight : null; }")
            out = c.js(LAYOUT_JS, MIN_PLOT_H)
            probs = [q for q in out['problems'] if q.startswith(('G0', 'W3', 'N9'))]
            g.check(f'{desc}: scroll box {sc} px is absent or holds a line; nothing cut', (sc is None or sc >= 8) and not probs, (sc, probs[:3]))
        finally:
            c.close()
    rows = r7_rows(7, 7)
    for st in STYLES:
        for size in ((90, 60), (120, 80), (160, 100)):
            o = dict(sm(style=st, maxPanels=36), labelSettings={'fontSize': 25}, axisSettings={'axisLabelFontSize': 25})
            c = Case(browser, rows, o, size=size, docmode='standards')
            try:
                sc = c.js("() => { const e = document.querySelector('.wf-sm-scroll'); return e ? e.clientHeight : null; }")
                out = c.js(LAYOUT_JS, MIN_PLOT_H)
                probs = [q for q in out['problems'] if q.startswith(('G0', 'W3'))]
                g.check(f'7x7 {st} {size[0]}x{size[1]} 25 px: scroll box {sc} absent or usable, nothing cut', (sc is None or sc >= 8) and not probs, (sc, probs[:3]))
            finally:
                c.close()


def h6(browser, g):
    """Fix round 7 H6 (review 7 item 6). Bars against baseline value labels crossed another mark's bar ('300%
    (partial)' at 1280x720 with 40 px type; '$3 (partial)' at 650x420; '813% (partial)' at 1024x560) and blank-step
    dashes overlapped each other (480x375, 36 panels). A label that meets another bar moves past it inside the plot or
    is dropped; a dash gives way to a label, another mark's bar and a dash already drawn. Review 7's cases 3, 18, 27,
    33, 39, then 16-40 px type over the two-panel data in three sizes."""
    for i in (3, 18, 27, 33, 39):
        rows, o, theme, size, extra, desc = r7_case(i)
        r7_layout(browser, g, desc, rows, o, theme, size, extra, want=['label crosses a bar', 'overlap', 'leaves panel'])
    # Blank-step dashes (text.wf-sm-gap-dash) are not in the text overlap check: a dash must not meet another dash,
    # a value label or another mark's bar (positive area). Review 7's 480x375 36-panel case, then 36 panels with
    # blank steps in three styles at three sizes.
    for i in (3,):
        rows, o, theme, size, extra, desc = r7_case(i)
        c = Case(browser, rows, o, theme=theme, size=size, extra=extra, docmode='standards')
        try:
            r = c.js(DASH_JS)
            g.check(f'{desc}: {r["dashes"]} dashes meet no dash, label or other bar', r['dashes'] > 0 and not r['hits'], r['hits'][:4])
        finally:
            c.close()
    for st in STYLES:
        for size in ((480, 375), (640, 420), (1024, 560)):
            o = dict(sm(style=st, maxPanels=36, columns=6), sortSettings={'maxCategories': 30})
            c = Case(browser, r7_rows(36, 30), o, theme='light', size=size, extra={'formats': {'variance': '$#,0.00'}}, docmode='standards')
            try:
                r = c.js(DASH_JS)
                g.check(f'36x30 {st} {size[0]}x{size[1]}: {r["dashes"]} dashes meet no dash, label or other bar', not r['hits'], r['hits'][:4])
            finally:
                c.close()
    for font in (16, 25, 40):
        for size in ((650, 420), (1024, 560), (1280, 720)):
            o = dict(sm(style='baselineBars', maxPanels=36), labelSettings={'fontSize': font}, sortSettings={'maxCategories': 30})
            r7_layout(browser, g, f'2x30 baseline {size[0]}x{size[1]} font {font}', r7_rows(2, 30), o, 'light', size,
                      {'formats': {'variance': '0.00%'}}, want=['label crosses a bar', 'overlap'])


def h8(browser, g):
    """Fix round 7 H8 (review 7 item 8). Deltas 5e-324 and -1e-323 threw 'RangeError: Invalid array length' in the
    gridline ticks: no marks and no render-finished event. Any finite input draws (or states) and the event always
    fires: the reviewer's input in every style, then subnormal spans beside normal panels, shared and own scales."""
    cases = [('reviewer', [row(f'Leg {j}', 'Dock', 0, v) for j, v in enumerate([5e-324, -1e-323])], {}),
             ('mixed', [row(f'Leg {j}', p, o, v) for p, o, vs in (('Tiny', 0, [5e-324, -1e-323, 2e-323]), ('Real', 100, [3, -2, 1]))
                        for j, v in enumerate(vs)], {}),
             ('own scales', [row(f'Leg {j}', p, o, v) for p, o, vs in (('Tiny', 1e-320, [5e-324, -1e-323]), ('Edge', -5e-324, [5e-324, 5e-324]))
                             for j, v in enumerate(vs)], {'independentScales': True})]
    for label, rows, kw in cases:
        for st in STYLES:
            c = Case(browser, rows, sm(style=st, **kw), size=(900, 500), extra={'formats': {'variance': '$#,0.00'}})
            try:
                rc = c.receipts(); n = len(c.marks()); stated = 'too small to show at this precision' in c.text()
                g.check(f'{label} {st}: marks {n} (or the precision state: {stated}), started {rc["started"]} = finished {rc["finished"]}, failed {rc["failed"]}, page errors {len(c.errors)}',
                        (n > 0 or stated) and rc['started'] == rc['finished'] and not rc['failed'] and not c.errors, (rc['failed'], c.errors[:2]))
            finally:
                c.close()


ALL_TEXT_JS = """() => { const r = document.querySelector('.wf-sm'); if (!r) return '';
  return [r.textContent].concat(Array.from(r.querySelectorAll('[aria-label],[title]'), e => (e.getAttribute('aria-label') || '') + ' ' + (e.getAttribute('title') || ''))).join(' | '); }"""


def h9(browser, g):
    """Fix round 7 H9 (review 7 item 9). Deltas +1e308 and -1e308 under '0.00%' read 'Infinity%' (the product
    n x 100 overflowed in the shared formatter). The visual's own percent path prints the whole digits: no
    'Infinity' or '∞' in any text, accessible name or tooltip, three styles, then three more percent formats."""
    # Fix round 8 (review 8 finding 3): multi-section percent formats read "+Infinity%" at +-1e308 (the section was
    # chosen after the x100 overflowed). Extended to +-1e300 and to two-section formats in all three styles; the
    # negative section's parentheses must reach the text.
    # The negative section's literal ("!") prints since shared round 3 (983c887).
    for fmt in ('0.00%', '0%', '#,0.0%', '0.00% "FY25"', '0.00%;(0.00%)', '#,0.0%;-#,0.0%"!"'):
        rows = [row(f'Leg {j}', 'Dock', 0, v) for j, v in enumerate([1e308, -1e308, 1e300, -1e300])]
        if ';' in fmt:
            c = Case(browser, rows, sm(), size=(1100, 620), extra={'formats': {'variance': fmt}})
            try:
                aria = ' | '.join(m['aria'] or '' for m in c.marks())
                mark = '(1000' if fmt.startswith('0.00%;') else '%!'
                g.check(f'{fmt}: the negative section ("{mark}") prints for -1e308 and -1e300', aria.count(mark) >= 2 and 'Infinity' not in aria and '∞' not in aria, aria[:300])
            finally:
                c.close()
        for st in STYLES if fmt in ('0.00%', '0.00%;(0.00%)') else ('verticalBridge',):
            c = Case(browser, rows, sm(style=st), size=(1100, 620), extra={'formats': {'variance': fmt}})
            try:
                text = c.js(ALL_TEXT_JS)
                tips = [c.js(R1_SHOW_JS, [i, 'focus']) for i in range(min(3, len(c.marks())))]
                blob = text + json.dumps(tips)
                g.check(f'{fmt} {st}: no Infinity or ∞ in text, names or tooltips', 'Infinity' not in blob and '∞' not in blob,
                        [t for t in blob.split(' | ') if 'Infinity' in t or '∞' in t][:3])
            finally:
                c.close()


def h10(browser, g):
    """Fix round 7 H10 (review 7 item 10). Numeric 7, text '7' and a text '7 (text) (1)' shared the caption
    '7 (text) (1)', and an empty-string panel had no caption. Captions (title and group name) are unique and never
    empty: the reviewer's names, then blanks, spaces and names that look like generated ones."""
    for label, names in (('reviewer', [7, '7', '7 (text)', '7 (text) (1)', '', None, '(Blank)']),
                         ('lookalikes', ['', ' ', None, '(Blank)', '(Empty text)', '(Empty text) (1)', 0, '0', False, 'false'])):
        rows = [row('Fees', n, 100, i + 1) for i, n in enumerate(names)]
        c = Case(browser, rows, sm(maxPanels=12), size=(1280, 720))
        try:
            caps = c.js("() => Array.from(document.querySelectorAll('.wf-sm-panel'), p => [(p.querySelector('.wf-sm-title') || {}).textContent || '', p.getAttribute('aria-label') || ''])")
            titles = [t for t, _ in caps]
            g.check(f'{label}: {len(caps)} panels, titles unique and non-empty {titles}',
                    len(caps) == len(names) and all(t.strip() for t in titles) and len(set(titles)) == len(titles), caps)
            g.check(f'{label}: group names unique', len({a for _, a in caps}) == len(caps), caps)
        finally:
            c.close()
    # Fix round 8 (review 8 finding 4): names that READ alike (NFC: precomposed "Café" and "Cafe" + U+0301) or show
    # nothing (zero-width U+200B, U+FEFF, spaces) collided or announced "Panel: , ...". Panels and drivers: every
    # caption is visually non-empty and unique as it reads (NFC, invisible characters removed), while each raw value
    # keeps its own panel / step (identity is not merged).
    import unicodedata
    reads = lambda s: re.sub('[​-‏⁠-⁤﻿­᠎͏]', '', unicodedata.normalize('NFC', s))
    names = ['Café', 'Café', '​', '', '  ', '﻿​', 'North']
    rows = [row('Fees', n, 100, i + 1) for i, n in enumerate(names)]
    c = Case(browser, rows, sm(maxPanels=12), size=(1280, 720))
    try:
        titles = c.js("() => Array.from(document.querySelectorAll('.wf-sm-panel'), p => (p.querySelector('.wf-sm-title') || {}).textContent || '')")
        rd = [reads(t).strip() for t in titles]
        g.check(f'NFC / invisible panels: {len(titles)} panels kept apart, captions visible and unique as read {titles}',
                len(titles) == len(names) and all(rd) and len(set(rd)) == len(rd), titles)
    finally:
        c.close()
    drv = ['Café', 'Café', '​', '', '  ', 'Tax']
    rows = [row(n, 'P', 100, i + 1) for i, n in enumerate(drv)]
    for st in STYLES:
        c = Case(browser, rows, sm(style=st, maxPanels=12), size=(1280, 720))
        try:
            steps = [h12_items(m['aria']) for m in c.marks() if m['kind'] not in ('start', 'end')]
            caps = [it[1][0] for it in steps if len(it) > 1]
            rd = [reads(x).strip() for x in caps]
            tips = c.js(H13_TIPS_JS)
            tip_caps = [items[1][0] for _, items in tips if items and len(items) > 1 and items[1][0] not in ('Forecast', 'Actual')]
            g.check(f'NFC / invisible drivers {st}: {len(caps)} step captions visible and unique as read {caps}',
                    len(caps) == len(drv) and all(rd) and len(set(rd)) == len(rd), caps)
            g.check(f'NFC / invisible drivers {st}: focus tooltips name the steps as the accessible names do',
                    sorted(set(tip_caps)) == sorted(set(caps)), (tip_caps, caps))
        finally:
            c.close()


def h11(browser, g):
    """Fix round 7 H11 (review 7 item 11, Low). Under '0.00% "FY25"' the quoted suffix was lost from labels whose
    number rounds to nonzero ('+0.01%' with no FY25; the nonzero test read the literal's digits). The literal is kept
    in labels, accessible names and tooltips, three styles, then two more quoted-literal formats."""
    for fmt, lit in (('0.00% "FY25"', 'FY25'), ('0.0% "pts"', 'pts'), ('"Q" 0.00%', 'Q')):
        rows = [row(f'Leg {j}', 'Dock', 0, v) for j, v in enumerate([.00008, -.00009, .0123, .000001])]
        for st in STYLES if lit == 'FY25' else ('verticalBridge',):
            c = Case(browser, rows, sm(style=st), size=(1100, 620), extra={'formats': {'variance': fmt}})
            try:
                vals = c.js("() => Array.from(document.querySelectorAll('.wf-sm text.wf-sm-value'), t => t.textContent)")
                aria = [m['aria'] for m in c.marks() if m['aria']]
                pct = [v for v in vals if '%' in v]
                g.check(f'{fmt} {st}: every percent label keeps "{lit}" {pct}', pct and all(lit in v for v in pct), vals)
                g.check(f'{fmt} {st}: accessible names keep "{lit}"', aria and all(lit in a for a in aria if '%' in a), aria[:3])
                # The literal's digits ("25" of FY25) are not the number's: a step that prints zero carries no sign.
                zero = [v for v in pct if re.search(r'\+\s*0(?:[.,]0+)?\s*%', v)]
                g.check(f'{fmt} {st}: a step that prints zero carries no "+" {zero}', not zero, pct)
            finally:
                c.close()
    # Fix round 8 (review 8 finding 8, Low): the exponent fallback (a nonzero no precision can show) dropped the
    # format's affixes: `0.00% "FY25"` at 1e-190 read "1e-188%" without FY25, the currency subnormal "-5e-324" without
    # "$". The section's own text is kept around the exponent digits, x100 only for an unquoted percent.
    for fmt, v, want in (('0.00% "FY25"', 1e-190, ['1e-188%', 'FY25']), ('$#,0.00', -5e-324, ['-$5e-324']),
                         ('#,0.00;(#,0.00)', -5e-324, ['(5e-324)']), ('0.00"%"', 1e-200, ['1e-200%']),
                         ('"EUR "0.00', 3e-310, ['EUR 3e-310']), ('#,0.00;-0.00%', -1e-200, ['-1e-198%'])):
        rows = [row('Leg 0', 'Dock', 0, v), row('Leg 1', 'Dock', 0, 1)]
        for st in STYLES:
            c = Case(browser, rows, sm(style=st), size=(1100, 620), extra={'formats': {'variance': fmt}})
            try:
                aria = [m['aria'] for m in c.marks() if m['aria'] and 'Leg 0' in m['aria']]
                tips = c.js(H13_TIPS_JS)
                tip = [json.dumps(items) for _, items in tips if items and any(k == 'Leg 0' for k, _ in items)]
                blob = ' '.join(aria + tip)
                g.check(f'{fmt} {v} {st}: the exponent form keeps its affixes {want}', aria and tip and all(w in blob for w in want), blob[:240])
            finally:
                c.close()


# ---- Fix round 8 (review 8) -----------------------------------------------------------------------------------------

H12_JS = """([sets]) => { const out = []; for (const rows of sets) { VW.updateVisual('host', {rows});
  const m = VW.instances.host.visual.smModel; const o = m && m.panels.find(p => p.isOther);
  const marks = Array.from(document.querySelectorAll('.wf-sm-mark')).filter(e => e.__data__ && e.__data__.panel && e.__data__.panel.isOther)
    .map((e, i) => { const d = e.__data__; return {kind: d.step ? d.step.kind : d.level ? 'level' : 'panel',
      idx: d.step ? o.bridge.indexOf(d.step) : d.level ? o.levels.indexOf(d.level) : -1, aria: e.getAttribute('aria-label')}; });
  out.push({o: o ? {status: o.status, opening: o.opening, closing: o.closing, net: o.net,
    bridge: o.bridge.map(b => [b.kind, b.value, b.cumEnd]), levels: o.levels.map(l => l.level)} : null, marks}); }
  return JSON.stringify(out); }"""
H12_TIP_JS = """() => { const r = VW.instances.host.receipts; const out = [];
  document.querySelectorAll('.wf-sm-mark').forEach(e => { const d = e.__data__; if (!d || !d.panel || !d.panel.isOther) return;
    const n = r.tooltipShows.length; e.focus(); const s = r.tooltipShows.slice(n); e.blur();
    out.push({aria: e.getAttribute('aria-label'), items: s.length ? s[s.length - 1].items : null}); });
  return JSON.stringify(out); }"""


def h12_number(text):
    """'$1,234.00' / '-$3.00' / '+$2.00' / '($3.00)' -> Fraction, or None when the text is not a plain number."""
    t = text.strip().replace(',', '').replace('$', '').replace(' (partial)', '')
    neg = t.startswith('(') and t.endswith(')')
    t = t.strip('()')
    try:
        v = Fraction(t)
    except (ValueError, ZeroDivisionError):
        return None
    return -v if neg else v


def h12_items(aria):
    """'Panel: Other (2), Reset: +$1.00, Running Total: $1.00' -> [(key, value-text)] (', ' separates items; the
    digits' own commas carry no space)."""
    out = []
    for part in (aria or '').split(', '):
        if ': ' in part:
            k, v = part.split(': ', 1)
            out.append((k, v))
    return out


def h12_sets(seed, count):
    """Seeded cancellation data for a summed Other panel: Lead (kept) plus 2 to 6 combined panels over the same two to
    four steps. Openings and deltas mix +-2^53..2^60 with small integers, so float sums of a step or an opening lose
    the small part while the exact balance is a small integer."""
    import random
    rnd = random.Random(seed)
    sets = []
    for _ in range(count):
        cats = ['Reset', 'Fee', 'Tax', 'Adj'][:rnd.randint(2, 4)]
        big = lambda: rnd.choice([1, -1]) * 2.0 ** rnd.randint(53, 60)
        small = lambda: float(rnd.randint(-9, 9))
        pick = lambda: big() if rnd.random() < 0.45 else small()
        panels = [('Lead', 0.0, [2.0 ** 57] + [0.0] * (len(cats) - 1))]
        for i in range(rnd.randint(2, 6)):
            panels.append((f'P{i}', pick(), [pick() for _ in cats]))
        sets.append([row(c, p, o, d) for p, o, ds in panels for c, d in zip(cats, ds)])
    return sets


def h12_check(other_ref, got, style, seen=None, defer=None):
    """The summed Other panel the visual built and announced vs the exact reference: every running total (bridge
    cumEnd, baseline level), the closing, and every number in its accessible names, each the exact value rounded
    once. Returns a list of mismatches."""
    bad = []
    o = got['o']
    if other_ref is None or other_ref.get('status') != 'ok' or o is None or o['status'] != 'ok':
        if (other_ref or {}).get('status', 'ok') != (o or {}).get('status', 'ok'):
            bad.append(('status', (other_ref or {}).get('status'), (o or {}).get('status')))
        return bad
    f = float
    exact_br = other_ref['bridge']          # (kind, value, cumStart, cumEnd, row)
    exact_lv = other_ref['levels']
    if f(o['closing']) != f(other_ref['closing']):
        bad.append(('closing', f(o['closing']), f(other_ref['closing'])))
    for i, b in enumerate(o['bridge']):
        if i < len(exact_br) and b[0] not in ('gap',) and f(b[2]) != f(exact_br[i][3]):
            bad.append(('cumEnd', i, b[0], f(b[2]), f(exact_br[i][3])))
    for i, lv in enumerate(o['levels']):
        if lv is not None and i < len(exact_lv) and exact_lv[i] is not None and f(lv) != f(exact_lv[i]):
            bad.append(('level', i, f(lv), f(exact_lv[i])))
    # Announced numbers: a running total, an Actual / Closing, a baseline level, each against the exact value.
    for m in got['marks']:
        items = dict(h12_items(m['aria']))
        want = []
        if m['kind'] == 'level' and m['idx'] >= 0 and exact_lv[m['idx']] is not None:
            name = [k for k in items if k not in ('Panel', 'Change')]
            if name:
                want.append((name[0], exact_lv[m['idx']]))
        elif m['kind'] in ('positive', 'negative', 'zero', 'other') and m['idx'] >= 0:
            want.append(('Running Total', exact_br[m['idx']][3]))
        elif m['kind'] == 'end':
            want.append(('Actual', other_ref['closing']))
        elif m['kind'] == 'panel':
            want.append(('Closing', other_ref['closing']))
        for k, exact in want:
            if k not in items:
                continue
            v = h12_number(items[k])
            if seen is not None:
                seen.append(k)
            if v is None or f(v) != f(exact):
                # Fix round 8 (Step S, shared fa1de0ba): Power BI prints at most 17 significant digits, so a total
                # past 2^53 is announced as Microsoft prints the exact value (-$144,115,188,075,855,900.00 for
                # -144115188075855872), which no longer parses back to the double. Such a text is checked against
                # the shared formatter's text for the exact value (h12_resolve); `defer` None keeps the strict test.
                if defer is not None and v is not None:
                    defer.append((items[k].replace(' (partial)', ''), f(exact), ('aria', style, m['kind'], k, items[k], f(exact))))
                else:
                    bad.append(('aria', style, m['kind'], k, items[k], f(exact)))
    return bad


def h12_resolve(defer, fmt='$#,0.00'):
    """Deferred announced totals (text, exact double, report): wrong unless the text is exactly what the shared
    formatModelNumber prints for the exact value (tests/nf_rows.cjs --format, one node run)."""
    if not defer:
        return []
    import subprocess
    texts = json.loads(subprocess.run(['node', str(Path(__file__).resolve().parent / 'nf_rows.cjs'), '--format'],
                                      input=json.dumps([[x, fmt] for _, x, _ in defer]), capture_output=True, text=True, check=True).stdout)
    return [rep for (text, _, rep), want in zip(defer, texts) if text != want]


def h12_other(data, st):
    """The exact summed Other for these rows. Horizontal ranked chooses its kept panels by the net change it
    displays: the visual ranks panels by each net rounded once to a double, ties broken by the first delivered row
    (orderPanels, the documented rule), so two nets that read the same value keep data order even where their exact
    sums differ below one unit in the last place (+2^60 + 3 against +2^60 + 5). The reference picks the same panels
    for that style; the Other built from them is still checked exactly. Measured at fix round 8: ranking by the
    exact fraction moved the kept panel in 53 of the 3,000 seeded sets, none of them a running-total defect."""
    if st != 'horizontalRanked':
        return ref.multiples(data, sort='data', max_panels=2, overflow='sumOther', style=st)['other']
    orig = ref.order
    ref.order = lambda ps, sort: sorted(ps, key=lambda p: (p['status'] != 'ok', -float(p['net']) if p['status'] == 'ok' else 0, p['first'])) \
        if sort == 'netChange' else orig(ps, sort)
    try:
        return ref.multiples(data, sort='data', max_panels=2, overflow='sumOther', style=st)['other']
    finally:
        ref.order = orig


# Microsoft's formatter (powerbi-visuals-utils-formattingutils 6.1.2, valueFormatter.format, culture en-US), run
# 2026-11-20 on values (2, -1, 0, 0.046, 1234.5); recorded outputs, as in _shared/tests/numberFormat.scale.cjs. RAISED:
# the same format at two places for 0.046 (a nonzero that prints zero is raised until a digit shows, fix round 6).
H13_FORMATS = [
    ('0.0"%"', ['2.0%', '-1.0%', '0.0%', '0.0%', '1234.5%'], '0.05%'),
    ('0.0\\%', ['2.0%', '-1.0%', '0.0%', '0.0%', '1234.5%'], '0.05%'),
    ('0.0 "% of plan"', ['2.0 % of plan', '-1.0 % of plan', '0.0 % of plan', '0.0 % of plan', '1234.5 % of plan'], '0.05 % of plan'),
    ('"%" 0.0', ['% 2.0', '-% 1.0', '% 0.0', '% 0.0', '% 1234.5'], '% 0.05'),
    ('0.0%', ['200.0%', '-100.0%', '0.0%', '4.6%', '123450.0%'], None),
    ('0.0% "FY25"', ['200.0% FY25', '-100.0% FY25', '0.0% FY25', '4.6% FY25', '123450.0% FY25'], None),
    ('0.0"%"%', ['200.0%%', '-100.0%%', '0.0%%', '4.6%%', '123450.0%%'], None),
    ('#,0.0"%";(#,0.0"%")', ['2.0%', '(1.0%)', '0.0%', '0.0%', '1,234.5%'], '0.05%'),
    # Negative sections with literal text (shared round 3, home bd06a5db, copied in 983c887).
    ('#,0.0%;-#,0.0%"!"', ['200.0%', '-100.0%!', '0.0%', '4.6%', '123,450.0%'], None),
    ('0.0;(0.0)"!"', ['2.0', '(1.0)!', '0.0', '0.0', '1234.5'], '0.05'),
    ('$0.0;"minus "$0.0', ['$2.0', 'minus $1.0', '$0.0', '$0.0', '$1234.5'], '$0.05'),
]
H13_VALUES = [2, -1, 0, 0.046, 1234.5]
H13_PANEL_TEXT_JS = """() => Array.from(document.querySelectorAll('.wf-sm-panel')).map(p => ({
  title: (p.querySelector('.wf-sm-title') || {}).textContent || '', aria: p.getAttribute('aria-label') || '',
  values: Array.from(p.querySelectorAll('text.wf-sm-value'), t => t.textContent),
  subs: Array.from(p.querySelectorAll('.wf-sm-sub, .wf-sm-net'), t => t.textContent),
  marks: Array.from(p.querySelectorAll('.wf-sm-mark'), e => e.getAttribute('aria-label') || '') }))"""
H13_TIPS_JS = """() => { const r = VW.instances.host.receipts; return Array.from(document.querySelectorAll('.wf-sm-mark'), e => {
  const n = r.tooltipShows.length; e.focus(); const s = r.tooltipShows.slice(n); e.blur();
  return [e.closest('.wf-sm-panel').querySelector('.wf-sm-title').textContent, s.length ? s[s.length - 1].items : null]; }); }"""
H13_SINGLE_JS = """() => ({ ticks: Array.from(document.querySelectorAll('.chart-area text.y-tick'), t => t.textContent),
  labels: Array.from(document.querySelectorAll('.wf-bar text.bar-label'), t => t.textContent),
  aria: Array.from(document.querySelectorAll('.chart-area [aria-label]'), e => e.getAttribute('aria-label')) })"""


def h13(browser, g):
    """Fix round 8 H13 (review 8 finding 2, High). A quoted or escaped percent multiplied by 100: under `0.0"%"` the
    value 2 printed "200.0%" (the local test was `indexOf("%")`). Eight formats x five values through every print path,
    each against Microsoft's recorded output: direct calls (the single chart's formatMeasure and Small multiples'
    smFmt), the single chart rendered (data labels and axis ticks), and each Small multiples style rendered (value
    labels, header sub-lines, accessible names, focus tooltips). Display units None and the format's own one place,
    so the label settings do not re-precision. Since the eaaa4f22 copy (separators follow the pattern) there is no
    grouping exception: every output equals Microsoft's text exactly."""
    c = Case(browser, [row('Leg', 'A', 0, 1)], sm(), size=(1100, 620))
    try:
        res = c.js("""([fmts, values]) => { const v = VW.instances.host.visual; const saved = v.modelFormat; const out = [];
            for (const f of fmts) { v.modelFormat = f; out.push(values.map(x => [v.formatMeasure(x, 'none', 1), v.smFmt(x, 'none', 1)])); }
            v.modelFormat = saved; return out; }""", [[f for f, _, _ in H13_FORMATS], H13_VALUES])
        bad = []
        for (fmt, want, _), got in zip(H13_FORMATS, res):
            for w, (single, small) in zip(want, got):
                for path, s in (('single', single), ('small multiples', small)):
                    if s != w:
                        bad.append((fmt, path, w, s))
        g.check(f'direct: {len(H13_FORMATS) * len(H13_VALUES) * 2} single-chart and small-multiples outputs equal the oracle', not bad, bad[:6])
    finally:
        c.close()
    # Rendered: one panel per value (opening 0, one step), so every number a panel prints is O(0), O(v) or +O(v).
    for st in STYLES:
        for fmt, want, raised in H13_FORMATS:
            rows = [row('Leg', name, 0, v) for name, v in zip('ABCDE', H13_VALUES)]
            o = dict(sm(style=st, maxPanels=12, columns=5), labelSettings={'displayUnits': 'none', 'decimalPlaces': 1})
            c = Case(browser, rows, o, size=(1280, 720), extra={'formats': {'variance': fmt, 'start': fmt}})
            try:
                panels = {p['title']: p for p in c.js(H13_PANEL_TEXT_JS)}
                tips = c.js(H13_TIPS_JS)
                bad, seen = [], 0
                for name, v, w in zip('ABCDE', H13_VALUES, want):
                    ok = {want[2], w, '+' + w} | ({raised, '+' + raised} if raised and v == 0.046 else set())
                    p = panels.get(name)
                    if p is None:
                        bad.append((name, 'no panel')); continue
                    texts = [('label', t) for t in p['values']]
                    for a in p['marks']:
                        texts += [('aria', val.replace(' (partial)', '')) for k, val in h12_items(a) if k != 'Panel']
                    for title, items in tips:
                        if title == name and items:
                            texts += [('tooltip', val) for k, val in items if k != 'Panel']
                    for kind, t in texts:
                        seen += 1
                        if t not in ok:
                            bad.append((name, kind, t, sorted(ok)))
                    # Header sub-lines carry the closing (and net): the oracle's text, never the x100 reading.
                    sub = ' '.join(p['subs'])
                    if v != 0 and w not in sub:
                        bad.append((name, 'sub-line', sub, w))
                g.check(f'{st} {fmt}: {seen} labels, accessible-name and tooltip values equal the oracle; sub-lines state it', seen >= 15 and not bad, bad[:4])
            finally:
                c.close()
    # Single chart (no Panel field: the single chart, byte-identical to the toggle off per fix round 2): data labels,
    # accessible names and axis ticks, one value at a time. A tick is a round value inside the data's span, so its
    # number may not exceed the span (x100 where the format holds an unquoted percent): a x100 reading is 100 times out.
    for fmt, want, raised in H13_FORMATS:
        o = {'labelSettings': {'displayUnits': 'none', 'decimalPlaces': 1}}
        c = Case(browser, [{'category': 'Leg', 'start': 0, 'variance': H13_VALUES[0]}], o, size=(900, 500), extra={'formats': {'variance': fmt, 'start': fmt}})
        try:
            bad, n, ticks = [], 0, 0
            pct = 100 if re.sub(r'"[^"]*"|\\.', '', fmt.split(';')[0]).count('%') else 1
            for v, w in zip(H13_VALUES, want):
                c.update({'rows': [{'category': 'Leg', 'start': 0, 'variance': v}]})
                r = c.js(H13_SINGLE_JS)
                ok = {want[2], w, '+' + w} | ({raised, '+' + raised} if raised and v == 0.046 else set())
                for kind, t in [('label', x) for x in r['labels']] + [('aria', a.split(': ', 1)[1]) for a in r['aria'] if ': ' in a]:
                    n += 1
                    if t not in ok:
                        bad.append((v, kind, t, sorted(ok)))
                for t in r['ticks']:
                    ticks += 1
                    m = re.search(r'-?[0-9][0-9,]*(?:\.[0-9]+)?', t)
                    if not m or abs(float(m.group(0).replace(',', ''))) > max(abs(v), 1) * pct * 1.25 + 1e-9:
                        bad.append((v, 'tick', t))
            g.check(f'single chart {fmt}: {n} data labels and accessible names equal the oracle; {ticks} axis ticks inside the span', n >= 15 and ticks >= 5 and not bad, bad[:4])
        finally:
            c.close()


def h12(browser, g):
    """Fix round 8 H12 (review 8 finding 1, High). A summed Other panel's running totals were float sums of the
    per-step sums: Lead opens 0 with Reset/Fee [2^57, 0], North opens 2^54 with [-2^54, 0], West opens 1 with
    [0, 2]; Other = North + West reads Reset $0, then $3 (exact: 1, then 3). The reviewer's case and its mirrored
    twin in all three styles (model, accessible names, focus tooltips), then 3,000 seeded cancellation sequences
    over 2 to 6 combined panels, each in all three styles, every prefix, level and closing (model and announced)
    against tests/sm_reference.py's exact sum_other."""
    fmt = {'formats': {'variance': '$#,0.00', 'start': '$#,0.00'}}
    review = [row('Reset', 'Lead', 0, 2. ** 57), row('Fee', 'Lead', 0, 0.0), row('Reset', 'North', 2. ** 54, -2. ** 54),
              row('Fee', 'North', 2. ** 54, 0.0), row('Reset', 'West', 1, 0.0), row('Fee', 'West', 1, 2.0)]
    mirror = [dict(r, start=-r['start'], variance=-r['variance']) for r in review]
    # Display units None and two places: every announced number is the exact value's own digits (Auto printed "B").
    obj = lambda st: dict(sm(style=st, maxPanels=2, panelOverflow='sumOther'), labelSettings={'displayUnits': 'none', 'decimalPlaces': 2})
    for label, data in (('review', review), ('mirrored', mirror)):
        for st in STYLES:
            exp = h12_other(data, st)
            c = Case(browser, data, obj(st), size=(1100, 620), extra=fmt)
            try:
                got = json.loads(c.js(H12_JS, [[data]]))[0]
                seen, defer = [], []
                bad = h12_check(exp, got, st, seen, defer)
                bad += h12_resolve(defer)
                # Bars against baseline draws this panel compact (its levels cannot make a 16 px bar beside the 2^54
                # opening): no mark announces a level there, and the model levels are what is checked.
                g.check(f'{label} {st}: Other running totals, levels, closing and {len(seen)} announced totals exact', not bad and (len(seen) >= 3 or st == 'baselineBars'), bad[:3])
                tips = json.loads(c.js(H12_TIP_JS))
                tbad = [(t['aria'], t['items']) for t in tips if t['items'] is None
                        or ', '.join(f'{k}: {v}' for k, v in t['items']) != t['aria']]
                g.check(f'{label} {st}: {len(tips)} focus tooltips state what the accessible names state', not tbad and (tips or st == 'baselineBars'), tbad[:2])
            finally:
                c.close()
    total, wrong = 0, {}
    for st in STYLES:
        sets = h12_sets(20261120, 3000)
        c = Case(browser, sets[0], obj(st), size=(1100, 620), extra=fmt)
        try:
            bad_here, seen, defer, deferred = [], [], [], 0
            for lo in range(0, len(sets), 100):
                chunk = sets[lo:lo + 100]
                outs = json.loads(c.js(H12_JS, [chunk]))
                for data, got in zip(chunk, outs):
                    exp = h12_other(data, st)
                    b = h12_check(exp, got, st, seen, defer)
                    total += 1
                    if b:
                        bad_here.append(b[0])
            deferred = len(defer)
            bad_here += h12_resolve(defer)
            wrong[st] = bad_here
            # Focus tooltips on a sample: they state exactly what the accessible names state (checked above).
            tips_n, tbad = 0, []
            for data in sets[:30]:
                c.js(H12_JS, [[data]])
                for t in json.loads(c.js(H12_TIP_JS)):
                    tips_n += 1
                    if t['items'] is None or ', '.join(f'{k}: {v}' for k, v in t['items']) != t['aria']:
                        tbad.append((t['aria'], t['items']))
            g.check(f'{st}: 30 seeded sets, {tips_n} Other focus tooltips equal the accessible names', tips_n and not tbad, tbad[:2])
            g.check(f'{st}: 3000 seeded summed-Other sequences, every prefix, level, closing and announced total exact '
                    f'({len(bad_here)} wrong, {len(seen)} announced totals read, {deferred} past 17 digits checked against the shared formatter)', not bad_here and len(seen) >= 3000, bad_here[:2])
        finally:
            c.close()
    print(f'  H12 seeded: {total} panel renders, wrong per style ' + ', '.join(f'{k} {len(v)}' for k, v in wrong.items()))



H14_JS = r"""() => { const host = document.getElementById('host'); const svg = host.querySelector('svg.variance-waterfall');
  const bg = svg && svg.querySelector('rect.wf-background'); const vis = el => { const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect(); return cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0 && r.width > 0 && r.height > 0; };
  const fillOf = el => el.getAttribute('fill') || getComputedStyle(el).fill;
  // A text's backdrop: the first filled shape under its centre other than the card background (a label drawn inside
  // a bar is read against the bar), else the card.
  // (geometric, not elementsFromPoint: bars and backings are pointer-events none, so hit testing skips them).
  const shapes = Array.from(host.querySelectorAll('svg rect, svg path')).filter(e => !e.matches('rect.wf-background, rect.wf-border') && vis(e));
  const under = t => { const r = t.getBoundingClientRect(); const cx = r.x + r.width / 2, cy = r.y + r.height / 2; let hit = null;
    for (const e of shapes) { const b = e.getBoundingClientRect(); if (cx < b.left || cx > b.right || cy < b.top || cy > b.bottom) continue;
      const f = fillOf(e); const op = +getComputedStyle(e).fillOpacity * +getComputedStyle(e).opacity;
      if (f && f !== 'none' && f !== 'transparent' && !/^url/.test(f) && !/rgba\([^)]*,\s*0\)$/.test(f) && op > 0) hit = f; }
    return hit; };
  const texts = Array.from(host.querySelectorAll('svg text')).filter(t => (t.textContent || '').trim() && vis(t)).map(t => [t.getAttribute('class') || 'text', fillOf(t), under(t)]);
  const marks = Array.from(host.querySelectorAll('.wf-bar rect, .wf-sm-mark rect, rect.wf-sm-mark')).filter(vis).map(r => [r.getAttribute('class') || 'rect', fillOf(r)]);
  return {bg: bg ? bg.getAttribute('fill') : null, page: getComputedStyle(document.body).backgroundColor, texts, marks}; }"""


def h14_rgba(c):
    """'#rgb', '#rrggbb', 'rgb()' or 'rgba()' as (r, g, b, a); None for none/url()/unknown."""
    c = (c or '').strip()
    m = re.fullmatch(r'#([0-9a-fA-F]{3})', c)
    if m:
        return tuple(int(x * 2, 16) for x in m.group(1)) + (1.0,)
    m = re.fullmatch(r'#([0-9a-fA-F]{6})', c)
    if m:
        return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) + (1.0,)
    m = re.fullmatch(r'rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)', c)
    if m:
        return (float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)) if m.group(4) else 1.0)
    return None


def h14_over(top, under):
    a = top[3]
    return tuple(top[i] * a + under[i] * (1 - a) for i in range(3)) + (1.0,)


def h14_contrast(x, y):
    def lum(c):
        ch = [v / 255 for v in c[:3]]
        ch = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
    a, b = sorted((lum(x), lum(y)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def h14(browser, g):
    """Fix round 8 B1 (shared round 2, owner 2026-11-20): Codex Theme Automatic follows a DARK report theme where the
    report saved no Background colour (autoBgIsUnset passed at the resolveCodexTheme call). Single chart and each Small
    multiples style on the harness dark page (#07071a): the card surface is dark, every visible text is at least 4.5:1
    against the card as composited over the page and every mark at least 3:1. Controls, each the shipped behaviour:
    a saved Background colour (also what a resolved fx rule delivers: a value under metadata.objects.background) keeps
    the white card; the light page; Background > Show off (no card); high contrast."""
    single = [{'category': c, 'start': 1200, 'variance': v} for c, v in zip(['Price', 'Volume', 'Mix', 'FX'], [180, -95, 42, -30])]
    panels = [row(c, p, 1200, v) for p in ('North', 'South') for c, v in zip(['Price', 'Volume', 'Mix'], [180, -95, 42])]
    saved = {'background': {'backgroundColor': {'solid': {'color': '#ffffff'}}, 'transparency': 0}}
    # The owner's case: a Background transparency saved (0, an opaque card) but no colour: the shipped Automatic painted
    # a white card on the dark page; now the Dark mode card at that transparency. Also nothing saved at all.
    opaque = {'background': {'transparency': 0}}
    cases = [('single, transparency 0 saved', single, dict(opaque)), ('single, nothing saved', single, {})] \
        + [(f'{st}, transparency 0 saved', panels, dict(sm(style=st), **opaque)) for st in STYLES]
    for name, rows_, objs in cases:
        c = Case(browser, rows_, objs, theme='dark', size=(900, 520))
        try:
            r = c.js(H14_JS)
        finally:
            c.close()
        page = h14_rgba(r['page'])
        card = h14_rgba(r['bg'])
        surface = h14_over(card, page) if card else page
        def back(u):
            return h14_over(h14_rgba(u), surface) if u and h14_rgba(u) else surface
        low_t = [(k, f, u, round(h14_contrast(h14_over(h14_rgba(f), back(u)), back(u)), 2)) for k, f, u in r['texts']
                 if h14_rgba(f) and h14_contrast(h14_over(h14_rgba(f), back(u)), back(u)) < 4.5]
        low_m = [(k, f, round(h14_contrast(h14_rgba(f), surface), 2)) for k, f in r['marks'] if h14_rgba(f) and h14_contrast(h14_over(h14_rgba(f), surface), surface) < 3]
        g.check(f'{name}, dark page, no Background colour: surface {r["bg"]} over {r["page"]} is dark; {len(r["texts"])} texts >= 4.5:1, '
                f'{len(r["marks"])} marks >= 3:1', h14_contrast(surface, (255, 255, 255, 1)) > 4.5 and len(r['texts']) >= 3 and len(r['marks']) >= 3
                and not low_t and not low_m, (low_t[:4], low_m[:4]))
    controls = [('saved Background colour (or a resolved fx rule)', 'dark', dict(saved), lambda bg: bg == 'rgba(255,255,255,1)'),
                ('light page, transparency 0 saved', 'light', dict(opaque), lambda bg: bg == 'rgba(255,255,255,1)'),
                ('light page', 'light', {}, lambda bg: bg == 'rgba(255,255,255,0)'),
                ('Background > Show off', 'dark', {'background': {'show': False}}, lambda bg: bg in ('none', None)),
                ('high contrast', 'hc', {}, lambda bg: bg in ('none', None))]
    for label, theme, objs, ok in controls:
        c = Case(browser, single, objs, theme=theme, size=(900, 520))
        try:
            r = c.js(H14_JS)
        finally:
            c.close()
        g.check(f'control, {label}: the shipped card ({r["bg"]})', ok(r['bg']), r['bg'])


def h15(browser, g):
    """Fix round 8 A5 (review 8): one pixel larger never shows less. The ruling (coordinator, for the owner's review):
    (plots, wholly visible headings, wholly visible value labels, served names) never falls lexicographically against
    the running maximum along a 1 px ladder, and headings in the DOM never fall. Short ladders around review 8's sizes
    (three panels, Columns 3: Bars against baseline 480 wide 229 -> 230 high, Vertical bridge 150 -> 151, Horizontal
    ranked 350 high 93 -> 94 wide) and the key-fold sizes (a narrower card wrapped the key open, 255 -> 256 wide),
    each size a fresh mount, in a Chromium with real scrollbars. tests/sm_ladder.py runs the full ladders."""
    import sm_ladder as lad
    ladders = [('H baselineBars', 'baselineBars', [(480, h) for h in range(220, 241)]),
               ('H verticalBridge', 'verticalBridge', [(480, h) for h in range(140, 161)]),
               ('W horizontalRanked', 'horizontalRanked', [(w, 350) for w in range(85, 101)])]
    # bfba6a0's full ladder fell here (order falls 51, all W baselineBars: (3, 2, 2, 15) at 206x350 but (3, 1, 1, 15)
    # from 256x350, the key wrapped open on the narrower card); the review's H sizes are not order falls at bfba6a0.
    ladders += [('W key baselineBars', 'baselineBars', [(w, 350) for w in range(200, 263)])]
    ladders += [(f'W key {st}', st, [(w, 350) for w in range(245, 266)]) for st in STYLES if st != 'baselineBars']
    order = ('plots', 'visible', 'values', 'names')
    real = real_scrollbars(browser)
    try:
        for name, st, sizes in ladders:
            best = at = None
            hbest = -1
            falls, hfalls = [], []
            for size in sizes:
                c = Case(real, lad.ROWS, sm(style=st, columns=3), size=size, docmode='standards')
                try:
                    r = c.js(lad.COUNT_JS, 0)
                finally:
                    c.close()
                t = tuple(r[k] for k in order)
                if best is not None and t < best:
                    falls.append((at, best, size, t))
                if best is None or t > best:
                    best, at = t, size
                if r['headings'] < hbest:
                    hfalls.append((size, r['headings']))
                hbest = max(hbest, r['headings'])
            g.check(f'{name} {sizes[0][0]}x{sizes[0][1]}..{sizes[-1][0]}x{sizes[-1][1]}: (plots, visible, values, names) never falls; '
                    f'headings never fall ({len(sizes)} sizes)', not falls and not hfalls, (falls[:2], hfalls[:2]))
        # The ranking itself (ruling point 2): where a second column brings more whole panels into view the search
        # takes it and gives up labels. Review 6's neg3 at 300 x 300 (Y9's pair): one column shows 1 whole heading and
        # 6 labels, two columns 2 and 4 (Vertical bridge) or 0 (Horizontal ranked); head chooses two (measured at
        # d4c3a3e, in the shared browser as Y9 runs it; with real scrollbars both builds keep one column), bfba6a0 chose
        # one.
        import sm_density
        rows, fmt = sm_density.SETS['neg3']
        for st in ('verticalBridge', 'horizontalRanked'):
            c = Case(browser, rows, sm(style=st), size=(300, 300), extra={'formats': fmt} if fmt else None)
            try:
                r = c.js(lad.COUNT_JS, 0)
            finally:
                c.close()
            g.check(f'neg3 {st} 300x300: the search ranks whole headings first (2 whole headings, {r["columns"]} columns)', r['visible'] >= 2, r)
        # Where whole headings tie, labels decide (ruling point 2): one column keeps every value label that two
        # columns lose (lease Vertical bridge 400 x 300: 16 labels against 0; neg3 Vertical bridge 300 x 420: 17
        # against 6; measured at d4c3a3e against a build without the column search).
        for dn, st, size, want in (('lease', 'verticalBridge', (400, 300), 16), ('neg3', 'verticalBridge', (300, 420), 17)):
            rows, fmt = sm_density.SETS[dn]
            c = Case(browser, rows, sm(style=st), size=size, extra={'formats': fmt} if fmt else None)
            try:
                r = c.js(lad.COUNT_JS, 0)
            finally:
                c.close()
            g.check(f'{dn} {st} {size[0]}x{size[1]}: headings tie, so the search keeps the labels ({r["values"]} >= {want}, {r["columns"]} columns)',
                    r['values'] >= want, r)
    finally:
        real.close()


H16_GAP_JS = """() => { const out = []; document.querySelectorAll('svg.wf-sm-plot').forEach(svg => { const H = svg.getBoundingClientRect();
  svg.querySelectorAll('rect.wf-sm-gap, .wf-sm-gap rect').forEach(r => { const b = r.getBoundingClientRect();
    if (b.top < H.top - 0.5 || b.bottom > H.bottom + 0.5 || b.left < H.left - 0.5 || b.right > H.right + 0.5)
      out.push([b.top - H.top, H.bottom - b.bottom, b.left - H.left, H.right - b.right].map(x => +x.toFixed(1))); }); }); return out; }"""


def h16(browser, g):
    """Fix round 8 A6 and A7 (review 8). A6: a vertical bridge's hollow blank-step box crossed the header's "own
    scale" tag (matrix case 69, 40.1 x 2.8 px). A7: Bars against baseline showed total labels in some panels and not
    others (cases 33, 71 and the 69 / 71 Bars against baseline variants: "E4 total labels mixed"). Review 8's matrix
    cases 33, 35, 69 and 71 as drawn, then each in all three styles: no A6 overlap and no E4 mixed labels
    (tests/sm_overlap_check.py's layout checks)."""
    from sm_overlap_check import review8_case, REVIEW8_EXTRA
    # (33, 2 x 7, Vertical bridge): the A6 repro at head, where the round-8 layout no longer draws case 69's crossing.
    # (70, Vertical bridge, 801 x 501): without the clamp two hollow boxes start 4.6 px above their plot.
    cases = [(i, None, None, None) for i in (33, 35, 69, 71)] + [(i, None, None, st) for i, st in REVIEW8_EXTRA] + [(33, 2, 7, 'verticalBridge'), (70, None, None, 'verticalBridge')]
    for i, n, k, st in cases:
        fixture, theme, size = review8_case(i, n, k, style=st)
        c = Case(browser, fixture['rows'], fixture['objects'], theme=theme, size=size, extra={'formats': fixture['formats']}, docmode='standards')
        try:
            out = c.js(LAYOUT_JS, MIN_PLOT_H)
            outside = c.js(H16_GAP_JS)
        finally:
            c.close()
        probs = [q for q in out['problems'] if q.startswith('A6 ') or q.startswith('E4 ')] + [f'gap box outside its plot {o}' for o in outside]
        g.check(f'review 8 case {i}{f" {n}x{k}" if n else ""} {st or "as drawn"} {size[0]}x{size[1]} {theme}: no A6 tag overlap, no mixed labels, every hollow box inside its plot', not probs, probs[:3])


B2_JS = """() => { const t = document.querySelector('.codex-card-signature-tl').parentElement; const se = document.scrollingElement;
  const tr = t.getBoundingClientRect();
  const one = cls => { const e = t.querySelector(':scope > .' + cls); if (!e) return null; const r = e.getBoundingClientRect();
    return { w: e.style.width, display: getComputedStyle(e).display, box: [r.left, r.top, r.right, r.bottom] }; };
  return { cw: t.clientWidth, ch: t.clientHeight, card: [tr.left, tr.top, tr.right, tr.bottom],
           tl: one('codex-card-signature-tl'), br: one('codex-card-signature-br'),
           scroll: [se.scrollWidth - se.clientWidth, se.scrollHeight - se.clientHeight, t.scrollWidth - t.clientWidth, t.scrollHeight - t.clientHeight] }; }"""
# The shared accent's ceiling (cardSignature.ts DEFAULTS size 52, thickness 4); bfba6a0 drew every arm at the ceiling.
B2_SIZE, B2_STROKE = 52, 4
B2_LADDER = [(480, 360), (320, 240), (300, 200), (240, 160), (200, 150), (180, 130), (156, 156), (155, 155), (150, 110),
             (130, 100), (120, 90), (110, 80), (100, 70), (96, 64), (90, 60), (400, 90), (90, 300)]


def s2(browser, g):
    """Shared round B2 (group S2: the name B2 is taken) (owner decision 2026-11-20): the corner accent shrinks on small cards, never grows:
    arm = min(set size, max(12, floor(shorter inner side / 3))), the stroke unchanged, flat bar untouched. Over a size
    ladder down to 90x60, with and without an 8 px border, Corner Brackets and Glass Tube, both corners: the arm equals
    the formula over the root's inner box; it is never larger than at bfba6a0 (every arm there was the ceiling, the
    painted box capped at the inner box); the painted accent stays inside the card; no scrollbar appears on the document
    or the root. A Flat Bar keeps the ceiling (it has no arm to scale)."""
    rows = [row(c, None, 1200, v) for c, v in zip(['Price', 'Volume', 'Mix', 'FX', 'Freight', 'Other'], [180, -60, 42, -12, 66, -30])]
    rows = [{k: v for k, v in r.items() if k != 'panel'} for r in rows]
    for border in (False, True):
        for style in ('cornerBracket', 'glassTube', 'flatBar'):
            for w, h in B2_LADDER:
                objects = {'cardSignature': {'show': True, 'style': style}}
                if border:
                    objects['visualBorder'] = {'show': True, 'width': 8}
                c = Case(browser, rows, objects, size=(w, h))
                try:
                    r = c.js(B2_JS)
                finally:
                    c.close()
                tag = f'{w}x{h} {style} {"8 px border" if border else "no border"}'
                inner = min(r['cw'], r['ch'])
                want = B2_SIZE if style == 'flatBar' else min(B2_SIZE, max(12, inner // 3))
                for corner in (('tl',) if style == 'flatBar' else ('tl', 'br')):
                    a = r[corner]
                    if not g.check(f'{tag} {corner}: accent present', a is not None, a):
                        continue
                    arm = float(a['w'][:-2]) if a['w'].endswith('px') else None
                    if style != 'flatBar':
                        g.check(f'{tag} {corner}: arm {arm} = min({B2_SIZE}, max(12, floor({inner}/3))) = {want}', arm == want, (arm, want))
                        g.check(f'{tag} {corner}: arm {arm} never larger than bfba6a0\'s {B2_SIZE}', arm is not None and arm <= B2_SIZE, arm)
                    if a['display'] != 'none':
                        bx, cd = a['box'], r['card']
                        inside = bx[0] >= cd[0] - 0.5 and bx[1] >= cd[1] - 0.5 and bx[2] <= cd[2] + 0.5 and bx[3] <= cd[3] + 0.5
                        g.check(f'{tag} {corner}: painted accent inside the card', inside, (bx, cd))
                        pw, ph = bx[2] - bx[0], bx[3] - bx[1]
                        cap_w, cap_h = min(B2_SIZE + B2_STROKE, r['cw']), min(B2_SIZE + B2_STROKE, r['ch'])
                        if style == 'cornerBracket':
                            g.check(f'{tag} {corner}: painted {pw:.0f}x{ph:.0f} within bfba6a0\'s {cap_w}x{cap_h}', pw <= cap_w + 0.5 and ph <= cap_h + 0.5, (pw, ph))
                g.check(f'{tag}: no scrollbar on the document or the root {r["scroll"]}', all(s <= 0 for s in r['scroll']), r['scroll'])


GROUPS = [('G3 missing numeric drivers', g3), ('G4 opening semantics', g4), ('G5 panel-local opening', g5),
          ('G6 arithmetic', g6), ('G7 shared scale', g7), ('G8 identities', g8), ('G9 no synthetic identity', g9),
          ('G10 cap disclosure', g10), ('G11 host reduction', g11), ('G12 empty/malformed', g12), ('G13 HC', g13),
          ('G14 responsive', g14), ('G15 events/licence', g15), ('S9 styles matrix', s9),
          ('C1 net from deltas', c1), ('C2 Other aggregate', c2), ('C3 Other step order', c3), ('T2 semantic colour', t2),
          ('C4 narrow endpoint labels', c4), ('C5 waterfall controls', c5), ('C6 owned tooltips', c6),
          ('C7 partial in accessible names', c7), ('C8 disclosure wording', c8), ('C9 subnormal tooltip', c9),
          ('D1 quantised bars', d1), ('D2 Style A key', d2), ('D3 HC Style A', d3), ('D4 word wrap', d4),
          ('D9 endpoint labels stay distinct', d9), ('D5 fill the window', d5), ('D6 shared-scale gridlines', d6), ('D7 names and tiny spans', d7),
          ('D8 opening label room', d8), ('F1 own-scale disclosure', f1), ('F2 small remainder kept', f2), ('F3 panel summary partial', f3), ('F4 precision-state oracle', f4),
          ('F5 cached number formatter', f5), ('R1 tooltip and aria values', r1),
          ('R2 summed notice follows Other', r2),
          ('R3 omitted rows behind drawn totals', r3), ('R6 negative zero', r6),
          ('R5 one partial form', r5), ('R8 alike panel names', r8),
          ('R7 key yields to the grid', r7), ('R4 Escape order', r4),
          ('V1 strings from resources', v1), ('V2 omitted-rows sentence', v2),
          ('V3 blank driver keeps its slot', v3), ('X1 a blank row stated once', x1),
          ('X2 Vertical blank slot mark', x2), ('X3 Horizontal blank slot mark', x3),
          ('X4 Style A closing slot', x4),
          ('X5 names at narrow widths', x5),
          ('N1 grid fits its box', n1),
          ('N2 total labels as precise as the header', n2),
          ('N3 Style A hidden steps keep the closing true', n3),
          ('N4 Style A blank slot mark', n4),
          ('N5 Other keeps its closing number', n5),
          ('N9 small cards scroll by whole panels', n9),
          ('N8 names turn rather than ellipsize', n8),
          ('E1 every panel shows its opening and closing', e1), ('E2 scrolling rows fit the box', e2),
          ('E3 baseline goes compact instead of slivers', e3), ('E4 one label mode per grid', e4),
          ('E5 baseline blank mark keeps its dash', e5),
          ('P1 no padding saved changes nothing', p1), ('P2 padding insets the content', p2),
          ('P3 padding clamped to 0..64', p3), ('P4 padding yields before the content starves', p4),
          ('P5 no right-click dead zone', p5), ('P6 pane shows the padding in force', p6),
          ('P7 omitted notice inside the padded box', p7),
          ('K1 explicit colours', k1), ('Z1 forced-mode text flips', z1), ('Z2 forced-mode chrome', z2), ('Z3 panel net figure ink', z3), ('B1 show background', b1),
          ('B2 show background off reads on the page', b2),
          ('B3 show background off: default marks read on the page', b3),
          ('B4 small multiples axis, earlier levels, blank dash', b4),
          ('L1 compact rows fit their box', l1),
          ('L2 a lone panel uses the height', l2),
          ('PA1 padding from inside the strokes', pa1),
          ('W1 blank-step dash meets no label', w1),
          ('W2 standards-mode names column', w2),
          ('W3 nothing half-drawn at the box edge', w3),
          ('W4 text fitting named cases', w4),
          ('W6 tooltip numbers and the Other minimum', w6),
          ('Y1 tooltip as precise as the label', y1),
          ('Y2 header sub-lines after the names gutter', y2),
          ('Y3 scrolling grid uses its height', y3),
          ('Y4 blank-step marks, review 5 mutants', y4),
          ('Y5 baseline bars get their span', y5),
          ('Y6 baseline tallest drawn bar', y6),
          ('Y7 tooltip numbers under a percent format', y7),
          ('Y8 the host never overflows its box', y8),
          ('Y9 a larger card never shows fewer labels', y9),
          ('H1 closing equals opening plus net', h1), ('H2 one full render per update', h2),
          ('H3 panels fit the scroll box width', h3), ('H4 more room never removes plots', h4),
          ('H5 no zero-height scroll box', h5), ('H6 baseline labels and dashes meet no mark', h6),
          ('H8 subnormal values draw', h8), ('H9 no Infinity percent', h9),
          ('H10 unique non-empty captions', h10), ('H11 quoted percent literal kept', h11),
          ('H12 summed Other running totals exact', h12), ('H13 quoted and escaped percent print as Microsoft prints', h13),
          ('H14 Automatic follows a dark report theme', h14), ('S2 corner accent shrinks, never grows', s2),
          ('H15 one pixel more never shows less', h15), ('H16 review 8 blank-step box and total labels', h16)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--groups', default='')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()
    wanted = [w.strip() for w in args.groups.split(',') if w.strip()]
    known = {n.split()[0] for n, _ in GROUPS}
    unknown = [w for w in wanted if w not in known]
    if unknown:  # fix round 2: a mixed list with an unknown name used to run the known groups and drop it silently
        print(f'SM_TESTS: HARNESS ERROR unknown group(s) {unknown}'); sys.exit(2)
    selected = [(n, f) for n, f in GROUPS if not wanted or n.split()[0] in wanted]
    if not selected:
        print('SM_TESTS: HARNESS ERROR no group selected'); sys.exit(2)
    passed = 0
    try:
        with sync_playwright() as runner:
            browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
            for name, fn in selected:
                g = Group(name)
                fn(browser, g)
                fails = [r for r in g.results if not r[1]]
                if not g.results:
                    print(f'GROUP {name}: HARNESS ERROR no checks ran'); sys.exit(2)
                print(f'GROUP {name}: {len(g.results) - len(fails)}/{len(g.results)} checks pass')
                for case, _, detail in fails[:8]:
                    print(f'  FAIL {case}: {str(detail)[:220]}')
                if args.verbose:
                    for case, ok, _ in g.results:
                        print(f'    {"ok  " if ok else "FAIL"} {case}')
                passed += not fails
            browser.close()
    except Exception as error:
        print(f'SM_TESTS: HARNESS ERROR {type(error).__name__}: {error}')
        sys.exit(2)
    for label, ms in TIMINGS:
        print(f'TIMING {label}: update ms {", ".join(f"{m:.1f}" for m in ms)}')
    if not wanted:
        print('GROUP G16 guide/PBIX acceptance: NOT RUN (Desktop only)')
    print(f'SM_TESTS: {passed}/{len(selected)} groups pass')
    sys.exit(0 if passed == len(selected) else 1)


if __name__ == '__main__':
    main()
