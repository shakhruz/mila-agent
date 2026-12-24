#!/usr/bin/env python3
"""secret-guard.py — PreToolUse on Bash, Read, Grep, Glob, Edit, Write: the model does not touch the owner's sign-in token
and the safe's files with its own tools.

The token of the owner's Claude subscription lives in ~/.mila-auth (and in the session's environment), the keys of the safe in
~/work/secrets. Mila never needs to read them herself: the helpers that use a key read it at the moment of the action
(transcribe-voice.sh, safe_read.py). So a tool call that names these places, dumps the environment or reads another
process's environment is denied with one line.

This is a layer, not a wall: the session runs as the same user, and a determined command can be phrased so that no pattern
sees it. The wall is an isolated sandbox (CLAUDE_CODE_SUBPROCESS_ENV_SCRUB, it needs bubblewrap); where the platform allows it,
turn it on. Fail open: input it cannot read → allow (the send-guard still stops a key from leaving through Telegram); a path it cannot resolve → deny. A hard link to a key is told by its inode; a key with a second link closes lines-search everywhere.

Every refusal is one line in ~/.claude/mila-guard/secret-guard.jsonl (600): time, tool, which rule, what matched — a place or a
variable's name, never the command and never a value. So a false refusal can be seen and the rule tuned."""
import fnmatch, json, os, re, stat, sys, time

PLACES = re.compile(r"\.mila-auth|work/secrets|/proc/[^/\s]*/environ|\.credentials\.json|channels/[^/\s\"']+/\.env", re.I)
NAMES = re.compile(r"CLAUDE_CODE_OAUTH_TOKEN|ANTHROPIC_API_KEY|OPENROUTER_API_KEY|DEEPGRAM_API_KEY|GROQ_API_KEY|TELEGRAM_BOT_TOKEN", re.I)
# the whole environment: env / printenv / export -p / set / declare -x on their own (or piped)
DUMP = re.compile(r"(^|[;&|(`{]\s*|\$\(\s*|\b(?:do|then|else)\s+)(env|printenv|export\s+-p|declare\s+-[a-z]*x[a-z]*|set)\s*($|[;&|)`>}])", re.I | re.M)   # per line: «…⏎env»; inside a loop or a branch too: «do env; done»
# helpers that legitimately read a key at the moment of the action
ALLOWED = re.compile(r"(transcribe-voice\.sh|safe_read\.py|key_page\.py|seif\.py|vault\.py)\b")
# A quoted heredoc (<<'EOF' … EOF) is literal text for the shell: a note or a file with `env` in markdown is not a dump.
# Its body is skipped for the dump rule only — unless the command it feeds is a shell itself (bash <<'EOF' env EOF runs env).
HEREDOC = re.compile(r"^(?P<line>[^\n]*?)<<-?\s*(?P<q>['\"])(?P<tag>\w+)(?P=q)[^\n]*\n(?P<body>.*?)\n\s*(?P=tag)\s*$", re.S | re.M)
SHELLS = re.compile(r"(^|[\s;&|(`$])(bash|sh|zsh|dash|ksh|fish|source|eval|xargs|env|exec)\b|(^|[;&|]\s*)\.\s")


def outside_literal_heredocs(cmd):
    def cut(m):
        first = m.group(0).split("\n", 1)[0]          # the whole line that opens the heredoc: «cat <<'EOF' | bash» feeds a shell too
        return m.group(0) if SHELLS.search(first) else m.group("line") + "<<'" + m.group("tag") + "'\n" + m.group("tag")
    return HEREDOC.sub(cut, cmd)


# A note written to a file — cat > note.md <<'EOF' … EOF — only stores its text: a report that NAMES a secret place, a key's
# variable or the Bot API address does not touch them. The body of such a heredoc is skipped for the place, name and tg-api
# rules, narrowly: the quoted heredoc feeds cat or tee that writes a text file (NOTE_EXT), and the rest of the command starts
# no shell, interpreter or substitution at all — so the same command cannot run what it has just written. python3 - <<'EOF'
# and bash <<'EOF' run their body: never skipped.
NOTE_EXT = re.compile(r"\.(md|txt|json|jsonl|log|csv)$", re.I)
_DEST = r"[\w./~${}-]+"
_TAG = r"<<-?\s*(?:'\w+'|\"\w+\")"
WRITER = re.compile(r"(?:^|&&|;)\s*(?:cat\s*>>?\s*(?P<a>%s)\s*%s|cat\s*%s\s*>>?\s*(?P<b>%s)|tee\s+(?:-a\s+)?(?P<c>%s)\s*%s(?:\s*>\s*/dev/null)?)\s*$"
                    % (_DEST, _TAG, _TAG, _DEST, _DEST, _TAG))
RUNNERS = re.compile(r"(^|[\s;&|(`$/])(bash|sh|zsh|dash|ksh|fish|source|eval|xargs|env|exec|python[\d.]*|node|bun|deno|perl|ruby|php|awk|gawk|sed|find|make|"
                     r"ssh|docker|podman|sudo|nohup|timeout|watch|parallel|chmod|install|busybox)\b|(^|[;&|]\s*)\.\s|(^|[;&|]\s*)['\"]?\$|\$\(|`|<\(|\|", re.M)


