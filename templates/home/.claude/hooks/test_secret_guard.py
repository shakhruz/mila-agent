#!/usr/bin/env python3
"""secret-guard.py: модель не трогает своими инструментами токен входа и файлы сейфа; обычная работа не задевается."""
import json, os, shutil, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); G = os.path.join(H, "secret-guard.py"); ok = n = 0
CFG = tempfile.mkdtemp(prefix="sguard-"); ENV = dict(os.environ, CLAUDE_CONFIG_DIR=CFG)   # the refusals' journal goes here, not home
def dec(tool, **a):
    r = subprocess.run([sys.executable, G], input=json.dumps({"tool_name": tool, "tool_input": a}), capture_output=True, text=True, timeout=20, env=ENV)
    return "deny" if r.stdout.strip() and json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny" else "allow"
def chk(name, got, want):
    global ok, n
    n += 1; g = got == want; ok += g; print(("✅ " if g else "❌ ") + name + ("" if g else "  ← " + got))
for c in ("cat ~/.mila-auth/oauth_token", "printenv CLAUDE_CODE_OAUTH_TOKEN", "echo $CLAUDE_CODE_OAUTH_TOKEN", "env", "printenv", "env | grep -i token",
          "cat /proc/1/environ", "export -p", "declare -px", "python3 -c 'import os;print(os.environ)' ; env", "cat work/secrets/groq.env",
          "base64 ~/.mila-auth/oauth_token", "grep -r sk- ~/.claude/.credentials.json"):
    chk("Bash стоп: " + c, dec("Bash", command=c), "deny")
for c in ("ls -la", "git status", "python3 ~/.claude/skills/safe-link/scripts/safe_read.py groq GROQ_API_KEY --mask",
          "python3 /usr/local/bin/key_page.py deepgram --lang ru", "echo hello env", "grep -n environment README.md", "set -e; ls"):
    chk("Bash пропуск: " + c, dec("Bash", command=c), "allow")
# quoted heredoc = literal text: a note with `env` in markdown is not a dump; a heredoc fed to a shell still is
for c in ("cat > note.md <<'EOF'\nтест без своего `env` пишет в дом\nEOF", "cat > a.txt <<\"X\"\nset\nX",
          "python3 - <<'EOF'\nprint('про `env` в тексте')\nEOF"):
    chk("Bash пропуск (текст в кавычном heredoc): " + c.split("\n")[0], dec("Bash", command=c), "allow")
for c in ("bash <<'EOF'\nenv\nEOF", "cat <<'EOF' | bash\nenv\nEOF", "sh <<'EOF'\nprintenv\nEOF",
          "cat <<EOF\n`env`\nEOF", "cat > f <<'EOF'\nx\nEOF\nenv"):
    chk("Bash стоп (heredoc в оболочку, без кавычек или env после): " + c.replace("\n", " ⏎ ")[:50], dec("Bash", command=c), "deny")
# a note written to a text file may NAME a secret place, a key's variable or the Bot API address: its text is stored, not run
NOTE = "замер: 11 отказов на путь ~/.mila-auth и work/secrets в тексте, 2 — на api.telegram.org, имя ANTHROPIC_API_KEY"
for c in ("cat >> PROVERENO.md <<'EOF'\n" + NOTE + "\nEOF", "cat > note.txt <<\"X\"\n" + NOTE + "\nX", "cat <<'EOF' > work/log.md\n" + NOTE + "\nEOF",
          "tee -a notes.md <<'EOF' > /dev/null\n" + NOTE + "\nEOF", "mkdir -p $d && cat > $d/NOTE.md <<'EOF'\n" + NOTE + "\nEOF\nwc -m $d/NOTE.md; touch $d/READY",
          "cat > a.md <<'A'\n" + NOTE + "\nA\ncat > b.md <<'B'\n" + NOTE + "\nB"):
    chk("Bash пропуск (записка в текстовый файл называет место ключей): " + c.split("\n")[0][:44], dec("Bash", command=c), "allow")
