"""Registered certified-behaviour deltas (fix round 8): the ONLY ways a legacy render may differ from main 75cda48
beyond tests/legacy_raw.py's svg inline -> block CSS delta. Each is a NAMED NARROW delta: a condition read from the
fixture's saved objects, formats, theme and size BEFORE looking at the output, and a mechanical proof of what the
difference may be. A differing render whose difference is not removed by the masks of the deltas whose condition it
meets is UNREGISTERED. A registered delta that explains no differing render in a run is STALE (both printed).

  auto-follows-report-theme  (shared round 2, B1) Codex Theme Mode Automatic (or absent), page (report theme)
        background dark, no Background colour saved, Background > Show not off, not high contrast. Proof: the render
        equals main once every colour value (#rgb, #rrggbb, rgb(), rgba()) is masked on both sides. The pane's Mode
        description is registered in tests/pane_check.py (REGISTERED_TEXT).
  corner-accent-scales       (shared round 2, B2) Card signature on, a corner style (not Flat bar), the card's
        shorter inner side (viewport minus 2 x border width) under 156 px. Proof: equal once the style attribute of the
        two accent divs (codex-card-signature-tl / -br) is masked.
  scaling-comma              (shared round 2) a format whose comma Microsoft scales (a comma before the decimal
        point, at the end of the pattern, or before a literal). Proof: equal once number text (text nodes and
        accessible names) is masked, and geometry numbers are masked where text changed.
  literal-text-format        (shared rounds 2 and 3) a format with quoted, escaped or unquoted literal text, an
        exponent, a zero-padded integer, or an explicit negative section. Proof as scaling-comma, with the format's own
        literal texts (quoted, escaped, unquoted letters) removed from both sides first: the old copy dropped them.
Receipts (tooltip items, JSON) are compared the same way value by value; their pointer coordinates are geometry and may
move only where a text changed.
  grouping-follows-pattern   (shared eaaa4f22, owner 2026-11-20 "no comma by default") a format without a grouping
        comma in its integer part (including no format at all), or a `#,0...%` pattern. Proof: every text node and
        accessible name is equal once digit-group commas are stripped from both sides; geometry numbers may move only
        in a render where such a text changed (the narrower or wider text moves the layout). A render where the
        stripped texts are equal but the SET of texts differs (a label that now fits, an ellipsis that went) is
        counted apart as grouping-follows-pattern/fit, with the texts named.
  negative-rounds-to-zero    (shared fa1de0ba) a negative value whose printed digits are all zero prints as Power BI
        prints it: no "-" in a single-section format, the negative section (parentheses) where the format has one.
        Proof: the two texts hold no nonzero digit and are equal once "-", "+" and parentheses are removed.
  no-format-general          (shared fa1de0ba) no format saved: Power BI's General reading (exponent form past 15
        digits or below the smallest fixed text, at most three decimals). Proof: equal once number text is masked.
  explicit-colour-verbatim   (fix round 9 V4, owner 2026-11-21: "a colour the author set survives every theme mode
        verbatim outside high contrast"; the Keep report colours toggle, never certified, is removed) Codex Theme Mode
        forced (Dark, Light, Neon; not Automatic), not high contrast, at least one colour saved in the objects. Main
        replaced a saved ink under 4.5:1 (chrome under 1.3:1) on the mode's surface with the mode's default. Proof:
        the same number of colour values in the same places, and every colour that differs is, on the branch, one of
        the saved colours (#rrggbb, alpha ignored); those are put back to main's value before the other masks run.
Every number-format proof above is checked against the recorded reference by tests/nf_before_after.cjs (N2: legacy
grid).
  label-precision            (fix round 1, owner Desktop report 2026-11-22; coordinator ruling 2026-11-23 "ACCEPT")
        adjacent axis ticks never read alike, a bar label under K/M/B carries at least 3 significant digits, and a
        tooltip or accessible name is never coarser than its label. Any render (the proof is the narrow part). Proof:
        each changed text (text node, accessible name, receipt value) has the same characters around its numbers as
        main's, and every number that differs is FINER on the branch: more decimals, and rounding it to main's decimal
        count (half up or half even) gives main's number exactly ("2K" -> "1.76K", "1K" -> "1.2K", "3K" -> "2.5K").
        Those texts are put back to main's before the other masks run; geometry numbers may move only in a render
        where such a text changed (the wider text moves the layout).
        label-precision/led-fit (pre-cert round 2026-11-23): the wider label narrows the plot, so a bar drawn as LED
        segments (n = floor((span + 3) / 12)) may hold one segment fewer or more. Proof: once the texts are put back
        and geometry masked, the renders are equal apart from wf-led rects, the same bars in the same order, and each
        bar's segment count differs by at most 1 (sort-asc-h narrow: Actual 24 -> 23).
  currency-compact           (pre-cert round 2026-11-23; owner rulings 2026-11-22, CHANGELOG Unreleased "Currency under
        display units: ... axis ticks and bar labels drop trailing zeros ("$12.5K")") a currency format saved (a "$",
        "€", "£", "¥" or "[$" in it, or "Currency") and display units not off. Proof: each changed text has the same
        characters around its numbers as main's, and every number that differs is the same value with trailing
        fraction zeros dropped ("$20.00K" -> "$20K", "+$4.20K" -> "+$4.2K"); a unit main printed after a negative
        section's closing parenthesis is read inside it first (main "($9.50)K", branch "($9.5K)": the shared
        formatter places one unit inside the section, d77648c). Texts are put back to main's before the other masks;
        geometry may move only where such a text changed. Exercised by control.sh's model-format (5 renders).
  format-decimals            (1a38abb, owner Desktop report on abf05f1; coordinator ruling desk4 "register pin-literal /
        pin-negzero as the decimals change") Decimal Places never saved (labelSettings.decimalPlaces absent) and a
        saved format whose first numeric section has fraction digits ("#,0.0", "$#,0.00"): value labels, tooltips and
        accessible names print the format's decimals where main printed 0. Proof: each changed text, the format's
        literals removed, is main's text with its numbers printed finer (as label-precision), or a reading with no
        nonzero digit on both sides equal once sign, parentheses and fraction zeros are removed (shared formatter:
        -0.004 in "$#,0.00;($#,0.00)" prints "($0.00)", main "$0"). Texts are put back to main's before the other
        masks run; geometry may move, and a category label may truncate differently, only where such a text changed.
Known browser classes (KNOWN_BROWSER_CLASSES; not certified-behaviour deltas, so never STALE and not in NAMES): applied
by tests/control.sh to the branch render only, because tests/baselines were recorded on Chrome 152.0.7977.82.
  chrome-color-mix-serialisation  Chrome 157 serialises color-mix(in srgb, C P%, transparent) with the complement
        written out ("transparent 45%)"); Chrome 152 wrote "transparent)". The source string is unchanged since main
        75cda48 (src/shared/codexThemeSettings.ts, cardSignature.ts). Rewritten back where P + Q = 100 exactly.
        Seen only in codex-retired-neon (4 renders, not high contrast: no glow there).
"""
import re
from decimal import Decimal, ROUND_HALF_UP, ROUND_HALF_EVEN