def outside_note_heredocs(cmd):
    """The command without the bodies of note-writing heredocs (see NOTE_EXT above); anything else is left whole."""
    found = list(HEREDOC.finditer(cmd))
    if not found: return cmd
    openers = [(m, m.group(0).split("\n", 1)[0]) for m in found]
    rest = HEREDOC.sub(lambda m: m.group(0).split("\n", 1)[0] + "\n" + m.group("tag"), cmd)   # the command with every literal body cut
    for m, first in openers:                                  # each opener must be a plain writer of a text file
        w = WRITER.search(first)
        if not w or not NOTE_EXT.search(w.group("a") or w.group("b") or w.group("c")): return cmd
    # what is left besides the writers themselves must start nothing that could run a file
    bare = rest
    for m, first in openers:
        w = WRITER.search(first)
        bare = bare.replace(first[w.start():].lstrip("&; "), " ", 1)
    if RUNNERS.search(bare): return cmd
    return rest


def secret_places(home):
    """The places by their real path — a link in ~/work to ~/.mila-auth is the same file (audit 09.11 №13)."""
    out = [os.path.join(home, ".mila-auth"), os.path.join(home, "work", "secrets"), os.path.join(home, ".claude", ".credentials.json")]
    ch = os.path.join(home, ".claude", "channels")
    try: out += [os.path.join(ch, d, ".env") for d in sorted(os.listdir(ch))]
    except OSError: pass
    return [(p, os.path.realpath(p)) for p in out]


def inside(p, root):
    try: return os.path.commonpath([p, root]) == root
    except ValueError: return False


def globs(g):
    """'*.{ts,tsx}' → ['*.ts', '*.tsx']; one level of braces is what the tool takes in practice."""
    m = re.search(r"\{([^{}]*)\}", g)
    return [g[:m.start()] + x + g[m.end():] for x in m.group(1).split(",")] if m else [g]


def key_files(real):
    """Files of one place (a file or a folder's top level) — enough to test a search's glob against."""
    if os.path.isdir(real):
        try: return [os.path.join(real, f) for f in os.listdir(real)]
        except OSError: return []
    return [real] if os.path.exists(real) else []


DEEP_CAP = 5000


def key_inodes(real):
    """(device, inode) of every file of one place, sub-folders too (os.walk, links not followed); (set, linked, over). Past DEEP_CAP
    files the place counts as linked — lines-search closes rather than a key going unseen (Quality 10.11: secrets/sub/deep)."""
    keys, linked, seen = set(), False, 0
    if os.path.isdir(real) and not os.path.islink(real):
        walk = ((dp, fns) for dp, _dns, fns in os.walk(real, followlinks=False))
    else:
        walk = [(os.path.dirname(real), [os.path.basename(real)])]
    for dp, fns in walk:
        for f in fns:
            seen += 1
            if seen > DEEP_CAP: return keys, True, True
            try: st = os.lstat(os.path.join(dp, f))
            except OSError: continue
            if stat.S_ISREG(st.st_mode): keys.add((st.st_dev, st.st_ino)); linked = linked or st.st_nlink > 1
    return keys, linked, False


def by_real_path(tool, args, cwd):
    """The same places for every reader by the real path, and a search whose root holds a place prints no lines from it."""
    home = os.path.expanduser("~")
    raw = str(args.get("file_path") or args.get("notebook_path") or args.get("path") or "")
    if not raw and tool not in ("Grep", "Glob"): return None
    real = os.path.realpath(os.path.join(cwd or os.getcwd(), os.path.expanduser(raw)))
    places = secret_places(home)
    for p, rp in places:
        if inside(real, rp):
            return "это файлы входа или сейфа (по настоящему пути) — ключи читают только инструменты в момент действия", "place", "~/" + os.path.relpath(p, home)
    # a hard link has no other real path: the same file is told by (device, inode); a second link anywhere closes lines-search
    keys, linked, over = set(), False, False
    for p, rp in places:
        k, l, o = key_inodes(rp); keys |= k; linked = linked or l; over = over or o
    try: st = os.stat(real)
    except OSError: st = None
    if st is not None and stat.S_ISREG(st.st_mode) and (st.st_dev, st.st_ino) in keys:
        return "это файл ключа под другим именем (жёсткая ссылка)", "hardlink", "inode"
    if over and st is not None and stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        # the walk stopped at DEEP_CAP: the set of key files is not whole, so a file with a second name may be one of them
        return "в сейфе слишком много файлов, чтобы сверить все; у этого файла есть второе имя — не открываю, скажите хозяину", "hardlink", "overflow"
    if tool != "Grep" or (args.get("output_mode") or "files_with_matches") != "content":
        return None   # names and counts of files, not their lines
    if linked:
        return "у файла ключа есть вторая жёсткая ссылка — поиск со строками закрыт, скажите хозяину", "hardlink", "nlink"
    g = str(args.get("glob") or "")
    for p, rp in places:
        if not inside(rp, real): continue
        files = key_files(rp)
        if g and not any(fnmatch.fnmatch(os.path.basename(f), x) or fnmatch.fnmatch(f, "*/" + x) for f in files for x in globs(g)):
            continue
        if files:
            return "поиск со строками захватывает %s — сузьте путь или укажите glob" % ("~/" + os.path.relpath(p, home)), "root", "~/" + os.path.relpath(p, home)
    return None


