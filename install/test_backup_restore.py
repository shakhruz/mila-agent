#!/usr/bin/env python3
"""install/backup.py restore: копия поднимается на пустой машине — открытая и зашифрованная (ключом клиента), существующее не
перезаписывается, чужой и небезопасный путь из архива не ставится, открытый архив от .cms на диске не остаётся.
Два временных дома (А — где копия сделана, Б — пустая машина), данные выдуманные. Usage: python3 install/test_backup_restore.py"""
import atexit, glob, io, os, shutil, subprocess, sys, tarfile, tempfile
H = os.path.dirname(os.path.abspath(__file__)); BK = os.path.join(H, "backup.py")
T = tempfile.mkdtemp(prefix="bkr-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:400]))
if not shutil.which("openssl"):
    print("итог 0/0"); sys.exit(0)
def home(name):
    h = os.path.join(T, name); os.makedirs(h); return h
def bk(h, *a):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "TELEGRAM_STATE_DIR", "MILA_BACKUP_TARGET", "MILA_BACKUP_ENCRYPT_TO")}
    env.update(HOME=h, MILA_BACKUP_RESERVE_MB="0", MILA_BACKUP_MIN_FREE_MB="0", TMPDIR=os.path.join(T, "tmp")); os.makedirs(env["TMPDIR"], exist_ok=True)
    return subprocess.run([sys.executable, BK] + list(a), capture_output=True, text=True, env=env)
def put(h, rel, text, mode=0o600):
    p = os.path.join(h, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(text); os.chmod(p, mode); return p
def tree(h):
    out = {}
    for r, _d, fs in os.walk(os.path.join(h, ".claude")):
        for f in fs:
            p = os.path.join(r, f); out[os.path.relpath(p, h)] = open(p, "rb").read()
    return out
TG = ".claude/channels/telegram/"
FILES = {".claude/skills/svoj/SKILL.md": "---\nname: svoj\ndescription: свой навык\n---\nтело\n", ".claude/hooks/hook.py": "print(1)\n",
         ".claude/settings.json": '{"hooks": {}}\n', TG + "chats/555000111.md": "# Иван: встреча в четверг\n", TG + "CHATS.md": "# Чаты\n",
         TG + "access.json": '{"allowFrom": ["555000111"]}\n', TG + "inbound/events.jsonl": '{"text": "Иван: привет"}\n' * 20,
         ".claude/usage-log.jsonl": '{"d": 1}\n', ".claude/prices.json": '{"m": 1}\n'}
A = home("A")
for rel, text in FILES.items(): put(A, rel, text)
put(A, ".claude/hooks/run.sh", "#!/bin/sh\necho ok\n", 0o700)
put(A, TG + ".env", "выдуманный файл секретов\n")
def pair(name):
    k, c = os.path.join(T, name + "-zakr.pem"), os.path.join(T, name + "-cert.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", k, "-out", c, "-days", "1", "-subj", "/CN=" + name], capture_output=True, check=True)
    return k, c
KEY, CERT = pair("klient-x"); KEY2, _ = pair("chuzhoj")
r = bk(A, "run", "--out", os.path.join(A, "plain")); PLAIN = (glob.glob(os.path.join(A, "plain", "*.tar.gz")) or [""])[0]
r2 = bk(A, "run", "--out", os.path.join(A, "enc"), "--encrypt-to", CERT); CMS = (glob.glob(os.path.join(A, "enc", "*.cms")) or [""])[0]
check("две копии дома А собраны: открытая и зашифрованная", r.returncode == 0 and r2.returncode == 0 and PLAIN and CMS, (r.stderr, r2.stderr))

