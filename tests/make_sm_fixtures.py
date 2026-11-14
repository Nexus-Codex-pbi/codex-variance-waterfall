#!/usr/bin/env python3
"""Writes tests/fixtures_sm.json: the Small multiples cases (every one binds Panel or turns the mode on).
Values are literals chosen so the expected closings are exact (tests/sm_reference.py recomputes them with
Fraction, never with the production module).   python3 tests/make_sm_fixtures.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRIVERS = ['Price', 'Volume', 'Mix', 'FX']
REGIONS = {  # opening, deltas per driver (same driver labels in every panel: P4)
    'North': (1200, [180, -95, 42, -30]),
    'South': (900, [-60, 120, -15, 25]),
    'East': (1500, [210, -180, 66, 12]),
    'West': (640, [35, 48, -22, -9]),
}


def rows_for(regions, drivers=DRIVERS, start=True):
    out = []
    for name, (opening, deltas) in regions.items():
        for d, v in zip(drivers, deltas):
            r = {'category': d, 'panel': name, 'variance': v}
            if start:
                r['start'] = opening
            out.append(r)
    return out


def sm(**kw):
    return {'smallMultiples': dict({'enabled': True}, **kw)}


def many(n, opening=100):
    regions = {}
    for i in range(n):
        regions[f'P{i:02d}'] = (opening + i, [i + 1, -(i % 3), 2, -1])
    return regions


F = {}
F['sm-vertical'] = {'rows': rows_for(REGIONS), 'objects': sm()}
F['sm-baseline'] = {'rows': rows_for(REGIONS), 'objects': sm(style='baselineBars')}
F['sm-horizontal'] = {'rows': rows_for(REGIONS), 'objects': sm(style='horizontalRanked')}
F['sm-independent'] = {'rows': rows_for({'Large': (120000, [9000, -4000, 2500, -1200]), 'Small': (300, [40, -12, 9, -3]),
                                          'Mid': (8000, [600, -250, 90, -40])}),
                       'objects': sm(independentScales=True, columns=3)}
F['sm-shared-mixed'] = {'rows': rows_for({'Large': (120000, [9000, -4000, 2500, -1200]), 'Small': (300, [40, -12, 9, -3]),
                                           'Mid': (8000, [600, -250, 90, -40])}),
                        'objects': sm(columns=3)}
F['sm-at-limit'] = {'rows': rows_for(many(12)), 'objects': sm(maxPanels=12, columns=4)}
F['sm-disclose'] = {'rows': rows_for(many(13)), 'objects': sm(maxPanels=12, columns=4)}
F['sm-sumother'] = {'rows': rows_for(many(13)), 'objects': sm(maxPanels=12, columns=4, panelOverflow='sumOther')}
F['sm-many'] = {'rows': rows_for(many(36)), 'objects': sm(maxPanels=36, columns=0)}
F['sm-invalid-opening'] = {'rows': (
    rows_for({'North': REGIONS['North']}) +
    [{'category': d, 'panel': 'Blank start', 'start': None, 'variance': v} for d, v in zip(DRIVERS, [5, 6, 7, 8])] +
    [{'category': d, 'panel': 'Mixed start', 'start': s, 'variance': v} for d, s, v in zip(DRIVERS, [100, 100, 101, 100], [1, 2, 3, 4])] +
    rows_for({'South': REGIONS['South']})), 'objects': sm()}
F['sm-unusable'] = {'rows': [
    {'category': 'Price', 'panel': 'North', 'start': 1200, 'variance': 180},
    {'category': 'Volume', 'panel': 'North', 'start': 1200, 'variance': None},
    {'category': 'Mix', 'panel': 'North', 'start': 1200, 'variance': 42},
    {'category': 'FX', 'panel': 'North', 'start': 1200, 'variance': 'n/a'},
    {'category': 'Price', 'panel': 'South', 'start': 900, 'variance': -60},
    {'category': 'Volume', 'panel': 'South', 'start': 900, 'variance': 120},
    {'category': 'Mix', 'panel': 'South', 'start': 900, 'variance': 0},
    {'category': 'FX', 'panel': 'South', 'start': 900, 'variance': 25}],
    'objects': sm(style='baselineBars')}
F['sm-typed-panels'] = {'rows': [
    {'category': 'Price', 'panel': 1, 'start': 10, 'variance': 1},
    {'category': 'Price', 'panel': '1', 'start': 20, 'variance': 2},
    {'category': 'Price', 'panel': None, 'start': 30, 'variance': 3},
    {'category': 'Mix', 'panel': 1, 'start': 10, 'variance': -1},
    {'category': 'Mix', 'panel': '1', 'start': 20, 'variance': -2},
    {'category': 'Mix', 'panel': None, 'start': 30, 'variance': -3}], 'objects': sm(columns=3)}
F['sm-long-labels'] = {'rows': rows_for({
    'Northern Territory and Regional Distribution Partners': REGIONS['North'],
    'South Australian Metropolitan Retail Channel': REGIONS['South'],
    'Eastern Seaboard Wholesale': REGIONS['East']},
    drivers=['Price realisation after rebates', 'Volume growth in core accounts', 'Product mix shift', 'Foreign exchange translation']),
    'objects': dict(sm(columns=3), labelSettings={'fontSize': 16}, axisSettings={'axisLabelFontSize': 14})}
F['sm-extreme'] = {'rows': [
    {'category': 'a', 'panel': 'Opposite large', 'start': 0, 'variance': '@@MAX'},
    {'category': 'b', 'panel': 'Opposite large', 'start': 0, 'variance': '@@-MAX'},
    {'category': 'a', 'panel': 'Cancel', 'start': 1e16, 'variance': 1},
    {'category': 'b', 'panel': 'Cancel', 'start': 1e16, 'variance': -1e16},
    {'category': 'a', 'panel': 'Overflow', 'start': '@@MAX', 'variance': '@@MAX'},
    {'category': 'b', 'panel': 'Overflow', 'start': '@@MAX', 'variance': 1},
    {'category': 'a', 'panel': 'Subnormal', 'start': 0, 'variance': '@@MIN'},
    {'category': 'b', 'panel': 'Subnormal', 'start': 0, 'variance': '@@MIN'}], 'objects': sm(columns=2, independentScales=True)}
F['sm-unaligned'] = {'rows': (
    rows_for({'North': REGIONS['North']}) +
    rows_for({'South': (900, [10, -20])}, drivers=['Freight', 'Price'])), 'objects': sm(style='horizontalRanked')}
F['sm-nostart'] = {'rows': rows_for(REGIONS, start=False), 'objects': sm()}
F['sm-panel-first'] = {'rows': rows_for(REGIONS), 'objects': sm(), 'categoryOrder': ['panel', 'category']}
F['sm-alpha'] = {'rows': rows_for(REGIONS), 'objects': sm(panelSort='alphabetical')}
F['sm-endtotal'] = {'rows': rows_for(REGIONS), 'objects': sm(panelSort='endTotal', style='baselineBars')}
F['sm-steps-other'] = {'rows': rows_for({'North': (1000, [10, -5, 7, -3, 4, 2, -1, 6]), 'South': (800, [3, 4, -2, 1, 5, -6, 2, 2])},
                                        drivers=[f'd{i}' for i in range(8)]),
                       'objects': dict(sm(), sortSettings={'maxCategories': 4})}
F['sm-edit-overflow'] = {'rows': rows_for(many(13)), 'objects': sm(maxPanels=12, columns=4), 'editMode': True}
F['sm-saved-out-of-range'] = {'rows': rows_for(REGIONS), 'objects': sm(columns=99, maxPanels=-4)}
F['sm-panel-off'] = {'rows': rows_for(REGIONS), 'objects': {}}
F['sm-panel-off-edit'] = {'rows': rows_for(REGIONS), 'objects': {}, 'editMode': True}
F['sm-no-panel'] = {'rows': [{'category': d, 'start': 1200, 'variance': v} for d, v in zip(DRIVERS, [180, -95, 42, -30])],
                    'objects': sm(), 'editMode': True}
F['sm-segment-vertical'] = {'rows': rows_for(REGIONS), 'objects': sm(), 'segment': True}
F['sm-segment-baseline'] = {'rows': rows_for(REGIONS), 'objects': sm(style='baselineBars'), 'segment': True}
F['sm-segment-horizontal'] = {'rows': rows_for(REGIONS), 'objects': sm(style='horizontalRanked'), 'segment': True}
F['sm-novariance'] = {'rows': [{'category': d, 'panel': 'North', 'start': 1200} for d in DRIVERS], 'objects': sm()}

if __name__ == '__main__':
    (HERE / 'fixtures_sm.json').write_text(json.dumps(F, indent=1) + '\n')
    print(f'wrote {len(F)} Small multiples fixtures')
