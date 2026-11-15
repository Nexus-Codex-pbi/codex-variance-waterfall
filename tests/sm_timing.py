#!/usr/bin/env python3
"""C10 update cost at the documented bound: 36 panels x 30 steps (Max panels 36, Max Categories 30), per
style. One mount, then N re-renders (width toggled by 1 px so every update redraws everything), each
timed by the host around visual.update (synchronous work, including any forced layout). Prints every
sample and the median per style.

  python3 tests/sm_timing.py [--runs 7]     (needs node tests/build.cjs first)
"""
import argparse
import statistics
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
from sm_tests import Case, big_rows, sm, STYLES  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', type=int, default=7)
    args = ap.parse_args()
    try:
        with sync_playwright() as runner:
            browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
            # big_rows repeats seven deltas, which flatters any per-value cache; 'distinct' gives every row
            # its own value (no two formatted strings alike within a panel).
            distinct = [dict(r, variance=round((j * 37 + i * 11) % 997 - 498.5 + j / 7, 3), start=1000 + i * 13.25)
                        for i in range(36) for j, r in enumerate(big_rows(1, 40))]
            distinct = [dict(r, panel=f'P{k // 40}') for k, r in enumerate(distinct)]
            for style, data, tag in [(s, big_rows(36, 40), 'repeating') for s in STYLES] + [(s, distinct, 'distinct') for s in STYLES]:
                objects = dict(sm(maxPanels=36, columns=0, style=style), sortSettings={'maxCategories': 30})
                c = Case(browser, data, objects)
                try:
                    panels = c.js("() => document.querySelectorAll('.wf-sm-panel').length")
                    for i in range(args.runs):
                        c.update({'width': 1023 if i % 2 == 0 else 1024})
                    all_ms = c.receipts()['updateMs']
                    ms = all_ms[-args.runs:]
                    print(f'TIMING {style} 36x30 {tag} ({panels} panels): first update {all_ms[0]:.1f} ms; re-renders '
                          + ', '.join(f'{m:.1f}' for m in ms) + f' ms; median {statistics.median(ms):.1f} ms')
                finally:
                    c.close()
            # The 30000-row host limit, 2 panels (the data-path cost: exact sums over 15000 deltas each).
            c = Case(browser, big_rows(2, 15000), sm(maxPanels=2))
            try:
                for i in range(args.runs):
                    c.update({'width': 1023 if i % 2 == 0 else 1024})
                ms = c.receipts()['updateMs'][-args.runs:]
                print('TIMING 30000 rows, 2 panels: ' + ', '.join(f'{m:.1f}' for m in ms) + f' ms; median {statistics.median(ms):.1f} ms')
            finally:
                c.close()
            browser.close()
    except Exception as error:
        print(f'SM_TIMING: HARNESS ERROR {type(error).__name__}: {error}')
        sys.exit(2)


if __name__ == '__main__':
    main()