COLOUR = re.compile(r'#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\([^)]*\)')
DIGIT_COMMA = re.compile(r'(?<=\d),(?=\d)')
TEXT_ATTRS = ('aria-label', 'aria-description', 'aria-roledescription', 'title', 'aria-valuetext')
ATTR = re.compile(r'([\w:-]+)="([^"]*)"')
TAG = re.compile(r'<[^>]*>')
NUMBER = re.compile(r'-?\d+(?:\.\d+)?(?:e[-+]?\d+)?')
ACCENT_STYLE = re.compile(r'(<div class="codex-card-signature codex-card-signature-(?:tl|br)"[^>]*?style=")[^"]*(")')

NAMES = ('auto-follows-report-theme', 'corner-accent-scales', 'scaling-comma', 'literal-text-format', 'grouping-follows-pattern',
         'negative-rounds-to-zero', 'no-format-general', 'explicit-colour-verbatim', 'label-precision', 'currency-compact',
         'format-decimals')
DARK_PAGES = {'#07071a'}
KNOWN_BROWSER_CLASSES = ('chrome-color-mix-serialisation',)
COLOR_MIX_157 = re.compile(r'(color-mix\(in srgb, (?:rgba?\([^()]*\)|#[0-9a-fA-F]+|[a-z]+) (\d+(?:\.\d+)?)%, transparent) '
                           r'(\d+(?:\.\d+)?)%\)')
