#!/usr/bin/env python3
"""Small multiples layout sanity, every fixtures_sm.json case x light/dark x narrow/wide + HC wide, plus 300x200 in
light/dark/HC:
no two visible text boxes overlap, no text leaves its panel or the card horizontally, no notice is
truncated, no value label crosses another mark's bar, no NaN/Infinity in geometry or text, the grid never
scrolls sideways, and every started update ended in exactly one terminal rendering event. Text inside the
scrolling grid is clipped to the grid's visible box first (scrolled-out text is not on screen). Truncated NAMES (ellipsis by design, full text on hover)
are counted, not failed. Fixtures in NO_PANEL (Small multiples on with no Panel field) draw the single chart by design and
are held to "no .wf-sm layer, host innerHTML and screenshot identical to the same fixture with Small multiples off".

  python3 tests/sm_overlap_check.py      (needs node tests/build.cjs first)
Exit 1 on any problem, 2 on a harness error.
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

# Mirrors src/multiplesRenderers.ts MIN_PLOT_H: plots at this height are the stated scrolling fallback.
MIN_PLOT_H = 64
# N9: the small card size added to the layout suite (the guide's 300x200 probe).
SMALL = (300, 200)
# Fix round 3: the round-2 reviewer's clip sizes. 200x150 joins 300x200 for every fixture in every theme, and both sizes
# also run padded (16 px every side) and with the 64 px cap plus border and signature chrome, light theme.
TINY = (200, 150)
PADDED = {
    'pad16': {'contentPadding': {k: 16 for k in ('top', 'right', 'bottom', 'left')}},
    'pad64chrome': {'contentPadding': {k: 64 for k in ('top', 'right', 'bottom', 'left')},
                    'visualBorder': {'show': True, 'width': 8}, 'cardSignature': {'show': True, 'style': 'glassTube'}},
    'pad0chrome': {'contentPadding': {k: 0 for k in ('top', 'right', 'bottom', 'left')},
                   'visualBorder': {'show': True, 'width': 8}, 'cardSignature': {'show': True, 'style': 'glassTube'}},
}
# Fix round 7: a short card, and the guide writer's E1-E4 fixtures (tests/fixtures_sm_round7.json).
SHORT = (1024, 150)
ROUND7 = json.loads((Path(__file__).resolve().parent / 'fixtures_sm_round7.json').read_text())
# Fix round 7 (review 7 items 3, 5, 6): review 7's own 48-case matrix (/tmp/vw-codex-review7/own.py), each case at its
# own size, theme, padding, type size, style and columns: awkward panel names, blank and text values, '$' and '%'.
def review7_rows(n, k, kind=0):
    names = [7, '7', '', None, '(Blank)', 'Dock ' + 'west ' * 18, '\u00c1'] + [f'Pier {i}' for i in range(7, 36)]
    cat = ['Freight', '', 'Fuel contract ' + 'quarter ' * 9, 'Allowance', 'Tax', 'Rebate']
    ds = ([0.125, -.375, 0, None, 'N/A', 2.875, -4.25] if kind == 0 else [8, -7, 0, 2, -3, 6])
    return [dict(panel=names[i], category=(cat[j % 6] if j < 6 else f'Driver {j}'), start=(i + 1) * (-13.25 if i % 2 else 9.75),
                 variance=ds[j % len(ds)]) for i in range(n) for j in range(k)]


def review7_case(i):
    """Review 7 matrix case i: (fixture, theme, (width, height), description)."""
    n = [1, 2, 7, 36][i % 4]; k = [1, 4, 7, 30, 13][i % 5]; pad = [0, 16, 32][(i // 3) % 3]; font = [8, 16, 25, 40][(i // 3) % 4]
    size = [(90, 60), (211, 154), (480, 350), (480, 375), (650, 420), (1280, 720), (1024, 560)][i % 7]
    style = ('baselineBars', 'verticalBridge', 'horizontalRanked')[i % 3]; theme = ['hc', 'dark', 'light'][(i // 3) % 3]
    objects = {'smallMultiples': {'enabled': True, 'style': style, 'columns': i % 6 + 1, 'maxPanels': 36, 'independentScales': bool(i % 2)},
               'labelSettings': {'fontSize': font}, 'axisSettings': {'axisLabelFontSize': font},
               'contentPadding': dict.fromkeys(['left', 'right', 'top', 'bottom'], pad), 'sortSettings': {'maxCategories': 30}}
    fixture = {'rows': review7_rows(n, k), 'objects': objects, 'formats': {'variance': ['$#,0.00', '0.00%'][i % 2]}}
    return fixture, theme, size, f'mat {i} {n}x{k} {style} {size[0]}x{size[1]} pad {pad} font {font} {theme}'


# Fix round 8 (A6, A7): review 8's 72-case matrix (/tmp/vw-codex-review8/audit.py stress), each case at its own size,
# theme, padding, type size, style and columns, with Transit rows: awkward names, blank, text and null values.
def review8_rows(n, k, sign=1):
    names = [11, '11', '11 (text)', '11 (text) (1)', '', None, '(Blank)', 'River freight terminal ' * 5] + ['Centre ' + str(i) for i in range(8, 36)]
    return [dict(panel=names[i], category=('  ' if j == 5 else 'Transit cost ' + str(j + 1)),
                 start=sign * ((i + 1) * 13.125 * (-1 if i % 3 == 1 else 1)),
                 variance=(sign * ((j * 5 + i * 13) % 37 - 16) / 8 if j % 11 not in (3, 6, 8) else [None, 'missing', 0][(3, 6, 8).index(j % 11)]))
            for i in range(n) for j in range(k)]


def review8_case(i, n=None, k=None, style=None):
    """Review 8 matrix case i (optionally another panel count, step count or style): (fixture, theme, size)."""
    n = n or [1, 2, 7, 36][i % 4]; k = k or [1, 3, 7, 13, 21, 30][(i // 4 + i) % 6]
    size = [(90, 60), (120, 80), (210, 153), (212, 155), (320, 204), (481, 349), (641, 419), (801, 501), (1280, 720)][i % 9]
    style = style or ('baselineBars', 'verticalBridge', 'horizontalRanked')[(i + i // 9) % 3]
    pad = [0, 16, 32][(i // 2) % 3]; font = [8, 13, 22, 40][(i // 3) % 4]
    objects = {'smallMultiples': {'enabled': True, 'style': style, 'columns': 1 + i % 6, 'maxPanels': 36, 'independentScales': bool(i % 2)},
               'sortSettings': {'maxCategories': 30}, 'labelSettings': {'fontSize': font}, 'axisSettings': {'axisLabelFontSize': font},
               'contentPadding': dict.fromkeys(['top', 'left', 'right', 'bottom'], pad)}
    fixture = {'rows': review8_rows(n, k, (-1) ** i), 'objects': objects, 'formats': {'variance': ['$#,0.00', '0.0%'][i % 2]}}
    return fixture, ['light', 'dark', 'hc'][(i // 4) % 3], size


# A7's reported cases (matrix 33: two panels x 30 steps, Bars against baseline, 641x419; matrix 71 and 35: 36 panels at
# 1280x720) and A6's (matrix 69: two panels x seven steps, Vertical bridge, 641x419) are matrix members; each also runs in
# the other two styles so the one-mode rule and the scale tag hold whatever the style.
REVIEW8_EXTRA = [(i, st) for i in (33, 35, 69, 71) for st in ('baselineBars', 'verticalBridge', 'horizontalRanked')]
# Fix round 4: review 4's fixtures (tests/fixtures_sm_fix4.json) at its sizes, and a sweep from 200x150.
FIX4 = json.loads((Path(__file__).resolve().parent / 'fixtures_sm_fix4.json').read_text())
FIX4_SIZES = [(200, 150), (300, 200), (360, 520), (480, 260), (640, 360), (1024, 560), (1280, 720)]
FIX4_SWEEP = [(w, h) for w in range(200, 681, 80) for h in range(150, 391, 40)]
# Fix round 5: review 5's fixtures (tests/fixtures_sm_fix5.json) at the same sizes.
FIX5 = json.loads((Path(__file__).resolve().parent / 'fixtures_sm_fix5.json').read_text())
# Fix round 2 ruling: Small multiples on with no Panel field draws the SINGLE chart, exactly as with the toggle off.
# These fixtures are held to that (fix round 3): no .wf-sm layer, a drawn single chart, and the host's innerHTML and
# the screenshot byte-identical to the same fixture rendered with smallMultiples.enabled = false.
NO_PANEL = {'sm-no-panel'}
SINGLE_JS = "() => ({ html: document.getElementById('host').innerHTML, sm: !!document.querySelector('.wf-sm'), bars: document.querySelectorAll('.wf-bar').length })"

JS = r"""(MIN_PLOT_H) => {
  const root = document.querySelector('.wf-sm');
  if (!root) return { problems: ['no .wf-sm rendered'], texts: 0, truncatedNames: 0, floorRows: 0 };
  const card = root.getBoundingClientRect();
  const problems = [];
  const scroller = root.querySelector('.wf-sm-scroll');
  if (scroller && scroller.scrollWidth > scroller.clientWidth + 1) problems.push('grid scrolls sideways ' + scroller.scrollWidth + '>' + scroller.clientWidth);
  const visible = el => { const s = getComputedStyle(el); return s.display !== 'none' && s.visibility !== 'hidden'; };
  const leaves = Array.from(root.querySelectorAll('p, span, button, text')).filter(e => visible(e) && e.textContent.trim()
    && !(e.tagName === 'text' && e.closest('.wf-sm-names') && false));
  let truncatedNames = 0;
  let floorRows = 0;
  const boxes = [];
  const view = scroller ? scroller.getBoundingClientRect() : null;
  const clip = (e, r) => {
    if (!view || !scroller.contains(e)) return r;
    const top = Math.max(r.top, view.top), bottom = Math.min(r.bottom, view.bottom);
    return { left: r.left, right: r.right, width: r.width, top, bottom, height: Math.max(0, bottom - top) };
  };
  for (const e of leaves) {
    if (e.tagName === 'span' && e.querySelector('span')) continue;
    const r = clip(e, e.getBoundingClientRect());
    if (r.width === 0 && r.height === 0) continue;
    if (view && scroller.contains(e) && r.height <= 0) continue;
    // Text scrolled out of view inside the grid is legitimately off-card vertically; only x matters.
    if (r.left < card.left - 0.5 || r.right > card.right + 0.5) problems.push('leaves card x "' + e.textContent.slice(0, 24) + '"');
    const panel = e.closest('.wf-sm-panel');
    if (panel) {
      const pb = panel.getBoundingClientRect();
      if (r.left < pb.left - 0.5 || r.right > pb.right + 0.5) problems.push('leaves panel x "' + e.textContent.slice(0, 24) + '"');
    }
    if (e.classList.contains('wf-sm-note') && e.scrollWidth > e.clientWidth + 1) problems.push('notice truncated "' + e.textContent.slice(0, 30) + '"');
    if (/…$/.test(e.textContent) || (e.classList.contains('wf-sm-title') && e.scrollHeight > e.clientHeight + 1)) truncatedNames++;
    boxes.push([e, r]);
  }
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const [ea, a] = boxes[i], [eb, b] = boxes[j];
    if (ea.contains(eb) || eb.contains(ea)) continue;
    const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    if (w > 1 && h > 1) problems.push('overlap "' + ea.textContent.slice(0, 20) + '" x "' + eb.textContent.slice(0, 20) + '"');
  }
  // A value label must not cross ANOTHER mark's bar (its own bar may sit under a label inside it).
  const bars = Array.from(root.querySelectorAll('.wf-sm-bar')).map(b => [b.closest('.wf-sm-mark'), clip(b, b.getBoundingClientRect())]);
  for (const [e, a] of boxes) {
    if (!e.classList.contains('wf-sm-value')) continue;
    const own = e.closest('.wf-sm-mark');
    for (const [m, b] of bars) {
      if (m === own) continue;
      const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (w > 1 && h > 1) { problems.push('label crosses a bar "' + e.textContent.slice(0, 20) + '"'); break; }
    }
  }
  for (const e of root.querySelectorAll('*')) {
    for (const attr of ['x', 'y', 'width', 'height', 'x1', 'x2', 'y1', 'y2', 'style']) {
      const v = e.getAttribute(attr);
      if (v && /NaN|Infinity/.test(v)) problems.push('bad ' + attr + ' on ' + e.tagName + ': ' + v.slice(0, 40));
      if (v && ['width', 'height'].includes(attr) && parseFloat(v) < 0) problems.push('negative ' + attr);
    }
  }
  if (/NaN|Infinity/.test(root.textContent)) problems.push('NaN/Infinity in text');
  // N1: a grid meant to fit is never taller than its box. It is meant to fit unless its plots are already at the
  // minimum (A/B: plot height MIN_PLOT_H; C: row pitch at the minimum for the axis font), when scrolling is the
  // stated fallback. Then every step name is inside the visible box, and in A/B the bottom-most chart of every
  // column carries the names whenever names are drawn (aligned steps: names once per column, under that chart).
  if (scroller) {
    const plots = Array.from(scroller.querySelectorAll('svg.wf-sm-plot'));
    const hits = plots.map(s => s.querySelector('.wf-sm-hit')).filter(Boolean).map(h => +h.getAttribute('height'));
    const nameEl = root.querySelector('.wf-sm-name');
    const axis = nameEl ? parseFloat(nameEl.getAttribute('font-size')) : 11;
    // Style C stacks its marks' hit rows in y; A and B place them side by side in x.
    const isC = plots.some(s => { const h = s.querySelectorAll('.wf-sm-hit'); return h.length > 1 && +h[1].getAttribute('y') > 0; });
    // C's row pitch at the fallback: max(font minimum, floor(MIN_PLOT_H / rows)) (src rowH with plotHeight at its minimum).
    const cRows = Math.max(1, ...plots.map(s => s.querySelectorAll('.wf-sm-hit').length));
    const minPitch = isC ? Math.max(Math.ceil(axis * 1.3) + 2, Math.floor(MIN_PLOT_H / cRows)) : MIN_PLOT_H;
    const tall = scroller.scrollHeight > scroller.clientHeight + 0.5;
    let atMin = hits.length > 0 && Math.min(...hits) <= minPitch + 0.5;
    if (tall && hits.length && !atMin) {
      // A/B: a scrolling grid fills its box with whole rows, so its plots may exceed the minimum. It was still meant
      // to scroll only if every row at the minimum plot height (plus the gaps) is taller than the box plus the cue.
      // Fix round 5 (review 5 item 4): C's scrolling rows share the box too, so C is held to the same test, each row
      // at its minimum pitch (its plot is its step rows: rows x pitch).
      const rows = new Map();
      plots.forEach(s => { const pnl = s.closest('.wf-sm-panel'), r = pnl.getBoundingClientRect(), k = Math.round(r.top + scroller.scrollTop);
        const plotH = isC ? +s.getAttribute('height') : +s.querySelector('.wf-sm-hit').getAttribute('height');
        const minH = isC ? s.querySelectorAll('.wf-sm-hit').length * minPitch : MIN_PLOT_H;
        rows.set(k, Math.max(rows.get(k) || 0, r.height - plotH + minH)); });
      const tops = Array.from(rows.keys()).sort((x, y) => x - y);
      const gap = parseFloat(getComputedStyle(scroller.querySelector('.wf-sm-grid')).rowGap) || 0;
      const need = Array.from(rows.values()).reduce((t, h) => t + h, 0) + gap * (tops.length - 1);
      const cue = root.querySelector('.wf-sm-scroll-cue');
      const cueSpace = cue ? cue.getBoundingClientRect().height + (parseFloat(getComputedStyle(cue).marginTop) || 0) : 0;
      atMin = need > scroller.clientHeight + cueSpace + 0.5;
    }
    if (plots.length && !atMin) {
      if (tall) problems.push('N1 grid taller than its box while meant to fit ' + scroller.scrollHeight + '>' + scroller.clientHeight);
      const vb = view.bottom + 0.5;
      // Fix round 8: a whitespace-only step name (review 8's two-space driver) draws no glyph: its box has zero height
      // wherever it sits, so it is not a name below the box (review 8 diag: [26, 52, 61], each a "    " at top = bottom).
      const hidden = Array.from(scroller.querySelectorAll('.wf-sm-name')).filter(n => n.textContent.trim() && n.getBoundingClientRect().height > 0
        && n.getBoundingClientRect().bottom > vb);
      if (hidden.length) problems.push('N1 ' + hidden.length + ' step names below the visible box');
    }
    // N9: a grid that scrolls shows whole panels (no panel cut by the box's bottom edge at the top of the scroll)
    // whenever one whole panel fits, and always carries a visible cue that there is more.
    if (tall) {
      const vb = view.bottom + 0.5;
      const ps = Array.from(scroller.querySelectorAll('.wf-sm-panel')).map(p => p.getBoundingClientRect());
      const oneFits = ps.some(r => r.height <= view.height + 0.5);
      // A first-row panel taller than the box is cut unavoidably (the cue covers it); any later row must not be.
      const cut = ps.filter(r => r.top > view.top + 0.5 && r.top < view.bottom - 0.5 && r.bottom > vb).length;
      if (oneFits && cut) problems.push('N9 ' + cut + ' panel(s) cut by the bottom of the scrolling grid');
      const cue = root.querySelector('.wf-sm-scroll-cue');
      const cr = cue && cue.getBoundingClientRect();
      if (!cue || !cue.textContent.trim() || !visible(cue) || cr.height <= 0 || cr.bottom > card.bottom + 0.5) problems.push('N9 the grid scrolls with no visible cue');
    }
    // E2: every row of a scrolling grid can be brought fully into view (snap rests at a row's top).
    if (tall) {
      const rowsH = new Map();
      Array.from(scroller.querySelectorAll('.wf-sm-panel')).forEach(pnl => { const r = pnl.getBoundingClientRect(), k = Math.round(r.top + scroller.scrollTop);
        rowsH.set(k, Math.max(rowsH.get(k) || 0, r.height)); });
      // A compact row (headers only, no plot) taller than its box is below the floor: no state shows less. It is
      // counted, not a problem; any row with a plot taller than its box is (it should have gone compact).
      const rowsP = new Map();
      Array.from(scroller.querySelectorAll('.wf-sm-panel')).forEach(pnl => { const r = pnl.getBoundingClientRect(), k = Math.round(r.top + scroller.scrollTop);
        if (pnl.querySelector('svg.wf-sm-plot')) rowsP.set(k, true); });
      const tallRows = Array.from(rowsH.entries()).filter(([, h]) => h > scroller.clientHeight + 0.5);
      floorRows = tallRows.filter(([k]) => !rowsP.get(k)).length;
      const over = tallRows.filter(([k]) => rowsP.get(k)).map(([, h]) => h);
      if (over.length) problems.push('E2 ' + over.length + ' row(s) taller than the scroll box ' + Math.round(Math.max(...over)) + '>' + scroller.clientHeight);
    }
    const panelsAll = Array.from(scroller.querySelectorAll('.wf-sm-panel'));
    const isA = !!scroller.querySelector('.wf-sm-baseline');
    const kindOf = m => m.__data__ && m.__data__.step ? m.__data__.step.kind : (m.__data__ && m.__data__.level ? 'level' : null);
    const hasNum = t => /[0-9]/.test(t || '');
    const unclipped = e => e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight <= e.clientHeight + 1;
    const modes = { d: new Set(), t: new Set() };
    const sharedTall = [];
    panelsAll.forEach(pnl => {
      const title = (pnl.querySelector('.wf-sm-title') || {}).textContent || '?';
      const plot = pnl.querySelector('svg.wf-sm-plot');
      const drawn = !!plot || pnl.classList.contains('wf-sm-compact');
      if (!drawn) return;
      // E1: the opening and the closing are each on screen: the header sub-line (both sides of the range, not
      // clipped) or both total bars' value labels.
      const subs = Array.from(pnl.querySelectorAll('.wf-sm-sub'));
      const subText = subs.map(e => e.textContent).join(' ');
      const parts = subText.split('\u2192');
      const subOk = parts.length === 2 && hasNum(parts[0]) && hasNum(parts[1]) && subs.every(e => unclipped(e)
        && Array.from(e.querySelectorAll('span')).every(unclipped));
      const marks = plot ? Array.from(plot.querySelectorAll('.wf-sm-mark')) : [];
      const lab = m => { const v = m.querySelector('.wf-sm-value'); return v && hasNum(v.textContent) && visible(v); };
      const st = marks.find(m => kindOf(m) === 'start'), en = marks.find(m => kindOf(m) === 'end');
      const labelsOk = !isA && st && en && lab(st) && lab(en);
      if (!subOk && !labelsOk) problems.push('E1 "' + title + '" shows its opening and closing nowhere on screen (sub "' + subText.slice(0, 30) + '")');
      if (!plot) return;
      // E3: Bars against baseline never draws slivers: the tallest level bar on a scale is at least 16 px
      // (measured: a 36 px plot draws 13.7 px bars whose levels differ by under 1 px). On the shared scale that is
      // the grid's tallest bar (a panel of small values honestly draws short bars beside tall ones); a panel on
      // its own scale fills it, so its own tallest bar is held to it.
      if (isA) {
        const hs = Array.from(plot.querySelectorAll('.wf-sm-bar')).map(e => e.getBoundingClientRect().height);
        const own = !!pnl.querySelector('.wf-sm-own-scale');
        if (hs.length && own && Math.max(...hs) < 16) problems.push('E3 "' + title + '" draws sliver bars (tallest ' + Math.max(...hs).toFixed(1) + ' px)');
        if (hs.length && !own) sharedTall.push(Math.max(...hs));
      }
      // E4: one label mode per grid: driver labels on in every panel or none; totals labelled in every panel or none.
      const drv = marks.filter(m => !['start', 'end', 'gap', 'level', null].includes(kindOf(m)));
      const drvOn = drv.filter(lab).length;
      if (!isA && drv.length) modes.d.add(drvOn === 0 ? 'none' : drvOn === drv.length ? 'all' : 'some');
      const tots = isA ? [marks.filter(m => m.querySelector('.wf-sm-value')).length > 0] : [st, en].filter(Boolean).map(lab);
      if (tots.length) modes.t.add(tots.every(Boolean) ? 'all' : tots.some(Boolean) ? 'some' : 'none');
    });
    if (sharedTall.length && Math.max(...sharedTall) < 16) problems.push('E3 the shared scale draws sliver bars (tallest ' + Math.max(...sharedTall).toFixed(1) + ' px)');
    if (modes.d.size > 1 || modes.d.has('some')) problems.push('E4 driver labels mixed in one grid: ' + Array.from(modes.d).join('/'));
    if (modes.t.size > 1 || modes.t.has('some')) problems.push('E4 total labels mixed in one grid: ' + Array.from(modes.t).join('/'));
    if (!isC && scroller.querySelector('svg.wf-sm-plot .wf-sm-name')) {
      const cols = new Map();
      plots.forEach(s => { const pnl = s.closest('.wf-sm-panel'), r = pnl.getBoundingClientRect(), k = Math.round(r.left);
        if (!cols.has(k) || r.top > cols.get(k).top) cols.set(k, { top: r.top, svg: s }); });
      const bare = Array.from(cols.values()).filter(c => !c.svg.querySelector('.wf-sm-name')).length;
      if (bare) problems.push('N1 ' + bare + ' column(s) whose bottom chart has no step names');
    }
  }
  // Fix round 3 (G0): nothing extends past the root box at glyph level. Every line fragment of every text node (Range
  // client rects, so a nowrap line cut by CSS ellipsis or a clamped line hidden by overflow still counts at its laid-out
  // size) lies inside the root box. Text in the scrolling grid is clipped to the grid's visible box vertically first
  // (scrolled-out rows are the stated fallback, not a clip); horizontally it is held to the root like the rest.
  const host = document.getElementById('host').getBoundingClientRect();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let tn, past = 0, pastEg = '';
  while ((tn = walker.nextNode())) {
    if (!tn.textContent.trim()) continue;
    const el = tn.parentElement;
    if (!visible(el) || el.closest('title')) continue;
    const range = document.createRange(); range.selectNodeContents(tn);
    for (const q of Array.from(range.getClientRects())) {
      if (q.width < 0.5 || q.height < 0.5) continue;
      let top = q.top, bottom = q.bottom;
      if (view && scroller.contains(el)) { top = Math.max(top, view.top); bottom = Math.min(bottom, view.bottom); if (bottom - top <= 0.5) continue; }
      if (q.left < host.left - 0.5 || q.right > host.right + 0.5 || top < host.top - 0.5 || bottom > host.bottom + 0.5) {
        past++;
        if (!pastEg) pastEg = '"' + tn.textContent.trim().slice(0, 28) + '" [' + [q.left, top, q.right, bottom].map(Math.round).join(',') + '] in [' + [host.left, host.top, host.right, host.bottom].map(Math.round).join(',') + ']';
      }
    }
  }
  if (past) problems.push('G0 ' + past + ' text fragment(s) extend past the root box, e.g. ' + pastEg);
  // Fix round 4 (W1): a blank step's en dash never meets another text box (review 4 F1: at 300x200 the dash ran into
  // the closing label, so "1.28M" read "-1.28M"). Strict intersection of the boxes, clipped to the scroll box first.
  const dashes = Array.from(root.querySelectorAll('.wf-sm-gap-dash')).filter(e => visible(e) && e.textContent.trim());
  const others = Array.from(root.querySelectorAll('p, span, button, text')).filter(e => visible(e) && e.textContent.trim()
    && !e.classList.contains('wf-sm-gap-dash') && !e.querySelector('span'));
  for (const d of dashes) {
    const a = clip(d, d.getBoundingClientRect());
    if (a.height <= 0) continue;
    for (const o of others) {
      if (o.contains(d) || d.contains(o)) continue;
      const b = clip(o, o.getBoundingClientRect());
      if (b.height <= 0 || b.width <= 0) continue;
      const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ox > 0 && oy > 0) problems.push('W1 blank-step dash meets "' + o.textContent.trim().slice(0, 24) + '" (' + ox.toFixed(1) + 'x' + oy.toFixed(1) + ')');
    }
  }
  // Fix round 4 (W1 box): a blank step's hollow dashed box never meets or touches a text box either (the contact sheet
  // after the dash fix: Bars against baseline's closing label, pinned to the panel edge, ran across the box at 300x200
  // and butted its right edge at 640x360). Edges in contact count.
  const gapBoxes = Array.from(root.querySelectorAll('rect.wf-sm-gap')).filter(e => visible(e));
  for (const d of gapBoxes) {
    const a = clip(d, d.getBoundingClientRect());
    if (a.height <= 0) continue;
    for (const o of others) {
      const b = clip(o, o.getBoundingClientRect());
      if (b.height <= 0 || b.width <= 0) continue;
      const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ox >= 0 && oy >= 0) problems.push('W1 blank-step box meets "' + o.textContent.trim().slice(0, 24) + '" (' + ox.toFixed(1) + 'x' + oy.toFixed(1) + ')');
    }
  }
  // Fix round 8 (A6, review 8 item 6): a panel's "own scale" tag (a header text) never meets a plot mark: bars, the
  // blank-step box and dash, connectors, baselines and the plot's texts, each clipped to the scroll box first.
  const plotMarks = Array.from(root.querySelectorAll('svg.wf-sm-plot rect, svg.wf-sm-plot path, svg.wf-sm-plot line, svg.wf-sm-plot text'))
    .filter(e => !e.classList.contains('wf-sm-hit') && visible(e));
  for (const t of root.querySelectorAll('.wf-sm-own-scale')) {
    if (!visible(t)) continue;
    const a = clip(t, t.getBoundingClientRect());
    if (a.height <= 0 || a.width <= 0) continue;
    for (const m of plotMarks) {
      const b = clip(m, m.getBoundingClientRect());
      if (b.height <= 0 || b.width <= 0) continue;
      const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ox > 0 && oy > 0) { problems.push('A6 scale tag meets a plot mark ' + (m.getAttribute('class') || m.tagName) + ' (' + ox.toFixed(1) + 'x' + oy.toFixed(1) + ')'); break; }
    }
  }
  // Fix round 4 (W3): nothing is half-drawn. A text fragment partly visible must be whole inside every clipping
  // ancestor (overflow not visible, the scroll box included): review 4 F3, the Horizontal grid's "1.28M" at
  // [248,153,278,165] under a scroll box ending at 154. A fragment wholly scrolled out is not on screen and is skipped.
  const clipOf = el => { let bx = { l: -1e9, t: -1e9, r: 1e9, b: 1e9 };
    for (let e = el.parentElement; e && e !== document.documentElement; e = e.parentElement) {
      if (getComputedStyle(e).overflow === 'visible') continue;
      const q = e.getBoundingClientRect();
      bx = { l: Math.max(bx.l, q.left), t: Math.max(bx.t, q.top), r: Math.min(bx.r, q.right), b: Math.min(bx.b, q.bottom) };
    }
    return bx; };
  const hw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let half = 0, halfEg = '';
  while ((tn = hw.nextNode())) {
    if (!tn.textContent.trim()) continue;
    const el = tn.parentElement;
    if (!visible(el) || el.closest('title, desc, style')) continue;
    let qs;
    if (el instanceof SVGElement) qs = [(el.closest('text') || el).getBoundingClientRect()];
    else { const rg = document.createRange(); rg.selectNodeContents(tn); qs = Array.from(rg.getClientRects()); }
    const cb = clipOf(el);
    for (const q of qs) {
      if (q.width < 0.5 || q.height < 0.5) continue;
      const vw = Math.min(q.right, cb.r) - Math.max(q.left, cb.l), vh = Math.min(q.bottom, cb.b) - Math.max(q.top, cb.t);
      if (vw <= 0.5 || vh <= 0.5) continue;
      if (q.left < cb.l - 0.5 || q.right > cb.r + 0.5 || q.top < cb.t - 0.5 || q.bottom > cb.b + 0.5) {
        half++;
        if (!halfEg) halfEg = '"' + tn.textContent.trim().slice(0, 28) + '" [' + [q.left, q.top, q.right, q.bottom].map(Math.round).join(',') + '] clip [' + [cb.l, cb.t, cb.r, cb.b].map(Math.round).join(',') + ']';
      }
    }
  }
  if (half) problems.push('W3 ' + half + ' text fragment(s) half-drawn by a clipping box, e.g. ' + halfEg);
  // Fix round 5 (Y3, review 5 item 4): a grid that scrolls by whole rows leaves no band of more than half a row pitch
  // unused under its last element (12 stores at 480x260 Horizontal: one 108 px row in a 112 px box, 96 px empty under
  // the key). Measured from the root's content box (inside its padding) to the lowest child's margin box. A row
  // taller than its box (the compact floor) is exempt: no state shows less; so is a compact grid (headers only: no
  // plot to give the room to, and a header row is never stretched).
  if (scroller && scroller.classList.contains('wf-sm-snap') && !scroller.querySelector('.wf-sm-compact')) {
    const cs = getComputedStyle(root);
    const contentBottom = card.bottom - parseFloat(cs.paddingBottom) - parseFloat(cs.borderBottomWidth);
    const lowest = Math.max(...Array.from(root.children).map(e => e.getBoundingClientRect().bottom + parseFloat(getComputedStyle(e).marginBottom)));
    const first = scroller.querySelector('.wf-sm-panel');
    const ph = first ? first.getBoundingClientRect().height : 0;
    const unused = contentBottom - lowest;
    if (ph > 0 && ph <= scroller.clientHeight + 0.5 && unused > (ph + 12) / 2 + 0.5) problems.push('Y3 scrolling grid leaves ' + Math.round(unused) + ' px unused under it (row pitch ' + Math.round(ph + 12) + ')');
  }
  const rc = VW.instances.host.receipts;
  if (rc.started !== rc.finished + rc.failed.length) problems.push('terminal events ' + rc.started + ' started, ' + rc.finished + ' finished, ' + rc.failed.length + ' failed');
  if (rc.failed.length) problems.push('renderingFailed ' + JSON.stringify(rc.failed).slice(0, 120));
  return { problems, texts: boxes.length, truncatedNames, floorRows };
}"""


def single_chart_case(browser, bundle, fixture, theme, width, height, extra=None):
    """Small multiples on with no Panel field: the single chart, identical (innerHTML + PNG) to the toggle off."""
    shots = {}
    for label, overlay in (('on', extra), ('off', render.deep_merge(extra or {}, {'smallMultiples': {'enabled': False}}))):
        config = render.mount_config(fixture, theme, width, height, overlay)
        ctx, page, errors = render.make_page(browser, width, height, bundle)
        try:
            page.evaluate('c => VW.mountVisual(c)', config)
            page.evaluate('VW.settle()')
            got = page.evaluate(SINGLE_JS)
            got['png'] = page.screenshot()
            got['errors'] = errors
            rc = page.evaluate('({started: VW.instances.host.receipts.started, finished: VW.instances.host.receipts.finished, failed: VW.instances.host.receipts.failed})')
            got['terminal'] = rc['started'] == rc['finished'] + len(rc['failed']) and not rc['failed']
        finally:
            ctx.close()
        shots[label] = got
    on, off = shots['on'], shots['off']
    problems = []
    if on['sm']:
        problems.append('SM on, no Panel: a .wf-sm layer was drawn (expected the single chart)')
    if not on['bars']:
        problems.append('SM on, no Panel: no single-chart .wf-bar drawn')
    if on['html'] != off['html']:
        problems.append(f'SM on, no Panel: host innerHTML differs from Small multiples off ({len(on["html"])} vs {len(off["html"])} chars)')
    if on['png'] != off['png']:
        problems.append('SM on, no Panel: screenshot differs from Small multiples off')
    if not on['terminal'] or not off['terminal']:
        problems.append('SM on/off, no Panel: rendering events not one terminal each')
    for label in ('on', 'off'):
        if shots[label]['errors']:
            problems.append(f'page errors ({label}) {shots[label]["errors"]}')
    return {'problems': problems, 'texts': 0, 'truncatedNames': 0, 'floorRows': 0, 'singleChart': True}


def main():
    bundle = render.OUT_ROOT / 'bundle' / 'visual.js'
    fixtures = render.load_fixtures('fixtures_sm.json')
    results, bad = [], 0
    try:
        with sync_playwright() as runner:
            browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
            only = sys.argv[1:]   # optional case-name substrings (a targeted re-run); none = the whole suite
            # N9: the shared matrix (light/dark x narrow/wide + HC wide) plus a small card, 300x200, in every theme.
            cases = [(n, fx, th, render.VIEWPORTS[vp]) for n, fx, th, vp in render.case_matrix(fixtures)]
            cases += [(f'{fx}__{th}__small', fx, th, SMALL) for fx in fixtures for th in ('light', 'dark', 'hc')]
            cases += [(f'{fx}__{th}__tiny', fx, th, TINY) for fx in fixtures for th in ('light', 'dark', 'hc')]
            overlays = {}
            for fx in list(fixtures):
                for pn, ov in PADDED.items():
                    for sz, (w, h) in (('tiny', TINY), ('small', SMALL)):
                        nm = f'{fx}__light__{sz}__{pn}'
                        cases.append((nm, fx, 'light', (w, h)))
                        overlays[nm] = ov
            # Fix round 7: a short card (1024x150) for every fixture, and the guide writer's E1-E4 cases.
            cases += [(f'{fx}__{th}__short', fx, th, SHORT) for fx in fixtures for th in ('light', 'dark', 'hc')]
            for fx in ROUND7:
                fixtures[fx] = ROUND7[fx]
                cases += [(f'{fx}__{th}__{w}x{h}', fx, th, (w, h)) for th in ('light', 'dark', 'hc') for w, h in ((480, 360), (1024, 560), SHORT)]
            # Fix round 4: review 4's two-panel data (a blank last driver; F1 dash, F2/F3 Horizontal rows) and its
            # 12-store data, all three styles, at the review's sizes in every theme, plus a size sweep from 200x150
            # (light) for the two-panel data: W1 (dash vs label) and W3 (nothing half-drawn) hold at every size.
            for fx in FIX4:
                fixtures[fx] = FIX4[fx]
                cases += [(f'{fx}__{th}__{w}x{h}', fx, th, (w, h)) for th in ('light', 'dark', 'hc') for w, h in FIX4_SIZES]
                if fx.startswith('r4-two-'):
                    cases += [(f'{fx}__light__sweep{w}x{h}', fx, 'light', (w, h)) for w, h in FIX4_SWEEP if (w, h) not in FIX4_SIZES]
            # Fix round 5: review 5's two-panel currency data (item 2: the Horizontal sub-lines at 360x520 overlapped once
            # the shared-names gutter narrowed the panels) and its 12-store data (item 4: the band under a scrolling
            # grid), three styles, review 4's sizes in every theme, plus the same light sweep for the two-panel data.
            for fx in FIX5:
                fixtures[fx] = FIX5[fx]
                cases += [(f'{fx}__{th}__{w}x{h}', fx, th, (w, h)) for th in ('light', 'dark', 'hc') for w, h in FIX4_SIZES]
                if fx.startswith('r5-duo-'):
                    cases += [(f'{fx}__light__sweep{w}x{h}', fx, 'light', (w, h)) for w, h in FIX4_SWEEP if (w, h) not in FIX4_SIZES]
            # Fix round 7: review 7's 48-case matrix (sideways scroll, text outside its panel, cut instructions, labels
            # over bars, dash overlaps).
            for i in range(48):
                fixture, theme, size, _desc = review7_case(i)
                fixtures[f'r7-mat{i:02d}'] = fixture
                cases.append((f'r7-mat{i:02d}__{theme}__{size[0]}x{size[1]}', f'r7-mat{i:02d}', theme, size))
            # Fix round 8: review 8's 72-case matrix, and its A6/A7 cases in all three styles.
            for i in range(72):
                fixture, theme, size = review8_case(i)
                fixtures[f'r8-mat{i:02d}'] = fixture
                cases.append((f'r8-mat{i:02d}__{theme}__{size[0]}x{size[1]}', f'r8-mat{i:02d}', theme, size))
            for i, st in REVIEW8_EXTRA:
                fixture, theme, size = review8_case(i, style=st)
                fixtures[f'r8-x{i:02d}-{st}'] = fixture
                cases.append((f'r8-x{i:02d}-{st}__{theme}__{size[0]}x{size[1]}', f'r8-x{i:02d}-{st}', theme, size))
            for name, fx, theme, size in cases:
                if only and not any(o in name for o in only):
                    continue
                width, height = size
                if fx in NO_PANEL:
                    out = single_chart_case(browser, bundle, fixtures[fx], theme, width, height, overlays.get(name))
                    results.append(dict(out, case=name))
                    if out['problems']:
                        bad += 1
                    continue
                config = render.mount_config(fixtures[fx], theme, width, height, overlays.get(name))
                ctx, page, errors = render.make_page(browser, width, height, bundle)
                try:
                    page.evaluate('c => VW.mountVisual(c)', config)
                    page.evaluate('VW.settle()')
                    out = page.evaluate(JS, MIN_PLOT_H)
                finally:
                    ctx.close()
                if errors:
                    out['problems'].append(f'page errors {errors}')
                results.append(dict(out, case=name))
                if out['problems']:
                    bad += 1
            browser.close()
    except Exception as error:
        print(f'SM_LAYOUT: HARNESS ERROR {error}')
        sys.exit(2)
    for r in results:
        if r['problems']:
            print('PROBLEM', r['case'], r['problems'][:4])
    texts = sum(r['texts'] for r in results)
    names = sum(r['truncatedNames'] for r in results)
    floor = [r['case'] for r in results if r.get('floorRows')]
    single = [r for r in results if r.get('singleChart')]
    print(f'single chart (SM on, no Panel) identical to SM off: {sum(1 for r in single if not r["problems"])}/{len(single)} case(s)')
    print(f'compact rows taller than their box (below the floor): {len(floor)} case(s) {floor[:6]}')
    print(f'SM_LAYOUT: {len(results) - bad}/{len(results)} cases clean; {texts} text boxes checked; {names} names ellipsized (by design)')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
