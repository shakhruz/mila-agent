#!/usr/bin/env python3
"""install/backup.py: ключ хранилища личных данных в общую копию не идёт никогда; в копии — только
предупреждение «ключ хранится отдельно»; отдельная копия ключа делается командой pd-key в отдельное место; значение ключа
не печатается. Дома выдуманные, ключ собирается здесь. Usage: python3 install/test_backup_pd_key.py"""
import atexit, glob, json, os, shutil, stat, subprocess, sys, tarfile, tempfile
H = os.path.dirname(os.path.abspath(__file__)); BK = os.path.join(H, "backup.py")
T = os.path.realpath(tempfile.mkdtemp(prefix="bkpd-")); atexit.register(shutil.rmtree, T, True)
ok = n = 0
os.umask(0o022)      # как у службы: права задаёт код, а не маска песочницы
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:600]))
def home(name):
    h = os.path.join(T, name); os.makedirs(h); return h
def bk(h, *a, **extra):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "TELEGRAM_STATE_DIR", "MILA_BACKUP_TARGET", "MILA_BACKUP_ENCRYPT_TO", "MILA_WORK", "MILA_BACKUP_MAX_FILE_MB", "MILA_BACKUP_OUT", "PD_KEY", "PD_VAULT")}
    env.update(HOME=h, MILA_BACKUP_RESERVE_MB="0", MILA_BACKUP_MIN_FREE_MB="0", TMPDIR=os.path.join(T, "tmp")); env.update(extra); os.makedirs(env["TMPDIR"], exist_ok=True)
    r = subprocess.run([sys.executable, BK] + list(a), capture_output=True, text=True, env=env); r.vse = r.stdout + r.stderr; return r
def put(h, rel, data, mode=0o600):
    p = os.path.join(h, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data if isinstance(data, bytes) else data.encode("utf-8")); os.chmod(p, mode); return p
def mode(p): return stat.S_IMODE(os.stat(p).st_mode)
KL1 = ("ab12" * 16 + "\n").encode(); KL2 = ("cd34" * 16 + "\n").encode()      # выдуманные ключи: 32 байта шестнадцатеричной строкой
KLF = ".config/mila/pd.key"; VAULT = "work/state/pd/vault.enc"
def arhiv(h): return sorted(glob.glob(os.path.join(h, "mila-backups", "mila-*.tar.gz")))[-1]
def opis(h):
    with tarfile.open(arhiv(h)) as t: return json.load(t.extractfile("mila/MANIFEST.json")), t.getnames(), b"".join(t.extractfile(m).read() for m in t.getmembers() if m.isfile())
STROKA = "хранилищ"      # общий корень всех строк о ключе хранилища

# 1. хранилища и ключа нет — о ключе ни слова
Z = home("Z"); put(Z, "work/NOW.md", "# клиент X ждёт договор\n")
r = bk(Z, "run"); man, names, _ = opis(Z); st = bk(Z, "status")
check("1. дома без хранилища личных данных: копия делается, о ключе хранилища — ни строки, в описи предупреждения нет",
      r.returncode == 0 and STROKA not in r.vse.lower() and "pd_key" not in man and not [x for x in st.stdout.split("\n") if x.startswith(("🔴", "🟢")) and STROKA in x.lower()], (r.vse[-300:], st.stdout[-300:]))

# 2. хранилище и ключ есть, отдельной копии ключа нет
A = home("A"); put(A, "work/NOW.md", "# клиент X ждёт договор\n"); put(A, VAULT, b"\x01\x02zashifrovano\x03"); put(A, KLF, KL1)
r = bk(A, "run"); man, names, telo = opis(A)
check("2. хранилище есть, отдельной копии ключа нет: копия делается (код 0) и сразу говорит красной строкой, что ключа в ней нет и отдельной копии нет, с командой",
      r.returncode == 0 and "🔴 Ключ хранилища личных данных в копию не входит, а отдельной копии ключа нет" in r.stdout and "backup.py pd-key --dest" in r.stdout, r.vse[-500:])
check("   в общей копии — только предупреждение: опись говорит «ключ … хранится отдельно», хранилище в архиве есть, файла ключа и его значения в архиве нет",
      "хранится отдельно" in man.get("pd_key", "") and "mila/work/state/pd/vault.enc" in names and not [x for x in names if x.endswith("pd.key")] and KL1.strip() not in telo, (man.get("pd_key"), [x for x in names if "pd" in x]))