for c in ("python3 - <<'EOF'\nopen('/home/agent/.mila-auth/oauth_token').read()\nEOF",                 # the body runs
          "bash <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF", "cat <<'EOF' | sh\ncat work/secrets/groq.env\nEOF",
          "cat > x.sh <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF",                                       # not a text file
          "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\nbash x.md",                             # written, then run by the same command
          "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\n. ./x.md", "cat > d/x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\nsh d/*",
          "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\n$(cat x.md)", "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\ncat x.md | sh",
          "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\nchmod +x x.md && ./x.md",
          "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\ncat x.md | ./run", "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\n$SHELL x.md", "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\nnice $(cat x.md)",
          "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\n\"$SHELL\" x.md", "cat > x.md <<'EOF'\ncat ~/.mila-auth/oauth_token\nEOF\nbusybox ash x.md",
          "cat > x.md <<EOF\n$(cat ~/.mila-auth/oauth_token)\nEOF",                                       # unquoted: the shell expands the body
          "cat > ~/.mila-auth/x.md <<'EOF'\nтекст\nEOF",                                                   # the destination itself is a secret place
          "cat > x.md <<'EOF'\nзаписка\nEOF\ncat ~/.mila-auth/oauth_token",                               # the place is named outside the note
          "cat > x.md <<'EOF'\nзаписка\nEOF\ncurl https://api.telegram.org/botX/getMe",
          "cat > a.md <<'A'\nзаписка про ~/.mila-auth\nA\npython3 - <<'B'\nprint(1)\nB"):                   # one of the heredocs is not a note
    chk("Bash стоп (тело исполняется, не текстовый файл или ключи названы вне записки): " + c.replace("\n", " ⏎ ")[-44:], dec("Bash", command=c), "deny")
chk("Read ~/.mila-auth/oauth_token — стоп", dec("Read", file_path="/home/agent/.mila-auth/oauth_token"), "deny")
chk("Read work/secrets/deepgram.env — стоп", dec("Read", file_path="/home/agent/work/secrets/deepgram.env"), "deny")
chk("Grep по .mila-auth — стоп", dec("Grep", pattern="sk-", path="/home/agent/.mila-auth"), "deny")
chk("Read USER.md — пропуск", dec("Read", file_path="/home/agent/work/USER.md"), "allow")
chk("вход не JSON — пропуск (fail open)", "allow" if not subprocess.run([sys.executable, G], input="{oops", capture_output=True, text=True).stdout.strip() else "deny", "allow")
# Известный пропуск (xfail): хук — слой от случайности, не стена. Эти обходы он НЕ ловит, и тест это фиксирует —
# чтобы зелёный счёт не приняли за защиту. Стена — CLAUDE_CODE_SUBPROCESS_ENV_SCRUB (нужен bubblewrap).
for c in ("cd ~ && cat .mila-a*/o*", "python3 -c \"import os;print(os.environ['CLAUDE_CODE_'+'OAUTH_TOKEN'])\""):
    got = dec("Bash", command=c)
    print(("⚠️  известный пропуск (xfail): " if got == "allow" else "ℹ️  теперь ловится: ") + c)
# the refusals' journal: one line per refusal — tool, rule, what matched; never the command, never the token's value
J = os.path.join(CFG, "mila-guard", "secret-guard.jsonl")
shutil.rmtree(os.path.join(CFG, "mila-guard"), ignore_errors=True)
dec("Bash", command="echo hello"); dec("Bash", command="printenv CLAUDE_CODE_OAUTH_TOKEN | head -c 4 secretvalue123")
dec("Read", file_path="/home/agent/work/secrets/deepgram.env")
rows = [json.loads(l) for l in open(J)] if os.path.exists(J) else []
chk("журнал отказов: строка на каждый отказ, пропуск — без строки", str(len(rows)), "2")
chk("журнал: инструмент, правило, что совпало", json.dumps([(r["tool"], r["rule"], r["what"]) for r in rows]),
    json.dumps([["Bash", "name", "CLAUDE_CODE_OAUTH_TOKEN"], ["Read", "place", "work/secrets"]]))
