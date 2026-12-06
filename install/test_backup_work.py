#!/usr/bin/env python3
"""install/backup.py: репетиция восстановления и состав копии. Дом А (выдуманные данные) → зашифрованная копия ключом клиента →
пустой дом Б → Мила помнит то, что знала: рабочая папка и память сессии едут в копии. Служебное, ключи, ссылки и слишком большие
файлы в копию не идут — и названы в описи, а не потеряны молча. Usage: python3 install/test_backup_work.py"""
import atexit, glob, json, os, shutil, subprocess, sys, tarfile, tempfile
H = os.path.dirname(os.path.abspath(__file__)); BK = os.path.join(H, "backup.py")
T = tempfile.mkdtemp(prefix="bkw-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:500]))
if not shutil.which("openssl"):
    print("итог 0/0"); sys.exit(0)
def home(name):
    h = os.path.join(T, name); os.makedirs(h); return h
def bk(h, *a, **extra):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "TELEGRAM_STATE_DIR", "MILA_BACKUP_TARGET", "MILA_BACKUP_ENCRYPT_TO", "MILA_WORK", "MILA_BACKUP_MAX_FILE_MB")}
    env.update(HOME=h, MILA_BACKUP_RESERVE_MB="0", MILA_BACKUP_MIN_FREE_MB="0", TMPDIR=os.path.join(T, "tmp")); env.update(extra); os.makedirs(env["TMPDIR"], exist_ok=True)
    return subprocess.run([sys.executable, BK] + list(a), capture_output=True, text=True, env=env)
def put(h, rel, text, mode=0o600):
    p = os.path.join(h, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(text if isinstance(text, bytes) else text.encode("utf-8")); os.chmod(p, mode); return p
TG = ".claude/channels/telegram/"; PR = ".claude/projects/-home-x-work/"
# то, что Мила знала: пять проверочных файлов репетиции
KNOWS = {"work/NOW.md": "# Где мы сейчас: клиент X ждёт договор\n", "work/memory/ivan.md": "# Иван любит короткие отчёты\n",
         PR + "memory/urok.md": "# Урок: проверять до ответа\n", TG + "chats/555000111.md": "# Иван: встреча в четверг\n",
         TG + "access.json": '{"allowFrom": ["555000111"]}\n'}
MORE = {"work/dela.jsonl": '{"дело": "отчёт"}\n', "work/razvitie/plan/PLAN.md": "# План\n", PR + "memory/vetv/karta.md": "# Карта\n",
        ".claude/skills/svoj/SKILL.md": "---\nname: svoj\ndescription: свой навык\n---\nтело\n"}
A = home("A")
for rel, text in list(KNOWS.items()) + list(MORE.items()): put(A, rel, text)
put(A, "work/tools/run.sh", "#!/bin/sh\necho ok\n", 0o700)
# чего в копии быть не должно
put(A, PR + "sessiya-1.jsonl", '{"role": "user", "content": "транскрипт разговора"}\n')          # транскрипт — не память
put(A, PR + "podpapka/ne-pamyat.md", "не память\n"); put(A, ".claude/projects/zametka-v-korne.md", "в корне\n")
put(A, "work/.git/config", "[core]\n"); put(A, "work/node_modules/x/index.js", "x\n"); put(A, "work/venv/bin/python", "x\n")
put(A, "work/razvitie/__pycache__/m.pyc", b"\x00\x01"); put(A, "work/secrets/dostup.txt", "выдуманный доступ\n")
put(A, "work/.env", "выдуманный файл секретов\n"); put(A, "work/klient.pem", "выдуманный сертификат\n"); put(A, "work/id_rsa", "x\n")
put(A, "work/video/bolshoe.bin", b"\x00" * (2 * 1024 * 1024 + 10)); put(A, "work/video/maloe.bin", b"\x01" * 1024)
BARE = "z9" * 20                                                                                  # голый ключ одной строкой — собирается в тесте
NAMES = ["github.env", "cloudflare.env", "prod.env", "credentials.json", "secrets.json", "token.txt", "Secrets-Prod.YAML", "credentials-google.json", "bot_token_new.txt", "STAGE.ENV", "Klient-X.PEM", "prod.env.bak", "github.env.bak-20261205"]
for nm in NAMES: put(A, "work/dostupy/" + nm, BARE + "\n")
OKNAMES = ["environment.md", "tokenizer.py", "secretary.md", "credentials-howto.md", "otchet.envelope.md"]              # похожие имена без ключей — берём
for nm in OKNAMES: put(A, "work/dostupy/" + nm, "обычный файл\n")
os.symlink("/etc/hostname", os.path.join(A, "work/ssylka.md")); os.symlink(os.path.join(A, ".claude"), os.path.join(A, "work/ssylka-papka"))
put(A, "work/zametka-s-klyuchom.md", "заметка\nAPI_TOKEN=" + "q7" * 14 + "\nконец заметки\n")   # секрет внутри заметки — собирается в тесте
def pair(name):
    k, c = os.path.join(T, name + "-zakr.pem"), os.path.join(T, name + "-cert.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", k, "-out", c, "-days", "1", "-subj", "/CN=" + name], capture_output=True, check=True)
    return k, c
