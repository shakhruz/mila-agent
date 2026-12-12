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
check("   относительное имя, пусто, не список — отказ; системная программа вне домов — годится", otkaz(D.ne_iz_doma, ["claude", "--version"], [T]) == "iz_doma" and otkaz(D.ne_iz_doma, [], [T]) == "iz_doma" and otkaz(D.ne_iz_doma, "x", [T]) == "iz_doma" and D.ne_iz_doma(["/usr/bin/env", "/usr/bin/true"], [T]) == ["/usr/bin/env", "/usr/bin/true"])
check("   папка с похожим началом имени — не дом", D.ne_iz_doma(["/usr/bin/env"], ["/usr/b"]) == ["/usr/bin/env"])
# исполняется не только argv[0]: скрипт в аргументе, код в строке, окружение
K = [os.path.dirname(hs)]; skr = put(hs, "x.py", b"print(1)\n"); sh = put(hs, "x.sh", b"echo 1\n")
def iz(argv, **kw): return otkaz(D.ne_iz_doma, argv, K, **kw) == "iz_doma"
check("   интерпретатор со скриптом из дома — отказ (исполнился бы код жильца)", iz(["/usr/bin/python3", skr]) and iz(["/bin/sh", sh]) and iz(["/usr/bin/python3", "-B", skr]))
check("   путь дома в строке кода — отказ", iz(["/bin/sh", "-c", ". " + sh]) and iz(["/bin/bash", "-c", "source %s; true" % sh]))
check("   «ключ=путь в дом» и сам дом аргументом — отказ", iz(["/usr/bin/git", "--git-dir=" + hs + "/.git", "status"]) and iz(["/usr/bin/tar", "-C", hs, "-xf", "/tmp/a.tar"]) and iz(["/usr/bin/rsync", "/opt/a", hs + "/"]))
check("   путь дома внутри строки-аргумента любой программы — отказ", iz(["/usr/bin/logger", "смотри " + hs + "/x.txt"]) and iz(["/usr/bin/find", "/opt:" + hs]) and iz(["/usr/bin/podman", "exec", "x", "sh", "-c", "cat " + hs + "/a"]))
os.symlink(skr, os.path.join(T, "skript-ssylka.py"))
check("   скрипт из дома по ссылке извне — отказ", otkaz(D.ne_iz_doma, ["/usr/bin/python3", os.path.join(T, "skript-ssylka.py")], [hs]) == "iz_doma")
for kod in (["/bin/sh", "-c", "echo 1"], ["/usr/bin/python3", "-c", "print(1)"], ["/usr/bin/python3.12", "-c", "x"], ["/usr/bin/python3", "-Bc", "x"], ["/usr/bin/python3", "-m", "http.server"],
            ["/usr/bin/node", "-e", "1"], ["/usr/bin/node", "--eval", "1"], ["/usr/bin/perl", "-e", "1"], ["/usr/bin/bun", "-e", "1"], ["/usr/bin/env", "/usr/bin/python3", "-c", "x"],
            ["/usr/bin/timeout", "20", "/bin/sh", "-c", "x"], ["/usr/bin/nice", "-n", "5", "/bin/bash", "-c", "x"], ["/usr/bin/env", "A=1", "/bin/sh", "-c", "x"]):
    check("   интерпретатор с кодом в строке — отказ: %s" % " ".join(kod[:4]), iz(kod))
check("   за обёрткой программа — только полным путём", iz(["/usr/bin/env", "python3", "/opt/s.py"]) and iz(["/usr/bin/timeout", "20", "podman", "ps"]))
for mozhno in (["/usr/bin/python3", "/opt/svc/run.py", "--once"], ["/usr/bin/python3", "/opt/svc/run.py", "-c", "nastrojka", "-m", "rezhim"], ["/usr/bin/python3", "-B", "/opt/svc/run.py"], ["/usr/bin/env", "/usr/bin/python3", "/opt/s.py"],
               ["/usr/bin/podman", "exec", "mila-companion-ivan", "claude", "--version"], ["/usr/bin/podman", "exec", "mila-companion-ivan", "sh", "-c", "claude --version"],
               ["/usr/bin/timeout", "20", "/usr/bin/podman", "exec", "x", "claude", "--version"], ["/usr/bin/systemctl", "--user", "is-enabled", "x.timer"]):
    check("   своя программа службы и команда в контейнере — можно: %s" % " ".join(mozhno[:4]), D.ne_iz_doma(mozhno, K) == mozhno)
