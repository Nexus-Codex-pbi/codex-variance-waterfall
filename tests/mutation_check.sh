#!/usr/bin/env bash
# Can the baseline fail? One formatting-object POSITIVE control plus one-line source mutations to legacy
# code (render geometry, notice text, an empty-state message, a format-pane label); each must make the
# control report a NON-zero difference count. A build or harness error (control exit 2) is a FAILURE of
# this script, never a pass. Each source file is restored with `git checkout -- <file>` and the tree
# must be clean afterwards.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
cd "$REPO"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
fail=0
harness=0
count_changed() {  # $1 = control output, $2 = variant -> "changed total" (empty when the line is missing)
  local line
  line=$(echo "$1" | sed -n "s/^CONTROL $2: \([0-9]*\)\/\([0-9]*\) identical.*/\1 \2/p")
  [ -n "$line" ] || { echo ""; return; }
  set -- $line
  echo $(( $2 - $1 )) "$2"
}
# P0: formatting-object positive control (barWidth 0.6 -> 0.55), no source change
out=$(bash "$HERE/control.sh" positive); rc=$?
read changed total <<< "$(count_changed "$out" positive)"
if [ $rc -eq 2 ] || [ -z "${changed:-}" ]; then echo "POSITIVE: HARNESS OR BUILD ERROR (exit $rc)"; echo "$out" | tail -5; harness=$((harness+1)); fail=1
else
  echo "POSITIVE barWidth=0.55: $changed/$total cases changed (control exit $rc)"
  [ "$changed" -gt 0 ] || { echo "POSITIVE: BASELINE CANNOT SEE A FORMATTING-OBJECT CHANGE"; fail=1; }
fi
mutate() {  # file anchor replacement
  local n; n=$(grep -cF -- "$2" "$1")
  if [ "$n" != "1" ]; then echo "anchor matched $n times in $1 (need exactly 1): $2"; return 1; fi
  python3 - "$1" "$2" "$3" <<'PY'
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1
open(p, 'w').write(s.replace(a, r))
PY
}
run_mutation() {  # name file anchor replacement
  local name="$1" file="$2"
  mutate "$file" "$3" "$4" || { echo "MUTATION $name: HARNESS ERROR (anchor did not match exactly once)"; harness=$((harness+1)); fail=1; return; }
  out=$(bash "$HERE/control.sh" absent); rc=$?
  git checkout -- "$file"
  read changed total <<< "$(count_changed "$out" absent)"
  if [ $rc -eq 2 ] || [ -z "${changed:-}" ]; then echo "MUTATION $name: HARNESS OR BUILD ERROR (exit $rc)"; echo "$out" | tail -5; harness=$((harness+1)); fail=1; return; fi
  echo "MUTATION $name: $changed/$total cases changed (control exit $rc)"
  if [ "$changed" -eq 0 ]; then echo "MUTATION $name: BASELINE CANNOT SEE THIS CHANGE"; fail=1; fi
  [ -z "$(git status --porcelain -- src)" ] || { echo "MUTATION $name: tree not clean after revert"; fail=1; }
}
run_mutation M1-led-geometry src/visual.ts 'const SEG = 9, GAP = 3;' 'const SEG = 9, GAP = 3.5;'
run_mutation M2-notice-text src/visual.ts '"categories"} omitted - no numeric value; totals are partial' '"categories"} skipped - no numeric value; totals are partial'
run_mutation M3-empty-state src/visual.ts '"Start Value must contain the same numeric opening balance for every category."' '"Start Value must contain one numeric opening balance for every category."'
# Pane sensitivity: a one-line label change in a legacy card must make the pane check differ.
mutate src/settings.ts 'displayName: "Max Categories",' 'displayName: "Max categories",' || { echo "MUTATION M4-pane-label: HARNESS ERROR (anchor did not match exactly once)"; harness=$((harness+1)); fail=1; }
node "$HERE/build.cjs" > /dev/null 2>&1 || { echo "M4: build failed"; fail=1; }
out=$(python3 "$HERE/pane_check.py"); rc=$?
git checkout -- src/settings.ts
echo "MUTATION M4-pane-label: $(echo "$out" | head -1) (pane exit $rc)"
[ $rc -eq 1 ] || { echo "MUTATION M4-pane-label: PANE CHECK DID NOT REPORT A DIFFERENCE"; fail=1; }
# leave the bundle matching the (restored) source
node "$HERE/build.cjs" > /dev/null 2>&1 || { echo "final rebuild failed"; fail=1; }
[ -z "$(git status --porcelain -- src)" ] && echo "tree clean after mutations" || { echo "TREE DIRTY"; fail=1; }
echo "MUTATION harness errors: $harness"
[ "$harness" -gt 0 ] && fail=2
echo "MUTATION_EXIT $fail"
exit $fail
