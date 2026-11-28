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

fu = lambda free: (lambda p: types.SimpleNamespace(free=free))
os.environ["MILA_BACKUP_RESERVE_MB"] = "1"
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
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
