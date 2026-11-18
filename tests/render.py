#!/usr/bin/env python3
"""Render the Variance Waterfall bundle in headless Chrome and save normalised DOM + PNG per case.

  python3 tests/render.py --out DIR [--overlay JSON] [--cases SUBSTR,...] [--fixtures a,b] [--fixture-file F] [--no-png]

Needs the bundle from `node tests/build.cjs` ($VW_OUT/bundle/visual.js).
Each fixture in tests/fixtures.json is {rows, objects, ...config}; --overlay is deep-merged OVER the
fixture's objects (so a variant such as smallMultiples.enabled reaches every case). reduced_motion is
emulated so the shared settle() motion helper is a no-op. Adapted from the pbiProgressBarCard harness.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT_ROOT = Path(os.environ.get('VW_OUT', '/tmp/vw-multiples-harness'))
CHROME = os.environ.get('VW_CHROME', '/usr/bin/google-chrome')
# Document mode of the harness page (fix round 4): 'standards' writes <!doctype html> first (Power BI hosts a visual in
# a standards-mode iframe), the default since every suite was run once in each mode with identical results; 'quirks'
# omits it (every round before fix round 4). VW_DOCMODE overrides the default.
DOCMODE = os.environ.get('VW_DOCMODE', 'standards')

VIEWPORTS = {'narrow': (360, 520), 'wide': (1024, 560)}
THEMES = {
    'light': {'pageBackground': '#ffffff'},
    'dark': {'pageBackground': '#07071a'},
    'hc': {'pageBackground': '#000000', 'highContrast': True},
}
# Fixture keys copied verbatim into the mount config (everything except rows/objects).
PASSTHROUGH = ('segment', 'formats', 'noDataView', 'noValues', 'licencePlans', 'noLicenseManager', 'licenceReject',
               'categoryObjects', 'categoryOrder', 'zeroRows', 'editMode', 'hcForeground', 'hcBackground', 'allowInteractions')


def strings():
    return json.loads((HERE.parent / 'stringResources' / 'en-US' / 'resources.resjson').read_text())


def deep_merge(a, b):
    out = dict(a or {})
    for key, value in (b or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def case_matrix(fixtures):
    cases = []
    for fx in fixtures:
        for theme in ('light', 'dark'):
            for vp in ('narrow', 'wide'):
                cases.append((f'{fx}__{theme}__{vp}', fx, theme, vp))
        cases.append((f'{fx}__hc__wide', fx, 'hc', 'wide'))
    return cases


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_fixtures(name='fixtures.json'):
    return json.loads((HERE / name).read_text())


def make_page(browser, width, height, bundle, docmode=None):
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1, reduced_motion='reduce')
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    mode = docmode or DOCMODE
    if mode not in ('standards', 'quirks'):
        raise ValueError(f'VW_DOCMODE must be standards or quirks, not {mode!r}')
    page.set_content(('<!doctype html>' if mode == 'standards' else '') + '<html><head></head><body style="margin:0"></body></html>')
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(HERE / 'host.js'))
    page.add_script_tag(path=str(HERE / 'normalize.js'))
    return context, page, errors


def mount_config(fixture, theme, width, height, overlay=None, extra=None):
    config = deep_merge({'width': width, 'height': height, 'rows': fixture['rows'],
                         'objects': deep_merge(fixture.get('objects', {}), overlay or {}), 'strings': strings()}, THEMES[theme])
    for key in PASSTHROUGH:
        if key in fixture:
            config[key] = fixture[key]
    config.update(extra or {})
    return config


def render_case(browser, bundle, name, fixture, theme, vp, overlay, out_dir, png=True, dom_out=True, extra=None):
    width, height = VIEWPORTS[vp] if isinstance(vp, str) else vp
    config = mount_config(fixture, theme, width, height, overlay, extra)
    context, page, errors = make_page(browser, width, height, bundle)
    result = {'case': name, 'pageErrors': errors}
    try:
        page.evaluate('c => VW.mountVisual(c)', config)
        page.evaluate('VW.settle()')
        dom = page.evaluate('vwSerialize()')
        receipts = page.evaluate('({failed: VW.instances.host.receipts.failed, started: VW.instances.host.receipts.started, finished: VW.instances.host.receipts.finished})')
        result.update({'renderingFailed': len(receipts['failed']), 'failedDetail': receipts['failed'], 'started': receipts['started'], 'finished': receipts['finished']})
        if dom_out:
            (out_dir / 'dom').mkdir(parents=True, exist_ok=True)
            (out_dir / 'dom' / f'{name}.txt').write_text(dom)
        result['domSha256'] = sha(dom.encode())
        if png:
            (out_dir / 'png').mkdir(parents=True, exist_ok=True)
            shot = page.screenshot(path=str(out_dir / 'png' / f'{name}.png'))
            result['pngSha256'] = sha(shot)
    except Exception as error:  # a render exception is a finding, never swallowed silently
        result['exception'] = str(error)
    finally:
        result['pageErrors'] = errors
        context.close()
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--overlay', default='{}')
    ap.add_argument('--cases', default='')
    ap.add_argument('--fixtures', default='')
    ap.add_argument('--fixture-file', default='fixtures.json')
    ap.add_argument('--bundle', default='')
    ap.add_argument('--no-png', action='store_true')
    ap.add_argument('--no-dom', action='store_true')
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    overlay = json.loads(args.overlay)
    fixtures = load_fixtures(args.fixture_file)
    names = args.fixtures.split(',') if args.fixtures else list(fixtures.keys())
    filters = [c for c in args.cases.split(',') if c]
    cases = [c for c in case_matrix(names) if not filters or any(f in c[0] for f in filters)]
    bundle = Path(args.bundle) if args.bundle else OUT_ROOT / 'bundle' / 'visual.js'
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    results = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=CHROME, headless=True, args=['--no-sandbox'])
        for name, fx, theme, vp in cases:
            results.append(render_case(browser, bundle, name, fixtures[fx], theme, vp, overlay, out_dir, not args.no_png, not args.no_dom))
        browser.close()
    (out_dir / 'results.json').write_text(json.dumps(results, indent=1))
    bad = [r for r in results if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed')]
    print(json.dumps({'cases': len(results), 'withFindings': len(bad), 'out': str(out_dir)}))
    for r in bad:
        print('FINDING', json.dumps({k: r.get(k) for k in ('case', 'exception', 'pageErrors', 'renderingFailed', 'failedDetail')}))


if __name__ == '__main__':
    main()
