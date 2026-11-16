#!/usr/bin/env python3
"""Format pane vs main. Builds main's source (git archive main) into $VW_OUT/main-out with this harness's
build.cjs, mounts every legacy fixture in both bundles with the smallMultiples object absent, disabled,
"bogus" and disabled-with-every-hidden-setting-non-default, and compares the full getFormattingModel() JSON.
The intended differences, the new Small multiples card (uid smallMultiples-card) and the Content padding card
(uid contentPadding-card), are removed before
comparing; nothing else may differ.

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
MODEL_JS = """() => {
  const m = VW.instances.host.visual.getFormattingModel();
  if (!window.PANE_KEEP_SM) m.cards = (m.cards || []).filter(c => c.uid !== 'smallMultiples-card' && c.uid !== 'contentPadding-card');
  return JSON.stringify(m);
}"""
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
                out[f'{name}/{variant}'] = page.evaluate(MODEL_JS)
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
    print(f'PANE: {same}/{len(a)} formatting models identical to main {sha[:7]} (Small multiples and Content padding cards '
          f'{"KEPT" if os.environ.get("PANE_KEEP_SM") else "excluded"})')
    for d in diffs[:10]:
        print('PANE DIFF', d)
    sys.exit(0 if not diffs else 1)


if __name__ == '__main__':
    main()
