#!/bin/bash
# run_all.sh names the place of a failure by itself: under a failed test it prints that test's own ❌ lines (or the tail of its
# output when there are none); a green test stays one line. A red run in CI is read without logging into the machine.
# bash tests/test_run_all_show.sh
set -u; H="$(cd "$(dirname "$0")/.." && pwd)"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ok=0; n=0; chk(){ n=$((n+1)); if eval "$2" >/dev/null 2>&1; then ok=$((ok+1)); echo "✅ $1"; else echo "❌ $1"; fi; }
R="$T/repo"; mkdir -p "$R/tests" "$R/tools" "$R/skills" "$R/templates" "$R/packs"; cp "$H/tests/run_all.sh" "$R/tests/"
printf '#!/bin/bash\necho "✅ первое"\n[ -z "$TESTS_PART" ] || { echo "a part leaked into the test"; exit 1; }\necho "итог 1/1"\n' > "$R/tests/test_good.sh"
BAD='плохо'; MARK='вот это место упало'
printf '#!/bin/bash\necho "✅ раз"\necho "%s %s"\necho "✅ три"\necho "итог 2/3"\nexit 1\n' "$(printf '\342\235\214')" "$MARK" > "$R/tests/test_bad.sh"
printf '#!/bin/bash\necho "строка до"\necho "последняя строка без значка: %s"\nexit 3\n' "$BAD" > "$R/tests/test_crash.sh"
printf 'print("итог 1/1")\n' > "$R/tools/check_frontmatter.py"; printf 'print("итог 1/1")\n' > "$R/tools/kitchen_lint.py"
git -C "$R" init -q; git -C "$R" add -A; git -C "$R" -c user.email=t@example.com -c user.name=t commit -qm x
out=$(cd "$R" && env -u CI bash tests/run_all.sh 2>&1); rc=$?
printf '%s\n' "$out" > "$T/out.txt"
chk "упавший тест: итог красный, код 1, названы оба упавших" "[ $rc -eq 1 ] && grep -q 'FAILED 2/5: bash tests/test_bad.sh bash tests/test_crash.sh' $T/out.txt"
chk "под упавшим тестом — его собственная строка с местом падения, с отступом" "grep -q '^      .*$MARK' $T/out.txt"
chk "зелёные строки упавшего теста под ним не печатаются" "! grep -q '^      .*✅' $T/out.txt"
chk "тест упал без значков — под ним хвост его вывода" "grep -q '^      последняя строка без значка: $BAD' $T/out.txt && grep -q '^      строка до' $T/out.txt"
chk "зелёный тест — одна строка, без раскрытия" "[ \$(grep -v '^time ' $T/out.txt | grep -c 'test_good.sh') -eq 1 ] && ! grep -q '^      .*первое' $T/out.txt"
printf '#!/bin/bash\necho "итог 1/1"\n' > "$R/tests/test_bad.sh"; printf '#!/bin/bash\necho "итог 1/1"\n' > "$R/tests/test_crash.sh"
out=$(cd "$R" && env -u CI bash tests/run_all.sh 2>&1); rc=$?; printf '%s\n' "$out" > "$T/out2.txt"
chk "все зелёные — ALL GREEN, код 0, ни одной раскрытой строки" "[ $rc -eq 0 ] && grep -q 'ALL GREEN · 5' $T/out2.txt && ! grep -q '^      ' $T/out2.txt"
chk "время и самые долгие тесты названы, а итог остаётся последней строкой" "grep -Eq '^time [0-9]+ s · longest: [0-9]+ s ' $T/out2.txt && tail -1 $T/out2.txt | grep -q 'ALL GREEN'"
# parts: every check of the list runs in exactly one of them
names() { grep -E '^(✅|❌|⚠️|⏭) ' "$1" | sed -E 's/^[^ ]+ +//; s/  .*//' | sort; }
names "$T/out2.txt" > "$T/all.txt"
for of in 1 2 3 5; do : > "$T/sum.txt"; codes=""
  for k in $(seq 1 $of); do (cd "$R" && env -u CI TESTS_PART=$k/$of bash tests/run_all.sh) > "$T/p.txt" 2>&1; codes="$codes$?"; names "$T/p.txt" >> "$T/sum.txt"; done
  sort "$T/sum.txt" > "$T/sum2.txt"
  chk "частей $of: вместе — весь список, без повторов и пропусков, каждая зелёная" "[ \$(wc -l < $T/all.txt) -eq 5 ] && cmp $T/all.txt $T/sum2.txt && ! printf '%s' '$codes' | grep -q '[^0]'"
done
printf '#!/bin/bash\necho "%s %s"\nexit 1\n' "$(printf '\342\235\214')" "$MARK" > "$R/tests/test_bad.sh"; r1=0; r2=0
(cd "$R" && env -u CI TESTS_PART=1/2 bash tests/run_all.sh) > "$T/p1.txt" 2>&1 || r1=$?; (cd "$R" && env -u CI TESTS_PART=2/2 bash tests/run_all.sh) > "$T/p2.txt" 2>&1 || r2=$?
chk "упавший тест красит ровно свою часть" "[ $((r1+r2)) -eq 1 ] && [ \$(cat $T/p1.txt $T/p2.txt | grep -c '^FAILED 1/') -eq 1 ]"
for w in 0/2 3/2 2 a/b 1/0 1/2/3 ' '; do out=$(cd "$R" && env -u CI TESTS_PART="$w" bash tests/run_all.sh 2>&1); rc=$?; printf '%s\n' "$out" > "$T/w.txt"
  chk "часть «${w}» — отказ с причиной, ни одного теста, не зелёное" "[ $rc -eq 2 ] && grep -q 'nothing was run' $T/w.txt && ! grep -q 'GREEN\|test_' $T/w.txt"; done
out=$(cd "$R" && env -u CI TESTS_PART=9/9 bash tests/run_all.sh 2>&1); rc=$?
chk "в части не оказалось ни одного теста — красное, а не зелёное" "[ $rc -eq 1 ] && ! printf '%s' \"\$out\" | grep -q GREEN"
printf '#!/bin/bash\nsleep 2\necho "итог 1/1"\n' > "$R/tests/test_bad.sh"
(cd "$R" && env -u CI TESTS_WARN_AFTER=0 bash tests/run_all.sh) > "$T/w1.txt" 2>&1; w1=$?; (cd "$R" && env -u CI TESTS_WARN_AFTER=600 bash tests/run_all.sh) > "$T/w2.txt" 2>&1
chk "прогон подошёл к пределу — предупреждение, но не отказ; далеко от предела — тихо" "[ $w1 -eq 0 ] && grep -q '^::warning' $T/w1.txt && ! grep -q '::warning' $T/w2.txt"
chk "самый долгий тест назван первым" "grep -Eq 'longest: [2-9] s bash tests/test_bad.sh' $T/w2.txt"
echo "итог $ok/$n"; [ $ok -eq $n ]