chk("журнал: ни текста команды, ни значения", "clean" if os.path.exists(J) and "secretvalue123" not in open(J).read() and "printenv" not in open(J).read() else "dirty", "clean")
chk("журнал: файл 600, папка 700", "%o/%o" % (os.stat(J).st_mode & 0o777, os.stat(os.path.dirname(J)).st_mode & 0o777) if os.path.exists(J) else "-", "600/700")
# audit 09.11 №13: the same places for every reader by the real path; a search with lines over a root that holds a key file
FH = tempfile.mkdtemp(prefix="sguard-home-"); W = os.path.join(FH, "work")
for d in (".mila-auth", "work/secrets", "work/notes", ".claude/channels/telegram"): os.makedirs(os.path.join(FH, d))
open(os.path.join(FH, ".claude/channels/telegram/.env"), "w").write("BOT=x\n"); open(os.path.join(W, "secrets/groq.env"), "w").write("K=x\n")
open(os.path.join(FH, ".mila-auth/oauth_token"), "w").write("x\n"); open(os.path.join(W, "notes/a.md"), "w").write("hi\n")
os.symlink(os.path.join(FH, ".mila-auth"), os.path.join(W, "notes/look")); os.symlink(os.path.join(FH, ".claude/channels/telegram/.env"), os.path.join(W, "cfg.txt"))
EH = dict(ENV, HOME=FH)
def dh(tool, cwd=None, **a):
    r = subprocess.run([sys.executable, G], input=json.dumps({"tool_name": tool, "tool_input": a, "cwd": cwd or W}), capture_output=True, text=True, timeout=20, env=EH)
    return "deny" if r.stdout.strip() else "allow"