st = bk(A, "status")
check("   status: та же красная строка; ключ назван среди того, что не сохраняется намеренно", "отдельной копии ключа нет" in st.stdout and "ключ хранилища ПДн" in st.stdout and "есть на машине" in st.stdout, st.stdout[-600:])

E = home("E"); put(E, "work/NOW.md", "# клиент X\n"); put(E, VAULT, b"\x01zashifrovano"); put(E, "work/state/pd/pd.key", KL1); r = bk(E, "run", PD_KEY=os.path.join(E, "work/state/pd/pd.key")); man, names, telo = opis(E)
check("   ключ положили прямо в рабочую папку, рядом с хранилищем (PD_KEY): в архив он всё равно не идёт — ни файлом, ни значением; хранилище идёт",
      r.returncode == 0 and "mila/work/state/pd/vault.enc" in names and not [x for x in names if x.endswith(".key")] and KL1.strip() not in telo, [x for x in names if "pd" in x])

# 3. куда копию ключа класть нельзя
net = [bk(A, "pd-key"), bk(A, "pd-key", "--dest", os.path.join(A, "mila-backups", "klyuch")), bk(A, "pd-key", "--dest", os.path.join(A, "work", "klyuch")),
       bk(A, "pd-key", "--dest", os.path.join(A, ".config", "mila")), bk(A, "pd-key", "--dest", os.path.join(A, ".claude", "skills", "x"), )]
check("3. отдельное место — не любое: без --dest — код 2; папка архивов, рабочая папка (раздел «work»), папка навыков (её ещё нет на диске) и папка самого ключа — отказ с причиной, ничего не записано",
      net[0].returncode == 2 and [x.returncode for x in net[1:]] == [1, 1, 1, 1] and "папка архивов" in net[1].stderr and "раздел «work»" in net[2].stderr and "та же папка" in net[3].stderr and "раздел «skills»" in net[4].stderr
      and not os.path.exists(os.path.join(A, "work", "klyuch")) and not os.path.exists(os.path.join(A, "mila-backups", "klyuch")) and not os.path.exists(os.path.join(A, "mila-backups", ".pd-key-copy.json"))
      and sorted(os.listdir(os.path.join(A, ".config", "mila"))) == ["pd.key"] and not os.path.exists(os.path.join(A, ".claude", "skills")), [(x.returncode, x.stderr[:120]) for x in net])

# 4. отдельная копия
SEJF = os.path.join(T, "nositel", "sejf"); r = bk(A, "pd-key", "--dest", SEJF); kop = glob.glob(os.path.join(SEJF, "mila-pd-*.key")); otm = os.path.join(A, "mila-backups", ".pd-key-copy.json")
check("4. pd-key --dest <отдельное место>: копия ключа лежит там (права 600, папка 700), байт в байт; лишних файлов нет; значение ключа не напечатано",
      r.returncode == 0 and len(kop) == 1 and open(kop[0], "rb").read() == KL1 and mode(kop[0]) == 0o600 and mode(SEJF) == 0o700 and os.listdir(SEJF) == [os.path.basename(kop[0])]
      and KL1.strip().decode() not in r.vse and "ab12ab12" not in r.vse and "Значение ключа не печатаю" in r.stdout, (r.vse, os.listdir(SEJF) if os.path.isdir(SEJF) else None))
check("   отметка рядом с архивами (права 600): где копия и когда; самого ключа в отметке нет", os.path.isfile(otm) and mode(otm) == 0o600 and json.load(open(otm))["file"] == kop[0] and "ab12" not in open(otm).read(), open(otm).read() if os.path.isfile(otm) else None)
st = bk(A, "status"); r = bk(A, "run")
check("   после этого status и run говорят зелёной строкой: ключ хранится отдельно, где, копия сверена; красной строки нет; значение не напечатано",
      all("🟢 Ключ хранилища личных данных хранится отдельно: %s" % kop[0] in x.stdout and "сверена" in x.stdout and "отдельной копии ключа нет" not in x.stdout and "ab12ab12" not in x.vse for x in (st, r)), (st.stdout[-400:], r.stdout[-400:]))