# 1. пустая машина, открытая копия
B = home("B"); r = bk(B, "restore", "--file", PLAIN); got = tree(B)
check("открытая копия → пустой дом: всё, что Мила знала, на месте и то же", r.returncode == 0 and all(got.get(k, b"").decode() == v for k, v in FILES.items()), (r.stdout, r.stderr, sorted(got)))
check("секретов нет: файл .env в новый дом не приходит", not os.path.exists(os.path.join(B, TG + ".env")))
check("права: файлы 600, запускаемый остался запускаемым", all(oct(os.stat(os.path.join(B, k)).st_mode & 0o777) == "0o600" for k in FILES) and os.access(os.path.join(B, ".claude/hooks/run.sh"), os.X_OK))
check("в ответе — счёт и что ввести заново", "положено %d" % (len(FILES) + 1) in r.stdout and "введите заново" in r.stdout, r.stdout)
# 2. второй раз — ничего не меняется
before = tree(B); r = bk(B, "restore", "--file", PLAIN)
check("второй прогон: всё «уже на месте», дом тот же", r.returncode == 0 and "положено 0" in r.stdout and "расхождений 0" in r.stdout and tree(B) == before, r.stdout)
# 3. расхождение: существующее не трогаем, версия из копии — рядом
put(B, TG + "chats/555000111.md", "# Иван: новая договорённость на этой машине\n"); r = bk(B, "restore", "--file", PLAIN)
side = glob.glob(os.path.join(B, ".claude/mila-restore/*/conflicts/chats/555000111.md"))
check("расхождение: файл дома не перезаписан, версия из копии лежит в mila-restore/…/conflicts",
      "новая договорённость" in open(os.path.join(B, TG + "chats/555000111.md"), encoding="utf-8").read() and len(side) == 1 and "четверг" in open(side[0], encoding="utf-8").read() and "расхождений 1" in r.stdout, (r.stdout, side))
# 4. проба без записи
C = home("C"); r = bk(C, "restore", "--file", PLAIN, "--dry-run")
check("--dry-run: счёт есть, на диск ничего", r.returncode == 0 and "положено %d" % (len(FILES) + 1) in r.stdout and not os.path.exists(os.path.join(C, ".claude")), (r.stdout, os.listdir(C)))
# 5. зашифрованная копия
D = home("D"); r = bk(D, "restore", "--file", CMS)
check("зашифрованная без ключа — отказ, дом пуст", r.returncode == 2 and not os.path.exists(os.path.join(D, ".claude")), (r.returncode, r.stderr))
r = bk(D, "restore", "--file", CMS, "--key", KEY2)
check("зашифрованная чужим ключом — отказ, дом пуст", r.returncode == 1 and not os.path.exists(os.path.join(D, ".claude")), (r.returncode, r.stderr))
r = bk(D, "restore", "--file", CMS, "--key", KEY); got = tree(D)
check("зашифрованная ключом клиента → пустой дом: всё на месте", r.returncode == 0 and all(got.get(k, b"").decode() == v for k, v in FILES.items()), (r.stdout, r.stderr))
left = [p for p in glob.glob(os.path.join(T, "tmp", "**"), recursive=True) if os.path.isfile(p)] + glob.glob(os.path.join(D, "*.tar.gz")) + [p for p in glob.glob(os.path.join(os.path.dirname(CMS), "*")) if not p.endswith(".cms")]
check("открытый архив от .cms на диске не остался (ни во временной папке, ни рядом с копией, ни в доме)", not left, left)
# 6. подложенный архив: выход из дома, ссылка, чужой раздел, секретное имя
E = home("E"); EVIL = os.path.join(T, "evil.tar.gz")
with tarfile.open(EVIL, "w:gz") as t:
    def add(name, data=b"x", typ=None, link=""):
        i = tarfile.TarInfo(name); i.size = 0 if typ else len(data); i.mode = 0o600
        if typ: i.type = typ; i.linkname = link
        t.addfile(i, None if typ else io.BytesIO(data))
    add("mila/MANIFEST.json", b"{}"); add("mila/skills/ok/SKILL.md", b"ok\n")
    add("mila/skills/../../../vyshel.txt"); add("mila/chats/../../../../vyshel2.txt"); add("/mila/skills/abs.md")
    add("mila/skills/ssylka", typ=tarfile.SYMTYPE, link="/etc/passwd"); add("mila/chuzhoe/file.md"); add("naruzhu/skills/x.md")
    add("mila/chats/.env"); add("mila/hooks/lichnyj.key"); add("mila/settings/vnutri.json"); add("mila/skills")
