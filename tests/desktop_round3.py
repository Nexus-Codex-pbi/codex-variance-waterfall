#!/usr/bin/env python3
"""Desktop round 3 (owner Desktop report on abf05f1, 2026-11-23): cases for the three certified bugs it found.

  DR1  bookmark restore, single chart: the host hands back ids REBUILT from saved selectors (equal identity, a
       different getKey() text, as Desktop does; tests/host.js trackSelection). Exactly the restored bars stay at full
       strength and every other bar dims, from the callback alone and again after an update with no click.
  DR2  the same in Small multiples (step marks of two panels).
  DR3  a format that prints its own sign ("+0.0%;-0.0%"): one "+" on a rise, in the single chart's labels and tooltips
       and in Small multiples' panel deltas, labels and tooltips.
  DR4  the format's decimals are kept when Decimal Places was never saved: 3.22% prints "+3.2%" (was "+3%"), single
       chart and Small multiples, labels and tooltips. A saved Decimal Places still wins (0 -> "+3%").
  DR5  control: a click selection still dims (Ctrl adds), and with nothing selected no bar carries an opacity.
  DR6  desk4 (owner shot 400x250 on 1a38abb): a value label that does not fit at the format's decimals steps down to
       fewer decimals (to 0) before it is dropped. Small multiples 400x250 draws every label f8ca89e drew, one sign
       each, while the tooltip and accessible name keep "+3.2%"; the single chart (12 steps, 300x180) draws the
       labels it hid; a saved Decimal Places is never stepped down.
  DR7  desk4 W6: a Small multiples tooltip is never coarser than the single chart's tooltip for the same value
       (South closing 1,575 under Auto units: "Actual=1.57K", was "1.6K").

Every expected string is a literal here. Needs `node tests/build.cjs` first ($VW_OUT/bundle/visual.js).
Prints one line per group and "DESKTOP_ROUND3: N/M groups pass"; exit 1 on a failed check.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

SIZE = (760, 400)
PCT = '+0.0%;-0.0%'
# The owner's WF2 shape in percent: Forecast 13%, Churn -2.76%, Markets +5.98%, Price +3.22%, Promos -1.84%.
STEPS = [('Churn', -0.0276), ('Markets', 0.0598), ('Price', 0.0322), ('Promos', -0.0184)]
SINGLE = {'rows': [{'category': c, 'start': 0.13, 'variance': v} for c, v in STEPS], 'objects': {},
          'formats': {'variance': PCT, 'start': PCT}}
SM_ROWS = [{'category': c, 'panel': p, 'start': s, 'variance': v * k}
           for p, s, k in (('South', 0.13, 1), ('North', 0.10, 0.5)) for c, v in STEPS]
SM = {'rows': SM_ROWS, 'objects': {'smallMultiples': {'enabled': True}}, 'formats': {'variance': PCT, 'start': PCT}}

BARS_JS = """() => Array.from(document.querySelectorAll('.wf-bar')).map(e => ({
  label: e.__data__ && e.__data__.label, type: e.__data__ && e.__data__.type,
  key: e.__data__ && e.__data__.selectionId ? e.__data__.selectionId.getKey() : null,
  opacity: e.style.getPropertyValue('opacity') || null, aria: e.getAttribute('aria-label') }))"""
SM_MARKS_JS = """() => { const v = VW.instances.host.visual; return Array.from(document.querySelectorAll('.wf-sm-mark')).map(e => {
  const d = e.__data__, id = d ? v.smIdFor(d) : null;
  return { panel: d && d.panel.key, step: d && d.step ? d.step.label : null, key: id ? id.getKey() : null,
    opacity: e.style.getPropertyValue('opacity') || null, aria: e.getAttribute('aria-label'),
    tip: d ? v.smTooltipItems(d).map(i => i.displayName + '=' + i.value).join(' | ') : '' }; }); }"""
TEXTS_JS = "sel => Array.from(document.querySelectorAll(sel + ' text')).map(t => t.textContent)"
SM_TEXT_JS = "() => { const r = document.querySelector('.wf-sm'); return r ? r.textContent : ''; }"


class Run:
    def __init__(self, browser, fixture, extra=None, size=SIZE):
        self.ctx, self.page, self.errors = render.make_page(browser, *size, render.OUT_ROOT / 'bundle' / 'visual.js')
        fx = dict(fixture)
        self.config = render.mount_config(fx, 'light', *size, None, dict({'trackSelection': True}, **(extra or {})))
        self.page.evaluate('c => VW.mountVisual(c)', self.config)
        self.page.evaluate('VW.settle()')

    def js(self, code, arg=None):
        return self.page.evaluate(code, arg) if arg is not None else self.page.evaluate(code)

    def restore(self, keys):
        self.js('k => VW.instances.host.receipts.hostRestore(k)', keys)
        self.js('VW.settle()')

    def update(self):
        self.js('() => VW.updateVisual("host", {})')
        self.js('VW.settle()')

    def close(self):
        self.ctx.close()


def dims_exactly(marks, held, label):
    """Every mark whose key is held is undimmed, every other keyed mark dims (opacity 0.4)."""
    bad = [m for m in marks if m['key'] is not None and ((m['key'] in held) != (m['opacity'] is None))]
    if bad:
        return [f'{label}: {len(bad)} marks wrong, e.g. {bad[:2]}']
    if not any(m['opacity'] for m in marks):
        return [f'{label}: no mark dimmed']
    return []


def dr1(browser):
    run = Run(browser, SINGLE)
    try:
        bars = run.js(BARS_JS)
        held = [b['key'] for b in bars if b['label'] in ('Markets', 'Price', 'Promos')]
        fails = [] if len(held) == 3 else [f'expected 3 keyed bars, found {len(held)}']
        run.restore(held)
        fails += dims_exactly(run.js(BARS_JS), set(held), 'after restore callback')
        run.update()
        fails += dims_exactly(run.js(BARS_JS), set(held), 'after an update with no click')
        dimmed = sorted(b['label'] for b in run.js(BARS_JS) if b['opacity'])
        return fails, f'dimmed after update: {dimmed}'
    finally:
        run.close()


def dr2(browser):
    run = Run(browser, SM)
    try:
        marks = run.js(SM_MARKS_JS)
        held = sorted({m['key'] for m in marks if m['key'] and m['step'] in ('Markets', 'Price') and m['panel'] is not None})
        fails = [] if len(held) == 4 else [f'expected 4 held step ids (2 steps x 2 panels), found {len(held)}']
        run.restore(held)
        fails += dims_exactly(run.js(SM_MARKS_JS), set(held), 'after restore callback')
        run.update()
        after = run.js(SM_MARKS_JS)
        fails += dims_exactly(after, set(held), 'after an update with no click')
        n = sum(1 for m in after if m['opacity'])
        return fails, f'{n} of {len(after)} marks dimmed, {sum(1 for m in after if m["key"] in held)} held'
    finally:
        run.close()


def dr3(browser):
    fails = []
    run = Run(browser, SINGLE)
    try:
        texts = run.js(TEXTS_JS, '.wf-chart, svg')
        aria = [b['aria'] for b in run.js(BARS_JS)]
        tip = run.js('() => VW.instances.host.visual.valueText(0.0598)')
        for t in texts + aria + [tip]:
            if t and '++' in t:
                fails.append(f'single chart double sign: {t!r}')
        if '+6.0%' not in texts:
            fails.append(f'single chart Markets label "+6.0%" missing: {sorted(set(texts))[:14]}')
    finally:
        run.close()
    run = Run(browser, SM)
    try:
        text = run.js(SM_TEXT_JS)
        marks = run.js(SM_MARKS_JS)
        if '++' in text:
            fails.append(f'small multiples panel text has "++": {text[:160]!r}')
        for m in marks:
            for t in (m['tip'], m['aria'] or ''):
                if '++' in t:
                    fails.append(f'small multiples tooltip/aria double sign: {t[:120]!r}')
                    break
        price = [m['tip'] for m in marks if m['panel'] and m['step'] == 'Price' and 'South' in (m['tip'] or '')]
        if not price or '+3.2%' not in price[0]:
            fails.append(f'small multiples South Price tooltip lacks "+3.2%": {price[:1]}')
        return fails[:6], f'SM South Price tooltip: {price[0] if price else None}'
    finally:
        run.close()


def dr4(browser):
    fails = []
    run = Run(browser, SINGLE)
    try:
        texts = run.js(TEXTS_JS, '.wf-chart, svg')
        want = ['+13.0%', '-2.8%', '+6.0%', '+3.2%', '-1.8%', '+17.6%']
        miss = [w for w in want if w not in texts]
        if miss:
            fails.append(f'single chart labels missing {miss}; drew {sorted(set(texts))[:16]}')
        tips = [run.js('v => VW.instances.host.visual.valueText(v)', v) for v in (0.0322, -0.0276, 0.176)]
        if tips != ['+3.2%', '-2.8%', '+17.6%']:
            fails.append(f'single chart tooltips {tips}, want ["+3.2%", "-2.8%", "+17.6%"]')
        aria = {b['label']: b['aria'] for b in run.js(BARS_JS)}
        if aria.get('Price') != 'Price: +3.2%':
            fails.append(f'single chart Price accessible name {aria.get("Price")!r}, want "Price: +3.2%"')
        line = f'single Price label/tooltip: {"+3.2%" if "+3.2%" in texts else "?"} / {tips[0]}'
    finally:
        run.close()
    run = Run(browser, SM)
    try:
        text = run.js(SM_TEXT_JS)
        for w in ('+3.2%', '+13.0%'):
            if w not in text:
                fails.append(f'small multiples text lacks {w!r}: {text[:200]!r}')
    finally:
        run.close()
    saved = dict(SINGLE, objects={'labelSettings': {'decimalPlaces': 0}})
    run = Run(browser, saved)
    try:
        texts = run.js(TEXTS_JS, '.wf-chart, svg')
        if '+3%' not in texts or '+3.2%' in texts:
            fails.append(f'saved Decimal Places 0 must print "+3%": drew {sorted(set(texts))[:16]}')
    finally:
        run.close()
    return fails, line


def dr5(browser):
    run = Run(browser, SINGLE)
    try:
        fails = []
        if any(b['opacity'] for b in run.js(BARS_JS)):
            fails.append('a bar carries an opacity with nothing selected')
        run.js("""() => { const bars = Array.from(document.querySelectorAll('.wf-bar'));
          const at = l => bars.find(b => b.__data__ && b.__data__.label === l);
          at('Markets').dispatchEvent(new MouseEvent('click', {bubbles: true}));
          return new Promise(r => setTimeout(() => { at('Price').dispatchEvent(new MouseEvent('click', {bubbles: true, ctrlKey: true})); r(); }, 30)); }""")
        run.js('VW.settle()')
        bars = run.js(BARS_JS)
        held = {b['key'] for b in bars if b['label'] in ('Markets', 'Price')}
        fails += dims_exactly(bars, held, 'click then Ctrl+click')
        return fails, f'dimmed: {sorted(b["label"] for b in bars if b["opacity"])}'
    finally:
        run.close()


VISIBLE_LABELS_JS = """() => Array.from(document.querySelectorAll('.wf-sm-value, .bar-label'))
  .filter(t => t.style.display !== 'none').map(t => t.textContent)"""
# What f8ca89e drew at 400x250 for SM (vw_sm_light_400x250_before.png, with its "++" read as one sign).
DR6_SM_WANT = ['+13%', '-3%', '+6%', '+3%', '-2%', '+18%', '+10%', '-1%', '+3%', '+2%', '-1%', '+12%']
SINGLE12 = {'rows': [{'category': f'{c}{i}', 'start': 0.13, 'variance': v} for i in range(3) for c, v in STEPS],
            'objects': {}, 'formats': {'variance': PCT, 'start': PCT}}

KG = '#,0.0" kg"'
KG_TOTALS = {'rows': [{'category': c, 'start': 1200, 'variance': v} for c, v in
                      zip(['Price', 'Volume', 'Mix', 'FX', 'Freight', 'Rebates'], [180, -95, 42, -30, 66, -12])],
             'objects': {'labelSettings': {'displayUnits': 'none'}, 'axisSettings': {'displayUnits': 'none'}},
             'formats': {'variance': KG, 'start': KG}}


def dr6(browser):
    fails = []
    run = Run(browser, SM, size=(400, 250))
    try:
        drawn = run.js(VISIBLE_LABELS_JS)
        if drawn != DR6_SM_WANT:
            fails.append(f'SM 400x250 labels {drawn}, want {DR6_SM_WANT}')
        marks = run.js(SM_MARKS_JS)
        price = [m for m in marks if m['panel'] and m['step'] == 'Price' and 'South' in (m['tip'] or '')]
        if not price or 'Price=+3.2%' not in price[0]['tip'] or '+3.2%' not in (price[0]['aria'] or ''):
            fails.append(f'SM South Price tooltip/aria must keep "+3.2%": {[(m["tip"], m["aria"]) for m in price[:1]]}')
        line = f'SM 400x250: {" ".join(drawn)}; South Price tip {price[0]["tip"] if price else None!r}'
    finally:
        run.close()
    run = Run(browser, SINGLE12, size=(300, 180))
    try:
        drawn = run.js(VISIBLE_LABELS_JS)
        if '-2%' not in drawn or any('++' in t for t in drawn):
            fails.append(f'single 12 steps 300x180: the stepped label "-2%" is not drawn: {drawn}')
        tip = run.js('() => VW.instances.host.visual.valueText(-0.0184)')
        if tip != '-1.8%':
            fails.append(f'single tooltip {tip!r}, want "-1.8%"')
        line += f'; single 300x180: {drawn}'
    finally:
        run.close()
    # desk15 (certified bug since 1a38abb): a single-chart TOTAL label steps down too. legacy_raw pin-literal at 360x520
    # hid Forecast "1,200.0 kg" and Actual "1,351.0 kg" (main 75cda48 drew "1,200" and "1,351").
    run = Run(browser, KG_TOTALS, size=(360, 520))
    try:
        drawn = run.js(VISIBLE_LABELS_JS)
        for want in ('1,200', '1,351'):
            if not any(t.startswith(want) for t in drawn):
                fails.append(f'single "#,0.0 kg" 360x520: the {want} total label is not drawn: {drawn}')
        line += f'; single kg 360x520: {drawn}'
    finally:
        run.close()
    for name, fx, size in (('single', SINGLE12, (300, 180)), ('SM', SM, (400, 250))):
        saved = dict(fx, objects=dict(fx['objects'], labelSettings={'decimalPlaces': 1}))
        run = Run(browser, saved, size=size)
        try:
            drawn = run.js(VISIBLE_LABELS_JS)
            if any('.' not in t for t in drawn):
                fails.append(f'{name}: a saved Decimal Places 1 must never step down: drew {drawn}')
        finally:
            run.close()
    return fails, line


W6_ROWS = [{'category': c, 'panel': p, 'start': s, 'variance': v} for c, p, s, v in (
    ('Price', 'North', 1200, 1000), ('Volume', 'North', 1200, -903), ('Mix', 'North', 1200, 0.5),
    ('Price', 'South', 950, 1000), ('Volume', 'South', 950, -400), ('Mix', 'South', 950, 25))]


def dr7(browser):
    fails = []
    run = Run(browser, {'rows': W6_ROWS, 'objects': {'smallMultiples': {'enabled': True}}})
    try:
        marks = run.js(SM_MARKS_JS)
        end = [m['tip'] for m in marks if (m['panel'] or '').endswith('South') and m['step'] == 'Actual']
        single = run.js('() => VW.instances.host.visual.valueText(1575)')
        if single != '1.57K':
            fails.append(f'single chart tooltip for 1,575 {single!r}, want "1.57K"')
        if not end or 'Actual=1.57K' not in end[0]:
            fails.append(f'SM South Actual tooltip {end[:1]}, want "Actual=1.57K"')
        return fails, f'SM South Actual tip {end[0] if end else None!r}'
    finally:
        run.close()


GROUPS = [('DR1', dr1), ('DR2', dr2), ('DR3', dr3), ('DR4', dr4), ('DR5', dr5), ('DR6', dr6), ('DR7', dr7)]

V, MR = 'src/visual.ts', 'src/multiplesRenderers.ts'
# Each mutant plants one plausible defect; at least one named group must FAIL on it (`--mutants`).
MUTANTS = [
    ('VM1', V, 'a selected id matched by its getKey() text, not by identity (the Desktop restore fault)',
     'selected.some(s => !!s && id.equals(s))', 'selected.some(s => !!s && id.getKey() === s.getKey())', ['DR1', 'DR2']),
    ('VM2', V, 'an update no longer re-applies the selection (restore dims until the next update only)',
     '        this.prepareBarInteractions();\n        this.syncSelection();\n', '        this.prepareBarInteractions();\n', ['DR1']),
    ('VM3', V, 'Small multiples adds "+" in front of a format\'s own sign',
     'return (rise && body.charAt(0) !== "+" ? "+" : "") + body;', 'return (rise ? "+" : "") + body;', ['DR3']),
    ('VM4', MR, 'a Small multiples step label adds "+" in front of a format\'s own sign',
     'showsNonZero(body) && body.charAt(0) !== "+" ? "+"', 'showsNonZero(body) ? "+"', ['DR3']),
    ('VM5', V, 'a single-chart bar label adds "+" in front of a format\'s own sign',
     'd.value > 0 && body.charAt(0) !== "+" ? "+" : "";', 'd.value > 0 ? "+" : "";', ['DR3']),
    ('VM6', V, 'an unsaved Decimal Places reads 0 again (the format\'s places dropped)',
     '        return fraction ? clamp((fraction[1].match(/0/g) || []).length, 0, 6) : 0;\n', '        return 0;\n', ['DR4']),
    ('VM7', V, 'Small multiples ignores the format\'s places',
     '        const decimalPlaces = this.placesInForce();\n        this.currentDisplayUnits = displayUnits;',
     '        const decimalPlaces = this.axisPlaces();\n        this.currentDisplayUnits = displayUnits;', ['DR4']),
    ('VM8', MR, 'Small multiples value labels never step down (dropped at the format\'s decimals, the 1a38abb defect)',
     'const steps = style === "baselineBars" ? [] : ctx.stepFormats || [];', 'const steps: Array<(v: number) => string> = [];', ['DR6']),
    ('VM9', V, 'the single chart never steps a label down',
     '        return this.savedDecimalPlaces === null ? decimalPlaces : 0;', '        return 0;', ['DR6']),
    ('VM10', MR, 'a total keeps the format\'s decimals when the grid stepped down (so it is dropped)',
     '    const fmt = ctx.stepFormat || ctx.format;', '    const fmt = ctx.format;', ['DR6']),
    ('VM11', V, 'a Small multiples tooltip prints the grid\'s raised precision even when coarser than the single chart',
     'const body = single && digits(single) > digits(grid) && showsNonZero(single, this.smLiterals()) ? single : grid;',
     'const body = grid;', ['DR7']),
    ('VM12', V, 'the step-down ignores a saved Decimal Places',
     '        const stepFormats = this.savedDecimalPlaces === null\n', '        const stepFormats = true\n', ['DR6']),
    ('VM13', V, 'desk15: a single-chart total label never steps down (hidden at the format\'s decimals, the 1a38abb defect)',
     'if (fitted < 6 && relabel && places > 0) {', 'if (fitted < 6 && relabel && places > 0 && d.type !== "total") {', ['DR6']),
]


def run_mutants(only):
    import os
    import subprocess
    repo = Path(__file__).resolve().parent.parent
    out = Path(os.environ.get('VW_OUT', '/tmp/vw-multiples-harness')) / 'desktop-round3-mutant'
    env = dict(os.environ, VW_OUT=str(out))
    caught = 0
    chosen = [m for m in MUTANTS if not only or m[0] in only]
    for mid, rel, what, anchor, repl, groups in chosen:
        path = repo / rel
        original = path.read_text()
        if original.count(anchor) != 1:
            print(f'{mid} HARNESS ERROR anchor occurs {original.count(anchor)} times')
            continue
        try:
            path.write_text(original.replace(anchor, repl))
            if subprocess.run(['node', str(repo / 'tests' / 'build.cjs')], env=env, capture_output=True).returncode:
                print(f'{mid} HARNESS ERROR build failed')
                continue
        finally:
            path.write_text(original)
        res = subprocess.run([sys.executable, str(Path(__file__).resolve()), ','.join(groups)], env=env, capture_output=True, text=True)
        failed = [ln.split()[0] for ln in res.stdout.splitlines() if ' FAIL' in ln]
        if failed:
            caught += 1
            print(f'{mid} CAUGHT by {failed} ({what})')
        else:
            print(f'{mid} SURVIVED ({what}): {res.stdout.strip().splitlines()[-1:]} {res.stderr[-200:]}')
    print(f'DESKTOP_ROUND3_MUTANTS: {caught}/{len(chosen)} caught')
    sys.exit(0 if caught == len(chosen) else 1)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--mutants':
        run_mutants(set(sys.argv[2].split(',')) if len(sys.argv) > 2 else None)
    only = set(sys.argv[1].split(',')) if len(sys.argv) > 1 else None
    passed = total = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=render.CHROME, args=['--disable-gpu'])
        try:
            for gid, fn in GROUPS:
                if only and gid not in only:
                    continue
                total += 1
                try:
                    fails, note = fn(browser)
                except Exception as error:  # a harness exception is a failure, never a pass
                    fails, note = [f'exception: {error}'], ''
                if fails:
                    print(f'{gid} FAIL: ' + ' ; '.join(fails))
                else:
                    passed += 1
                    print(f'{gid} PASS ({note})')
        finally:
            browser.close()
    print(f'DESKTOP_ROUND3: {passed}/{total} groups pass')
    sys.exit(0 if passed == total else 1)


if __name__ == '__main__':
    main()