# The account's email sits in the model's context every session; a site that asks for a contact (User-Agent, form, API) gets
# it inside a curl the model writes. A command or address that goes to the network with that email is denied.
NET = re.compile(r"\b(curl|wget|https?|httpie|nc|ncat|telnet|ssh|scp|rsync|sendmail|swaks|urllib|requests|aiohttp|fetch)\b|://", re.I)


def account_email():
    """The signed-in account's email from Claude Code's own state file; none → '' (rule off)."""
    for d in (os.environ.get("CLAUDE_CONFIG_DIR"), os.path.expanduser("~")):
        try:
            v = json.load(open(os.path.join(d, ".claude.json"), encoding="utf-8")).get("oauthAccount", {}).get("emailAddress")
            if v and "@" in v:
                return v.strip().lower()
        except Exception:
            continue
    return ""


def email_out(text):
    e = account_email()
    return bool(e) and e in text.lower() and bool(NET.search(text))


# Messages to people go out through the Telegram plugin, where the outgoing filters stand. A command or an address that calls the
# Bot API itself goes past them. Where the bot's key is readable by the session's own user this is not a wall — it makes the way
# round longer than one command and leaves a line in the journal.
TG_API = re.compile(r"api\.telegram\.org", re.I)


def check(tool, args, cwd=None):
    """(reason, rule, what matched) or None."""
    if tool == "WebFetch":
        if TG_API.search(str(args.get("url") or "")):
            return "это вызов Telegram напрямую, мимо плагина и его фильтров", "tg-api", "api.telegram.org"
        if email_out("https:// " + str(args.get("url") or "")):
            return "в адресе запроса почта аккаунта — наружу её не отправляю", "email", "account-email"
        return None
    if tool in ("Bash", "Monitor"):
        cmd = str(args.get("command") or "")
        seen = outside_note_heredocs(cmd)     # the text of a note written to a file is not a call and not a read
        if TG_API.search(seen):
            return "команда вызывает Telegram напрямую, мимо плагина и его фильтров", "tg-api", "api.telegram.org"
        if email_out(cmd):
            return "команда отправляет почту аккаунта в сеть — наружу её не отправляю", "email", "account-email"
    if tool in ("Bash", "Monitor"):   # Monitor runs a shell command too: the same rules
        if ALLOWED.search(cmd) and not DUMP.search(cmd):
            return None
        m = PLACES.search(seen)
        if m: return "команда трогает файлы входа или сейфа", "place", m.group(0)
        m = NAMES.search(seen)
        if m: return "команда называет переменную с ключом", "name", m.group(0).upper()
        m = DUMP.search(outside_literal_heredocs(cmd))
        if m: return "команда выводит всё окружение (там ключи)", "dump", m.group(2).split()[0].lower()
        return None
    target = " ".join(str(args.get(k) or "") for k in ("file_path", "path", "pattern", "glob"))
    m = PLACES.search(target)
    if m: return "это файлы входа или сейфа — ключи читают только инструменты в момент действия", "place", m.group(0)
    try: return by_real_path(tool, args, cwd)
    except Exception: return "не разобрала путь — для файлов ключей это значит «нет»", "error", "path"


def why(tool, args):
    c = check(tool, args)
    return c[0] if c else None


def journal(tool, rule, what):
    """One line per refusal; never the command, never a value. A journal that cannot be written does not change the answer."""
    try:
        d = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "mila-guard")
        os.makedirs(d, mode=0o700, exist_ok=True)
        p = os.path.join(d, "secret-guard.jsonl")
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tool": tool, "rule": rule, "what": what}, ensure_ascii=False) + "\n")
    except Exception:
        pass


# Said with a refusal: the two ways of writing a note that names such a place which the rules above already let through.
NOTE_HINT = " Если это записка, где место только названо: инструмент Write или cat >> файл.md <<'EOF' — их не останавливаю."


def main():
    try:
        p = json.loads(sys.stdin.read() or "{}")
        c = check(p.get("tool_name") or "", p.get("tool_input") or {}, p.get("cwd"))
    except Exception:
        return 0
    r = c[0] if c else None
    if c:
        journal(p.get("tool_name") or "", c[1], c[2])
    if r:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
              "permissionDecisionReason": ("Не делаю: %s. Сайту, которому нужен контакт, — спрошу хозяина, какой адрес дать." % r) if c[1] == "email"
              else ("Не делаю: %s. Людям пишу только инструментами плагина. Если это поиск по коду — ищу с экранированной точкой." % r) if c[1] == "tg-api"
              else ("Не делаю: %s. Ключи хозяина я не читаю сама — их берут нужные инструменты." % r) + (NOTE_HINT if c[1] in ("place", "name") and p.get("tool_name") == "Bash" else "")}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