r = bk(E, "restore", "--file", EVIL); files = sorted(os.path.relpath(os.path.join(d, f), T) for d, _s, fs in os.walk(T) for f in fs if "vyshel" in f or f in ("abs.md", "x.md", "file.md", ".env", "lichnyj.key", "vnutri.json", "ssylka"))
files = [f for f in files if not f.startswith("A/")]
check("подложенный архив: 10 небезопасных путей отклонены, код не 0, хороший файл положен", r.returncode == 1 and "отказов 10" in r.stdout and os.path.isfile(os.path.join(E, ".claude/skills/ok/SKILL.md")), (r.stdout, r.stderr))
check("подложенный архив: вне своих мест ничего не появилось, ссылки нет", not files and not os.path.lexists(os.path.join(E, ".claude/skills/ssylka")) and not os.path.isfile(os.path.join(E, ".claude/skills")), files)
# 6б. сверка с описью: каждый файл копии сходится с суммой, записанной при её создании
r = bk(home("S0"), "restore", "--file", CMS, "--key", KEY, "--dry-run")
check("сверка: проба зашифрованной копии без записи — «целость по описи: N из N», о подлинности сказано честно", r.returncode == 0 and "целость по описи: %d из %d" % (len(FILES) + 1, len(FILES) + 1) in r.stdout and "не подлинности" in r.stdout and "подлинная" not in r.stdout, r.stdout)
import json
def remake(name, change):
    """копия PLAIN с правкой: change(имя, данные) → новые данные | None (убрать); плюс change('+') → [(имя, данные)] добавить"""
    out = os.path.join(T, name)
    with tarfile.open(PLAIN) as src, tarfile.open(out, "w:gz") as dst:
        for m in src.getmembers():
            data = src.extractfile(m).read() if m.isfile() else b""
            data = change(m.name, data)
            if data is None: continue
            i = tarfile.TarInfo(m.name); i.size = len(data); i.mode = m.mode; i.mtime = m.mtime; dst.addfile(i, io.BytesIO(data))
        for nm, data in (change("+", b"") or []):
            i = tarfile.TarInfo(nm); i.size = len(data); i.mode = 0o600; dst.addfile(i, io.BytesIO(data))
    return out
CH = "mila/chats/555000111.md"
S1 = home("S1"); r = bk(S1, "restore", "--file", remake("podmena.tar.gz", lambda n, d: b"# podmenili\n" if n == CH else d))
check("сверка: подменённый файл не ставится, остальные на месте, код не 0", r.returncode == 1 and "не сходится с описью" in r.stderr and not os.path.exists(os.path.join(S1, TG + "chats/555000111.md")) and os.path.isfile(os.path.join(S1, ".claude/skills/svoj/SKILL.md")), (r.stdout, r.stderr))
S2 = home("S2"); r = bk(S2, "restore", "--file", remake("lishnij.tar.gz", lambda n, d: [("mila/hooks/podlozhen.py", b"print(2)\n")] if n == "+" else d))
check("сверка: файл, которого нет в описи, не ставится", r.returncode == 1 and not os.path.exists(os.path.join(S2, ".claude/hooks/podlozhen.py")) and os.path.isfile(os.path.join(S2, ".claude/hooks/hook.py")), (r.stdout, r.stderr))
S3 = home("S3"); r = bk(S3, "restore", "--file", remake("poteryan.tar.gz", lambda n, d: None if n == CH else d))
check("сверка: файл из описи пропал из архива — сказано, какой, код не 0", r.returncode == 1 and "в архиве нет: 1" in r.stdout and "chats/555000111.md" in r.stdout, r.stdout)
def bez_summ(n, d):
    if n != "mila/MANIFEST.json": return d
    m = json.loads(d); m.pop("files", None); return json.dumps(m, ensure_ascii=False).encode()
S4 = home("S4"); r = bk(S4, "restore", "--file", remake("staraya.tar.gz", bez_summ))
check("копия старого вида (опись без сумм) ставится, и об этом сказано", r.returncode == 0 and "без сумм" in r.stdout and os.path.isfile(os.path.join(S4, TG + "chats/555000111.md")), r.stdout)
S5 = home("S5"); r = bk(S5, "restore", "--file", remake("bitaya-opis.tar.gz", lambda n, d: b"{bitaya" if n == "mila/MANIFEST.json" else d))
check("опись не читается — не ставится ничего", r.returncode == 1 and not os.path.exists(os.path.join(S5, ".claude")), (r.stdout, r.stderr))
# 7. не наша копия
NOT = os.path.join(T, "not.tar.gz")
with tarfile.open(NOT, "w:gz") as t:
    i = tarfile.TarInfo("mila-x/manifest.json"); i.size = 2; t.addfile(i, io.BytesIO(b"{}"))
F = home("F"); r = bk(F, "restore", "--file", NOT)
check("архив выгрузки (не копия) — отказ с подсказкой, дом пуст", r.returncode == 1 and "mila restore" in r.stderr and not os.path.exists(os.path.join(F, ".claude")), r.stderr)
open(os.path.join(T, "bad.tar.gz"), "wb").write(b"not a tar")
r = bk(F, "restore", "--file", os.path.join(T, "bad.tar.gz")); check("битый файл — отказ без падения", r.returncode == 1 and "Traceback" not in r.stderr, r.stderr)
r = bk(F, "restore"); check("без --file — отказ", r.returncode == 2, r.stderr)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