CURRENCY = re.compile(r'[$€£¥]|\[\$')
LED = re.compile(r'[ \t]*<rect class="wf-led"[^>]*>(?:</rect>)?\n?')   # raw innerHTML or normalize.js lines
BAR = re.compile(r'<g aria-label="[^"]*" class="wf-bar"')


def chrome_color_mix(html):
    """chrome-color-mix-serialisation: Chrome 157's "C P%, transparent Q%)" (P + Q = 100) back to Chrome 152's
    "C P%, transparent)". Returns (html, number of rewrites)."""
    n = [0]

    def back(m):
        if Decimal(m.group(2)) + Decimal(m.group(3)) != 100:
            return m.group(0)
        n[0] += 1
        return m.group(1) + ')'
    return COLOR_MIX_157.sub(back, html), n[0]


def _is_currency(f):
    return bool(f) and (f.strip().lower() == 'currency' or bool(CURRENCY.search(f)))


UNIT_AFTER_PAREN = re.compile(r'\)(K|M|bn|B|T)(?![A-Za-z])')


def compacts(a, b):
    """currency-compact: b is a with currency amounts printed without trailing fraction zeros (and a unit main put
    after a negative section's parenthesis read inside it)."""
    moved = UNIT_AFTER_PAREN.sub(r'\1)', a)
    if a == b or NUMBER.sub('N', moved) != NUMBER.sub('N', b):
        return False
    a, dropped = moved, moved != a   # the unit read inside the parenthesis is itself the change
    for p, q in zip(NUMBER.findall(a), NUMBER.findall(b)):
        if p == q:
            continue
        if 'e' in p + q or _decimals(q) >= _decimals(p) or Decimal(p) != Decimal(q):
            return False
        dropped = True
    return dropped


def _compact_back(a, b):
    """b with every text that compacts main's text at the same position put back to main's (currency-compact)."""
    ta, tb = texts(a), texts(b)
    if len(ta) != len(tb):
        return b
    back, clash = {}, set()
    for x, y in zip(ta, tb):
        if compacts(x, y):
            if back.get(y, x) != x:
                clash.add(y)
            back[y] = x
    for y in clash:
        back.pop(y, None)
    if not back:
        return b
    return _map_text(b, lambda t: t.replace(t.strip(), back[t.strip()]) if t.strip() in back else t)


def _led_fit(a, b):
    """label-precision/led-fit: equal once wf-led rects are removed (geometry masked), same bars, and each bar's LED
    count within 1 of main's."""
    ga, gb = _mask_geometry(a), _mask_geometry(b)
    if LED.sub('', ga) != LED.sub('', gb):
        return False
    pa, pb = BAR.split(a), BAR.split(b)
    if len(pa) != len(pb) or len(pa) < 2:
        return False
    # Each part after a split is one bar's markup up to the next bar (the LED rects sit inside their bar's group).
    return all(abs(len(LED.findall(x)) - len(LED.findall(y))) <= 1 for x, y in zip(pa[1:], pb[1:])) and ga != gb


