#!/usr/bin/env python3
"""install/backup.py verify: репетиция восстановления последней копии — во временном доме, пробой, без записи в свой дом.
🟢 целая копия · 🔴 нет копий, порченый файл, пропавший из архива файл, обрезанный архив, пустой файл, битый .cms, не тот ключ ·
🟡 старая копия, зашифрованная без ключа. Данные выдуманные. Usage: python3 install/test_backup_verify.py"""
import atexit, glob, hashlib, io, json, os, shutil, subprocess, sys, tarfile, tempfile, time
H = os.path.dirname(os.path.abspath(__file__)); BK = os.path.join(H, "backup.py")
T = tempfile.mkdtemp(prefix="bkv-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:400]))
if not shutil.which("openssl"):
    print("итог 0/0"); sys.exit(0)
TMP = os.path.join(T, "tmp"); os.makedirs(TMP)
def home(name):
    h = os.path.join(T, name); os.makedirs(h); return h
def bk(h, *a, **over):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "TELEGRAM_STATE_DIR", "MILA_BACKUP_TARGET", "MILA_BACKUP_ENCRYPT_TO", "MILA_WORK")}
    env.update(HOME=h, MILA_BACKUP_RESERVE_MB="0", MILA_BACKUP_MIN_FREE_MB="0", TMPDIR=TMP); env.update(over)
    return subprocess.run([sys.executable, BK] + list(a), capture_output=True, text=True, env=env, preexec_fn=lambda: os.umask(0o022))   # umask как у обычного дома: права 600 должен давать код, не umask
