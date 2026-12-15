#!/usr/bin/env python3
"""install/backup.py: зашифрованная копия для запуска у клиента. Архив шифруется открытым
сертификатом клиента; открытый не хранится и не уезжает; расшифровать можно только его закрытым ключом. Сертификат и ключ
создаются в тесте (выдуманные), всё во временном HOME. Usage: python3 install/test_backup_encrypt.py"""
import atexit, glob, os, shutil, subprocess, sys, tarfile, tempfile, types
H = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="bke-"); atexit.register(shutil.rmtree, T, True)
os.environ["HOME"] = T; os.environ.pop("CLAUDE_CONFIG_DIR", None); os.environ["MILA_BACKUP_RESERVE_MB"] = "0"; os.environ["MILA_BACKUP_MIN_FREE_MB"] = "0"
os.makedirs(os.path.join(T, ".claude", "channels", "telegram", "inbound"))
open(os.path.join(T, ".claude", "channels", "telegram", "inbound", "events.jsonl"), "w").write('{"text": "Иван: привет"}\n' * 50)
sys.path.insert(0, H)
import backup as B
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:300]))
if not shutil.which("openssl"):
    print("итог 0/0"); sys.exit(0)
def mk(name):
    k, c = os.path.join(T, name + ".key"), os.path.join(T, name + ".pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", k, "-out", c, "-days", "1",
                    "-subj", "/CN=client-x-backup"], capture_output=True, check=True)
    return k, c
KEY, CERT = mk("client"); KEY2, CERT2 = mk("other")
OUT = os.path.join(T, "bk")
ERR = os.path.join(T, "err.txt")
def run(**kw):
    so, se = sys.stdout, sys.stderr
    try:
        sys.stdout = open(os.devnull, "w"); sys.stderr = open(ERR, "w"); return B.cmd_run(OUT, keep=7, **kw)
    finally:
        sys.stderr.close(); sys.stdout, sys.stderr = so, se
def err(): return open(ERR).read()
files = lambda: sorted(os.path.basename(p) for p in glob.glob(os.path.join(OUT, "*")))
rc = run(encrypt_to=CERT)
check("копия с шифрованием: код 0, в папке только .tar.gz.cms", rc == 0 and len(files()) == 1 and files()[0].endswith(".tar.gz.cms"), files())
enc = os.path.join(OUT, files()[0])
try: tarfile.open(enc).getnames(); check("зашифрованный файл не открывается как архив", False)
except tarfile.TarError: check("зашифрованный файл не открывается как архив", True)
check("права 600", oct(os.stat(enc).st_mode & 0o777) == "0o600")
plain = os.path.join(T, "restored.tar.gz")
r = subprocess.run([sys.executable, "-I", os.path.join(H, "backup.py"), "decrypt", "--file", enc, "--key", KEY, "--dest", plain], capture_output=True, text=True)
check("ключ клиента расшифровывает — внутри архив с MANIFEST", r.returncode == 0 and "mila/MANIFEST.json" in tarfile.open(plain).getnames(), r.stderr)
r = subprocess.run([sys.executable, "-I", os.path.join(H, "backup.py"), "decrypt", "--file", enc, "--key", KEY2, "--dest", plain + "2"], capture_output=True, text=True)
check("чужой ключ — не расшифровывает, файлов не осталось", r.returncode == 1 and not glob.glob(plain + "2*"), r.stderr)
# openssl с чужим ключом изредка возвращает код 0 и шум вместо архива. Ловим наверняка: подставной openssl, который «расшифровал» в шум.
FAKE = os.path.join(T, "fakebin"); os.makedirs(FAKE)
open(os.path.join(FAKE, "openssl"), "w").write("#!/bin/sh\nwhile [ $# -gt 1 ]; do [ \"$1\" = -out ] && o=$2; shift; done\nhead -c 4096 /dev/urandom | tr '\\037' 'x' > \"$o\"\nexit 0\n"); os.chmod(os.path.join(FAKE, "openssl"), 0o755)
env = dict(os.environ, PATH=FAKE + os.pathsep + os.environ.get("PATH", ""))
r = subprocess.run([sys.executable, "-I", os.path.join(H, "backup.py"), "decrypt", "--file", enc, "--key", KEY2, "--dest", plain + "3"], capture_output=True, text=True, env=env)
check("openssl вернул «успех», а на выходе не архив (так бывает с чужим ключом) — отказ: код 1, «не расшифровалось», файлов не осталось", r.returncode == 1 and "не расшифровалось" in r.stderr and "🟢" not in r.stdout and not glob.glob(plain + "3*"), (r.returncode, r.stdout, r.stderr))
# вторая ступень: шум, который случайно начался с подписи gzip, — тоже не архив
open(os.path.join(FAKE, "openssl"), "w").write("#!/bin/sh\nwhile [ $# -gt 1 ]; do [ \"$1\" = -out ] && o=$2; shift; done\n{ printf '\\037\\213'; head -c 4096 /dev/urandom; } > \"$o\"\nexit 0\n")
r = subprocess.run([sys.executable, "-I", os.path.join(H, "backup.py"), "decrypt", "--file", enc, "--key", KEY2, "--dest", plain + "4"], capture_output=True, text=True, env=env)
check("шум с подписью gzip в начале (раз в 65 536 таких случаев) — тоже отказ: внутри нет заголовка tar; файлов не осталось", r.returncode == 1 and "не расшифровалось" in r.stderr and "🟢" not in r.stdout and not glob.glob(plain + "4*"), (r.returncode, r.stdout, r.stderr))
open(os.path.join(FAKE, "openssl"), "w").write("#!/bin/sh\nwhile [ $# -gt 1 ]; do [ \"$1\" = -out ] && o=$2; shift; done\nprintf 'x' | gzip > \"$o\"\nexit 0\n")
r = subprocess.run([sys.executable, "-I", os.path.join(H, "backup.py"), "decrypt", "--file", enc, "--key", KEY2, "--dest", plain + "5"], capture_output=True, text=True, env=env)
check("настоящий gzip, но внутри не tar — отказ", r.returncode == 1 and not glob.glob(plain + "5*"), (r.returncode, r.stderr))
check("в списке копий зашифрованная видна", any(n.endswith(".cms") for n, _s, _m in B.archives(OUT)))
for p in glob.glob(os.path.join(OUT, "*")): os.remove(p)
rc = run(encrypt_to=os.path.join(T, "нет.pem"))
check("нет сертификата — отказ словами «нет сертификата», ничего не создано", rc == 1 and not files() and "нет сертификата" in err(), err())
bad = os.path.join(T, "bad.pem"); open(bad, "w").write("не сертификат")
rc = run(encrypt_to=bad)
check("шифрование не удалось — ни открытого, ни недописанного не осталось", rc == 1 and not files(), files())
shipped = []
B.ship = lambda path, target, keep_remote=30: shipped.append(path) or True
rc = run(encrypt_to=CERT, target="user@host:/bk")
check("на другую машину уезжает только зашифрованный", rc == 0 and len(shipped) == 1 and shipped[0].endswith(".cms"), shipped)
for p in glob.glob(os.path.join(OUT, "*")): os.remove(p)
fu = lambda free: (lambda p: types.SimpleNamespace(free=free))
d = sum(B.path_size(s) for _k, s, _w in B.ITEMS if os.path.exists(s))
f1, need1, _ = B.space_check(OUT, disk_usage=fu(10 ** 12)); f2, need2, _ = B.space_check(OUT, disk_usage=fu(10 ** 12), copies=2)
check("с шифрованием место считается на две копии", need2 - need1 == d and d > 0, (need1, need2, d))
# сбой openssl посреди записи: недописанный .cms.part и открытый архив — убраны
real_run = B.subprocess.run
def half(cmd, **kw):
    if cmd[:2] == ["openssl", "cms"]:
        open(cmd[cmd.index("-out") + 1], "wb").write(b"partial"); return types.SimpleNamespace(returncode=1, stderr="disk full")
    return real_run(cmd, **kw)