def _unquoted(f):
    return re.sub(r'"[^"]*"|\'[^\']*\'|\\.', '', f)


def format_classes(f):
    """Which number-format deltas a saved format string can meet (None = no format)."""
    out = set()
    if f is None or f == '':
        out |= {'grouping-follows-pattern', 'no-format-general'}
        return out
    u = _unquoted(f)
    sections = u.split(';')
    for s in sections:
        integer = re.split(r'\.', s)[0]
        digits = re.search(r'[0#][0#,]*', integer)
        has_group = bool(digits and re.search(r'[0#],+[0#]', digits.group(0)))
        if not has_group or '%' in s:
            out.add('grouping-follows-pattern')
    if re.search(r'[0#],+(?=\.|;|$|[^0#,])', u):
        out.add('scaling-comma')
    if re.search(r'"|\'|\\', f) or re.search(r'[Ee][+-]?0', u) or re.search(r'(?:^|;)0{2,}(?:$|;|\.)', u) \
            or ';' in u or re.search(r'[A-DF-Za-df-z~]', u):
        out.add('literal-text-format')
    return out


def _hex(c):
    """A colour value as lower-case #rrggbb (alpha dropped), or None (a CSS name is not read)."""
    c = c.strip().lower()
    m = re.fullmatch(r'#([0-9a-f]{6})(?:[0-9a-f]{2})?', c)
    if m:
        return '#' + m.group(1)
    m = re.fullmatch(r'#([0-9a-f])([0-9a-f])([0-9a-f])', c)
    if m:
        return '#' + ''.join(x * 2 for x in m.groups())
    m = re.fullmatch(r'rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,[^)]*)?\)', c)
    if m:
        return '#' + ''.join(f'{int(x):02x}' for x in m.groups())
    return None


def saved_colours(objects):
    """Every colour saved in the objects (a {'solid': {'color': ...}} fill), as #rrggbb."""
    out = set()

    def walk(x):
        if isinstance(x, dict):
            s = x.get('solid')
            if isinstance(s, dict) and isinstance(s.get('color'), str) and _hex(s['color']):
                out.add(_hex(s['color']))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(objects or {})
    return out


def _verbatim(cond, a, b):
    """explicit-colour-verbatim: b with each differing colour that is a saved colour put back to a's value."""
    saved = {c.split(':', 1)[1] for c in cond if isinstance(c, str) and c.startswith('saved-colour:')}
    ca, cb = list(COLOUR.finditer(a)), list(COLOUR.finditer(b))
    if not saved or len(ca) != len(cb):
        return b
    out, at = [], 0
    for x, y in zip(ca, cb):
        if x.group(0) != y.group(0) and _hex(y.group(0)) in saved:
            out.append(b[at:y.start()] + x.group(0))
            at = y.end()
    return ''.join(out) + b[at:] if out else b


def conditions(objects, formats, theme, viewport):
    """The registered deltas whose condition this render meets (read from inputs only)."""
    o = objects or {}
    cond = set()
    mode = (o.get('codexTheme') or {}).get('mode')
    bg = o.get('background') or {}
    if theme == 'dark' and mode in (None, 'auto') and bg.get('backgroundColor') is None and bg.get('show') is not False:
        cond.add('auto-follows-report-theme')
    sig = o.get('cardSignature') or {}
    border = o.get('visualBorder') or {}
    bw = (border.get('width', 1) if border.get('show') else 0) or 0
    if sig.get('show') and sig.get('style', 'corner') != 'flatBar' and min(viewport) - 2 * bw < 156:
        cond.add('corner-accent-scales')
    if theme != 'hc' and mode not in (None, 'auto'):
        saved = saved_colours(o)
        if saved:
            cond.add('explicit-colour-verbatim')
            cond |= {'saved-colour:' + c for c in saved}
    cond.add('negative-rounds-to-zero')   # any format: the proof itself is the narrow part
    cond.add('label-precision')           # any render: the proof itself is the narrow part
    units = [(o.get(k) or {}).get('displayUnits') for k in ('labelSettings', 'axisSettings')]
    if any(_is_currency(f) for f in (formats or {}).values()) and not all(u == 'none' for u in units):
        cond.add('currency-compact')
    fmts = list((formats or {}).values()) or [None]
    for f in fmts:
        cond |= format_classes(f)
    if (o.get('labelSettings') or {}).get('decimalPlaces') is None \
            and any(f and re.search(r'\.[0#]*0', _unquoted(f).split(';')[0]) for f in fmts):
        cond.add('format-decimals')
    return cond