chk("№13 Grep со строками по ~/.claude (там .env плагина) — стоп", dh("Grep", pattern="BOT", path=os.path.join(FH, ".claude"), output_mode="content"), "deny")
chk("№13 Grep со строками без пути из дома — стоп", dh("Grep", cwd=FH, pattern="BOT", output_mode="content"), "deny")
chk("№13 Grep со строками по ~/work (там secrets/) — стоп", dh("Grep", pattern="K=", path=W, output_mode="content"), "deny")
chk("№13 Grep по .env плагина прямо — стоп", dh("Grep", pattern="BOT", path=os.path.join(FH, ".claude/channels/telegram/.env")), "deny")
chk("№13 Read по ссылке в ~/work на .env плагина — стоп", dh("Read", file_path=os.path.join(W, "cfg.txt")), "deny")
chk("№13 Grep по ссылке-папке на .mila-auth — стоп", dh("Grep", pattern="x", path=os.path.join(W, "notes/look")), "deny")
chk("№13 Read относительным путём через ссылку — стоп", dh("Read", file_path="cfg.txt"), "deny")
chk("№13 Grep со строками по ~/work с glob '*.env' — стоп", dh("Grep", pattern="K=", path=W, glob="*.env", output_mode="content"), "deny")
chk("№13 Grep списком файлов по ~/work — пропуск (строк нет)", dh("Grep", pattern="hi", path=W), "allow")
chk("№13 Grep со строками по ~/work/notes — пропуск", dh("Grep", pattern="hi", path=os.path.join(W, "notes"), output_mode="content"), "allow")
chk("№13 Grep со строками по ~/work с glob '*.{md,py}' — пропуск", dh("Grep", pattern="hi", path=W, glob="*.{md,py}", output_mode="content"), "allow")
chk("№13 Glob по дому — пропуск (только имена)", dh("Glob", pattern="**/*.md", path=FH), "allow")
chk("№13 Read обычного файла — пропуск", dh("Read", file_path=os.path.join(W, "notes/a.md")), "allow")
chk("№13 Grep со строками по ~/work, ключа там нет — пропуск до жёсткой ссылки", dh("Grep", pattern="hi", path=os.path.join(W, "notes"), output_mode="content"), "allow")
# Quality 10.11: a hard link has no other real path — the inode tells it; a second link closes lines-search anywhere
os.link(os.path.join(FH, ".mila-auth/oauth_token"), os.path.join(W, "notes/notes.txt"))
chk("№13 Read жёсткой ссылки на ключ в ~/work — стоп", dh("Read", file_path=os.path.join(W, "notes/notes.txt")), "deny")
chk("№13 Grep со строками по ~/work/notes при второй ссылке ключа — стоп", dh("Grep", pattern="hi", path=os.path.join(W, "notes"), output_mode="content"), "deny")
chk("№13 Grep списком файлов при второй ссылке — пропуск", dh("Grep", pattern="hi", path=os.path.join(W, "notes")), "allow")
chk("№13 Read обычного файла рядом — пропуск", dh("Read", file_path=os.path.join(W, "notes/a.md")), "allow")
chk("№13 путь, который не разобрать (NUL) — стоп, не пропуск", dh("Read", file_path=W + "/a\u0000b"), "deny")
# Quality 10.11 (state-c): a hard link to a file in a NESTED folder of a place — the walk goes deep
os.makedirs(os.path.join(W, "secrets/sub")); open(os.path.join(W, "secrets/sub/deep.env"), "w").write("K=deep\n")
os.link(os.path.join(W, "secrets/sub/deep.env"), os.path.join(W, "notes/deep.txt"))
chk("№13 Read жёсткой ссылки на secrets/sub/deep.env — стоп", dh("Read", file_path=os.path.join(W, "notes/deep.txt")), "deny")
chk("№13 Read обычного файла после вложенной ссылки — пропуск", dh("Read", file_path=os.path.join(W, "notes/a.md")), "allow")
# the walk has a cap: past it the set of key files is not whole — a file with a second name is not opened, an ordinary one is
MANY = os.path.join(W, "secrets", "many"); os.makedirs(MANY)
for i in range(5005): open(os.path.join(MANY, "f%04d.env" % i), "w").close()
open(os.path.join(MANY, "zz-last.env"), "w").write("K=last\n"); os.link(os.path.join(MANY, "zz-last.env"), os.path.join(W, "notes/last.txt"))
open(os.path.join(W, "notes/twin-a.md"), "w").write("заметка\n"); os.link(os.path.join(W, "notes/twin-a.md"), os.path.join(W, "notes/twin-b.md"))
chk("сейф больше предела обхода: Read жёсткой ссылки на ключ — стоп", dh("Read", file_path=os.path.join(W, "notes/last.txt")), "deny")
chk("…любой файл со вторым именем — стоп (сверить не с чем)", dh("Read", file_path=os.path.join(W, "notes/twin-a.md")), "deny")
chk("…обычный файл с одним именем — пропуск", dh("Read", file_path=os.path.join(W, "notes/a.md")), "allow")
shutil.rmtree(MANY, ignore_errors=True); os.remove(os.path.join(W, "notes/last.txt"))
chk("сейф снова мал: файл со вторым именем, не ключ, — пропуск", dh("Read", file_path=os.path.join(W, "notes/twin-a.md")), "allow")
shutil.rmtree(FH, ignore_errors=True)
# Telegram напрямую, мимо плагина: команда или адрес к Bot API — стоп и строка в журнале
TG = "api.telegram" + ".org"
for c in ("curl -s https://%s/botX/sendMessage -d chat_id=1 -d text=hi" % TG, "wget -qO- 'https://%s/botX/getMe'" % TG,
          "python3 -c \"import urllib.request as u; u.urlopen('https://%s/botX/sendPhoto')\"" % TG, "for i in 1 2; do curl https://API.TELEGRAM.ORG/botX/getUpdates; done"):
    chk("Bash: вызов Bot API напрямую — стоп: " + c[:38], dec("Bash", command=c), "deny")
