#!/usr/bin/env python3
"""Independent reference for Small multiples arithmetic and ordering. Written from the rules in card
#1137 / scope section 9, NOT from src/multiples.ts: exact rational arithmetic (fractions.Fraction), panel
identity by (type, value), text order by UTF-16 code units (what JavaScript's < compares), invalid panels
after valid ones for metric orders, ties by first delivered row.

Used by tests/sm_tests.py; `python3 tests/sm_reference.py` runs its own self-checks.
"""
import math
from fractions import Fraction

FLOAT_MAX = Fraction(1.7976931348623157e308)
TAGS = {'@@undef': None, '@@NaN': None, '@@Inf': None, '@@-Inf': None,
        '@@MAX': 1.7976931348623157e308, '@@-MAX': -1.7976931348623157e308, '@@MIN': 5e-324}


def reading(raw):
    """A variance/opening cell as an exact number, or None when it is not a usable number (blank, text,
    non-finite). Numeric text is a number (the shipped 1180.2.4 policy: JavaScript Number('7') is 7)."""
    if isinstance(raw, str) and raw in TAGS:
        raw = TAGS[raw]
    if raw is None or isinstance(raw, bool):
        return None if raw is None else Fraction(int(raw))
    if isinstance(raw, (int, float)):
        return Fraction(raw) if math.isfinite(raw) else None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        return Fraction(value) if math.isfinite(value) else None
    return None


def panel_key(raw):
    if isinstance(raw, str) and raw in TAGS:
        raw = TAGS[raw]
    if raw is None:
        return ('null',)
    if isinstance(raw, bool):
        return ('b', raw)
    if isinstance(raw, (int, float)):
        return ('n', float(raw))
    return ('s', raw)


def utf16(s):
    return s.encode('utf-16-be')


def fits(x):
    return abs(x) <= FLOAT_MAX


def panels(rows, steps=10, has_start=None, other='Other', blank_label=None):
    """Per panel, in first-appearance order: dict(key, label, first, status, opening, running, closing,
    bridge=[(kind, value, cumStart, cumEnd, row)], levels=[level or None], unusable)."""
    if has_start is None:
        has_start = any('start' in r for r in rows)
    order, by = [], {}
    for i, r in enumerate(rows):
        k = panel_key(r.get('panel'))
        if k not in by:
            by[k] = {'key': k, 'raw': r.get('panel'), 'first': i, 'rows': []}
            order.append(by[k])
        by[k]['rows'].append(i)
    out = []
    for p in order:
        rs = [rows[i] for i in p['rows']]
        label = None if p['key'] == ('null',) else str(p['raw']) if not isinstance(p['raw'], float) else repr(p['raw'])
        unusable = sum(1 for r in rs if reading(r.get('variance')) is None)
        base = dict(key=p['key'], label=label, first=p['first'], rows=p['rows'], unusable=unusable)
        if has_start:
            first = reading(rs[0].get('start'))
            if first is None:
                out.append(dict(base, status='noOpening'))
                continue
            if any(reading(r.get('start')) != first for r in rs):
                out.append(dict(base, status='inconsistentOpening'))
                continue
            opening = first
        else:
            opening = Fraction(0)
        out.append(build(base, opening, [(p['rows'][j], reading(r.get('variance'))) for j, r in enumerate(rs)], steps))
    return out


def build(base, opening, cells, steps):
    usable = [(row, v) for row, v in cells if v is not None]
    running, total = [], opening
    for _, v in usable:
        total += v
        running.append(total)
    if not fits(opening) or any(not fits(x) for x in running):
        return dict(base, status='overflow', opening=opening)
    closing = running[-1] if running else opening
    bridge = [('start', opening, Fraction(0), opening, -1)]
    shown = min(len(usable), steps)
    for j in range(shown):
        row, v = usable[j]
        before = opening if j == 0 else running[j - 1]
        kind = 'positive' if v > 0 else 'negative' if v < 0 else 'zero'
        bridge.append((kind, v, before, running[j], row))
    if len(usable) > shown:
        before = opening if shown == 0 else running[shown - 1]
        bridge.append(('other', sum((v for _, v in usable[shown:]), Fraction(0)), before, closing, -1))
    bridge.append(('end', closing, Fraction(0), closing, -1))
    levels, k = [], 0
    for row, v in cells:
        if v is None:
            levels.append(None)
        else:
            levels.append(running[k])
            k += 1
    return dict(base, status='ok', opening=opening, running=running, closing=closing, net=closing - opening,
                bridge=bridge, levels=levels)