def _decimals_same(a, b, formats):
    """format-decimals: b is a printed at the format's decimals (see the module doc)."""
    def lit(t):
        for x in literals(formats):
            t = t.replace(x, '')
        return t.strip()
    x, y = lit(a), lit(b)
    if refines(x, y):
        return True
    zero = lambda t: re.sub(r'(\d)\.0+(?!\d)', r'\1', _nrz(t))
    return bool(re.search(r'\d', x)) and not re.search(r'[1-9]', x + y) and zero(x) == zero(y)


def _decimals_back(a, b, formats):
    """b with every text that is main's at the format's decimals put back to main's (format-decimals)."""
    ta, tb = texts(a), texts(b)
    if len(ta) != len(tb):
        return b
    back, clash = {}, set()
    for x, y in zip(ta, tb):
        if x != y and _decimals_same(x, y, formats):
            if back.get(y, x) != x:
                clash.add(y)
            back[y] = x
    for y in clash:
        back.pop(y, None)
    if not back:
        return b
    return _map_text(b, lambda t: t.replace(t.strip(), back[t.strip()]) if t.strip() in back else t)


def texts(html):
    """Text nodes and accessible-name attribute values, in document order."""
    out = [t for t in (x.strip() for x in TAG.split(html)) if t]
    for m in ATTR.finditer(html):
        if m.group(1) in TEXT_ATTRS and m.group(2):
            out.append(m.group(2))
    return out


def _map_text(html, fn):
    """Apply fn to text nodes and accessible-name values only."""
    def attr(m):
        return f'{m.group(1)}="{fn(m.group(2))}"' if m.group(1) in TEXT_ATTRS else m.group(0)
    parts = re.split(r'(<[^>]*>)', html)
    return ''.join(ATTR.sub(attr, p) if p.startswith('<') else fn(p) for p in parts)


def _mask_geometry(html):
    """Numbers inside tag attributes other than accessible names (x, width, transform, style lengths)."""
    def attr(m):
        return m.group(0) if m.group(1) in TEXT_ATTRS else f'{m.group(1)}="{NUMBER.sub("N", m.group(2))}"'
    return re.sub(r'<[^>]*>', lambda t: ATTR.sub(attr, t.group(0)), html)


def _nrz(t):
    """A text with no nonzero digit, without its sign and parentheses ("-0.0%" and "(0.0%)" -> "0.0%")."""
    return re.sub(r'[-+()\u2212]', '', t) if re.search(r'\d', t) and not re.search(r'[1-9]', t) else t


GEN_NUM = re.compile(r'-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?')
HALF_THOUSANDTH = Decimal('5e-4') + Decimal('1e-12')
PART_IN_1E15 = Decimal('1e-15')