check("   окружение с путём из дома — отказ: PATH, PYTHONPATH, NODE_PATH, LD_PRELOAD, BASH_ENV, HOME", all(iz(["/usr/bin/true"], env={n: v}) for n, v in (("PATH", hs + "/bin:/usr/bin"), ("PYTHONPATH", hs), ("NODE_PATH", "/opt:" + hs + "/n"), ("LD_PRELOAD", hs + "/x.so"), ("BASH_ENV", hs + "/.bashrc"), ("HOME", hs))))
check("   путь дома в любой переменной окружения — отказ; чистое окружение — можно", iz(["/usr/bin/true"], env={"LYUBAYA": "--config " + hs + "/c.json"}) and not iz(["/usr/bin/true"], env=D.okruzhenie()) and not iz(["/usr/bin/true"], env={"PYTHONPATH": "/opt/svc"}))
# Дом назван другим написанием пути (ссылка на пути к домам; на macOS так всегда: /var → /private/var, tmp лежит под ссылкой).
# Строка-аргумент и окружение сверялись с домом ТЕКСТОМ, по раскрытому пути, — нераскрытое написание проходило мимо.
T3 = tempfile.mkdtemp(prefix="domfd-ssylka-"); atexit.register(shutil.rmtree, T3, True)      # ссылка лежит ВНЕ папки домов
ks = os.path.join(T3, "doma-po-ssylke"); os.symlink(os.path.dirname(hs), ks); hs2 = os.path.join(ks, os.path.basename(hs))
def iz2(argv, korni, **kw): return otkaz(D.ne_iz_doma, argv, korni, **kw) == "iz_doma"
for nazv, korni, h in (("дома названы раскрытым путём, в строке — путь через ссылку", K, hs2), ("дома названы через ссылку, в строке — раскрытый путь", [ks], os.path.realpath(hs)),
                       ("и дома, и строка — через ссылку", [ks], hs2), ("один дом через ссылку, в строке — он же через ссылку", [hs2], hs2)):
    check("   %s: строка-аргумент — отказ" % nazv, iz2(["/usr/bin/logger", "смотри " + h + "/x.txt"], korni) and iz2(["/usr/bin/find", "/opt:" + h], korni)
          and iz2(["/usr/bin/podman", "exec", "x", "sh", "-c", "cat " + h + "/a"], korni) and iz2(["/usr/bin/logger", "дом " + h], korni))
    check("   %s: любая переменная окружения — отказ" % nazv, iz2(["/usr/bin/true"], korni, env={"LYUBAYA": "--config " + h + "/c.json"}) and iz2(["/usr/bin/true"], korni, env={"LYUBAYA": "дом=" + h}))
check("   ссылка извне на файл дома внутри строки-аргумента и в окружении — отказ", iz2(["/usr/bin/logger", "запусти " + os.path.join(T, "skript-ssylka.py") + " сейчас"], [hs])
      and iz2(["/usr/bin/true"], [hs], env={"LYUBAYA": "-f " + os.path.join(T, "skript-ssylka.py")}))
check("   строки без пути в дом по-прежнему можно: чужие пути, знаки вокруг пути, похожее начало имени",
      not iz2(["/usr/bin/logger", "смотри /opt/svc/x.txt, (/usr/bin/env); '/etc/hosts' \"/opt/a\" a=/opt/b|/opt/c"], K) and not iz2(["/usr/bin/logger", "папка " + os.path.dirname(hs) + "-drugaya/x"], [hs])
      and not iz2(["/usr/bin/true"], K, env={"LYUBAYA": "--config /opt/svc/c.json", "PUSTO": ""}))