def order(ps, sort):
    if sort == 'data':
        return sorted(ps, key=lambda p: p['first'])
    if sort == 'alphabetical':
        return sorted(ps, key=lambda p: (p['label'] is None, utf16(p['label'] or ''), p['first']))
    metric = 'net' if sort == 'netChange' else 'closing'
    return sorted(ps, key=lambda p: (p['status'] != 'ok', -(p[metric]) if p['status'] == 'ok' else 0, p['first']))


def sum_other(rest, rows, steps):
    """Explicit additive Other panel: openings once per panel, deltas by category key in first-appearance
    order, closing = sum of every omitted opening and usable delta."""
    if any(p['status'] != 'ok' for p in rest):
        return {'status': 'otherIncomplete', 'count': len(rest)}
    keys, sums = [], {}
    for p in rest:
        for i in p['rows']:
            v = reading(rows[i].get('variance'))
            if v is None:
                continue
            k = panel_key(rows[i].get('category'))
            if k not in sums:
                sums[k] = Fraction(0)
                keys.append(k)
            sums[k] += v
    opening = sum((p['opening'] for p in rest), Fraction(0))
    closing = opening + sum(sums.values(), Fraction(0))
    built = build({'key': ('other',), 'label': None, 'first': rest[0]['first'], 'rows': [], 'unusable': 0},
                  opening, [(-1, sums[k]) for k in keys], steps)
    built.update(count=len(rest), closing=closing)
    return built


def multiples(rows, steps=10, sort='data', max_panels=12, overflow='disclose', style='verticalBridge'):
    if style == 'horizontalRanked':
        sort = 'netChange'
    ps = order(panels(rows, steps), sort)
    shown, omitted, summed, other = ps, 0, 0, None
    if len(ps) > max_panels:
        if overflow == 'sumOther':
            keep = max_panels - 1
            other = sum_other(ps[keep:], rows, steps)
            shown, summed = ps[:keep], len(ps) - keep
        else:
            shown, omitted = ps[:max_panels], len(ps) - max_panels
    return {'panels': shown, 'other': other, 'total': len(ps), 'omitted': omitted, 'summed': summed}


def close(a, b, rel=1e-12):
    """Relative-tolerance float comparison (both finite)."""
    if not (math.isfinite(a) and math.isfinite(b)):
        return False
    if a == b:
        return True
    return abs(a - b) <= rel * max(abs(a), abs(b))


if __name__ == '__main__':
    # Self-checks with literals (no production code involved).
    r = panels([{'category': 'a', 'panel': 'P', 'start': 100, 'variance': 5},
                {'category': 'b', 'panel': 'P', 'start': 100, 'variance': -2}])
    assert r[0]['levels'] == [105, 103] and r[0]['closing'] == 103
    assert panels([{'category': 'a', 'panel': 'P', 'start': 1e16, 'variance': 1},
                   {'category': 'b', 'panel': 'P', 'start': 1e16, 'variance': -1e16}])[0]['closing'] == 1
    ks = [panel_key(1), panel_key('1'), panel_key(None)]
    assert len(set(ks)) == 3
    names = order([{'label': s, 'first': i, 'status': 'ok'} for i, s in enumerate(['b', 'B', 'a', 'Ä', '\U0001F600', '�'])], 'alphabetical')
    assert [p['label'] for p in names] == ['B', 'a', 'b', 'Ä', '\U0001F600', '�'], [p['label'] for p in names]
    assert reading('7') == 7 and reading('n/a') is None and reading('  ') is None and reading(0) == 0
    print('sm_reference self-checks: 5/5 pass')
