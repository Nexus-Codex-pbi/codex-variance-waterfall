#!/usr/bin/env python3
"""24c narrow vertical kg totals: exercise the actual bundled renderer, not a text mock."""
from copy import deepcopy
from itertools import product

from playwright.sync_api import sync_playwright

import render
from desktop_round3 import KG_TOTALS

EXPECTED = {'none': ['1,200.0 kg', '1,351.0 kg'], 'auto': ['1.2K kg', '1.35K kg']}
QA_JS = """() => {
  const chart = document.querySelector('.chart-area');
  const svg = chart.ownerSVGElement.getBoundingClientRect();
  const groups = [...chart.querySelectorAll('.wf-bar')];
  const labels = groups.map(g => g.querySelector('.bar-label')).filter(Boolean);
  const rect = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const overlaps = (a, b) => Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > 0.1
                           && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 0.1;
  const total = ['#start', '#end'].map(key => groups.find(g => g.__data__.key === key));
  return {
    marks: groups.length,
    connectors: chart.querySelectorAll('.connector').length,
    labels: labels.length,
    totals: total.map(g => {
      const label = g?.querySelector('.bar-label');
      if (!label) return null;
      const b = rect(label);
      const backing = g.querySelector('.wf-label-backing');
      const ink = backing ? rect(backing) : b;
      const others = labels.filter(t => t !== label && t.style.display !== 'none')
                           .map(rect);
      const adjacentBars = groups.filter(other => other !== g).flatMap(other =>
        [...other.querySelectorAll('rect')].map(rect));
      return {
        text: label.textContent,
        x: b[0], visible: label.style.display !== 'none' && b[2] > b[0],
        size: parseFloat(label.getAttribute('font-size')),
        stacked: label.querySelectorAll('tspan').length,
        overflow: ink[0] < svg.left - 0.1 || ink[1] < svg.top - 0.1
           || ink[2] > svg.right + 0.1 || ink[3] > svg.bottom + 0.1,
        overlaps: [...others, ...adjacentBars].some(other => overlaps(ink, other)),
        aria: g.getAttribute('aria-label')
      };
    })
  };
}"""


def case(browser, width, height, unit, theme, position, quantised, *, hidden=False, screenshot=None):
    fx = deepcopy(KG_TOTALS)
    fx['objects']['labelSettings'].update(displayUnits=unit, valuePosition=position, showValues=not hidden)
    fx['objects']['waterfall'] = {'quantisedMode': quantised}
    if theme != 'hc':
        fx['objects']['codexTheme'] = {'mode': theme}
    context, page, errors = render.make_page(browser, width, height, render.OUT_ROOT / 'bundle/visual.js')
    try:
        page.evaluate('config => VW.mountVisual(config)', render.mount_config(fx, theme, width, height))
        page.evaluate('VW.settle()')
        result = page.evaluate(QA_JS)
        assert not errors, errors
        assert result['marks'] == 8 and result['connectors'] == 7, result
        if hidden:
            assert result['labels'] == 0, result
            return
        for label, expected in zip(result['totals'], EXPECTED[unit]):
            assert label and label['visible'] and label['text'] == expected, (expected, label)
            assert label['size'] >= 6 and not label['overflow'] and not label['overlaps'], label
            assert 'kg' in label['aria'], label
            if width >= 640:
                assert label['stacked'] == 0, label
        if screenshot:
            page.screenshot(path=str(screenshot))
    finally:
        context.close()


def main():
    count = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=render.CHROME, args=['--disable-gpu'])
        for unit, theme, quantised in product(EXPECTED, ('light', 'dark', 'hc'), (True, False)):
            case(browser, 360, 350, unit, theme, 'auto', quantised,
                 screenshot=render.OUT_ROOT / '24c-none-360-dark.png' if
                 (unit, theme, quantised) == ('none', 'dark', True) else None)
            count += 1
        for unit in EXPECTED:
            for position in ('inside', 'outside'):
                case(browser, 360, 350, unit, 'dark', position, True)
                count += 1
            for width in (320, 640):
                case(browser, width, 350, unit, 'dark', 'auto', True)
                count += 1
        case(browser, 360, 350, 'none', 'dark', 'auto', True, hidden=True)
        print(f'24c vertical totals: {count + 1}/{count + 1} actual renderer checks PASS')


if __name__ == '__main__':
    main()