check("   путь дома в скобках, кавычках и после знака «=» внутри строки — отказ", all(iz2(["/usr/bin/logger", x], K) for x in ("(" + hs2 + "/a)", "'" + hs2 + "/a'", "x=" + hs2 + "/a;y", "a|" + hs2)))
check("   сам дом через ссылку в скобках и кавычках, и после «путь=»: знак вокруг пути не прячет дом", all(iz2(["/usr/bin/logger", x], [hs]) for x in ("(" + hs2 + ")", "'" + hs2 + "'", '"' + hs2 + '"', "--map=/opt/a=" + hs2 + "/x", "<" + hs2 + ">", "a&" + hs2 + "|b")))
hp = os.path.join(T3, "dom s probelom (1)"); os.makedirs(hp)
check("   дом с пробелом и скобкой в имени: путь из строки по кускам не собрать — ловит сверка текстом", iz2(["/usr/bin/logger", "смотри " + hp + "/x.txt"], [hp]) and iz2(["/usr/bin/true"], [hp], env={"LYUBAYA": "-f " + hp + "/c.json"}))
hps = os.path.join(ks, os.path.basename(hs), "papka s probelom (2)"); os.makedirs(hps)
check("   папка дома с пробелом и скобкой, названная через ссылку, — отказ: путь собирается по кускам строки", iz2(["/usr/bin/logger", "смотри " + hps + "/x.txt сейчас"], K) and iz2(["/usr/bin/true"], K, env={"LYUBAYA": "-f '" + hps + "/c.json'"}))
check("   строка, в которой кусков-путей больше, чем можно проверить, — отказ, а не пропуск", iz2(["/usr/bin/logger", " ".join(["/opt/a"] * 200)], K) and not iz2(["/usr/bin/logger", " ".join(["/opt/a"] * 20)], K))
check("   путь дома через ссылку, приклеенный к ключу или знаку: -o/путь, -I/путь, @/путь, ключ/путь — отказ (и в окружении)",
      all(iz2(["/usr/bin/curl", x], [hs]) for x in ("-o" + hs2 + "/x", "-I" + hs2, "@" + hs2 + "/d.json", "--out" + hs2 + "/x", "file://" + hs2 + "/x", "x" + hs2 + "/y"))
      and iz2(["/usr/bin/true"], [hs], env={"LYUBAYA": "-d @" + hs2 + "/d.json"}))
check("   приклеенный путь НЕ в дом и относительный путь — по-прежнему можно", not iz2(["/usr/bin/curl", "-o/opt/svc/x", "-I/usr/include", "@/opt/d.json", "work/x/y", "a/b"], [hs]))
check("   текущая папка в доме — отказ; вне дома — можно", iz(["/usr/bin/true"], cwd=hs + "/work") and not iz(["/usr/bin/true"], cwd="/"))
check("   чистое окружение: системный PATH и язык, из окружения службы ничего; добавки — только строки", set(D.okruzhenie()) == {"PATH", "LANG"} and "/home" not in D.okruzhenie()["PATH"] and D.okruzhenie({"A": "1", "B": 2}) .get("A") == "1" and "B" not in D.okruzhenie({"A": "1", "B": 2}))
check("   без списка домов и с пустым аргументом — отказ, а не молчаливое «можно»", otkaz(D.ne_iz_doma, ["/usr/bin/true"], []) == "iz_doma" and otkaz(D.ne_iz_doma, ["/usr/bin/true", ""], K) == "iz_doma" and otkaz(D.ne_iz_doma, ["/usr/bin/true", 5], K) == "iz_doma")
# список разрешённых программ службы: главный рубеж — всё, чего в нём нет, отказ
RZ = ["/usr/bin/podman", "/usr/bin/timeout"]
def rz(argv, spisok=RZ): return otkaz(D.ne_iz_doma, argv, K, razresheno=spisok) == "iz_doma"
def rs(argv, spisok): return otkaz(D.ne_iz_doma, argv, K, razresheno=spisok) == "spisok"
check("   со списком: программа из списка — можно", D.ne_iz_doma(["/usr/bin/podman", "exec", "mila-companion-ivan", "claude", "--version"], K, razresheno=RZ)[0] == "/usr/bin/podman")
check("   со списком: обёртка и программа за ней — обе должны быть в списке", D.ne_iz_doma(["/usr/bin/timeout", "20", "/usr/bin/podman", "ps"], K, razresheno=RZ)[2] == "/usr/bin/podman" and rz(["/usr/bin/timeout", "20", "/usr/bin/find", "/opt"]) and rz(["/usr/bin/env", "/usr/bin/podman", "ps"]))
for obhod in (["/usr/bin/awk", "BEGIN{system(\"id\")}"], ["/usr/bin/xargs", "sh"], ["/usr/bin/find", "/opt", "-exec", "sh", ";"], ["/usr/bin/python3", "/opt/svc/run.py"], ["/usr/bin/true"]):
    check("   со списком: программа не из списка службы — отказ: %s" % " ".join(obhod[:2]), rz(obhod) and not otkaz(D.ne_iz_doma, obhod, K))
