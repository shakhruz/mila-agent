#!/usr/bin/env bash
# apply reports by name what it left as it stands in the home (13.12: a hook edited locally stayed old after an update, and the
# report named only the folder with new versions). Clean temp home → apply → local edit of one hook → a newer release changes
# two hooks → apply: the edited one is named in "ostavlen_mestnyj" and stays, the untouched one is updated and not named.
# Nothing outside the temp folder.  bash skills/mila-update/test_apply_mestnyj.sh
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
T="$(mktemp -d)"; trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT; export HOME="$T/home" CLAUDE_CONFIG_DIR="$T/home/.claude" MILA_WORK="$T/home/work"
mkdir -p "$CLAUDE_CONFIG_DIR" "$MILA_WORK"; echo "знакомство: пройдено" > "$MILA_WORK/USER.md"
cp -R "$REPO" "$T/rel"; rm -rf "$T/rel/.git"
U="python3 $HERE/update.py"; ok=0; n=0
chk() { n=$((n+1)); if eval "$2" >/dev/null 2>&1; then ok=$((ok+1)); echo "✅ $1"; else echo "❌ $1"; fi; }
key() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print('\n'.join(d.get('ostavlen_mestnyj', ['НЕТ КЛЮЧА'])))" "$1"; }
mkdir -p "$MILA_WORK/inbox"; INB="$MILA_WORK/inbox/to-admin.jsonl"   # ящик администратора этого дома есть
skaz() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d.get('starshej_skazano'), ','.join(d.get('kryuchki_mestnye', ['НЕТ КЛЮЧА'])))" "$1"; }
$U apply --src "$T/rel" --yes "тест: первая установка" > "$T/a0.json" 2>&1
PUSTO0=$([ -s "$INB" ] && echo net || echo da)
chk "первая установка на чистый дом: ключ есть и пуст" "[ -z \"\$(key $T/a0.json)\" ]"
H="$CLAUDE_CONFIG_DIR/hooks"
printf '\n# local edit\n' >> "$H/session-start.py"; cp "$H/session-start.py" "$T/mine.py"
# a newer release: both hooks changed, version raised
python3 - "$T/rel" <<'PY'
import json, sys, os
rel = sys.argv[1]
for f in ("session-start.py", "secret-guard.py"):
    open(os.path.join(rel, "templates/home/.claude/hooks", f), "a", encoding="utf-8").write("\n# newer release\n")
p = os.path.join(rel, "release.json"); d = json.load(open(p, encoding="utf-8"))
v = d["version"].split("."); v[-1] = str(int(v[-1]) + 1); d["version"] = ".".join(v); json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
$U apply --src "$T/rel" --yes "тест: обновление поверх правки" > "$T/a1.json" 2>&1
chk "отчёт называет оставленный местным файл: session-start.py" "key $T/a1.json | grep -q 'session-start.py'"
chk "нетронутый крючок в этот список не попал" "! key $T/a1.json | grep -q 'secret-guard'"
chk "правленый крючок в доме остался местным, байт в байт" "cmp -s $H/session-start.py $T/mine.py"
chk "нетронутый крючок обновлён из выпуска" "cmp -s $H/secret-guard.py $T/rel/templates/home/.claude/hooks/secret-guard.py"
NEWV=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('vasha_pravka_new_v',''))" "$T/a1.json")
chk "новая версия правленого файла лежит рядом, в папке из отчёта" "[ -n \"$NEWV\" ] && find \"$NEWV\" -name 'session-start.py' | grep -q . && grep -q 'newer release' \"\$(find \"$NEWV\" -name 'session-start.py' | head -1)\""
# a hook left local: one line to the administrator's inbox, and only then
chk "первая установка (ничего не оставлено): строки администратору нет" "[ $PUSTO0 = da ] && [ \"\$(skaz $T/a0.json)\" = 'False ' ]"
chk "крючок остался местным: в отчёте он назван отдельно и сказано, что администратору написано" "skaz $T/a1.json | grep -q '^True .*session-start.py'"
chk "в ящике администратора ровно одна строка: вид alert, имя крючка, версия и папка с новой версией" "[ \$(wc -l < $INB) -eq 1 ] && python3 -c \"import json,sys; r=json.loads(open(sys.argv[1]).read()); assert r['kind']=='alert' and 'session-start.py' in r['text'] and 'secret-guard' not in r['text'] and sys.argv[2] in r['text'] and 'крючок остался местным' in r['text']\" $INB $NEWV"
# rights through python: «stat -c» is GNU only, macOS has «stat -f» (13.12: this very check went red on macOS)
chk "файл ящика — только владельцу (600)" "python3 -c 'import os, stat, sys; sys.exit(0 if stat.S_IMODE(os.stat(sys.argv[1]).st_mode) == 0o600 else 1)' $INB"
# an edited file that is NOT a hook: named in the report, no line to the administrator
printf '\n# local edit\n' >> "$CLAUDE_CONFIG_DIR/skills/mila-update/SKILL.md"
python3 - "$T/rel" <<'PY'
import json, sys, os
rel = sys.argv[1]
open(os.path.join(rel, "skills/mila-update/SKILL.md"), "a", encoding="utf-8").write("\n<!-- newer release -->\n")
p = os.path.join(rel, "release.json"); d = json.load(open(p, encoding="utf-8"))
v = d["version"].split("."); v[-1] = str(int(v[-1]) + 1); d["version"] = ".".join(v); json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
: > "$INB"; rm -rf "$MILA_WORK/inbox.bak"
$U apply --src "$T/rel" --yes "тест: правка не крючка" > "$T/a2.json" 2>&1
chk "оставлен местным ещё и НЕ крючок (навык mila-update): в отчёте назван, в списке крючков его нет" "key $T/a2.json | grep -qx 'mila-update' && [ \"\$(skaz $T/a2.json)\" = 'True session-start.py' ]"
chk "строка администратору за это обновление одна и только о крючке (он всё ещё местный); файла навыка в ней нет" "[ \$(wc -l < $INB) -eq 1 ] && grep -q 'крючок остался местным: session-start.py\\. ' $INB"
# no inbox folder in the home: nothing is written, the update does not fail
rm -rf "$MILA_WORK/inbox"
python3 - "$T/rel" <<'PY'
import json, sys, os
rel = sys.argv[1]
open(os.path.join(rel, "templates/home/.claude/hooks/session-start.py"), "a", encoding="utf-8").write("\n# newer release 2\n")
p = os.path.join(rel, "release.json"); d = json.load(open(p, encoding="utf-8"))
v = d["version"].split("."); v[-1] = str(int(v[-1]) + 1); d["version"] = ".".join(v); json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
$U apply --src "$T/rel" --yes "тест: дома без ящика" > "$T/a3.json" 2>&1; K3=$?
chk "в доме нет папки ящика: обновление проходит, крючок назван, «сказано» — нет, папка не создана" "[ $K3 -eq 0 ] && skaz $T/a3.json | grep -q '^False .*session-start.py' && [ ! -e $MILA_WORK/inbox ]"
echo "итог $ok/$n"; [ $ok -eq $n ]