def put(h, rel, text, mode=0o600):
    p = os.path.join(h, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(text); os.chmod(p, mode); return p
def snapshot(h):   # файлы и папки: пустой временный дом, забытый после пробы, — тоже след; папки архивов — не дом (там отметка verify)
    skip = ("copies", "copies0", "enc", "mila-backups")
    return sorted(os.path.relpath(os.path.join(r, x), h) for r, ds, fs in os.walk(h) for x in ds + fs
                  if not os.path.relpath(os.path.join(r, x), h).split(os.sep)[0] in skip)
def first(r):
    return (r.stdout.strip().splitlines() or [""])[0]
def rebuild(src, dst, edit):
    """Пересобрать архив: edit(name, data) → data или None (выкинуть); опись не трогаем — порча должна быть видна по описи."""
    with tarfile.open(src, "r:gz") as a, tarfile.open(dst, "w:gz") as b:
        for m in a.getmembers():
            data = a.extractfile(m).read() if m.isfile() else b""
            if m.name != "mila/MANIFEST.json":
                data = edit(m.name, data)
                if data is None:
                    continue
            m.size = len(data); b.addfile(m, io.BytesIO(data))

TG = ".claude/channels/telegram/"
FILES = {".claude/skills/svoj/SKILL.md": "---\nname: svoj\ndescription: свой навык\n---\nтело\n", ".claude/hooks/hook.py": "print(1)\n",
         ".claude/settings.json": '{"hooks": {}}\n', TG + "chats/555000111.md": "# Иван: встреча в четверг\n", TG + "CHATS.md": "# Чаты\n",
         TG + "access.json": '{"allowFrom": ["555000111"]}\n', TG + "inbound/events.jsonl": '{"text": "Иван: привет"}\n' * 20,
         ".claude/usage-log.jsonl": '{"d": 1}\n', ".claude/prices.json": '{"m": 1}\n', "work/NOW.md": "# сейчас: клиент X ждёт план\n",
         "work/memory/klient-x.md": "клиент X — встреча в четверг\n"}
A = home("A")
for rel, text in FILES.items(): put(A, rel, text)
put(A, TG + ".env", "выдуманный файл секретов\n")
OUT = os.path.join(A, "copies")

# 0. копий нет
OUT0 = os.path.join(A, "copies0"); bk(A, "run", "--out", OUT0); r = bk(A, "status", "--out", OUT0)
check("status с копией, но без репетиции: ⚪ «репетиции не было» с подсказкой verify", "Репетиции восстановления не было" in r.stdout and "verify" in r.stdout, (r.stdout[-400:], r.stderr[-400:]))
bk(A, "verify", "--out", OUT0); m0 = os.path.join(OUT0, ".last-verify.json")
check("первая отметка создаётся с правами 600", os.path.exists(m0) and oct(os.stat(m0).st_mode & 0o777) == "0o600", oct(os.stat(m0).st_mode & 0o777) if os.path.exists(m0) else "нет")
r = bk(A, "verify", "--out", OUT)
check("копий нет → 🔴 и код 1", r.returncode == 1 and first(r).startswith("🔴") and "копий нет" in r.stdout, (r.stdout, r.stderr))

# 1. целая копия
r = bk(A, "run", "--out", OUT); PLAIN = (glob.glob(os.path.join(OUT, "*.tar.gz")) or [""])[0]
check("контроль: копия собрана", r.returncode == 0 and PLAIN, r.stderr)
r = bk(A, "status", "--out", OUT)
check("status после красной репетиции без копий: 🔴 «копия — НЕ восстановилась бы (копий нет…)»", "🔴 Последняя репетиция" in r.stdout and "копия — НЕ восстановилась бы" in r.stdout and "копий нет" in r.stdout, r.stdout[-500:])
before_home, before_tmp = snapshot(A), snapshot(TMP)
r = bk(A, "verify", "--out", OUT)
check("целая копия → 🟢 «восстановится», файлов и опись N из N", r.returncode == 0 and first(r).startswith("🟢") and "восстановится" in first(r)
      and "файлов %d" % len(FILES) in first(r) and "по описи %d из %d" % (len(FILES), len(FILES)) in first(r), (r.stdout, r.stderr))
check("первая строка — вердикт одной строкой с именем копии", os.path.basename(PLAIN) in first(r), first(r))
check("свой дом не тронут, временный дом убран, во TMPDIR ничего не осталось", snapshot(A) == before_home and snapshot(TMP) == before_tmp, (snapshot(TMP), [p for p in snapshot(A) if p not in before_home]))
check("в выводе сказано: проба, на диск не писала", "на диск не писала" in r.stdout, r.stdout)
check("отказов на экране нет (чистая копия)", "отказ" not in r.stderr, r.stderr)
mark = os.path.join(OUT, ".last-verify.json")
check("отметка рядом с архивами: green, имя копии, права 600", os.path.exists(mark) and json.load(open(mark))["verdict"] == "green" and json.load(open(mark))["archive"] == os.path.basename(PLAIN) and oct(os.stat(mark).st_mode & 0o777) == "0o600", open(mark).read() if os.path.exists(mark) else "нет")
r = bk(A, "status", "--out", OUT)
check("status после репетиции: 🟢 «восстановилась бы» с именем копии", "🟢 Последняя репетиция" in r.stdout and "восстановилась бы" in r.stdout and os.path.basename(PLAIN) in r.stdout, r.stdout)
check("отметка — не архив: в списке архивов её нет", "Архивы: 1," in r.stdout, r.stdout)
# новая копия после репетиции: status — 🟡 «последняя копия ещё не репетирована», а не 🟢 про старую
newer = os.path.join(OUT, "mila-ivan-99991231-235959.tar.gz"); shutil.copy(PLAIN, newer); os.utime(newer, (time.time() + 5,) * 2)
r = bk(A, "status", "--out", OUT)
check("копия новее отметки → 🟡 «последняя копия … ещё не репетирована; последняя репетиция — по <старой>»", "🟡 Последняя копия " + os.path.basename(newer) in r.stdout and "ещё не репетирована" in r.stdout and os.path.basename(PLAIN) in r.stdout and "🟢 Последняя репетиция" not in r.stdout, r.stdout[-600:])
bk(A, "verify", "--out", OUT); r = bk(A, "status", "--out", OUT)
check("после verify по новой копии — снова 🟢 и имя новой", "🟢 Последняя репетиция" in r.stdout and os.path.basename(newer) in r.stdout, r.stdout[-400:])
os.remove(newer); bk(A, "verify", "--out", OUT)

# 1в. --write: настоящая запись во временный дом, сверка на диске, уборка; при нехватке места — проба без записи
before_tmp = snapshot(TMP)
r = bk(A, "verify", "--out", OUT, "--write")
check("--write: 🟢, «записано во временный дом N, на диске сошлись все», полная репетиция", r.returncode == 0 and first(r).startswith("🟢") and "записано во временный дом %d, на диске сошлись все" % len(FILES) in first(r) and "полная репетиция" in r.stdout, (r.stdout, r.stderr))
check("--write: временный дом убран, во TMPDIR ничего не осталось", snapshot(TMP) == before_tmp, snapshot(TMP))
r = bk(A, "verify", "--out", OUT, "--write", MILA_BACKUP_MIN_FREE_MB=str(10 ** 9))
check("--write при нехватке места: 🟡 «места для полной репетиции нет … проба без записи», код 0", r.returncode == 0 and first(r).startswith("🟡") and "места для полной репетиции нет" in first(r) and "проба без записи" in first(r), (r.stdout, r.stderr))
r = bk(A, "verify", "--out", OUT)
check("без --write — по-прежнему проба, «на диск не писала»", "на диск не писала" in r.stdout and "записано во временный дом" not in first(r), r.stdout)
# 1г. --write-on N: полная репетиция только в названный день недели (так ставит ночной таймер: вс), в остальные — проба
r = bk(A, "verify", "--out", OUT, "--write-on", "7", MILA_BACKUP_TODAY="2026-12-13")     # воскресенье
check("--write-on 7 в воскресенье: полная репетиция, «записано во временный дом»", r.returncode == 0 and "записано во временный дом %d" % len(FILES) in first(r), r.stdout)
for den, imya in (("2026-12-12", "суббота"), ("2026-12-14", "понедельник"), ("2026-12-09", "среда")):
    r = bk(A, "verify", "--out", OUT, "--write-on", "7", MILA_BACKUP_TODAY=den)
    check("--write-on 7, %s: проба без записи, 🟢" % imya, r.returncode == 0 and first(r).startswith("🟢") and "на диск не писала" in r.stdout and "записано во временный дом" not in first(r), r.stdout)
r = bk(A, "verify", "--out", OUT, "--write-on", "1", MILA_BACKUP_TODAY="2026-12-14")
check("--write-on 1 в понедельник: полная репетиция — день берётся из флага, не зашит", "записано во временный дом" in first(r), r.stdout)
r = bk(A, "verify", "--out", OUT, "--write", "--write-on", "7", MILA_BACKUP_TODAY="2026-12-09")
check("--write вместе с --write-on: явный --write сильнее — запись в любой день", "записано во временный дом" in first(r), r.stdout)
for plohoj in ("0", "8", "вс"):
    r = bk(A, "verify", "--out", OUT, "--write-on", plohoj)
    check("--write-on %s — отказ разбора (код 2), копия не трогается" % plohoj, r.returncode == 2, r.stdout + r.stderr)
r = bk(A, "verify", "--out", OUT, "--write-on", "7", MILA_BACKUP_TODAY="не-дата")
check("битая дата в MILA_BACKUP_TODAY — берётся сегодняшний день, не падение", r.returncode == 0 and first(r).startswith("🟢"), r.stdout + r.stderr)
sys.path.insert(0, H); import backup as _B, datetime as _D
check("write_today: без флага — нет; каждый день недели совпадает только со своим номером", not _B.write_today(None) and not _B.write_today(0)
      and all(_B.write_today(n, _D.date(2026, 12, 7) + _D.timedelta(days=i)) == (n == i + 1) for n in range(1, 8) for i in range(7)))
check("--write-on: временный дом убран и после недельной репетиции", snapshot(TMP) == before_tmp, snapshot(TMP))
# 1д. отметка последней удачной ПОЛНОЙ репетиции: status показывает её дату; старше 8 суток — красная (недельная молча пропала)
import datetime as _dt
OUTF = os.path.join(A, "copies-full"); bk(A, "run", "--out", OUTF); FM = os.path.join(OUTF, ".last-full-verify.json")
bk(A, "verify", "--out", OUTF); r = bk(A, "status", "--out", OUTF)
check("полная: после пробы без записи отметки нет, status — ⚪ «полной репетиции ещё не было»", not os.path.exists(FM) and "⚪ Полной репетиции" in r.stdout and "ещё не было" in r.stdout and "🟢 Последняя репетиция" in r.stdout, r.stdout[-500:])
r = bk(A, "verify", "--out", OUTF, "--write", MILA_BACKUP_MIN_FREE_MB=str(10 ** 9))
check("полная: места нет → запись не состоялась (🟡 проба) → отметки полной нет", first(r).startswith("🟡") and not os.path.exists(FM), r.stdout)
r = bk(A, "verify", "--out", OUTF, "--write"); fm = json.load(open(FM)) if os.path.exists(FM) else {}
arch = sorted(glob.glob(os.path.join(OUTF, "mila-*.tar.gz*")))[-1]
check("полная: удачная запись → отметка 0600 с временем и именем копии", r.returncode == 0 and oct(os.stat(FM).st_mode & 0o777) == "0o600" and fm.get("archive") == os.path.basename(arch) and "t" in fm, fm)
r = bk(A, "status", "--out", OUTF)
check("полная: status — 🟢 «Последняя полная репетиция …: копия … записана во временный дом и сошлась»", "🟢 Последняя полная репетиция" in r.stdout and os.path.basename(arch) in r.stdout.split("полная репетиция", 1)[1] and "сошлась" in r.stdout, r.stdout[-500:])
def sdvig(sutok):
    m = json.load(open(FM)); m["t"] = (_dt.datetime.now(_dt.timezone.utc).astimezone() - _dt.timedelta(days=sutok)).isoformat(timespec="seconds"); json.dump(m, open(FM, "w"), ensure_ascii=False)
    return bk(A, "status", "--out", OUTF).stdout
check("полная: 7,9 суток назад — ещё зелёная", "🟢 Последняя полная репетиция" in sdvig(7.9))
o = sdvig(8.1)
check("полная: 8,1 суток назад — 🔴 «не было 8 сут.» и подсказка verify --write", "🔴 Полной репетиции не было 8 сут." in o and "verify --write" in o and "🟢 Последняя полная" not in o, o[-400:])
check("полная: 30 суток — 🔴 с числом суток", "🔴 Полной репетиции не было 30 сут." in sdvig(30))
check("полная: время из будущего — 🔴, не зелёная", "🔴 Полной репетиции" in sdvig(-2))
t_staroe = json.load(open(FM))["t"]; bk(A, "verify", "--out", OUTF)
check("полная: проба без записи отметку полной не трогает (красная остаётся красной)", json.load(open(FM))["t"] == t_staroe and "🔴 Полной репетиции" in bk(A, "status", "--out", OUTF).stdout)
open(arch, "wb").write(b"ne arhiv"); r = bk(A, "verify", "--out", OUTF, "--write")
check("полная: порченая копия с --write → 🔴, отметка полной не обновлена", r.returncode != 0 and first(r).startswith("🔴") and json.load(open(FM))["t"] == t_staroe, r.stdout)
open(FM, "w").write("{не json"); o = bk(A, "status", "--out", OUTF).stdout
check("полная: битая отметка — ⚪ «ещё не было», status не падает", "⚪ Полной репетиции" in o)
json.dump({"t": 5, "archive": "x"}, open(FM, "w")); o = bk(A, "status", "--out", OUTF).stdout
check("полная: отметка с не-датой — ⚪, status не падает", "⚪ Полной репетиции" in o, o[-300:])
# 2. последняя — по времени, не по имени
old = os.path.join(OUT, "mila-aaa-00000000-000000.tar.gz"); shutil.copy(PLAIN, old); os.utime(old, (time.time() - 40 * 3600,) * 2)
r = bk(A, "verify", "--out", OUT)
check("из нескольких копий берётся свежая (по времени файла)", r.returncode == 0 and os.path.basename(PLAIN) in first(r) and "aaa" not in first(r), first(r))
r = bk(A, "verify", "--file", old)
check("--file: старая копия цела, но 🟡 «копии N часов — ночная копия не состоялась»", r.returncode == 0 and first(r).startswith("🟡") and "ночная копия не состоялась" in first(r) and "восстановится" in first(r), first(r))
os.remove(old)

# 3. порча: файл в архиве подменён, опись прежняя
BAD = os.path.join(T, "bad.tar.gz")
rebuild(PLAIN, BAD, lambda name, d: d.replace(b"\xd1\x87\xd0\xb5\xd1\x82\xd0\xb2\xd0\xb5\xd1\x80\xd0\xb3", b"\xd0\xbf\xd1\x8f\xd1\x82\xd0\xbd\xd0\xb8\xd1\x86\xd1\x83") if name.endswith("555000111.md") else d)
r = bk(A, "verify", "--file", BAD, "--out", OUT, "--write")
check("подменённый файл и --write → 🔴 отказов 1 (негодное на диск не ложится), временный дом убран", r.returncode == 1 and "отказов 1" in first(r) and snapshot(TMP) == before_tmp, (first(r), snapshot(TMP)))
r = bk(A, "verify", "--file", BAD, "--out", OUT)
check("подменённый файл при прежней описи → 🔴 «не восстановится целиком», отказов 1, код 1", r.returncode == 1 and first(r).startswith("🔴") and "не восстановится" in first(r) and "отказов 1" in first(r), (r.stdout, r.stderr))
r = bk(A, "status", "--out", OUT)
check("status после красной репетиции: 🔴 «НЕ восстановилась бы»", "🔴 Последняя репетиция" in r.stdout and "НЕ восстановилась бы" in r.stdout, r.stdout)
bk(A, "verify", "--out", OUT)   # вернуть зелёную отметку
check("отказ не кричит в stderr построчно — всё в вердикте", "отказ (" not in r.stderr, r.stderr)

# 4. пропажа: файла из описи в архиве нет
LOST = os.path.join(T, "lost.tar.gz")
rebuild(PLAIN, LOST, lambda name, d: None if name.endswith("NOW.md") else d)
r = bk(A, "verify", "--file", LOST)
check("файл из описи пропал из архива → 🔴, назван", r.returncode == 1 and first(r).startswith("🔴") and "в архиве нет 1" in first(r) and "NOW.md" in first(r), first(r))

# 5. лишний файл — не из описи (подброшен)
EXTRA = os.path.join(T, "extra.tar.gz")
with tarfile.open(PLAIN, "r:gz") as a, tarfile.open(EXTRA, "w:gz") as b:
    for m in a.getmembers():
        b.addfile(m, io.BytesIO(a.extractfile(m).read() if m.isfile() else b""))
    i = tarfile.TarInfo("mila/skills/podbroshen.md"); blob = b"chuzhoe\n"; i.size = len(blob); b.addfile(i, io.BytesIO(blob))
r = bk(A, "verify", "--file", EXTRA)
check("файл, которого нет в описи, → 🔴 отказов 1", r.returncode == 1 and "отказов 1" in first(r), first(r))

# 6. обрезанный архив и пустой файл
CUT = os.path.join(T, "cut.tar.gz"); open(CUT, "wb").write(open(PLAIN, "rb").read()[: os.path.getsize(PLAIN) // 2])
r = bk(A, "verify", "--file", CUT)
check("обрезанный архив → 🔴 «не читается», код 1", r.returncode == 1 and first(r).startswith("🔴") and "не восстановится" in first(r), (r.stdout, r.stderr))
EMPTY = os.path.join(T, "empty.tar.gz"); open(EMPTY, "wb").close()
r = bk(A, "verify", "--file", EMPTY)
check("пустой файл → 🔴 «файл пустой»", r.returncode == 1 and "пустой" in first(r), first(r))
r = bk(A, "verify", "--file", os.path.join(T, "net-takoy.tar.gz"))
check("--file на несуществующий → 🔴 «копии нет»", r.returncode == 1 and "копии нет" in first(r), first(r))

# 7. не копия: архив без описи
NOMAN = os.path.join(T, "noman.tar.gz")
with tarfile.open(NOMAN, "w:gz") as b:
    i = tarfile.TarInfo("mila/skills/x.md"); i.size = 2; b.addfile(i, io.BytesIO(b"x\n"))
r = bk(A, "verify", "--file", NOMAN)
check("архив без MANIFEST.json → 🔴 «это не копия mila backup»", r.returncode == 1 and "не копия mila backup" in first(r), first(r))

# 8. копия старого вида — без сумм: 🟡, целость не проверить
OLDKIND = os.path.join(T, "oldkind.tar.gz")
with tarfile.open(PLAIN, "r:gz") as a, tarfile.open(OLDKIND, "w:gz") as b:
    for m in a.getmembers():
        data = a.extractfile(m).read() if m.isfile() else b""
        if m.name == "mila/MANIFEST.json":
            man = json.loads(data); man.pop("files", None); data = json.dumps(man).encode()
        m.size = len(data); b.addfile(m, io.BytesIO(data))
r = bk(A, "verify", "--file", OLDKIND)
check("копия без сумм → 🟡 «опись без сумм», код 0", r.returncode == 0 and first(r).startswith("🟡") and "опись без сумм" in first(r), first(r))

# 9. зашифрованная: без ключа — файл цел, 🟡; с ключом — 🟢; не тот ключ — 🔴; битый .cms — 🔴
def pair(name):
    k, c = os.path.join(T, name + "-zakr.pem"), os.path.join(T, name + "-cert.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", k, "-out", c, "-days", "1", "-subj", "/CN=" + name], capture_output=True, check=True)
    return k, c
KEY, CERT = pair("klient-x"); KEY2, _ = pair("chuzhoj")
ENC = os.path.join(A, "enc"); r = bk(A, "run", "--out", ENC, "--encrypt-to", CERT); CMS = (glob.glob(os.path.join(ENC, "*.cms")) or [""])[0]
check("контроль: зашифрованная копия собрана", r.returncode == 0 and CMS, r.stderr)
r = bk(A, "verify", "--out", ENC)
check("зашифрованная без ключа → 🟡 «файл цел, содержимое здесь не проверить», код 0, подсказка с --key", r.returncode == 0 and first(r).startswith("🟡")
      and "содержимое здесь не проверить" in first(r) and "--key" in r.stdout, (r.stdout, r.stderr))
before_tmp = snapshot(TMP)
r = bk(A, "verify", "--out", ENC, "--key", KEY)
check("зашифрованная с ключом клиента → 🟢 восстановится, опись N из N", r.returncode == 0 and first(r).startswith("🟢") and "по описи %d из %d" % (len(FILES), len(FILES)) in first(r), (r.stdout, r.stderr))
check("открытый архив после пробы на диске не остался", snapshot(TMP) == before_tmp, snapshot(TMP))
r = bk(A, "verify", "--out", ENC, "--key", KEY2)
check("не тот ключ → 🔴 «не расшифровалась»", r.returncode == 1 and "не расшифровалась" in first(r), (r.stdout, r.stderr))
BROKEN = os.path.join(T, "broken.tar.gz.cms"); open(BROKEN, "wb").write(os.urandom(300))
r = bk(A, "verify", "--file", BROKEN)
check("битый .cms без ключа → 🔴 «повреждён»", r.returncode == 1 and "повреждён" in first(r), (r.stdout, r.stderr))

# 10. restore после переделки — как прежде (контроль рефакторинга)
B = home("B"); r = bk(B, "restore", "--file", PLAIN)
check("контроль: restore открытой копии в пустой дом — 🟢, положено N", r.returncode == 0 and "положено %d" % len(FILES) in r.stdout, (r.stdout, r.stderr))
check("контроль: в доме Б файлы те же", all(open(os.path.join(B, k), encoding="utf-8").read() == v for k, v in FILES.items()))
r = bk(B, "restore", "--file", BAD)
check("контроль: restore порченой копии — отказ назван в stderr, код 1", r.returncode == 1 and "не сходится с описью" in r.stderr, (r.stdout, r.stderr))
# --write: несовпадение после настоящей записи (битый диск) — красное; снаружи не воспроизвести, поэтому в процессе с подставной сверкой
import importlib, io, contextlib
os.environ["MILA_BACKUP_MIN_FREE_MB"] = "0"; os.environ["MILA_BACKUP_RESERVE_MB"] = "0"   # иначе 10 % большого диска > свободного места → проба без записи
sys.path.insert(0, H); B = importlib.import_module("backup")
B._check_written = lambda home, where: (3, ["mila/work/NOW.md"])
buf = io.StringIO()
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
    rc = B._verify_inner(OUT, PLAIN, None, True)
check("--write: файл на диске не сошёлся с описью после записи → 🔴 «после настоящей записи не сошлись», код 1", rc == 1 and buf.getvalue().startswith("🔴") and "после настоящей записи не сошлись с описью 1" in buf.getvalue(), buf.getvalue()[:300])
print("итог %d/%d" % (ok, n))
sys.exit(0 if ok == n else 1)