check("   пустой список разрешённых — отказ всему (а не «можно всё»)", rz(["/usr/bin/podman", "ps"], []) and rz(["/usr/bin/true"], []))
os.symlink("/usr/bin/env", os.path.join(T, "podman-ssylka"))
check("   ссылка на другую программу под «разрешённым» видом — сверяется настоящий путь", rz([os.path.join(T, "podman-ssylka"), "x"], RZ) and not rz([os.path.join(T, "podman-ssylka"), "x"], ["/usr/bin/env"]))
_cwd = os.getcwd(); os.chdir("/usr/bin")
try: otn = rs(["/usr/bin/true"], ["true"]) and rs(["/usr/bin/podman", "ps"], ["podman"])
finally: os.chdir(_cwd)
check("   имя без полного пути в списке разрешённых — список не годится (отказ spisok), даже из папки самой программы", otn)
# сам список: запись, которую может подменить не только root, делает негодным весь список
T2 = tempfile.mkdtemp(prefix="domfd-spisok-"); atexit.register(shutil.rmtree, T2, True)
os.symlink("/usr/bin/awk", os.path.join(T2, "ffmpeg"))
check("   запись списка — ссылка из чужой папки на другую программу: отказ spisok, и не только этой программе", rs([os.path.join(T2, "ffmpeg"), "x"], [os.path.join(T2, "ffmpeg")]) and rs(["/usr/bin/timeout", "1", "/usr/bin/true"], RZ + [os.path.join(T2, "ffmpeg")]))
check("   запись списка в доме — отказ spisok", rs(["/usr/bin/true"], ["/usr/bin/true", skr]))
_lstat = os.lstat
def lstat_root(p, *a, **kw):                               # папка пробы — «как у root»: проверяем права и ссылки, а не владельца
    st = _lstat(p, *a, **kw)
    return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, 0, 0) + tuple(st)[6:10]) if (str(p).startswith(T2) or str(p) == os.path.dirname(T2)) and not str(p).endswith("chuzhoj") else st
