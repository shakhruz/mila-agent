#!/usr/bin/env python3
"""install/backup.py: копия проверяет место до записи и не оставляет недописанный архив (28.11: копия без такой проверки
заполнила общий диск сервера). Всё во временном HOME, данные выдуманные. Usage: python3 install/test_backup_space.py"""
import atexit, errno, glob, os, shutil, sys, tarfile, tempfile, types
H = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="bks-"); atexit.register(shutil.rmtree, T, True)
os.environ["HOME"] = T; os.environ.pop("CLAUDE_CONFIG_DIR", None)
os.makedirs(os.path.join(T, ".claude", "channels", "telegram", "inbound"))
open(os.path.join(T, ".claude", "channels", "telegram", "inbound", "events.jsonl"), "w").write('{"text": "Иван: привет"}\n' * 200)
sys.path.insert(0, H)
import backup as B
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:300]))
OUT = os.path.join(T, "bk")
def leftovers(): return glob.glob(os.path.join(OUT, "*"))
quiet = lambda f, *a, **k: (lambda so, se: (setattr(sys, "stdout", open(os.devnull, "w")), setattr(sys, "stderr", open(os.devnull, "w")), f(*a, **k)))(sys.stdout, sys.stderr)

fu = lambda free, total=10 ** 12: (lambda p: types.SimpleNamespace(free=free, total=total))
os.environ["MILA_BACKUP_RESERVE_MB"] = "1"; os.environ["MILA_BACKUP_MIN_FREE_MB"] = "0"
SC = getattr(B, "space_check", None)
r = SC(T, disk_usage=fu(10)) if SC else (True, 0, 0)
check("мало места: space_check — нельзя, нужно > данных", r[0] is False and r[1] > 1024 * 1024, r)
r = SC(T, disk_usage=fu(10 ** 12)) if SC else (False, 0, 0)
check("места много: можно", r[0] is True)

so, se = sys.stdout, sys.stderr
os.environ["MILA_BACKUP_RESERVE_MB"] = str(10 ** 9)          # запас больше любого диска
try:
    sys.stdout = sys.stderr = open(os.devnull, "w"); rc = B.cmd_run(OUT, keep=7)
finally:
    sys.stdout, sys.stderr = so, se
check("запаса не хватает — отказ, код 1, ни архива, ни .part", rc == 1 and not leftovers(), leftovers())
for a in leftovers(): os.remove(a)

os.environ["MILA_BACKUP_RESERVE_MB"] = "0"
try:
    sys.stdout = sys.stderr = open(os.devnull, "w"); rc = B.cmd_run(OUT, keep=7)
finally:
    sys.stdout, sys.stderr = so, se
arcs = glob.glob(os.path.join(OUT, "mila-*.tar.gz"))
check("контроль: место есть — архив записан и читается", rc == 0 and len(arcs) == 1 and tarfile.open(arcs[0]).getnames())
for a in leftovers(): os.remove(a)

real = tarfile.TarFile.addfile
def full(self, *a, **k): raise OSError(errno.ENOSPC, "No space left on device")
tarfile.TarFile.addfile = full
try:
    sys.stdout = sys.stderr = open(os.devnull, "w"); rc = B.cmd_run(OUT, keep=7)
finally:
    sys.stdout, sys.stderr = so, se; tarfile.TarFile.addfile = real
check("диск кончился посреди записи — код 1, недописанный .part удалён", rc == 1 and not leftovers(), leftovers())
os.environ["MILA_BACKUP_RESERVE_MB"] = "не число"
RB = getattr(B, "_reserve_bytes", None)
check("кривой запас — по умолчанию 1024 МБ, не падаем", bool(RB) and RB() == 1024 * 1024 * 1024)

# ── что должно остаться людям: 10 % диска или 5 ГБ (Качество 06.12: семь ночных копий с рабочей папкой — десятки ГБ) ──
os.environ["MILA_BACKUP_RESERVE_MB"] = "0"; os.environ.pop("MILA_BACKUP_MIN_FREE_MB", None)
G = 1024 ** 3
check("порог по умолчанию: диск 100 ГБ → 10 ГБ (10 %), диск 20 ГБ → 5 ГБ (пол)", B._min_free_bytes(100 * G) == 10 * G and B._min_free_bytes(20 * G) == 5 * G)
os.environ["MILA_BACKUP_MIN_FREE_MB"] = "0"; check("MILA_BACKUP_MIN_FREE_MB=0 — только запас (тесты, временные папки)", B._min_free_bytes(100 * G) == 0)
os.environ.pop("MILA_BACKUP_MIN_FREE_MB", None)
items = [("work", os.path.join(T, ".claude", "channels", "telegram", "inbound"), "x")]   # данных ~10 КБ; важен порог, не данные
r = B.space_check(T, items=items, disk_usage=fu(free=4 * G, total=100 * G)); check("свободно 4 ГБ на диске 100 ГБ (порог 10 ГБ) — честный отказ, не заполнение до нуля", r[0] is False and r[1] >= 10 * G, r)
r = B.space_check(T, items=items, disk_usage=fu(free=12 * G, total=100 * G)); check("свободно 12 ГБ — можно", r[0] is True, r)
r = B.space_check(T, items=items, disk_usage=fu(free=6 * G, total=20 * G)); check("маленький диск 20 ГБ: пол 5 ГБ, свободно 6 — можно", r[0] is True, r)
# ── ротация: keep=3 по умолчанию — четвёртая ночь удаляет первую; старые считаются в status ──
os.environ["MILA_BACKUP_MIN_FREE_MB"] = "0"; os.environ["MILA_BACKUP_RESERVE_MB"] = "0"
for a in leftovers(): os.remove(a)
import time
for i in range(3):
    pth = os.path.join(OUT, "mila-host-2026120%d-031000.tar.gz" % (i + 1)); open(pth, "wb").write(b"x" * 1024); t0 = time.time() - (3 - i) * 86400; os.utime(pth, (t0, t0))
import io as _io
_err = _io.StringIO()
try:
    sys.stdout = open(os.devnull, "w"); sys.stderr = _err; rc = B.cmd_run(OUT)
finally:
    sys.stdout, sys.stderr = so, se
names = sorted(os.path.basename(a) for a in glob.glob(os.path.join(OUT, "mila-*.tar.gz")))
check("контроль: четвёртая копия записана (код 0)", rc == 0, _err.getvalue()[-300:])
check("keep по умолчанию 3: после четвёртой копии первая удалена, осталось три, новая на месте", rc == 0 and len(names) == 3 and "mila-host-20261201-031000.tar.gz" not in names and "mila-host-20261203-031000.tar.gz" in names, names)
check("ротация — по времени, не по имени: новая копия с другим именем машины (сортируется раньше по алфавиту) не удалена", any("mila-host-" not in nm for nm in names), names)
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): B.cmd_status(OUT)
check("status: «занимают <объём>» рядом со списком архивов", "занимают" in buf.getvalue(), buf.getvalue()[-300:])
check("archives_bytes — сумма размеров копий", B.archives_bytes(OUT) == sum(os.path.getsize(a) for a in glob.glob(os.path.join(OUT, "mila-*.tar.gz"))))
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
