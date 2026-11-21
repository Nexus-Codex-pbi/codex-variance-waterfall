#!/usr/bin/env python3
"""Format pane vs main. Builds main's source (git archive main) into $VW_OUT/main-out with this harness's
build.cjs, mounts every legacy fixture in both bundles with the smallMultiples object absent, disabled,
"bogus" and disabled-with-every-hidden-setting-non-default, and compares the full getFormattingModel() JSON.
The intended differences are removed before comparing BY PROPERTY NAME (fix round 8 G1; until then the two new
cards were dropped whole by uid, so a property added to either card later could not be seen): every property of
NEW_CARD_PROPERTIES and ADDED is removed from both models, then a card left with no slice (only a card whose every
slice was a named property) is dropped. A new property on either card stays in the model and differs. ONE registered
text delta: REGISTERED_TEXT (the Codex Theme Mode description, shared round 2 B1, "Automatic follows ... the report
theme"), replaced by main's text on the branch model and counted. Nothing else may differ.

  python3 tests/pane_check.py        (needs node tests/build.cjs first; builds main on first run)
Prints "PANE: N/M formatting models identical to main (Small multiples and Content padding cards excluded)".
PANE_KEEP_SM=1 keeps both cards (sensitivity proof: every model must then differ). Exit 2 = harness error.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
# Suite roll 261116-fxb: properties added to pre-existing cards on purpose. Their slices (and a card's top-level toggle
# slot) are removed from BOTH models before comparing (main has none, so only this branch's model changes); everything
# else must still be identical. How many models held one is printed, so the filter is never silently idle.
# Fix round 9 (V4): codexTheme.keepReportColours removed (never certified); the Codex Theme card equals main's.
ADDED = [['background', 'show']]
# The two new cards, by property (capabilities.json objects smallMultiples and contentPadding at this round).
NEW_CARD_PROPERTIES = [['smallMultiples', p] for p in ('enabled', 'style', 'columns', 'maxPanels', 'independentScales', 'panelSort', 'panelOverflow')] \
    + [['contentPadding', p] for p in ('top', 'right', 'bottom', 'left')]
REGISTERED_TEXT = [('Automatic follows your Background colour; Dark and Light force the Codex look',
                    'Automatic follows your Background colour, or the report theme when none is set; Dark and Light force the Codex look')]
MODEL_JS = """([added, registered]) => {
  const m = VW.instances.host.visual.getFormattingModel();
  let text = 0;
  if (!window.PANE_KEEP_SM) { const walkText = x => { if (Array.isArray(x)) x.forEach(walkText); else if (x && typeof x === 'object') {
      for (const k in x) { if (typeof x[k] === 'string') { for (const [was, now] of registered) if (x[k] === now) { x[k] = was; text++; } } else walkText(x[k]); } } };
    walkText(m); }
  const hit = d => !!d && added.some(([o, p]) => d.objectName === o && d.propertyName === p);
  let removed = 0;
  const walk = x => { if (Array.isArray(x)) { for (let i = x.length - 1; i >= 0; i--) {
        const e = x[i]; if (e && (hit(e) || hit(e.control && e.control.properties && e.control.properties.descriptor))) { x.splice(i, 1); removed++; }
        else walk(e); } }
      else if (x && typeof x === 'object') {
        const t = x.topLevelToggle; if (t && hit(t.control && t.control.properties && t.control.properties.descriptor)) { delete x.topLevelToggle; removed++; }
        for (const k in x) walk(x[k]); } };
  if (!window.PANE_KEEP_SM) walk(m);
  // A card left with no slice in any group held only named properties: drop it (and its now-empty shell).
  const slices = c => (c.groups || []).reduce((n, g) => n + (g.slices || []).length + (g.container ? 1 : 0) + (g.topLevelToggle ? 1 : 0), 0)
      + (c.topLevelToggle ? 1 : 0);
  if (!window.PANE_KEEP_SM) m.cards = (m.cards || []).filter(c => slices(c) > 0);
  return JSON.stringify([m, removed, text]);
}"""
REMOVED = {}
TEXT = {}
VARIANTS = (
    ('absent', {}),
    ('disabled', {'smallMultiples': {'enabled': False}}),
    ('bogus', {'smallMultiples': {'enabled': 'bogus'}}),
    ('hidden', {'smallMultiples': {'enabled': False, 'style': 'baselineBars', 'columns': 5, 'maxPanels': 3,
                                   'independentScales': True, 'panelSort': 'alphabetical', 'panelOverflow': 'sumOther'}}),
)


def main_bundle():
    src = render.OUT_ROOT / 'main-src'
    out = render.OUT_ROOT / 'main-out'
    sha = subprocess.run(['git', '-C', str(REPO), 'rev-parse', 'main'], capture_output=True, text=True, check=True).stdout.strip()
    stamp = out / 'source-sha.txt'
    bundle = out / 'bundle' / 'visual.js'
    if bundle.exists() and stamp.exists() and stamp.read_text().strip() == sha:
        return bundle, sha
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    archive = subprocess.run(['git', '-C', str(REPO), 'archive', 'main'], capture_output=True, check=True).stdout
    subprocess.run(['tar', '-x', '-C', str(src)], input=archive, check=True)
    (src / 'tests').mkdir(exist_ok=True)
    for name in ('build.cjs', 'source-loader.cjs', 'style-loader.cjs'):
        shutil.copy(HERE / name, src / 'tests' / name)
    os.symlink(REPO / 'node_modules', src / 'node_modules')
    env = dict(os.environ, VW_OUT=str(out))
    subprocess.run(['node', str(src / 'tests' / 'build.cjs')], env=env, check=True, capture_output=True)
    stamp.write_text(sha + '\n')
    return bundle, sha


def models(browser, bundle, fixtures):
    out = {}
    for name, fx in fixtures.items():
        for variant, overlay in VARIANTS:
            config = render.mount_config(fx, 'light', 360, 520, overlay)
            ctx, page, errors = render.make_page(browser, 360, 520, bundle)
            try:
                if os.environ.get('PANE_KEEP_SM'):
                    page.evaluate('window.PANE_KEEP_SM = true')
                page.evaluate('c => VW.mountVisual(c)', config)
                page.evaluate('VW.settle()')
                m, removed, text = json.loads(page.evaluate(MODEL_JS, [ADDED + NEW_CARD_PROPERTIES, REGISTERED_TEXT]))
                TEXT[str(bundle)] = TEXT.get(str(bundle), 0) + (1 if text else 0)
                out[f'{name}/{variant}'] = json.dumps(m)
                REMOVED[str(bundle)] = REMOVED.get(str(bundle), 0) + (1 if removed else 0)
            finally:
                ctx.close()
            if errors:
                raise RuntimeError(f'page error in {name}/{variant}: {errors}')
    return out


def main():
    try:
        with sync_playwright() as runner:
            browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
            mb, sha = main_bundle()
            fixtures = render.load_fixtures()
            a = models(browser, mb, fixtures)
            b = models(browser, render.OUT_ROOT / 'bundle' / 'visual.js', fixtures)
            browser.close()
    except Exception as error:  # a harness failure is never "identical"
        print(f'PANE: HARNESS ERROR {error}')
        sys.exit(2)
    if not a or set(a) != set(b):
        print(f'PANE: HARNESS ERROR model sets differ ({len(a)} vs {len(b)})')
        sys.exit(2)
    diffs = [k for k in a if a[k] != b[k]]
    same = len(a) - len(diffs)
    print(f'PANE: {same}/{len(a)} formatting models identical to main {sha[:7]} (Small multiples and Content padding properties '
          f'{"KEPT" if os.environ.get("PANE_KEEP_SM") else "removed by name"})')
    print(f'PANE registered text delta (Codex Theme Mode description, B1): {TEXT.get(str(render.OUT_ROOT / "bundle" / "visual.js"), 0)}'
          f'/{len(b)} branch models, {TEXT.get(str(mb), 0)}/{len(a)} main models')
    print(f'PANE added properties {[".".join(x) for x in ADDED]}: present in {REMOVED.get(str(render.OUT_ROOT / "bundle" / "visual.js"), 0)}'
          f'/{len(b)} branch models, {REMOVED.get(str(mb), 0)}/{len(a)} main models (removed before comparing)')
    for d in diffs[:10]:
        print('PANE DIFF', d)
    sys.exit(0 if not diffs else 1)


if __name__ == '__main__':
    main()
