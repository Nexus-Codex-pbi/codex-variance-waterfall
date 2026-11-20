#!/usr/bin/env python3
"""G1 (fix round 8): the four behaviours this branch adds are NEW settings, not legacy changes.

For each behaviour, a saved report that does not carry the role or property (ABSENT) renders identically to main
75cda48's live bundle: raw host innerHTML, PNG bytes and the interaction receipts (legacy_raw.one, the registered
svg inline -> block CSS control applies to the css field only, which is not compared here). With the role or
property PRESENT the branch differs from main (innerHTML or PNG). Both halves run in the document mode VW_DOCMODE
names (standards by default; control.sh runs quirks too).

  Panel role        absent: no Panel field                            present: a Panel field bound, the toggle off
                    also: no Panel field with Small multiples on (identical: the single chart); a Panel field with
                    the toggle on (differs: the grid)
  Content padding   absent: no contentPadding                         present: 16 px saved on every side
  Show Background   absent: no background.show                        present: background.show = false
  Keep report       absent: no codexTheme.keepReportColours           present: keepReportColours = true (forced Dark,
  colours                                                                       set colours: fixture user-dark)

  High contrast ignores Show Background and Keep report colours by design (B1/B3 and K1 in sm_tests.py), so for those
  two the present half runs in light themes and the high-contrast case is listed separately, required identical.

  python3 tests/new_settings.py        (needs node tests/build.cjs first)
Prints one line per behaviour and NEW_SETTINGS_EXIT 0 when every absent case is identical and every present case
differs; 1 otherwise; 2 on a harness error.
"""
import copy
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import legacy_raw as L  # noqa: E402
import pane_check  # noqa: E402
import render  # noqa: E402

# Themes and sizes outside every registered delta's condition: light and high contrast (Automatic follows a dark
# report theme only on a dark page), card sizes above the corner accent's 156 px threshold, fixtures with no format.
CASES = [('light', 'wide'), ('light', 'narrow'), ('hc', 'wide')]


def with_panel(fx, on):
    out = copy.deepcopy(fx)
    # Two panels whose rows sum to the fixture's own, so a difference from main is the behaviour, not the data
    # (measured: bound with the toggle off draws "Small multiples are turned off, so the Panel field is not drawn.").
    out['rows'] = [dict(r, panel=p, start=r['start'] / 2, variance=r['variance'] / 2) for p in ('North', 'South') for r in fx['rows']]
    out['objects'] = render.deep_merge(out.get('objects'), {'smallMultiples': {'enabled': on}})
    return out


def overlay(fx, extra):
    out = copy.deepcopy(fx)
    out['objects'] = render.deep_merge(out.get('objects'), extra)
    return out


# (name, fixture, absent, present, themes the present half runs in, also: [(label, make, 'identical' | 'differ', themes)])
LIGHT = {'light'}
ALL = {'light', 'hc'}
BEHAVIOURS = [
    ('Panel role', 'negatives', lambda f: f, lambda f: with_panel(f, False), ALL,
     [('no Panel field, Small multiples on', lambda f: overlay(f, {'smallMultiples': {'enabled': True}}), 'identical', ALL),
      ('Panel field, toggle on', lambda f: with_panel(f, True), 'differ', ALL)]),
    ('Content padding', 'negatives', lambda f: f, lambda f: overlay(f, {'contentPadding': dict.fromkeys(['top', 'right', 'bottom', 'left'], 16)}), ALL, []),
    ('Show Background', 'negatives', lambda f: f, lambda f: overlay(f, {'background': {'show': False}}), LIGHT,
     [('present, high contrast (by design unchanged)', lambda f: overlay(f, {'background': {'show': False}}), 'identical', {'hc'})]),
    ('Keep report colours', 'user-dark', lambda f: f, lambda f: overlay(f, {'codexTheme': {'keepReportColours': True}}), LIGHT,
     [('present, high contrast (by design unchanged)', lambda f: overlay(f, {'codexTheme': {'keepReportColours': True}}), 'identical', {'hc'})]),
]


def same(a, b):
    return [k for k in ('html', 'png', 'rec') if a[k] != b[k]]


def main():
    bad = 0
    try:
        mb, sha = pane_check.main_bundle()
        branch = render.OUT_ROOT / 'bundle' / 'visual.js'
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
            print(f'NEW_SETTINGS browser {b.version}; main {sha[:7]}; document {render.DOCMODE}')
            for name, fixture, absent, present, pthemes, also in BEHAVIOURS:
                base = L.FX[fixture]
                counts = {'absent': [0, 0], 'present': [0, 0]}
                extra = {lbl: [0, 0] for lbl, _, _, _ in also}
                notes = []
                for theme, vp in CASES:
                    m = L.one(b, mb, base, theme, vp, {})
                    a = L.one(b, branch, absent(base), theme, vp, {})
                    d = same(a, m)
                    counts['absent'][0] += not d; counts['absent'][1] += 1
                    if d:
                        notes.append(f'absent {theme}/{vp} differs in {d}')
                    if theme in pthemes:
                        p = L.one(b, branch, present(base), theme, vp, {})
                        differs = p['html'] != m['html'] or p['png'] != m['png']
                        counts['present'][0] += differs; counts['present'][1] += 1
                        if not differs:
                            notes.append(f'present {theme}/{vp} equals main')
                    for lbl, make, want, themes in also:
                        if theme not in themes:
                            continue
                        # main never sees the role or property: it is compared with main on the absent input
                        x = L.one(b, branch, make(base), theme, vp, {})
                        dx = same(x, m)
                        good = (not dx) if want == 'identical' else (x['html'] != m['html'] or x['png'] != m['png'])
                        extra[lbl][0] += good; extra[lbl][1] += 1
                        if not good:
                            notes.append(f'{lbl} {theme}/{vp}: {dx or "equals main"}')
                ok = counts['absent'][0] == counts['absent'][1] and counts['present'][0] == counts['present'][1] \
                    and all(v[0] == v[1] for v in extra.values())
                bad += not ok
                tail = ''.join(f'; {lbl}: {v[0]}/{v[1]} {w}' for (lbl, v), (_, _, w, _) in zip(extra.items(), also))
                print(f'NEW_SETTINGS {name} ({fixture}): absent {counts["absent"][0]}/{counts["absent"][1]} identical to main '
                      f'(innerHTML, PNG, receipts); present {counts["present"][0]}/{counts["present"][1]} differ{tail}'
                      + (f' | {notes[:4]}' if notes else ''))
            b.close()
    except Exception as error:  # noqa: BLE001
        print(f'NEW_SETTINGS: HARNESS ERROR {error}')
        print('NEW_SETTINGS_EXIT 2')
        sys.exit(2)
    print(f'NEW_SETTINGS_EXIT {1 if bad else 0}')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
