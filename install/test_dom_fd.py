#!/usr/bin/env python3
"""dom_fd.py — служба хоста не верит дому. Подкладки: ссылки на каждом месте пути, жёсткие ссылки, каналы, подмена после
открытия. В конце — четыре случая из служб: заявка из дома, ответ в дом, файл с владельцем дома, запрет исполнять из дома.
Данные выдуманные. Usage: python3 test_dom_fd.py"""
import atexit, os, shutil, stat, sys, tempfile, threading, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import dom_fd as D
T = tempfile.mkdtemp(prefix="domfd-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:400]))
def otkaz(f, *a, **kw):
    try: f(*a, **kw); return None
    except D.Otkaz as e: return e.args[0]
def dom():
    h = tempfile.mkdtemp(dir=T); os.makedirs(os.path.join(h, "work", "inbox")); os.makedirs(os.path.join(h, "work", "outbox")); return h
def put(h, rel, data=b"x"):
    p = os.path.join(h, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(data); return p
os.umask(0o022)
CHUZHOE = os.path.join(T, "chuzhoe.txt"); open(CHUZHOE, "w").write("чужой секрет")
CHUZHAYA = os.path.join(T, "chuzhaya-papka"); os.makedirs(CHUZHAYA); open(os.path.join(CHUZHAYA, "a.json"), "w").write("чужое в папке")

# ── 1. путь ──
for plohoj in ("/etc/passwd", "", "a/../b", "../x", "a//b", "a/./b", ".", "..", "a\x00b", None, 5, "/".join(["a"] * 40), "я" * 200):
    check("1. путь %r — отказ «put»" % (plohoj if not isinstance(plohoj, str) or len(plohoj) < 30 else plohoj[:12] + "…",), otkaz(D.chasti, plohoj) == "put")
check("   обычный путь — части", D.chasti("work/inbox/a.json") == ["work", "inbox", "a.json"] and D.chasti("файл с пробелом.txt") == ["файл с пробелом.txt"])

# ── 2. дом ──
h = dom(); os.symlink(h, os.path.join(T, "dom-ssylka"))
check("2. дом-ссылка не открывается", otkaz(D.Dom, os.path.join(T, "dom-ssylka")) == "ssylka")
check("   дома нет / не папка — отказ словом", otkaz(D.Dom, os.path.join(T, "net")) == "net" and otkaz(D.Dom, CHUZHOE) == "ne_papka")
check("   дом, которым владеет root, — отказ", otkaz(D.Dom, "/") == "vladelec_root")
d = D.Dom(h)
check("   владелец дома взят с самой папки", (d.uid, d.gid) == (os.stat(h).st_uid, os.stat(h).st_gid))

# ── 3. чтение заявки ──
put(h, "work/outbox/z.json", b'{"a": 1}')
check("3. обычная заявка читается", d.prochitat("work/outbox/z.json", 100) == b'{"a": 1}')
os.symlink(CHUZHOE, os.path.join(h, "work/outbox/ssylka.json"))
check("   заявка-ссылка на чужой файл — отказ, чужое не прочитано", otkaz(d.prochitat, "work/outbox/ssylka.json", 100) == "ssylka")
os.symlink(CHUZHAYA, os.path.join(h, "work/papka-ssylka"))
check("   ссылка-папка в середине пути — отказ", otkaz(d.prochitat, "work/papka-ssylka/a.json", 100) == "ssylka")
os.symlink(os.path.join(h, "work"), os.path.join(h, "w2"))
check("   ссылка на папку внутри того же дома — тоже отказ (путь должен быть прямым)", otkaz(d.prochitat, "w2/outbox/z.json", 100) == "ssylka")
os.link(CHUZHOE, os.path.join(h, "work/outbox/zhestkaya.json"))
check("   жёсткая ссылка на чужой файл — отказ", otkaz(d.prochitat, "work/outbox/zhestkaya.json", 100) == "zhestkaya_ssylka")
put(h, "work/outbox/bolshoj.json", b"a" * 101)
check("   больше предела — отказ; ровно предел — читается", otkaz(d.prochitat, "work/outbox/bolshoj.json", 100) == "bolshoj" and len(d.prochitat("work/outbox/bolshoj.json", 101)) == 101)
os.mkfifo(os.path.join(h, "work/outbox/kanal.json")); t0 = time.time()
check("   канал (FIFO) вместо заявки — отказ сразу, служба не висит", otkaz(d.prochitat, "work/outbox/kanal.json", 100) == "ne_fajl" and time.time() - t0 < 2)
check("   папка вместо файла, нет файла, файл вместо папки в пути — отказ словом", otkaz(d.prochitat, "work/outbox", 100) == "ne_fajl" and otkaz(d.prochitat, "work/outbox/net.json", 100) == "net" and otkaz(d.prochitat, "work/outbox/z.json/x", 100) == "ne_papka")
rastet = put(h, "work/outbox/rastet.json", b"a" * 50); real_fstat = os.fstat
def fstat_staryj(fd):
    st = real_fstat(fd)
    if stat.S_ISREG(st.st_mode) and st.st_size == 50: open(rastet, "ab").write(b"b" * 500)      # файл вырос сразу после проверки размера
    return st
os.fstat = fstat_staryj
try: r = otkaz(d.prochitat, "work/outbox/rastet.json", 100)
finally: os.fstat = real_fstat
check("   файл вырос после проверки размера — всё равно не больше предела: отказ", r == "bolshoj", r)
check("   est: обычный файл — да; ссылка, папка, канал, нет — нет", d.est("work/outbox/z.json") and not d.est("work/outbox/ssylka.json") and not d.est("work/outbox") and not d.est("work/outbox/kanal.json") and not d.est("work/outbox/net") and not d.est("../x"))

# ── 4. новый файл ──
d.sozdat("work/inbox/otvet.json", b"otvet")
p = os.path.join(h, "work/inbox/otvet.json")
check("4. новый файл создан: содержимое, права 0600 при любой маске", open(p, "rb").read() == b"otvet" and stat.S_IMODE(os.stat(p).st_mode) == 0o600)
check("   файл уже есть — отказ «est», прежнее цело", otkaz(d.sozdat, "work/inbox/otvet.json", b"drugoe") == "est" and open(p, "rb").read() == b"otvet")
os.symlink(os.path.join(T, "kuda.txt"), os.path.join(h, "work/inbox/lovushka.json"))
check("   на месте файла — ссылка в никуда: не создаём по ней", otkaz(d.sozdat, "work/inbox/lovushka.json", b"x") == "est" and not os.path.exists(os.path.join(T, "kuda.txt")))
check("   папка назначения — ссылка: отказ, в чужой папке ничего не появилось", otkaz(d.sozdat, "work/papka-ssylka/novyj.json", b"x") == "ssylka" and os.listdir(CHUZHAYA) == ["a.json"])
check("   папки нет — отказ; с papki=True — создаётся со всеми папками 0700", otkaz(d.sozdat, "work/novaya/gl/a.json", b"x") == "net" and d.sozdat("work/novaya/gl/a.json", b"x", papki=True) is None and stat.S_IMODE(os.stat(os.path.join(h, "work/novaya/gl")).st_mode) == 0o700)
d.sozdat("work/inbox/gruppa.json", b"x", mode=0o660)
check("   права — ровно какие просили: маска службы (022) их не срезает", stat.S_IMODE(os.stat(os.path.join(h, "work/inbox/gruppa.json")).st_mode) == 0o660)
vyzovy = []
d2 = D.Dom(h, fchown=lambda fd, u, g: vyzovy.append((os.fstat(fd).st_ino, u, g))); d2.uid, d2.gid = 4242, 4343          # как будто служба — не владелец дома
d2.sozdat("work/inbox/dlya-doma.json", b"x")
ino = os.stat(os.path.join(h, "work/inbox/dlya-doma.json")).st_ino
check("   владелец задаётся по дескриптору самого файла: владелец и группа дома", vyzovy == [(ino, 4242, 4343)], vyzovy)
vyzovy.clear(); d2.sozdat("work/glubzhe/eshche/f.json", b"x", papki=True)
check("   созданные по пути папки тоже отдаются владельцу дома", len(vyzovy) == 3 and all(v[1:] == (4242, 4343) for v in vyzovy), vyzovy)
def net_prav(fd, u, g): raise PermissionError()
d3 = D.Dom(h, fchown=net_prav); d3.uid = 4242
check("   владельца сменить не удалось — отказ, недоделанный файл убран", otkaz(d3.sozdat, "work/inbox/nedodelan.json", b"x") == "oshibka" and not os.path.exists(os.path.join(h, "work/inbox/nedodelan.json")))
d2.zakryt(); d3.zakryt()

# ── 5. замена и удаление ──
d.zamenit("work/inbox/otvet.json", b"novoe")
check("5. замена: новое содержимое, 0600, временных файлов рядом не осталось", open(p, "rb").read() == b"novoe" and stat.S_IMODE(os.stat(p).st_mode) == 0o600 and not [x for x in os.listdir(os.path.dirname(p)) if x.endswith(".tmp")])
os.symlink(CHUZHOE, os.path.join(h, "work/inbox/zamena-ssylka.json")); d.zamenit("work/inbox/zamena-ssylka.json", b"nashe")
check("   на месте имени — ссылка на чужой файл: заменена сама запись, чужой файл цел", open(CHUZHOE).read() == "чужой секрет" and not os.path.islink(os.path.join(h, "work/inbox/zamena-ssylka.json")) and open(os.path.join(h, "work/inbox/zamena-ssylka.json"), "rb").read() == b"nashe")
check("   замена папки — отказ, временного не осталось", otkaz(d.zamenit, "work/inbox", b"x") == "ne_fajl" and not [x for x in os.listdir(os.path.join(h, "work")) if x.endswith(".tmp")])
check("   замена через папку-ссылку — отказ", otkaz(d.zamenit, "work/papka-ssylka/a.json", b"x") == "ssylka" and open(os.path.join(CHUZHAYA, "a.json")).read() == "чужое в папке")
d.udalit("work/outbox/ssylka.json")
check("   удаление ссылки убирает саму ссылку, чужой файл цел", not os.path.lexists(os.path.join(h, "work/outbox/ssylka.json")) and os.path.exists(CHUZHOE))
check("   удаление папки, несуществующего, через папку-ссылку — отказ", otkaz(d.udalit, "work/outbox") == "ne_fajl" and otkaz(d.udalit, "work/outbox/net") == "net" and otkaz(d.udalit, "work/papka-ssylka/a.json") == "ssylka" and os.path.exists(os.path.join(CHUZHAYA, "a.json")))
check("   список папки: имена; папка-ссылка — отказ; предел числа имён", "z.json" in d.spisok("work/outbox") and otkaz(d.spisok, "work/papka-ssylka") == "ssylka" and len(d.spisok("work/outbox", limit=2)) == 2)

# ── 6. подмена после открытия ──
h6 = dom(); put(h6, "work/outbox/z.json", b"nastoyashchee"); d6 = D.Dom(h6)
os.rename(h6, h6 + ".ubran"); os.symlink(CHUZHAYA, h6)                    # дом по прежнему имени теперь — ссылка на чужую папку
check("6. дом подменён после открытия: служба читает тот дом, что открыла", d6.prochitat("work/outbox/z.json", 100) == b"nastoyashchee")
d6.sozdat("work/inbox/posle.json", b"x")
check("   и пишет в него же, а не туда, куда теперь ведёт имя", os.path.exists(os.path.join(h6 + ".ubran", "work/inbox/posle.json")) and os.listdir(CHUZHAYA) == ["a.json"])
os.rename(os.path.join(h6 + ".ubran", "work/outbox"), os.path.join(h6 + ".ubran", "work/outbox.ubran")); os.symlink(CHUZHAYA, os.path.join(h6 + ".ubran", "work/outbox"))
check("   папку внутри подменили ссылкой — следующий вызов отказывает", otkaz(d6.prochitat, "work/outbox/a.json", 100) == "ssylka")
d6.zakryt()
check("   после закрытия дескриптор отпущен, повторное закрытие не падает", d6.fd == -1 and d6.zakryt() is None)
with D.Dom(h) as dd: fdn = dd.fd
try: os.fstat(fdn); zhiv = True
except OSError: zhiv = False
check("   with закрывает дом", not zhiv)

# ── 7. четыре случая из служб ──
hs = dom(); ds = D.Dom(hs)
put(hs, "work/outbox/golos-1.json", b'{"tekst": "ozvuch"}'); os.symlink(CHUZHOE, os.path.join(hs, "work/outbox/golos-2.json"))
vzyato = []
for imya in ds.spisok("work/outbox"):
    r = otkaz(lambda: vzyato.append(ds.prochitat("work/outbox/" + imya, 4096)))
    ds.udalit("work/outbox/" + imya)                                       # заявку убираем в любом случае — и ссылку тоже
check("7. служба голоса: заявки читаются из папки дома, заявка-ссылка не читается, обе убраны, чужой файл цел", vzyato == [b'{"tekst": "ozvuch"}'] and ds.spisok("work/outbox") == [] and open(CHUZHOE).read() == "чужой секрет")
put(hs, "work/outbox/list.json", b'{"kto": "x"}'); zayavka = ds.prochitat("work/outbox/list.json", 1024); ds.zamenit("work/inbox/list-otvet.json", b'{"mesto": 7}', papki=True)
check("   мост листа ожидания: заявка прочитана, ответ лёг в дом файлом 0600", zayavka == b'{"kto": "x"}' and open(os.path.join(hs, "work/inbox/list-otvet.json"), "rb").read() == b'{"mesto": 7}')
ds.sozdat("work/inbox/signal/novoe.json", b'{"est": true}', papki=True)
check("   сторож: сигнал — новый файл в папке дома; повторный с тем же именем не перезаписывает", otkaz(ds.sozdat, "work/inbox/signal/novoe.json", b"x") == "est")
prog = put(hs, ".local/bin/claude", b"#!/bin/sh\necho 1\n"); os.chmod(prog, 0o755); os.symlink(prog, os.path.join(T, "claude-ssylka"))
check("   версия программы: файл из дома на хосте не исполняется — ни прямо, ни по ссылке извне", otkaz(D.ne_iz_doma, [prog, "--version"], [T]) == "iz_doma" and otkaz(D.ne_iz_doma, [os.path.join(T, "claude-ssylka"), "--version"], [hs]) == "iz_doma" and otkaz(D.ne_iz_doma, [prog], [hs]) == "iz_doma")
check("   относительное имя, пусто, не список — отказ; системная программа вне домов — годится", otkaz(D.ne_iz_doma, ["claude", "--version"], [T]) == "iz_doma" and otkaz(D.ne_iz_doma, [], [T]) == "iz_doma" and otkaz(D.ne_iz_doma, "x", [T]) == "iz_doma" and D.ne_iz_doma(["/usr/bin/env", "true"], [T]) == ["/usr/bin/env", "true"])
check("   папка с похожим началом имени — не дом", D.ne_iz_doma(["/usr/bin/env"], ["/usr/b"]) == ["/usr/bin/env"])
ds.zakryt(); d.zakryt()
check("   причины отказов — только слова из списка", set(D.PRICHINY) >= {"put", "ssylka", "ne_papka", "ne_fajl", "zhestkaya_ssylka", "bolshoj", "vladelec_root", "est", "net", "iz_doma", "oshibka"})

print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
