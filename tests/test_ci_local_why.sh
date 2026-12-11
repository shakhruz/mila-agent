#!/usr/bin/env bash
# run_ci_local.sh: a red run names not only the failed test but the check that failed in it (the lines run_all prints under ❌).
# A copy of the script runs against a stand-in run_all.sh in a temp folder: nothing real is run, no network is needed.
set -u
here="$(cd "$(dirname "$0")" && pwd)"; t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
mkdir -p "$t/tests" "$t/.github/workflows"; cp "$here/run_ci_local.sh" "$t/tests/"
echo "      run: pip install" > "$t/.github/workflows/tests.yml"
ok=0; n=0
chk() { n=$((n+1)); if eval "$2"; then ok=$((ok+1)); echo "✅ $1"; else echo "❌ $1"; printf '%s\n' "$out" | sed 's/^/   | /' | head -12; fi; }
cat > "$t/tests/run_all.sh" <<'RA'
echo "✅ python3 a/test_one.py                                   итог 5/5"
echo "❌ python3 a/test_two.py                                   итог 65/66"
echo "      ❌ the copy made tomorrow is the newest  ← got mila-ivan-1.tar.gz"
echo "✅ python3 a/test_three.py                                 итог 2/2"
echo; echo "FAILED 1/3: python3 a/test_two.py"; exit 1
RA
out="$(TMPDIR="$t" bash "$t/tests/run_ci_local.sh" UTC 2>&1)"; rc=$?
chk "a red run: exit code 1 and the zone's summary line" '[ $rc -eq 1 ] && printf "%s\n" "$out" | grep -q "^UTC  *FAILED 1/3: python3 a/test_two.py"'
chk "the failed test is named" 'printf "%s\n" "$out" | grep -q "^❌ python3 a/test_two.py"'
chk "and the check that failed in it — the indented reason line" 'printf "%s\n" "$out" | grep -q "the copy made tomorrow is the newest"'
chk "green tests are not listed" '! printf "%s\n" "$out" | grep -q "test_one\|test_three"'
cat > "$t/tests/run_all.sh" <<'RA'
echo "✅ python3 a/test_one.py                                   итог 5/5"
echo; echo "ALL GREEN · 1"; exit 0
RA
out="$(TMPDIR="$t" bash "$t/tests/run_ci_local.sh" UTC 2>&1)"; rc=$?
chk "a green run: exit code 0, one summary line, no test lines" '[ $rc -eq 0 ] && printf "%s\n" "$out" | grep -q "^UTC  *ALL GREEN · 1" && ! printf "%s\n" "$out" | grep -q "test_one"'
echo "итог $ok/$n"; [ $ok -eq $n ]