def _general_same(a, b):
    """Same text around the numbers, and each number pair the same value: equal, or within three-decimal rounding
    (5e-4), or within one part in 1e15 (a 15-digit General reading)."""
    a2, b2 = DIGIT_COMMA.sub('', a), DIGIT_COMMA.sub('', b)
    if GEN_NUM.sub('N', a2) != GEN_NUM.sub('N', b2):
        return False
    # Fix round 9 (V3): read as exact decimals. float() of the 309-digit text of +-1.7976931348623157e308 printed at 16
    # significant digits ("1797693134862316" + 293 zeros, past the largest double) is inf, so the pair read as unequal
    # although the two texts differ by 1.669e-16 of the value (sm-extreme, every theme).
    xa, xb = [Decimal(x) for x in GEN_NUM.findall(a2)], [Decimal(x) for x in GEN_NUM.findall(b2)]
    return bool(xa) and len(xa) == len(xb) and all(x == y or abs(x - y) <= HALF_THOUSANDTH or abs(x - y) <= abs(x) * PART_IN_1E15
                                                   for x, y in zip(xa, xb))


def _general(t):
    return GEN_NUM.sub('N', DIGIT_COMMA.sub('', t))


def literals(formats):
    """The literal texts of the saved formats (quoted, escaped, unquoted letter runs), longest first."""
    out = set()
    for f in (formats or {}).values():
        if not f:
            continue
        for q in re.findall(r'"[^"]*"|\'[^\']*\'|\\.', f):
            out.add(q[1:] if q[0] == '\\' else q[1:-1])
        out |= set(re.findall(r'[A-DF-Za-df-z]+', _unquoted(f)))
    return sorted((x for x in out if x.strip()), key=len, reverse=True)


def _decimals(n):
    return len(n.split('.')[1]) if '.' in n else 0


def refines(a, b):
    """label-precision: b is a with one or more numbers printed finer (more decimals, rounding back to a's number)."""
    if a == b or NUMBER.sub('N', a) != NUMBER.sub('N', b):
        return False
    finer = False
    for p, q in zip(NUMBER.findall(a), NUMBER.findall(b)):
        if p == q:
            continue
        if 'e' in p + q or _decimals(q) <= _decimals(p):
            return False
        step = Decimal(1).scaleb(-_decimals(p))
        if Decimal(p) not in (Decimal(q).quantize(step, rounding=ROUND_HALF_UP), Decimal(q).quantize(step, rounding=ROUND_HALF_EVEN)):
            return False
        finer = True
    return finer


def _precision_back(a, b):
    """b with every text that refines main's text at the same position put back to main's (label-precision)."""
    ta, tb = texts(a), texts(b)
    if len(ta) != len(tb):
        return b
    back, clash = {}, set()
    for x, y in zip(ta, tb):
        if refines(x, y):
            if back.get(y, x) != x:
                clash.add(y)
            back[y] = x
    for y in clash:
        back.pop(y, None)
    if not back:
        return b
    return _map_text(b, lambda t: t.replace(t.strip(), back[t.strip()]) if t.strip() in back else t)


def explain_rec(cond, a, b, formats=None, layout_moved=False):
    """Receipts JSON: the same masks value by value; 'coordinates' may differ only where some text changed, here or
    (layout_moved, pre-cert round 2026-11-23) in the render's html under label-precision or currency-compact: the
    interaction script aims at bar centres, which follow the moved layout although no tooltip text changed."""
    import json
    if a == b:
        return [], 0, None
    try:
        ja, jb = json.loads(a), json.loads(b)
    except ValueError:
        return None
    sa, sb = [], []

    def flat(x, out, path=''):
        if isinstance(x, dict):
            for k in sorted(x):
                flat(x[k], out, path + '/' + k)
        elif isinstance(x, list):
            for i, e in enumerate(x):
                flat(e, out, path + f'[{i}]' if not path.endswith('coordinates') else path)
        else:
            out.append((path, x))
    flat(ja, sa)
    flat(jb, sb)
    if [p for p, _ in sa] != [p for p, _ in sb]:
        return None
    pairs = [(p, x, y) for (p, x), (_, y) in zip(sa, sb) if x != y]
    text_changed = [(x, y) for p, x, y in pairs if isinstance(x, str)]
    geometry = [(x, y) for p, x, y in pairs if not isinstance(x, str)]
    pointer = ('coordinates', '/pos/x', '/pos/y')
    if geometry and not ((text_changed or layout_moved) and all(p.endswith(pointer) for p, x, y in pairs if not isinstance(x, str))):
        return None
    if not text_changed:
        return [], 0, None   # pointer coordinates only, following the html's registered text delta
    used, nodes = set(), 0
    for x, y in text_changed:
        e = explain(cond, x, y, formats, text_only=True)
        if e is None:
            return None
        used |= set(e[0])
        nodes += e[1]
    return sorted(used), nodes, None