# на Mac временная папка — ссылка (/var → /private/var): место названо через ссылку, копия на месте — строка зелёная, а не «не читается там, где была»
S = home("S"); put(S, "work/NOW.md", "# клиент X\n"); put(S, VAULT, b"\x01zashifrovano"); put(S, KLF, KL1); os.makedirs(os.path.join(T, "disk")); os.symlink(os.path.join(T, "disk"), os.path.join(T, "disk-ssylka"))
r = bk(S, "pd-key", "--dest", os.path.join(T, "disk-ssylka", "sejf")); st = bk(S, "status")
check("   место названо через ссылку на папку: копия сделана, status — зелёная строка с настоящим путём, красной нет", r.returncode == 0
      and "🟢 Ключ хранилища личных данных хранится отдельно: %s" % os.path.join(T, "disk", "sejf") in st.stdout and "не читается там" not in st.stdout, (r.vse, st.stdout[-600:]))

# 5. ключ сменился, копия пропала
put(A, KLF, KL2); st = bk(A, "status")
check("5. ключ на машине сменился: красная строка «не совпадает с ключом на машине» — старая копия не выдаётся за годную", "🔴 Отдельная копия ключа хранилища личных данных не совпадает" in st.stdout and "🟢 Ключ хранилищ" not in st.stdout, st.stdout[-400:])
r = bk(A, "pd-key", "--dest", SEJF); st = bk(A, "status")
check("   повторный pd-key заменяет копию новым ключом — снова зелёная строка", r.returncode == 0 and open(kop[0], "rb").read() == KL2 and "🟢 Ключ хранилища личных данных хранится отдельно" in st.stdout and os.listdir(SEJF) == [os.path.basename(kop[0])], (r.vse, st.stdout[-300:]))
os.rename(SEJF, SEJF + "-unesli"); st = bk(A, "status")
check("   носитель с копией унесли: красная строка «не читается там, где была» с путём", "🔴 Отдельная копия ключа хранилища личных данных не читается там, где была: %s" % kop[0] in st.stdout, st.stdout[-400:])
os.rename(SEJF + "-unesli", SEJF)

# 6. ключа на машине нет / ключ — ссылка
B = home("B"); put(B, VAULT, b"\x01zashifrovano"); st = bk(B, "status"); r = bk(B, "pd-key", "--dest", os.path.join(T, "nositel", "b"))
check("6. хранилище есть, ключа на машине нет: status говорит об этом красной строкой; pd-key — «копировать нечего», код 1, папка не создана",
      "🔴 Хранилище личных данных есть, а ключа на машине нет" in st.stdout and r.returncode == 1 and "копировать нечего" in r.stderr and not os.path.exists(os.path.join(T, "nositel", "b")), (st.stdout[-300:], r.vse))
chuzhoj = put(T, "chuzhoj.txt", "чужой файл\n"); os.makedirs(os.path.join(B, ".config", "mila")); os.symlink(chuzhoj, os.path.join(B, KLF)); r = bk(B, "pd-key", "--dest", os.path.join(T, "nositel", "b"))
check("   ключ — ссылка на чужой файл: не копирую (код 1), по ссылке не хожу", r.returncode == 1 and not os.path.exists(os.path.join(T, "nositel", "b")), r.vse)

# 7. восстановление на новой машине
C = home("C"); r = bk(C, "restore", "--file", arhiv(A))
check("7. восстановление на новой машине: хранилище на месте, ключа нет — жёлтая строка «ключ хранится отдельно: положите его … (права 600)» с путём",
      os.path.isfile(os.path.join(C, VAULT)) and not os.path.exists(os.path.join(C, KLF)) and "ключ хранится отдельно: положите его из отдельной копии в %s (права 600)" % os.path.join(C, KLF) in r.stdout, r.vse[-500:])
put(C, KLF, KL2); r2 = bk(C, "restore", "--file", arhiv(A)); D = home("D"); r3 = bk(D, "restore", "--file", arhiv(Z))
check("   ключ положен — строки больше нет; копия дома без хранилища её тоже не даёт", r2.returncode == 0 and "хранится отдельно" not in r2.stdout and r3.returncode == 0 and "хранится отдельно" not in r3.stdout, (r2.stdout[-300:], r3.stdout[-300:]))
print("итог %d/%d" % (ok, n))
sys.exit(0 if ok == n else 1)