KEY, CERT = pair("klient-x")
OUT = os.path.join(A, "work", "kopii")                                                             # папка копий — внутри рабочей папки
put(A, "work/kopii/staraya.tar.gz", b"\x1f\x8b" + b"\x00" * 100)
LIM = {"MILA_BACKUP_MAX_FILE_MB": "2"}
r = bk(A, "run", "--out", OUT, "--encrypt-to", CERT, **LIM); CMS = sorted(glob.glob(os.path.join(OUT, "*.cms")))
check("копия дома А собрана и зашифрована, открытого архива рядом нет", r.returncode == 0 and len(CMS) == 1 and len(glob.glob(os.path.join(OUT, "mila-*.tar.gz"))) == 0, (r.stdout, r.stderr))
check("run называет пропущенное: счёт и где список", "пропущено файлов и папок:" in r.stdout and "MANIFEST.json" in r.stdout, r.stdout)

# — репетиция: пустая машина, только .cms и ключ клиента
B = home("B"); r = bk(B, "restore", "--file", CMS[0], "--key", KEY)
got = {k: (open(os.path.join(B, k), encoding="utf-8").read() if os.path.isfile(os.path.join(B, k)) else None) for k in list(KNOWS) + list(MORE)}
check("РЕПЕТИЦИЯ: из .cms на пустом доме Мила помнит — 5 из 5 проверочных файлов те же", r.returncode == 0 and all(got[k] == v for k, v in KNOWS.items()), (r.stdout, r.stderr, {k: got[k] for k in KNOWS}))
check("рабочая папка и память сессии вернулись целиком (журнал дел, вложенные папки, ветви памяти, навык)", all(got[k] == v for k, v in MORE.items()), {k: got[k] for k in MORE})
check("запускаемый файл рабочей папки остался запускаемым", os.access(os.path.join(B, "work/tools/run.sh"), os.X_OK))
allB = sorted(os.path.relpath(os.path.join(d, f), B) for d, _s, fs in os.walk(B) for f in fs)
bad = [f for f in allB if any(x in f for x in ("sessiya-1", "ne-pamyat", "zametka-v-korne", "/.git/", "node_modules", "/venv/", "__pycache__", "secrets", "work/.env", ".env.bak", "github.env", ".pem", "id_rsa", "bolshoe", "ssylka", "staraya", "kopii"))]
check("не приехало: транскрипты и не-память из projects, служебные папки, ключи, большое, ссылки, сама папка копий", not bad, bad)
check("малый файл рядом с большим приехал", os.path.isfile(os.path.join(B, "work/video/maloe.bin")))
z = open(os.path.join(B, "work/zametka-s-klyuchom.md"), encoding="utf-8").read() if os.path.isfile(os.path.join(B, "work/zametka-s-klyuchom.md")) else ""
check("секрет внутри заметки рабочей папки вырезан, заметка осталась", "заметка" in z and "конец заметки" in z and "q7q7" not in z, z)

