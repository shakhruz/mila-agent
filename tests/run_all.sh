#!/usr/bin/env bash
# All core tests in one command (plan 17.10, item 5): every test_* in the repo + frontmatter. Sandboxed tests only, nothing outside temp dirs.
# Exit 0 — all green; otherwise the list of failed tests. Usage: bash tests/run_all.sh
# TESTS_PART=1/2 bash tests/run_all.sh runs every second check of the same list, TESTS_PART=2/2 the others: CI splits the slow macOS run
# into jobs this way. Every check belongs to exactly one part, by its number in the list, so a new test needs no entry anywhere.
cd "$(dirname "$0")/.." || exit 1
PART=1; PARTS=1
if [ -n "${TESTS_PART:-}" ]; then
  if ! printf '%s' "$TESTS_PART" | grep -Eq '^[1-9][0-9]?/[1-9][0-9]?$' || [ "${TESTS_PART%/*}" -gt "${TESTS_PART#*/}" ]; then
    echo "TESTS_PART=$TESTS_PART: expected k/n with 1 ≤ k ≤ n, for example 1/2 — nothing was run"; exit 2; fi
  PART="${TESTS_PART%/*}"; PARTS="${TESTS_PART#*/}"
fi
unset TESTS_PART   # a test that starts run_all.sh itself gets the whole list
unset TELEGRAM_STATE_DIR MILA_OUTBOX MILA_OWNER_CHAT   # tests never write into a real send queue
bad=(); n=0; num=0; times=""; began=$(date +%s)
mine() { num=$((num+1)); [ $((num % PARTS)) -eq $((PART % PARTS)) ]; }   # does the next check of the list belong to this part
RUN_TMP="$(mktemp -d)"; trap 'chmod -R u+w "$RUN_TMP" 2>/dev/null; rm -rf "$RUN_TMP"' EXIT   # every test gets its own TMPDIR, removed after it: repeated runs leave nothing in /tmp
run() { local t0; t0=$(date +%s); run_one "$@"; times="$times$(( $(date +%s) - t0 )) $*
"; }
run_one() { n=$((n+1)); local out td; td="$(mktemp -d "$RUN_TMP/t.XXXXXX")"; out=$(TMPDIR="$td" "$@" 2>&1 </dev/null); local rc=$?; chmod -R u+w "$td" 2>/dev/null; rm -rf "$td"   # stdin closed: a test must not eat the file list of the while-read loop
  local last; last=$(printf '%s\n' "$out" | grep -v '^\s*$' | tail -1)
  if printf '%s' "$last" | grep -Eq 'итог 0/0'; then   # test skipped itself (no font, no tool): visible, and a failure in CI
    if [ -n "$CI" ]; then printf '❌ %-55s %s (skipped in CI)\n' "$*" "$last"; bad+=("$*"); else printf '⚠️  %-55s %s\n' "$*" "$last"; fi; return; fi
  if [ $rc -eq 0 ] && ! printf '%s' "$last" | grep -Eq '❌|FAIL|итог ([0-9]+)/([0-9]+)' || printf '%s' "$last" | grep -Eq 'итог ([0-9]+)/\1$|итого: ([0-9]+) из \2$'; then
    printf '✅ %-55s %s\n' "$*" "$last"
  else printf '❌ %-55s %s\n' "$*" "$last"; bad+=("$*")
    # what exactly failed, right here: a red run on a machine nobody can log into (CI, macOS) must name the place by itself
    local why; why=$(printf '%s\n' "$out" | grep -E '❌|FAIL|Traceback|Error' | head -20)
    [ -n "$why" ] || why=$(printf '%s\n' "$out" | grep -v '^[[:space:]]*$' | tail -15)
    printf '%s\n' "$why" | cut -c1-400 | sed 's/^/      /'; fi; }
# docker/ is the Linux container image (GNU stat and sha256sum, setpriv, /proc, a fork right after the network stack): its tests
# are Linux-only and run in the Linux job and in the image build. On macOS they are listed as skipped, not run and not hidden.
LINUX_ONLY='^docker/'
while IFS= read -r t; do
  mine || continue
  if [ "$(uname)" = Darwin ] && printf '%s' "$t" | grep -Eq "$LINUX_ONLY"; then printf '⏭  %-55s Linux-only (the container image)\n' "$t"; continue; fi
  case "$t" in *.sh) run bash "$t" ;; *.py) run python3 "$t" ;;
    *.mjs) if command -v bun >/dev/null; then run bun "$t"; else run echo "$t: no bun — итог 0/0"; fi ;; esac   # tools/*.mjs run under bun; without it the test is shown as skipped (a failure in CI), not hidden
done < <(git ls-files | grep -E '(^|/)test_[^/]*\.(sh|py|mjs)$' | sort)
mine && run python3 tools/check_frontmatter.py skills templates packs
mine && run python3 tools/kitchen_lint.py   # internal task codes, message numbers, our server paths — caught before review, not after
echo; total=$(( $(date +%s) - began )); where=""; [ "$PARTS" -gt 1 ] && where=" · part $PART/$PARTS"
echo "time ${total} s$where · longest: $(printf '%s' "$times" | sort -rn | head -5 | awk '{s=$1; $1=""; printf "%s%s s%s", (NR>1 ? " · " : ""), s, $0}')"
# the limit of a CI job is not met by surprise: the run says it is close while it is still green
if [ -n "${TESTS_WARN_AFTER:-}" ] && [ "$total" -gt "$TESTS_WARN_AFTER" ]; then
  echo "::warning title=tests are close to the time limit::${total} s$where, the warning line is $TESTS_WARN_AFTER s. Add a part to the matrix in .github/workflows/tests.yml (1/3, 2/3, 3/3); no test has to go."; fi
[ $n -gt 0 ] || { echo "FAILED: not a single check ran$where"; exit 1; }
[ ${#bad[@]} -eq 0 ] && { echo "ALL GREEN · $n"; exit 0; } || { echo "FAILED ${#bad[@]}/$n: ${bad[*]}"; exit 1; }