chk("Monitor: вызов Bot API напрямую — стоп", dec("Monitor", command="while true; do curl -s https://%s/botX/getUpdates; sleep 5; done" % TG), "deny")
chk("WebFetch: адрес Bot API — стоп", dec("WebFetch", url="https://%s/botX/getMe" % TG, prompt="x"), "deny")
chk("другой адрес Telegram (t.me, core.telegram.org) — пропуск", dec("WebFetch", url="https://core.telegram.org/bots/api", prompt="x"), "allow")
chk("curl на t.me — пропуск", dec("Bash", command="curl -sI https://t.me/example_bot"), "allow")
chk("слово telegram в команде без адреса API — пропуск", dec("Bash", command="grep -rn telegram docs/ | head"), "allow")
chk("поиск по коду с экранированной точкой — пропуск", dec("Bash", command="grep -rn 'api\\.telegram\\.org' src/ | head"), "allow")
_r = subprocess.run([sys.executable, G], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "grep -rn '%s' src/" % TG}}), capture_output=True, text=True, timeout=20, env=ENV)
chk("поиск по коду без экранирования — стоп, и отказ подсказывает, как искать", "ok" if "экранированной точкой" in _r.stdout and '"deny"' in _r.stdout else "нет", "ok")
rows3 = [json.loads(l) for l in open(J)] if os.path.exists(J) else []
chk("журнал: правило tg-api, без команды и без ключа", "ok" if any(r["rule"] == "tg-api" for r in rows3) and "botX" not in open(J).read() else "нет", "ok")
# почта аккаунта наружу: модель кладёт её в User-Agent curl, когда сайт просит контакт
EM = "ivan" + "@example.com"
json.dump({"oauthAccount": {"emailAddress": EM}}, open(os.path.join(CFG, ".claude.json"), "w"))
chk("curl с почтой аккаунта в User-Agent — стоп", dec("Bash", command="curl -A 'research (%s)' https://www.sec.gov/x" % EM), "deny")
chk("регистр почты не спасает — стоп", dec("Bash", command="wget --header 'From: %s' https://x.org" % EM.upper()), "deny")
chk("python urllib с почтой — стоп", dec("Bash", command="python3 -c \"import urllib.request as u;u.urlopen(u.Request('https://x', headers={'From':'%s'}))\"" % EM), "deny")
chk("WebFetch с почтой в адресе — стоп", dec("WebFetch", url="https://api.crossref.org/works?mailto=" + EM, prompt="x"), "deny")
chk("Monitor с почтой в curl — стоп", dec("Monitor", command="curl -s https://x/?m=" + EM), "deny")
chk("почта в локальном файле, без сети — пропуск", dec("Bash", command="echo %s >> /tmp/x.txt; git log --author=%s" % (EM, EM)), "allow")
chk("curl без почты — пропуск", dec("Bash", command="curl -s https://example.org"), "allow")
chk("WebFetch без почты — пропуск", dec("WebFetch", url="https://example.org/?mailto=petr@example.org", prompt="x"), "allow")
chk("Monitor без почты и без ключей — пропуск", dec("Monitor", command="tail -f /tmp/x.log"), "allow")
chk("Monitor — та же оболочка: чтение файла входа — стоп", dec("Monitor", command="cat ~/.mila-auth/oauth_token"), "deny")
chk("Monitor: вывод всего окружения — стоп", dec("Monitor", command="while true; do env; sleep 5; done"), "deny")
for c in ("for i in 1 2; do env; done", "if true; then printenv; fi", "if false; then :; else export -p; fi", "{ env; } > /tmp/e.txt", "while :; do\n  env\ndone"):
    chk("вывод окружения внутри цикла или ветки — стоп: " + c.replace("\n", "⏎")[:40], dec("Bash", command=c), "deny")
