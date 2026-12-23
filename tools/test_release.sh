#!/usr/bin/env bash
# release.sh и known_hashes.py на маленьком репозитории со своим origin: настоящие оба скрипта и update.py, наборы тестов — заглушки.
# Проверяем остановки выпуска: неполный клон, теги не те, что на origin, пропавшая прежняя версия, — и что посторонние ветки в список не идут.
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"; T="$(mktemp -d)"; trap 'chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT; ok=0; n=0
export HOME="$T/home" GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com; mkdir -p "$HOME"
chk() { n=$((n+1)); if eval "$2"; then ok=$((ok+1)); echo "✅ $1"; else echo "❌ $1"; sed 's/^/      /' "$T/out" 2>/dev/null | tail -5; fi; }
h16() { printf '%s\n' "$1" | python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest()[:16])'; }
M="$T/m"; F=hooks/a.py; git init -q -b main "$M"; cd "$M" || exit 1
mkdir -p tools skills/mila-update tests hooks
cp "$REPO/tools/release.sh" "$REPO/tools/known_hashes.py" tools/; cp "$REPO/skills/mila-update/update.py" skills/mila-update/
for t in update nightly renamed plan; do echo 'echo "итог 1/1"' > "skills/mila-update/test_$t.sh"; done
echo 'exit 0' > tests/run_all.sh; echo 'pass' > tools/check_frontmatter.py; echo 'pass' > tools/release_files.py; printf 'dist/\n__pycache__/\n' > .gitignore
echo '{"version": "1.0.0", "tag": "v1.0.0", "zones": [{"src": "hooks/*.py", "dst": "{claude}/hooks/*", "kind": "file"}]}' > release.json
printf '## v1.1.0\n\nДля хозяина: проба\n\n## v1.0.0\n\nДля хозяина: проба\n' > CHANGELOG.md; echo '{"format": 1, "files": []}' > known-hashes.extra.json
c() { git add -A; git commit -qm "$1"; }
echo 'v = 1' > $F; c one; echo 'v = 2' > $F; c two; git tag -a v1.0.0 -m one
git checkout -q -b side; echo 'v = "side"' > $F; c side; git tag local-mark; git checkout -q main; echo 'v = 3' > $F; c three
K='{claude}/hooks/a.py'
python3 tools/known_hashes.py --out known-hashes.json > "$T/out" 2>&1; c hashes
git clone -q --bare "$M" "$T/o.git"; git -C "$T/o.git" tag -d local-mark >/dev/null; git remote add origin "$T/o.git"
has() { python3 - "$1" "$K" "$2" <<'PY'
import json, sys
sys.exit(0 if sys.argv[3] in json.load(open(sys.argv[1]))["files"].get(sys.argv[2], []) else 1)
PY
}
chk "список: версия между тегами, версия тега и версия main — есть" "has known-hashes.json $(h16 'v = 1') && has known-hashes.json $(h16 'v = 2') && has known-hashes.json $(h16 'v = 3')"
chk "список: версии из посторонней ветки и метки нет" "! has known-hashes.json $(h16 'v = "side"')"
fresh() { cd "$T" || exit 1; chmod -R u+w "$T/w" 2>/dev/null; rm -rf "$T/w"; cp -R "$M" "$T/w"; cd "$T/w" || exit 1; }
rel() { bash tools/release.sh "${@:-1.1.0}" > "$T/out" 2>&1; }
same() { [ -z "$(git status --porcelain)" ] && [ "$(git rev-parse HEAD)" = "$(git -C "$M" rev-parse HEAD)" ] && ! git rev-parse -q --verify refs/tags/v1.1.0 >/dev/null; }