def explain(cond, a, b, formats=None, text_only=False):
    """(deltas used, nodes changed by grouping, fit-change detail) when cond's masks make a == b, else None.
    a, b: main and branch serialisations (raw innerHTML or normalised DOM text); text_only: a and b are one text."""
    if text_only:
        if a == b:
            return [], 0, None
        if 'grouping-follows-pattern' in cond and DIGIT_COMMA.sub('', a) == DIGIT_COMMA.sub('', b):
            return ['grouping-follows-pattern'], 1, None
        if 'label-precision' in cond and refines(a, b):
            return ['label-precision'], 0, None
        if 'format-decimals' in cond and _decimals_same(a, b, formats):
            return ['format-decimals'], 0, None
        if 'currency-compact' in cond and compacts(a, b):
            return ['currency-compact'], 0, None
        if (_nrz(a) != a or _nrz(b) != b) and _nrz(a) == _nrz(b):
            return ['negative-rounds-to-zero'], 0, None
        if 'no-format-general' in cond and _general_same(a, b):
            return ['no-format-general'], 0, None
        if cond & {'scaling-comma', 'literal-text-format'}:
            def mt(t):
                for lit in literals(formats):
                    t = t.replace(lit, '')
                return NUMBER.sub('N', DIGIT_COMMA.sub('', t)).strip()
            if mt(a) == mt(b):
                return sorted(cond & {'scaling-comma', 'literal-text-format'}), 0, None
        return None
    if a == b:
        return [], 0, None
    used = []
    if 'explicit-colour-verbatim' in cond:
        b2 = _verbatim(cond, a, b)
        if b2 != b:
            used.append('explicit-colour-verbatim')
            b = b2
        if a == b:
            return used, 0, None
    if 'currency-compact' in cond:
        b2 = _compact_back(a, b)
        if b2 != b:
            used.append('currency-compact')
            b = b2
        if a == b:
            return used, 0, None
    if 'format-decimals' in cond:
        b2 = _decimals_back(a, b, formats)
        if b2 != b:
            used.append('format-decimals')
            b = b2
        if a == b:
            return used, 0, None
    if 'label-precision' in cond:
        b2 = _precision_back(a, b)
        if b2 != b:
            used.append('label-precision')
            b = b2
        if a == b:
            return used, 0, None
    if 'auto-follows-report-theme' in cond:
        a2, b2 = COLOUR.sub('C', a), COLOUR.sub('C', b)
        if a2 != a or b2 != b:
            if (a2, b2) != (a, b) and a != b:
                used.append('auto-follows-report-theme')
            a, b = a2, b2
        if a == b:
            return used, 0, None
    if 'corner-accent-scales' in cond:
        a2, b2 = ACCENT_STYLE.sub(r'\1S\2', a), ACCENT_STYLE.sub(r'\1S\2', b)
        if a2 == b2 and a != b:
            return used + ['corner-accent-scales'], 0, None
        if (a2, b2) != (a, b):
            used.append('corner-accent-scales')
        a, b = a2, b2
    nodes = 0
    ta, tb = texts(a), texts(b)
    number_deltas = []
    fns = []
    if 'grouping-follows-pattern' in cond:
        nodes = sum(1 for x, y in zip(ta, tb) if x != y and DIGIT_COMMA.sub('', x) == DIGIT_COMMA.sub('', y))
        if nodes:
            number_deltas.append('grouping-follows-pattern')
            fns.append(lambda t: DIGIT_COMMA.sub('', t))
    if cond & {'scaling-comma', 'literal-text-format'}:
        def mt(t):
            for lit in literals(formats):
                t = t.replace(lit, '')
            return NUMBER.sub('N', DIGIT_COMMA.sub('', t)).strip()
        if any(x != y and mt(x) == mt(y) for x, y in zip(ta, tb)):
            number_deltas += sorted(cond & {'scaling-comma', 'literal-text-format'})
            fns.append(mt)
    if any(x != y and (_nrz(x) != x or _nrz(y) != y) and _nrz(x) == _nrz(y) for x, y in zip(ta, tb)):
        number_deltas.insert(0, 'negative-rounds-to-zero')
        fns.insert(0, _nrz)
    if 'no-format-general' in cond and any(x != y and _general_same(x, y) for x, y in zip(ta, tb)) \
            and all(x == y or _general_same(fns[0](x) if fns else x, fns[0](y) if fns else y) or _general_same(x, y)
                    or (_nrz(x) == _nrz(y)) or DIGIT_COMMA.sub('', x) == DIGIT_COMMA.sub('', y) for x, y in zip(ta, tb) if _general(x) != x):
        number_deltas.append('no-format-general')
        fns.append(_general)
    if not fns:
        # label-precision / currency-compact alone: the texts are main's again; the layout may follow the text.
        text_deltas = [u for u in used if u in ('label-precision', 'currency-compact', 'format-decimals')]
        if not text_deltas:
            return None
        if _mask_geometry(a) == _mask_geometry(b):
            return used, 0, None
        if 'label-precision' in text_deltas and _led_fit(a, b):
            return used + ['label-precision/led-fit'], 0, None
        # The changed number text moved the layout so a category label truncates differently (as the number deltas'
        # fit change below; pre-cert round 2026-11-23, legacy_raw pin-currency-compact narrow: "Act..." -> "Actual").
        trunc = _truncations(a, b, ta, tb)
        if trunc:
            return used + [d + '/fit' for d in text_deltas], 0, {'truncation main -> branch': trunc[:8]}
        return None

    def fn(t):   # the masks of every delta that applies, composed in order
        for m in fns:
            t = m(t)
        return t
    a2, b2 = _map_text(a, fn), _map_text(b, fn)
    if a2 == b2 or _mask_geometry(a2) == _mask_geometry(b2):
        return used + number_deltas, nodes, None
    # Fit change: the number text became narrower or wider, so the layout moved and a category label now truncates
    # differently (or no longer truncates). Same elements (skeleton with every text replaced), every text pair equal
    # under the mask or one the truncation of the other. Counted apart, with the texts named.
    trunc = _truncations(a, b, ta, tb, fn)
    if trunc is None:
        return None
    return used + [d + '/fit' for d in number_deltas], nodes, {'truncation main -> branch': trunc[:8]}


def _truncations(a, b, ta, tb, fn=lambda t: t):
    """Fit change: same elements (skeleton with every text replaced, geometry masked) and every text pair equal under
    fn or one the truncation of the other. The truncated pairs, or None."""
    skel = lambda h: _mask_geometry(_map_text(h, lambda t: 'T' if t.strip() else t))
    if len(ta) != len(tb) or skel(a) != skel(b):
        return None
    cut = lambda t: t[:-3] if t.endswith('...') else t[:-1] if t.endswith('\u2026') else None
    trunc = []
    for x, y in zip(ta, tb):
        if fn(x) == fn(y):
            continue
        cx, cy = cut(x), cut(y)
        if (cx is not None and (y.startswith(cx) or (cy is not None and (cy.startswith(cx) or cx.startswith(cy))))) \
                or (cy is not None and x.startswith(cy)):
            trunc.append((x, y))
            continue
        return None
    return trunc