dost = sorted(os.listdir(os.path.join(B, "work/dostupy"))) if os.path.isdir(os.path.join(B, "work/dostupy")) else []
check("файлы с ключами по имени (*.env, credentials*.json, secrets*.json/yaml, *token*.txt) не приехали; голого ключа в доме Б нет",
      not [x for x in dost if x in NAMES] and not [f for f in allB if os.path.isfile(os.path.join(B, f)) and BARE.encode() in open(os.path.join(B, f), "rb").read()], dost)
check("похожие имена без ключей приехали (environment.md, tokenizer.py, secretary.md, credentials-howto.md)", all(x in dost for x in OKNAMES), dost)
# — опись: пропущенное названо
plain = os.path.join(T, "a.tar.gz"); r = bk(B, "decrypt", "--file", CMS[0], "--key", KEY, "--dest", plain)
with tarfile.open(plain) as t:
    names = t.getnames(); man = json.load(t.extractfile("mila/MANIFEST.json"))
sk = {x["path"]: x["why"] for x in man.get("skipped", [])}
check("опись: большой файл назван с размером и причиной", any(p.endswith("video/bolshoe.bin") and "больше 2 МБ" in w for p, w in sk.items()) and [x for x in man["skipped"] if x["path"].endswith("bolshoe.bin")][0]["bytes"] > 2 * 1024 * 1024, sk)
check("опись: папка с ключами и секретные имена названы (без содержимого)", any(p.endswith("work/secrets") for p in sk) and sum(1 for p, w in sk.items() if w == "секретное имя") >= 3 and "выдуманный" not in json.dumps(man, ensure_ascii=False), sk)
check("опись: все файлы с ключами по имени (в любом регистре) названы «секретное имя»", all(any(p.endswith("dostupy/" + nm) and w == "секретное имя" for p, w in sk.items()) for nm in NAMES), sorted(sk))
check("опись: полный счёт пропущенного и разделы work и memory", man.get("skipped_total") == len(man["skipped"]) >= 5 and {"work", "memory"} <= {i["key"] for i in man["items"]}, (man.get("skipped_total"), [i["key"] for i in man["items"]]))
check("в архиве нет ни транскрипта, ни ключей, ни папки копий", not [x for x in names if any(y in x for y in ("sessiya-1", "secrets/", "work/.env", ".env.bak", "github.env", ".pem", "id_rsa", "kopii", ".git/"))], names)

# — status говорит то же до копии
r = bk(A, "status", "--out", OUT, **LIM)
check("status: разделы work и memory видны, у work — «пропускается: N»", "work" in r.stdout and "memory" in r.stdout and "пропускается:" in r.stdout, r.stdout[:600])
# — потолок по умолчанию большой файл берёт; нечитаемый файл не роняет копию
r = bk(A, "run", "--out", os.path.join(T, "bez-potolka")); p2 = glob.glob(os.path.join(T, "bez-potolka", "*.tar.gz"))
with tarfile.open(p2[0]) as t: names2 = t.getnames()
check("без своего потолка (50 МБ) файл в 2 МБ в копии", r.returncode == 0 and any(x.endswith("video/bolshoe.bin") for x in names2), r.stdout)
if os.geteuid() != 0:
    os.chmod(os.path.join(A, "work/dela.jsonl"), 0o000); r = bk(A, "run", "--out", os.path.join(T, "nechit"))
    os.chmod(os.path.join(A, "work/dela.jsonl"), 0o600); p3 = glob.glob(os.path.join(T, "nechit", "*.tar.gz"))
    man3 = json.load(tarfile.open(p3[0]).extractfile("mila/MANIFEST.json")) if p3 else {}
    check("файл без права чтения: копия собрана, файл назван в описи «не читается»", r.returncode == 0 and any(x["path"].endswith("dela.jsonl") and "не читается" in x["why"] for x in man3.get("skipped", [])), (r.stdout, r.stderr))