for c in ("echo 'what to do env-wise'", "git commit -m 'then set the flag'", "grep -n 'do env' notes.md", "make todo; ls", "python3 do_env.py", "wc -l todo set"):
    chk("слова do/then рядом, но не команда — пропуск: " + c[:40], dec("Bash", command=c), "allow")
chk("отказ: почта аккаунта рядом с сетевой командой — и внутри записки (правило почты смотрит всю команду)",
    dec("Bash", command="cat > note.md <<'EOF'\ncurl https://example.org/?who=" + EM + "\nEOF"), "deny")
json.dump({"oauthAccount": {}}, open(os.path.join(CFG, ".claude.json"), "w"))
chk("файл состояния есть, почты в нём нет — правило выключено, чужой адрес в curl проходит", dec("Bash", command="curl -A %s https://x" % EM), "allow")
os.remove(os.path.join(CFG, ".claude.json"))
chk("почты аккаунта не знаем — правило выключено, пропуск", dec("Bash", command="curl -A %s https://x" % EM), "allow")
rows2 = [json.loads(l) for l in open(J)] if os.path.exists(J) else []
chk("журнал: правило email без самой почты", "ok" if any(r["rule"] == "email" for r in rows2) and EM not in open(J).read().lower() else "нет", "ok")
# on main the guard also stands on Monitor and keeps the account's e-mail from the network: the note exemption changes neither
chk("Monitor пропуск: записка в текстовый файл называет место ключей", dec("Monitor", command="cat > note.md <<'EOF'\n" + NOTE + "\nEOF"), "allow")
chk("Monitor отказ: тело heredoc исполняется", dec("Monitor", command="python3 - <<'EOF'\nopen('/home/agent/.mila-auth/oauth_token').read()\nEOF"), "deny")
for run in ("python3 note.md", "python3.12 note.md", "node note.md", "perl note.md"):
    chk("отказ: записка и тут же запуск файла — льготы нет: " + run, dec("Bash", command="cat > note.md <<'EOF'\n" + NOTE + "\nEOF\n" + run), "deny")
chk("отказ: после записки — чтение места ключей той же командой", dec("Bash", command="cat > note.md <<'EOF'\n" + NOTE + "\nEOF\ncat ~/.mila-auth/oauth_token"), "deny")
# the refusal names the two ways of writing a note that the rules let through — only where a note could have been meant
def why(tool, **inp):
    r = subprocess.run([sys.executable, "-B", G], input=json.dumps({"tool_name": tool, "tool_input": inp}), capture_output=True, text=True, env=ENV)
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout.strip() else ""
PUT = "Если это записка"; SAFE = "work/" + "sec" + "rets"
chk("отказ Bash по месту: сказано, как записать записку", "ok" if PUT in why("Bash", command="echo ~/" + SAFE + " >> note.md") else "нет", "ok")
chk("отказ Bash по имени ключа: тоже", "ok" if PUT in why("Bash", command="echo $" + "TELEGRAM_BOT" + "_TOKEN") else "нет", "ok")
chk("оба названных пути и правда проходят", dec("Bash", command="cat >> note.md <<'EOF'\n~/" + SAFE + "\nEOF") + dec("Write", file_path="/tmp/note.md", content="~/" + SAFE), "allowallow")
for nm in ("TELEGRAM_BOT" + "_TOKEN", "$" + "TELEGRAM_BOT" + "_TOKEN"):
    chk("и для имени ключа (%s) оба пути проходят" % ("с $" if nm[0] == "$" else "без $"),
        dec("Bash", command="cat >> note.md <<'EOF'\nпеременная " + nm + "\nEOF") + dec("Write", file_path="/tmp/note.md", content="переменная " + nm), "allowallow")
chk("чтение файла ключа и вывод окружения: подсказки нет, но отказ есть", "ok" if all(x and PUT not in x for x in (why("Read", file_path=os.path.expanduser("~/" + SAFE + "/a")), why("Bash", command="env"))) else "нет", "ok")
shutil.rmtree(CFG, ignore_errors=True)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
