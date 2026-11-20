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


def build(base, opening, cells, steps, coverage=None):
    """cells: [(row, value-or-None)] in delivered order. coverage: per usable step, True when every summed
    panel has it (Other only). Partial flags (scope: a total that misses input says so): a step after an
    unusable reading, or a step some summed panel lacks, is partial; a level is partial once any earlier
    reading was unusable or its own step is partial; the closing is partial when any reading was unusable."""
    usable = [(row, v) for row, v in cells if v is not None]
    full = coverage if coverage is not None else [True] * len(usable)
    running, total = [], opening
    for _, v in usable:
        total += v
        running.append(total)
    if not fits(opening) or any(not fits(x) for x in running):
        return dict(base, status='overflow', opening=opening)
    closing = running[-1] if running else opening
    gap_before, seen = [], False
    for row, v in cells:
        if v is None:
            seen = True
        else:
            gap_before.append(seen)
    bridge = [('start', opening, Fraction(0), opening, -1)]
    bridge_partial = [False]
    # Slots are the first `steps` DELIVERED cells: an unusable cell keeps its slot as a gap at the running
    # level before it (value 0, partial), so panels missing a driver still line up (fix round 4 V3).
    shown = 0
    for row, v in cells[:steps]:
        before = opening if shown == 0 else running[shown - 1]
        if v is None:
            bridge.append(('gap', Fraction(0), before, before, row))
            bridge_partial.append(True)
            continue
        kind = 'positive' if v > 0 else 'negative' if v < 0 else 'zero'
        bridge.append((kind, v, before, running[shown], row))
        bridge_partial.append(gap_before[shown] or not full[shown])
        shown += 1
    if len(usable) > shown:
        before = opening if shown == 0 else running[shown - 1]
        bridge.append(('other', sum((v for _, v in usable[shown:]), Fraction(0)), before, closing, -1))
        bridge_partial.append(any(gap_before[shown:]) or not all(full[shown:]))
    unusable = len(cells) - len(usable)
    bridge.append(('end', closing, Fraction(0), closing, -1))
    bridge_partial.append(unusable > 0)
    levels, level_partial, k, seen = [], [], 0, False
    for row, v in cells:
        if v is None:
            seen = True
            levels.append(None)
            level_partial.append(True)
        else:
            levels.append(running[k])
            level_partial.append(seen or not full[k])
            k += 1
    # Net change is the exact sum of the deltas (never closing minus opening after rounding).
    net = sum((v for _, v in usable), Fraction(0))
    return dict(base, status='ok', opening=opening, running=running, closing=closing, net=net,
                bridge=bridge, levels=levels, bridge_partial=bridge_partial, level_partial=level_partial)


def order(ps, sort):
    if sort == 'data':
        return sorted(ps, key=lambda p: p['first'])
    if sort == 'alphabetical':
        return sorted(ps, key=lambda p: (p['label'] is None, utf16(p['label'] or ''), p['first']))
    metric = 'net' if sort == 'netChange' else 'closing'
    return sorted(ps, key=lambda p: (p['status'] != 'ok', -(p[metric]) if p['status'] == 'ok' else 0, p['first']))


def step_order(sequences, first_seen):
    """The one step order every summed panel agrees with, or None when two panels disagree. A step must
    follow every step any panel lists before it (all pairs, not only neighbours); among the steps free to
    go next, the one seen first wins. Written as a plain quadratic loop on purpose."""
    must_follow = {}
    for seq in sequences:
        for i, a in enumerate(seq):
            must_follow.setdefault(a, set())
            for b in seq[i + 1:]:
                must_follow.setdefault(b, set()).add(a)
    placed, out = set(), []
    while len(out) < len(must_follow):
        free = [k for k in must_follow if k not in placed and must_follow[k] <= placed]
        if not free:
            return None
        pick = min(free, key=first_seen)
        placed.add(pick)
        out.append(pick)
    return out