# — исключения рабочей папки: человек убирает из копии то, что собирается заново, и это видно в описи
I = home("I"); put(I, "work/NOW.md", "# сейчас\n"); put(I, "work/src/proekt/main.py", "print(1)\n"); put(I, "work/venv314/lib/x.py", "x\n")
put(I, "work/razvitie/a/vyvod.log", "лог\n"); put(I, "work/razvitie/a/PLAN.md", "# план\n"); put(I, "work/razvitie/b/src/keep.md", "вложенный src\n")
put(I, "work/otchety/2026/bolshoj.csv", "a;b\n"); put(I, "work/otchety/itog.md", "итог\n")
put(I, "work/#chernovik.md", "файл с решёткой в имени\n"); put(I, ".claude/skills/svoj/SKILL.md", "---\nname: svoj\ndescription: x\n---\n"); put(I, ".claude/skills/svoj/zhurnal.log", "лог навыка\n"); put(I, ".claude/skills/.mila-backup-ignore", "*.log\nSKILL.md\n")
put(I, "work/.mila-backup-ignore", "# собирается заново\n#chernovik.md\n/src\nvenv*\n*.log\notchety/2026/*\n\n")
r = bk(I, "run", "--out", os.path.join(T, "i")); pi = glob.glob(os.path.join(T, "i", "*.tar.gz"))
with tarfile.open(pi[0]) as t: ni = t.getnames(); mi = json.load(t.extractfile("mila/MANIFEST.json"))
check("исключения: имя на любой глубине (venv*, *.log) и путь от корня (/src, otchety/2026/*) в копию не идут", not [x for x in ni if x.startswith("mila/work/") and ("venv314" in x or x.endswith(".log") or "bolshoj.csv" in x or x.startswith("mila/work/src/"))], ni)
check("исключения: остальное едет — план, итог, вложенная папка src, сам файл исключений", all(("mila/work/" + x) in ni for x in ("NOW.md", "razvitie/a/PLAN.md", "otchety/itog.md", "razvitie/b/src/keep.md", ".mila-backup-ignore")), ni)
check("исключения: названы в описи «исключено в .mila-backup-ignore»", sum(1 for x in mi["skipped"] if "исключено в" in x["why"]) >= 3 and "пропущено файлов и папок" in r.stdout, mi["skipped"])
put(I, "work/venv314/lib/bolshoe.bin", b"\x00" * (3 * 1024 * 1024)); r = bk(I, "status", "--out", os.path.join(T, "i"))
import re as _re2
mst = _re2.search(r"исключено по \.mila-backup-ignore: (\d+), (\S+ \S+)", r.stdout)
check("status: «исключено по .mila-backup-ignore: N, объём» — число образцов-попаданий и объём с диска (≥ 3 МБ)", bool(mst) and int(mst.group(1)) >= 3 and "МБ" in mst.group(2) and float(mst.group(2).split()[0].replace(",", ".")) >= 3, r.stdout[:900])
J = home("J"); put(J, "work/NOW.md", "# сейчас\n"); put(J, "work/a.log", "лог\n"); r = bk(J, "run", "--out", os.path.join(T, "j"))
check("исключения: строка с «#» — заметка, а не образец; файл исключений вне рабочей папки не действует (навык целиком в копии)", "mila/work/#chernovik.md" in ni and "mila/skills/svoj/SKILL.md" in ni and "mila/skills/svoj/zhurnal.log" in ni, ni)
check("status без файла исключений — такой строки нет", "исключено по" not in bk(J, "status", "--out", os.path.join(T, "j")).stdout)
with tarfile.open(glob.glob(os.path.join(T, "j", "*.tar.gz"))[0]) as t: check("без файла исключений — всё как раньше (лог едет)", "mila/work/a.log" in t.getnames(), t.getnames())

# — своя рабочая папка (MILA_WORK) и дом без рабочей папки
W2 = os.path.join(T, "drugaya-rabochaya"); put(W2, "NOW.md", "# другая\n"); r = bk(home("G"), "run", "--out", os.path.join(T, "g"), MILA_WORK=W2)
with tarfile.open(glob.glob(os.path.join(T, "g", "*.tar.gz"))[0]) as t: check("MILA_WORK: берётся названная рабочая папка", "mila/work/NOW.md" in t.getnames(), t.getnames())
E = home("E"); put(E, ".claude/skills/a/SKILL.md", "x\n"); r = bk(E, "run", "--out", os.path.join(T, "e"))
check("дом без рабочей папки и без projects — копия как раньше, без падения", r.returncode == 0 and "Traceback" not in r.stderr, (r.stdout, r.stderr))
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