B.subprocess.run = half; rc = run(encrypt_to=CERT); B.subprocess.run = real_run
check("openssl упал посреди записи — ни недописанного, ни открытого", rc == 1 and not files(), files())
# с шифрованием место нужно на две копии — при месте на одну копия отказывает
real_du = B.shutil.disk_usage
B.shutil.disk_usage = lambda p: types.SimpleNamespace(free=need1 + d // 2)
rc = run(encrypt_to=CERT); B.shutil.disk_usage = real_du
check("места хватает на одну копию, а шифрование требует две — отказ «мало места»", rc == 1 and not files() and "мало места" in err(), err())
# -stream: тот же DER, расшифровка даёт байт-в-байт тот же архив
import hashlib
for p in glob.glob(os.path.join(OUT, "*")): os.remove(p)
calls = []
real_run2 = B.subprocess.run
def spy(cmd, **kw):
    calls.append(list(cmd)); return real_run2(cmd, **kw)
B.subprocess.run = spy
keep_plain = {}
real_encrypt = B.encrypt
def enc_keep(path, cert):
    keep_plain["sha"] = hashlib.sha256(open(path, "rb").read()).hexdigest(); return real_encrypt(path, cert)
B.encrypt = enc_keep; rc = run(encrypt_to=CERT); B.encrypt = real_encrypt; B.subprocess.run = real_run2
encf = [p for p in glob.glob(os.path.join(OUT, "*.cms"))]
check("шифрование идёт с -stream (память не растёт с размером архива)", any(c[:3] == ["openssl", "cms", "-encrypt"] and "-stream" in c for c in calls), calls[:2])
out2 = os.path.join(T, "back.tar.gz")
r = subprocess.run([sys.executable, "-I", os.path.join(H, "backup.py"), "decrypt", "--file", encf[0], "--key", KEY, "--dest", out2], capture_output=True, text=True)
check("stream-архив расшифровывается байт-в-байт в тот же архив", r.returncode == 0 and hashlib.sha256(open(out2, "rb").read()).hexdigest() == keep_plain.get("sha"), r.stderr)
# status: открытые копии рядом с зашифрованными названы числом
open(os.path.join(OUT, "mila-old-20261101-000000.tar.gz"), "wb").write(b"x")
so = sys.stdout
try:
    sys.stdout = open(ERR, "w"); B.cmd_status(OUT, None)
finally:
    sys.stdout.close(); sys.stdout = so
check("status: «открытых копий: 1», backup.py их не удаляет", "Открытых копий" in err() and ": 1" in err() and "не трогает" in err(), err())
for p in glob.glob(os.path.join(OUT, "*")): os.remove(p)
rc = run()
check("контроль: без шифрования — обычный .tar.gz, как было", rc == 0 and files() and files()[0].endswith(".tar.gz"), files())
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