def sum_other(rest, rows, steps):
    """Explicit additive Other panel: openings once per panel, deltas by category key, in the step order
    every summed panel agrees with (otherwise the state otherIncompatible); closing = sum of every omitted
    opening and usable delta. A step only some panels have is partial, never zero-filled."""
    if any(p['status'] != 'ok' for p in rest):
        return {'status': 'otherIncomplete', 'count': len(rest)}
    first, sums, have, sequences = {}, {}, {}, []
    unusable = 0
    for p in rest:
        seq = []
        for i in p['rows']:
            v = reading(rows[i].get('variance'))
            if v is None:
                unusable += 1
                continue
            k = panel_key(rows[i].get('category'))
            if k not in sums:
                sums[k] = Fraction(0)
                first[k] = len(first)
            sums[k] += v
            if k not in seq:
                seq.append(k)
                have[k] = have.get(k, 0) + 1
        sequences.append(seq)
    keys = step_order(sequences, lambda k: first[k])
    if keys is None:
        return {'status': 'otherIncompatible', 'count': len(rest)}
    opening = sum((p['opening'] for p in rest), Fraction(0))
    closing = opening + sum(sums.values(), Fraction(0))
    built = build({'key': ('other',), 'label': None, 'first': rest[0]['first'], 'rows': [], 'unusable': unusable},
                  opening, [(-1, sums[k]) for k in keys], steps, coverage=[have[k] == len(rest) for k in keys])
    built.update(count=len(rest), closing=closing, step_keys=keys)
    if built['status'] == 'ok':
        built['bridge_partial'][-1] = unusable > 0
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
    # Net from the deltas, exactly: opening 1e16 + 1 rounds to 1e16 in floats, the net is still 1.
    big = panels([{'category': 'a', 'panel': 'P', 'start': 1e16, 'variance': 1}])[0]
    assert big['net'] == 1, big['net']
    # Incompatible orders: A lists Jan before Feb, B lists Feb before Jan -> no combined order.
    assert step_order([['Jan', 'Feb'], ['Feb', 'Jan']], ['Jan', 'Feb'].index) is None
    # Compatible but different coverage: the order respects both panels, first-seen breaks ties.
    assert step_order([['Jan', 'Mar'], ['Jan', 'Feb', 'Mar']], ['Jan', 'Mar', 'Feb'].index) == ['Jan', 'Feb', 'Mar']
    so = sum_other([dict(p, status='ok') for p in panels(
        [{'category': 'Jan', 'panel': 'A', 'start': 10, 'variance': 1}, {'category': 'Feb', 'panel': 'A', 'start': 10, 'variance': 2},
         {'category': 'Feb', 'panel': 'B', 'start': 100, 'variance': 30}, {'category': 'Jan', 'panel': 'B', 'start': 100, 'variance': 40}])],
        [{'category': 'Jan', 'variance': 1}, {'category': 'Feb', 'variance': 2}, {'category': 'Feb', 'variance': 30}, {'category': 'Jan', 'variance': 40}], 10)
    assert so['status'] == 'otherIncompatible', so
    # Fix round 8 (review 8 finding 1): a summed Other panel's running totals are exact over every summed opening and
    # delta. Lead [2^57, 0] from 0 stays; North opens 2^54 with [-2^54, 0], West opens 1 with [0, 2]: Other's balance
    # is 1 after Reset and 3 after Fee (float sums of the per-step sums read 0 then 3), and the mirror is -1, -3.
    for sgn in (1, -1):
        rr = [{'category': c, 'panel': p, 'start': sgn * o, 'variance': sgn * v} for p, o, c, v in (
            ('Lead', 0, 'Reset', 2. ** 57), ('Lead', 0, 'Fee', 0.), ('North', 2. ** 54, 'Reset', -2. ** 54),
            ('North', 2. ** 54, 'Fee', 0.), ('West', 1., 'Reset', 0.), ('West', 1., 'Fee', 2.))]
        ot = multiples(rr, max_panels=2, overflow='sumOther')['other']
        assert ot['running'] == [sgn * 1, sgn * 3] and ot['levels'] == [sgn * 1, sgn * 3] and ot['closing'] == sgn * 3, ot
    print('sm_reference self-checks: 9/9 pass')
