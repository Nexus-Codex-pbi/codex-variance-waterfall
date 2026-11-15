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
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import sm_reference as ref  # noqa: E402
from sm_overlap_check import JS as LAYOUT_JS  # noqa: E402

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
    def __init__(self, browser, rows, objects, theme='light', size=WIDE, extra=None):
        width, height = size
        fixture = {'rows': rows, 'objects': objects}
        fixture.update({k: v for k, v in (extra or {}).items() if k in render.PASSTHROUGH})
        self.config = render.mount_config(fixture, theme, width, height, None,
                                          {k: v for k, v in (extra or {}).items() if k not in render.PASSTHROUGH})
        self.ctx, self.page, self.errors = render.make_page(browser, width, height, render.OUT_ROOT / 'bundle' / 'visual.js')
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


def compare_marks(g, case, model, marks, style):
    by_panel = {}
    for m in marks:
        by_panel.setdefault(m['panel'], []).append(m)
    for p in model['panels']:
        if p['status'] != 'ok':
            g.check(f'{case} {p["key"]} draws no marks', p['key'] not in by_panel)
            continue
        got = by_panel.get(p['key'], [])
        want = p['levels'][:len(p['levels']) - p['hiddenLevels']] if style == 'baselineBars' else p['bridge']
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
            g.check(f'{style} zero is a usable step', [b['kind'] for b in p['bridge']] == ['start', 'zero', 'positive', 'positive', 'end'],
                    [b['kind'] for b in p['bridge']])
            g.check(f'{style} numeric text policy: "7" is 7 (closing literal 112)', p['closing'] == 112, p['closing'])
            g.check(f'{style} notice', '7 rows omitted - no numeric value; totals are partial' in c.text())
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
                compare_marks(g, f'{name}/{style}', m, c.marks(), style)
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
        if m['kind'] in ('positive', 'negative', 'start', 'end') and b and b['tag'] == 'rect' and m['value']:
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
        g.check('number 1, text "1", blank: three panels; blank labelled (literals)', titles == ['1', '1', '(Blank)'], titles)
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
                    out = c.js(LAYOUT_JS)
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


GROUPS = [('G3 missing numeric drivers', g3), ('G4 opening semantics', g4), ('G5 panel-local opening', g5),
          ('G6 arithmetic', g6), ('G7 shared scale', g7), ('G8 identities', g8), ('G9 no synthetic identity', g9),
          ('G10 cap disclosure', g10), ('G11 host reduction', g11), ('G12 empty/malformed', g12), ('G13 HC', g13),
          ('G14 responsive', g14), ('G15 events/licence', g15), ('S9 styles matrix', s9)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--groups', default='')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()
    wanted = [w.strip() for w in args.groups.split(',') if w.strip()]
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