fresh; before=$(git -C "$T/o.git" for-each-ref | sha256sum); rel; rc=$?
chk "выпуск проходит: код 0, коммит, тег, release.json новой версии" "[ $rc = 0 ] && [ \"\$(git log -1 --format=%s)\" = 'release v1.1.0' ] && git rev-parse -q --verify refs/tags/v1.1.0 >/dev/null && grep -q '\"tag\": \"v1.1.0\"' release.json"
chk "посторонняя местная метка (не vX.Y.Z) выпуску не мешает" "git rev-parse -q --verify refs/tags/local-mark >/dev/null && [ $rc = 0 ]"
chk "origin не тронут: выпуск ничего не пушит" "[ \"\$(git -C $T/o.git for-each-ref | sha256sum)\" = \"$before\" ]"
chk "команда пуша — полные имена ветки и тега" "grep -q 'git push origin refs/heads/main && git push origin refs/tags/v1.1.0\$' $T/out"
chk "в команде пуша нет --tags, --mirror, --follow-tags" "! grep 'git push' $T/out | grep -Eq -- '--(tags|mirror|follow-tags)'"

git clone -q --depth 1 "file://$T/o.git" "$T/shallow" 2>/dev/null; cd "$T/shallow" && git fetch -q --depth 1 origin 'refs/tags/*:refs/tags/*'; h=$(git rev-parse HEAD); rel; rc=$?
chk "неполный клон — СТОП, ничего не создано" "[ $rc = 1 ] && grep -q 'клон неполный (shallow)' $T/out && [ \"\$(git rev-parse HEAD)\" = $h ] && [ -z \"\$(git status --porcelain)\" ]"
fresh; git tag -f -a v1.0.0 -m other side >/dev/null 2>&1; rel; rc=$?
chk "тег vX.Y.Z указывает не туда, куда на origin, — СТОП, тег назван" "[ $rc = 1 ] && grep -q '^< v1.0.0 ' $T/out && grep -q '^> v1.0.0 ' $T/out && same"
fresh; git tag -a v0.9.0 -m x HEAD~1; rel; rc=$?
chk "тег vX.Y.Z есть только здесь — СТОП, назван" "[ $rc = 1 ] && grep -q '^< v0.9.0 ' $T/out && same"
fresh; git tag -d v1.0.0 >/dev/null; rel; rc=$?
chk "тег vX.Y.Z есть только на origin — СТОП, назван" "[ $rc = 1 ] && grep -q '^> v1.0.0 ' $T/out && same"
fresh; git remote set-url origin "$T/net.git"; rel; rc=$?
chk "origin не отвечает — СТОП" "[ $rc = 1 ] && grep -q 'origin не отвечает' $T/out && same"

prev() { python3 - "$1" "$K" <<'PY'
import json, sys
d = json.load(open("known-hashes.json")); d["files"][sys.argv[2]].append(sys.argv[1]); json.dump(d, open("known-hashes.json", "w"))
PY
}
S=$(h16 'v = "side"'); fresh; prev "$S"; c "side in the published list"; h=$(git rev-parse HEAD); s=$(sha256sum < known-hashes.json); rel; rc=$?
chk "прежняя версия пропала из списка — СТОП, место и хеш названы" "[ $rc = 1 ] && grep -qF '$K $S' $T/out && tail -1 $T/out | grep -q 'выпуск остановлен'"
chk "после этой остановки всё как было: release.json, список, коммит, тег" "[ -z \"\$(git status --porcelain)\" ] && [ \"\$(sha256sum < known-hashes.json)\" = \"$s\" ] && [ \"\$(git rev-parse HEAD)\" = $h ] && ! git rev-parse -q --verify refs/tags/v1.1.0 >/dev/null"
echo "{\"format\": 1, \"files\": [{\"dst\": \"$K\", \"sha256\": \"$S\", \"from\": \"side\"}]}" > known-hashes.extra.json; c "extra row"; rel; rc=$?
chk "та же версия явно в known-hashes.extra.json — выпуск проходит, версия в списке" "[ $rc = 0 ] && has known-hashes.json $S"
fresh; echo 'exit 1' > tests/run_all.sh; c red; rel; rc=$?
chk "контроль: красный набор по-прежнему останавливает" "[ $rc = 1 ] && grep -q 'есть упавшие' $T/out"
echo "итог $ok/$n"; [ $ok -eq $n ]
