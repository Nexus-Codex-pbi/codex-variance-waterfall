#!/usr/bin/env bash
# P10. Package check in SCRATCH COPIES only (never `pbiviz package` in the working tree):
#   1. record the working-tree dist/ sha256 of the shipped 1.0.0.19 package
#   2. git archive HEAD -> $VW_OUT/pkg/head, git archive main -> $VW_OUT/pkg/main (node_modules symlinked)
#   3. pbiviz package in each copy; unzip the HEAD package and grep it:
#      smallMultiples present, harness sentinel / test files absent
#   4. print both package sizes; re-check the working-tree dist sha256 and a clean tracked tree
#   5. (fix round 3) content.css is non-empty and holds every class selector of style/visual.less, and the same check
#      FAILS on a negative-control copy of HEAD built without the stylesheet import
# Exit 1 on any failed assertion. If a run is interrupted, do not kill pbiviz: `pgrep -f pbiviz`, wait,
# then compare the dist sha256 with the value printed in step 1.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
export VW_OUT="${VW_OUT:-/tmp/vw-multiples-harness}"
cd "$REPO"
SHIPPED=$(ls dist/*1.0.0.19.pbiviz 2>/dev/null | head -1)
fail=0
say() { echo "PACKAGE_CHECK $*"; }
bad() { echo "PACKAGE_CHECK FAIL $*"; fail=1; }

[ -n "$SHIPPED" ] || { bad "no dist/*1.0.0.19.pbiviz in the working tree"; exit 1; }
BEFORE=$(sha256sum "$SHIPPED" | cut -d' ' -f1)
say "working-tree $(basename "$SHIPPED") sha256 before: $BEFORE"

PKG="$VW_OUT/pkg"
rm -rf "$PKG" && mkdir -p "$PKG"
build_copy() {  # name ref
  local dir="$PKG/$1"
  mkdir -p "$dir"
  git archive "$2" | tar -x -C "$dir"
  ln -s "$REPO/node_modules" "$dir/node_modules"
  ( cd "$dir" && pbiviz package > "$PKG/$1-package.log" 2>&1 )
  local rc=$?
  say "$1 ($2 $(git rev-parse --short "$2")): pbiviz package exit $rc"
  tail -3 "$PKG/$1-package.log" | sed "s/^/PACKAGE_CHECK   $1 log: /"
  [ $rc -eq 0 ] || bad "$1 package failed"
}
build_copy head HEAD
build_copy main main
# Negative control (fix round 3): a copy of HEAD whose visual.ts never imports the stylesheet, the defect a sibling
# visual shipped (its ABC styles never reached the package while the harness injected them). The css assertion below
# must FAIL on this package, or the assertion cannot see the defect.
nocss_copy() {
  local dir="$PKG/nocss"
  mkdir -p "$dir"
  git archive HEAD | tar -x -C "$dir"
  ln -s "$REPO/node_modules" "$dir/node_modules"
  python3 - "$dir/src/visual.ts" <<'PY'
import sys
p = sys.argv[1]; s = open(p).read(); a = 'import "./../style/visual.less";\n'
assert s.count(a) == 1, 'stylesheet import not found exactly once'
open(p, 'w').write(s.replace(a, ''))
PY
  ( cd "$dir" && pbiviz package > "$PKG/nocss-package.log" 2>&1 )
  local rc=$?
  say "nocss (HEAD minus the stylesheet import): pbiviz package exit $rc"
  [ $rc -eq 0 ] || bad "nocss package failed"
}
nocss_copy
# content.css: non-empty and holding every class selector of style/visual.less (selectors only: comments removed, and
# only the text before each "{" is read, so a class named in a comment or a value cannot pass for a shipped rule).
css_check() {  # label pbiviz-file -> prints CSS lines, exit 0 when every selector is present
  python3 - "$REPO/style/visual.less" "$2" "$1" <<'PY'
import json, re, sys, zipfile
less, pkg, label = sys.argv[1:4]
src = re.sub(r'/\*.*?\*/', '', open(less).read(), flags=re.S)
src = re.sub(r'(^|[^:])//[^\n]*', r'\1', src)
selectors = set()
for chunk in re.findall(r'([^{};]*)\{', src):
    for m in re.finditer(r'(?<![\w-])\.(-?[A-Za-z_][\w-]*)', chunk):
        selectors.add(m.group(1))
z = zipfile.ZipFile(pkg)
res = [n for n in z.namelist() if n.startswith('resources/') and n.endswith('.pbiviz.json')]
content = json.loads(z.read(res[0])).get('content', {}) if res else {}
css = content.get('css') or ''
missing = sorted(c for c in selectors if not re.search(r'\.' + re.escape(c) + r'(?![\w-])', css))
print(f'PACKAGE_CHECK CSS {label}: content keys {sorted(content)}; content.css {len(css)} chars; '
      f'{len(selectors) - len(missing)}/{len(selectors)} visual.less class selectors present')
if missing: print(f'PACKAGE_CHECK CSS {label}: missing e.g. {missing[:6]}')
sys.exit(0 if css.strip() and selectors and not missing else 1)
PY
}
NOCSS_FILE=$(ls "$PKG"/nocss/dist/*.pbiviz 2>/dev/null | head -1)
if [ -n "$NOCSS_FILE" ]; then
  if css_check nocss "$NOCSS_FILE"; then bad "negative control: the css check PASSED a package built without the stylesheet import"
  else say "negative control: the css check fails a package built without the stylesheet import, as required"; fi
else bad "no nocss package for the negative control"; fi

HEAD_FILE=$(ls "$PKG"/head/dist/*.pbiviz 2>/dev/null | head -1)
MAIN_FILE=$(ls "$PKG"/main/dist/*.pbiviz 2>/dev/null | head -1)
if [ -n "$HEAD_FILE" ]; then
  mkdir -p "$PKG/unzipped"
  python3 - "$HEAD_FILE" "$PKG/unzipped" <<'PY'
import sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
for i in z.infolist():
    print('PACKAGE_CHECK   entry:', i.filename, i.file_size)
z.extractall(sys.argv[2])
PY
  css_check head "$HEAD_FILE" || bad "content.css missing, empty or short of visual.less class selectors"
  RES=$(ls "$PKG"/unzipped/resources/*.pbiviz.json 2>/dev/null | head -1)
  [ -n "$RES" ] || bad "no resources/*.pbiviz.json in the package"
  for must in '"smallMultiples"' '"panel"' 'wf-sm-grid'; do
    n=$(grep -o -- "$must" "$RES" | wc -l); [ "$n" -ge 1 ] && say "present: $must ($n occurrences)" || bad "missing from package: $must"
  done
  for mustnot in VW_HARNESS_SENTINEL_9c31 vwSerialize fixtures.json mutation_check; do
    n=$(grep -rlF -- "$mustnot" "$PKG/unzipped" | wc -l)
    [ "$n" -eq 0 ] && say "absent: $mustnot (files containing it: 0)" || bad "found in package: $mustnot ($n files)"
  done
  HEAD_BYTES=$(stat -c %s "$HEAD_FILE")
else
  bad "no HEAD package to inspect"; HEAD_BYTES=0
fi
MAIN_BYTES=$( [ -n "$MAIN_FILE" ] && stat -c %s "$MAIN_FILE" || echo 0)
say "package bytes: HEAD=$HEAD_BYTES main=$MAIN_BYTES difference=$((HEAD_BYTES - MAIN_BYTES))"
[ "$MAIN_BYTES" -gt 0 ] || bad "main scratch copy produced no package"

AFTER=$(sha256sum "$SHIPPED" | cut -d' ' -f1)
say "working-tree $(basename "$SHIPPED") sha256 after:  $AFTER"
[ "$AFTER" = "$BEFORE" ] || bad "working-tree dist changed"
[ -z "$(git status --porcelain --untracked-files=no)" ] && say "git tracked files clean" || { bad "git tracked files changed"; git status --short; }
rm -f "$PKG/head/node_modules" "$PKG/main/node_modules" "$PKG/nocss/node_modules"
[ $fail -eq 0 ] && say "ALL OK" || say "FAILED"
exit $fail