def nad(p): return D._zapis_nadezhna(p, D._korni(K))
os.chmod(T2, 0o755); horosh = os.path.join(T2, "bin"); os.mkdir(horosh, 0o755); os.chmod(horosh, 0o755); put(horosh, "svc"); os.chmod(os.path.join(horosh, "svc"), 0o755)
check("   без подмены владельца своя папка пробы — не root: запись ненадёжна", not nad(os.path.join(horosh, "svc")) or os.getuid() == 0)
D.os.lstat = lstat_root
try:
    rodit_obshij = _lstat(os.path.dirname(T2)).st_mode & 0o022
    check("   папка выше записи пишется всеми (общая временная) — запись ненадёжна", not nad(os.path.join(horosh, "svc")) if rodit_obshij else True)
    PREDKI = set(); _pp = os.path.dirname(T2)
    while True:                                            # все папки выше пробы — «как системные»: где бы ни лежала временная папка
        PREDKI.add(_pp)
        if _pp == os.path.dirname(_pp): break
        _pp = os.path.dirname(_pp)
    D.os.lstat = lambda p, *a, **kw: (lambda st: os.stat_result((stat.S_IFDIR | 0o755, st.st_ino, st.st_dev, st.st_nlink, 0, 0) + tuple(st)[6:10]) if str(p) in PREDKI else st)(lstat_root(p, *a, **kw))
    check("   запись, её папка и путь к ней — root и без записи группе и всем: надёжна; и чего ещё нет на диске — тоже", nad(os.path.join(horosh, "svc")) and nad(os.path.join(horosh, "net-takogo")) and nad("/usr/bin/true"))
    os.chmod(os.path.join(horosh, "svc"), 0o775); gr = not nad(os.path.join(horosh, "svc")); os.chmod(os.path.join(horosh, "svc"), 0o757); vs = not nad(os.path.join(horosh, "svc")); os.chmod(os.path.join(horosh, "svc"), 0o755)
    check("   файл записи пишется группой или всеми — ненадёжна", gr and vs and nad(os.path.join(horosh, "svc")))
    os.chmod(horosh, 0o775); pg = not nad(os.path.join(horosh, "svc")); os.chmod(horosh, 0o755)
    check("   папка записи пишется группой — ненадёжна", pg and nad(os.path.join(horosh, "svc")))
    obsh = os.path.join(T2, "obsh"); os.mkdir(obsh); os.chmod(obsh, 0o777); put(obsh, "cel"); os.chmod(os.path.join(obsh, "cel"), 0o755)
    os.symlink(os.path.join(obsh, "cel"), os.path.join(horosh, "ssylka")); os.symlink("/usr/bin/awk", os.path.join(horosh, "na-awk")); os.symlink("kolco", os.path.join(horosh, "kolco"))
    check("   ссылка из хорошей папки в общую — ненадёжна; на системную программу — надёжна; кольцо ссылок — ненадёжна", not nad(os.path.join(horosh, "ssylka")) and nad(os.path.join(horosh, "na-awk")) and not nad(os.path.join(horosh, "kolco")))
    put(horosh, "chuzhoj"); os.chmod(os.path.join(horosh, "chuzhoj"), 0o755)
    check("   файл записи не root (права те же, папка хорошая) — ненадёжна", (not nad(os.path.join(horosh, "chuzhoj")) or os.getuid() == 0) and nad(os.path.join(horosh, "svc")))
    check("   та же хорошая запись, но её папка объявлена домом — ненадёжна", not D._zapis_nadezhna(os.path.join(horosh, "svc"), D._korni([T2])) and nad(os.path.join(horosh, "svc")))
    check("   не полный путь и не строка — ненадёжны", not nad("true") and not nad(None) and not nad(""))
finally:
    D.os.lstat = _lstat
check("   список не отменяет остальных правил: разрешённая программа с путём дома в аргументе — отказ", rz(["/usr/bin/podman", "cp", hs + "/x", "c:/x"]) and otkaz(D.ne_iz_doma, ["/usr/bin/podman", "ps"], K, razresheno=RZ, cwd=hs) == "iz_doma")
check("   без списка — как раньше (второй рубеж): своя программа службы проходит", D.ne_iz_doma(["/usr/bin/python3", "/opt/svc/run.py"], K) == ["/usr/bin/python3", "/opt/svc/run.py"])
ds.zakryt(); d.zakryt()
check("   причины отказов — только слова из списка", set(D.PRICHINY) >= {"put", "ssylka", "ne_papka", "ne_fajl", "zhestkaya_ssylka", "bolshoj", "vladelec_root", "est", "net", "iz_doma", "oshibka"})

print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
