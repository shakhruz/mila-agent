#!/usr/bin/env python3
"""«Единая память», этап 2, шаг 2 — узел на SQLite, устройства и отзыв (pamyat_uzel.Uzel). Без сети: устройства (Device из
pamyat_zhurnal) обмениваются через узел напрямую. Данные выдуманные. Usage: python3 test_pamyat_uzel.py"""
import atexit, os, shutil, sqlite3, stat, sys, tempfile, threading, uuid
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import pamyat_zhurnal as P
import pamyat_uzel as U
T = tempfile.mkdtemp(prefix="epam-uzel-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:500]))
clock = [1_000_000.0]
def now():
    clock[0] += 60; return clock[0]
def uzel(name="u"): return U.Uzel(os.path.join(tempfile.mkdtemp(dir=T), name + ".db"), now)
def dev(name, vis="personal"):
    d = os.path.join(tempfile.mkdtemp(dir=T), name); os.makedirs(os.path.join(d, "memory")); return P.Device(os.path.join(d, "j"), os.path.join(d, "memory"), name, vis, now)
def card(text, source="owner"): return "---\nsource: %s\n---\n%s" % (source, text)
def put(d, key, text):
    p = os.path.join(d.mem, key); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(text)
def raw(d, key):
    p = os.path.join(d.mem, key); return open(p, encoding="utf-8").read() if os.path.isfile(p) else None
def ev(device, key="a.md", text="текст", vis="personal", kind="card", **kw):
    e = {"v": 2, "id": "e" + uuid.uuid4().hex, "ts": now(), "device": device, "vis": vis, "kind": kind, "key": key, "text": text, "source": "owner"}; e.update(kw); return e
def rows(u): 
    db = sqlite3.connect(u.path); db.row_factory = sqlite3.Row; r = [dict(x) for x in db.execute("SELECT * FROM events ORDER BY seq")]; db.close(); return r

# ── 1. файл узла и реестр устройств ──
os.umask(0o022)                                        # маска обычного дома: права файла задаёт сам код
u = uzel()
check("1. файл узла создан закрытым (0600), папка — 0700", stat.S_IMODE(os.stat(u.path).st_mode) == 0o600 and stat.S_IMODE(os.stat(os.path.dirname(u.path)).st_mode) == 0o700)
k_mac = u.add_device("mac-ivan", "owner"); k_srv = u.add_device("server-ivan", "owner"); k_team = u.add_device("sotrudnik-x", "team")
check("   ключ устройства — длинный случайный, у каждого свой", len(k_mac) >= 40 and len({k_mac, k_srv, k_team}) == 3)
check("   верный ключ → роль из реестра", u.auth("mac-ivan", k_mac) == "owner" and u.auth("sotrudnik-x", k_team) == "team")
check("   чужой ключ, пустой, не строка, неизвестное устройство → None", u.auth("mac-ivan", k_srv) is None and u.auth("mac-ivan", "") is None and u.auth("mac-ivan", None) is None and u.auth("net-takogo", k_mac) is None and u.auth(None, k_mac) is None)
blob = open(u.path, "rb").read()
check("   на узле ключа нет — только его sha256", k_mac.encode() not in blob and k_team.encode() not in blob and U._sha(k_mac).encode() in blob)
spis = u.devices()
check("   список для владельца: имена, роли, время; хешей нет", [(d["id"], d["role"]) for d in spis] == [("mac-ivan", "owner"), ("server-ivan", "owner"), ("sotrudnik-x", "team")] and all("key_sha" not in d and d["revoked_at"] is None for d in spis) and spis[0]["seen_at"] is not None)
for plohoe, rol in (("a b", "owner"), ("../x", "owner"), ("", "owner"), ("ok-imya", "admin"), ("ok-imya", ""), (None, "owner")):
    try: u.add_device(plohoe, rol); otkaz = False
    except ValueError: otkaz = True
    check("   негодное имя или роль (%r, %r) — отказ" % (plohoe, rol), otkaz)
try: u.add_device("mac-ivan", "team"); otkaz = False
except ValueError: otkaz = True
check("   занятое имя — отказ, роль прежняя", otkaz and u.auth("mac-ivan", k_mac) == "owner")
os.symlink(u.path, os.path.join(T, "ssylka.db"))
try: U.Uzel(os.path.join(T, "ssylka.db")); otkaz = False
except OSError: otkaz = True
check("   путь узла — ссылка: не открываем", otkaz)
u2 = U.Uzel(u.path, now)
check("   узел открывается заново: устройства и ключи на месте", u2.auth("mac-ivan", k_mac) == "owner" and len(u2.devices()) == 3)

# ── 2. приём событий ──
e1 = ev("mac-ivan"); a = u.accept("mac-ivan", [e1])
check("2. событие принято: seq 1, поля сохранены", len(a) == 1 and a[0]["seq"] == 1 and all(a[0][k] == e1[k] for k in e1), a)
a2 = u.accept("mac-ivan", [e1])
check("   повтор того же события — тот же seq, второго нет", a2 == a and len(rows(u)) == 1)
bez = ev("mac-ivan"); del bez["source"]; v1 = ev("mac-ivan", v=1); loc = ev("mac-ivan", vis="local-only"); chuzhoe = ev("server-ivan")
check("   без источника, v1, local-only, от чужого имени — не приняты", u.accept("mac-ivan", [bez, v1, loc, chuzhoe]) == [] and len(rows(u)) == 1)
check("   неизвестное устройство — ничего не принято", u.accept("net-takogo", [ev("net-takogo")]) == [] and len(rows(u)) == 1)
check("   не список — пусто, без падения", u.accept("mac-ivan", None) == [] and u.accept("mac-ivan", "строка") == [])
e2, e3 = ev("mac-ivan", "b.md"), ev("mac-ivan", "c.md")
a = u.accept("mac-ivan", [e2, bez, e3])
check("   в пачке негодное пропущено, годные приняты по порядку с номерами подряд", [x["id"] for x in a] == [e2["id"], e3["id"]] and [x["seq"] for x in a] == [2, 3])
podlog = dict(ev("server-ivan"), id=e1["id"])
check("   чужой id от другого устройства: ни второго события, ни чужого текста в ответ", u.accept("server-ivan", [podlog]) == [] and len(rows(u)) == 3)
mnogo = [ev("server-ivan", "m/%d.md" % i) for i in range(U.MAX_PUSH + 5)]
check("   за один приём — не больше предела", len(u.accept("server-ivan", mnogo)) == U.MAX_PUSH)

# ── 3. выдача по роли ──
u = uzel(); u.add_device("mac-ivan", "owner"); u.add_device("server-ivan", "owner"); u.add_device("sotrudnik-x", "team")
p1, t1, p2 = ev("mac-ivan", "lichnoe.md", "личное"), ev("mac-ivan", "obshchee.md", "общее", vis="team"), ev("mac-ivan", "lichnoe2.md", "личное 2")
u.accept("mac-ivan", [p1, t1, p2])
got, cur = u.pull("server-ivan", 0)
check("3. устройство владельца получает personal и team; курсор — последний номер", [e["key"] for e in got] == ["lichnoe.md", "obshchee.md", "lichnoe2.md"] and cur == 3)
got, cur = u.pull("sotrudnik-x", 0)
check("   сотрудник команды получает только team; курсор всё равно последний", [e["key"] for e in got] == ["obshchee.md"] and cur == 3 and all("личное" not in e["text"] for e in got))
got, cur = u.pull("sotrudnik-x", 0, "owner")
check("   роль из слов устройства не читается: «owner» в аргументе не даёт личного", [e["key"] for e in got] == ["obshchee.md"])
check("   после курсора — только новое; курсор не уходит назад", u.pull("server-ivan", 2) == ([dict(p2, seq=3)], 3) and u.pull("server-ivan", 3) == ([], 3) and u.pull("server-ivan", 99) == ([], 99))
check("   негодный курсор — как ноль; неизвестное устройство — пусто", len(u.pull("server-ivan", "абв")[0]) == 3 and len(u.pull("server-ivan", -5)[0]) == 3 and u.pull("net-takogo", 0) == ([], 0))
lichnoe_ot_team = ev("sotrudnik-x", "podlozhil.md", "подложил", vis="personal"); komandnoe = ev("sotrudnik-x", "zametka.md", "заметка", vis="team")
a = u.accept("sotrudnik-x", [lichnoe_ot_team, komandnoe])
check("   сотрудник команды personal прислать не может, team — может", [e["key"] for e in a] == ["zametka.md"] and "podlozhil.md" not in [r["key"] for r in rows(u)])
old = U.MAX_PULL; U.MAX_PULL = 2
got, cur = u.pull("server-ivan", 0); got2, cur2 = u.pull("server-ivan", cur)
U.MAX_PULL = old
check("   больше предела выдачи: отдано по пределу, курсор — по отданному, остальное следующим кругом", [e["seq"] for e in got] == [1, 2] and cur == 2 and [e["seq"] for e in got2] == [3, 4] and cur2 == 4, (cur, cur2))

# ── 4. «забыть» ──
u = uzel(); u.add_device("mac-ivan", "owner"); u.add_device("sotrudnik-x", "team")
c1 = ev("mac-ivan", "tajna.md", "тайна личная"); c2 = ev("mac-ivan", "obshchee.md", "общее v1", vis="team"); c3 = ev("mac-ivan", "obshchee.md", "личная приписка к общему")
u.accept("mac-ivan", [c1, c2, c3])
u.add_device("sotrudnik-y", "team"); _, cur_m = u.pull("mac-ivan", 0)
a1 = u.accept("sotrudnik-x", [ev("sotrudnik-x", "tajna.md", "", vis="team", kind="forget")])
r = {x["id"]: x["text"] for x in rows(u)}
check("4. сотрудник не может «забыть» личную карточку владельца: событие не принято, текст цел", a1 == [] and r[c1["id"]] == "тайна личная")
fch = ev("sotrudnik-x", "obshchee.md", "", vis="team", kind="forget"); svoe = ev("sotrudnik-x", "moya-novaya.md", "моя", vis="team")
a2, o2_ = u.accept2("sotrudnik-x", [fch, svoe])
check("   accept2: отклонённое названо явно (id и «chuzhaya»), принятое рядом принято; accept отдаёт только принятые", [x["id"] for x in a2] == [svoe["id"]] and o2_ == [{"id": fch["id"], "otkaz": "chuzhaya"}] and u.accept("sotrudnik-x", [fch]) == [])
check("   негодное событие (без источника) в отказы не попадает — просто не принято", u.accept2("sotrudnik-x", [{k: v for k, v in ev("sotrudnik-x", vis="team").items() if k != "source"}]) == ([], []) and u.accept2("net-takogo", [ev("net-takogo")]) == ([], []) and u.accept2("sotrudnik-x", None) == ([], []))
a2 = []
r = {x["id"]: x["text"] for x in rows(u)}
check("   сотрудник не может «забыть» общую карточку, которую завёл владелец: не принято, оба текста целы", a2 == [] and r[c2["id"]] == "общее v1" and r[c3["id"]] == "личная приписка к общему", r)
check("   непринятое «забыть» никому не отдаётся: у владельца общая карточка не пропадёт", all(x["kind"] != "forget" for x in u.pull("mac-ivan", cur_m)[0]) and all(x["kind"] != "forget" for x in rows(u)))
s1 = ev("sotrudnik-x", "zametka-x.md", "заметка сотрудника", vis="team"); u.accept("sotrudnik-x", [s1])
fx = ev("sotrudnik-x", "zametka-x.md", "", vis="team", kind="forget"); a3 = u.accept("sotrudnik-x", [fx])
r = {x["id"]: x["text"] for x in rows(u)}
check("   свою карточку сотрудник забывает: принято, текст стёрт, событие уходит остальным", [x["id"] for x in a3] == [fx["id"]] and r[s1["id"]] == "" and fx["id"] in [x["id"] for x in u.pull("mac-ivan", cur_m)[0]] and fx["id"] in [x["id"] for x in u.pull("sotrudnik-y", 0)[0]])
s2 = ev("sotrudnik-x", "sovmestnaya.md", "начал сотрудник", vis="team"); o2 = ev("mac-ivan", "sovmestnaya.md", "дописал владелец", vis="team"); u.accept("sotrudnik-x", [s2]); u.accept("mac-ivan", [o2])
a4 = u.accept("sotrudnik-x", [ev("sotrudnik-x", "sovmestnaya.md", "", vis="team", kind="forget")])
r = {x["id"]: x["text"] for x in rows(u)}
check("   карточку, к которой приложил руку владелец, сотрудник забыть не может — даже начатую им самим", a4 == [] and r[s2["id"]] == "начал сотрудник" and r[o2["id"]] == "дописал владелец")
y1 = ev("sotrudnik-y", "zametka-y.md", "заметка другого сотрудника", vis="team"); u.accept("sotrudnik-y", [y1])
a5 = u.accept("sotrudnik-x", [ev("sotrudnik-x", "zametka-y.md", "", vis="team", kind="forget")])
check("   карточку другого сотрудника — тоже нет", a5 == [] and {x["id"]: x["text"] for x in rows(u)}[y1["id"]] == "заметка другого сотрудника")
a6 = u.accept("sotrudnik-x", [ev("sotrudnik-x", "nikogda-ne-bylo.md", "", vis="team", kind="forget")])
check("   «забыть» по карточке, которой на узле нет, — принимается (стирать нечего)", len(a6) == 1)
fo = ev("mac-ivan", "sovmestnaya.md", "", vis="team", kind="forget"); u.accept("mac-ivan", [fo]); fob = ev("mac-ivan", "obshchee.md", "", kind="forget"); u.accept("mac-ivan", [fob])
r = {x["id"]: x["text"] for x in rows(u)}
check("   владелец забывает любую: стёрты и его тексты, и тексты сотрудника; общая и личная версии", r[s2["id"]] == "" and r[o2["id"]] == "" and r[c2["id"]] == "" and r[c3["id"]] == "")
f = ev("mac-ivan", "tajna.md", "", kind="forget"); c4 = ev("mac-ivan", "tajna.md", "новая после забвения")
u.accept("mac-ivan", [f]); u.accept("mac-ivan", [c4])
r = {x["id"]: x["text"] for x in rows(u)}
check("   «забыть» от владельца стирает прежние тексты карточки на узле; написанное после — живёт", r[c1["id"]] == "" and r[c4["id"]] == "новая после забвения")
check("   стирание с затиранием включено на каждом соединении узла", u._db().execute("PRAGMA secure_delete").fetchone()[0] == 1)
check("   в самом файле узла стёртого текста не остаётся, живой текст на месте", "тайна личная".encode() not in open(u.path, "rb").read() and "общее v1".encode() not in open(u.path, "rb").read() and "новая после забвения".encode() in open(u.path, "rb").read())

# «забыть» доходит до всех, кто карточку видел: карточка была командной, стала личной, потом забыта
u = uzel(); u.add_device("mac-ivan", "owner"); u.add_device("sotrudnik-x", "team")
k1 = ev("mac-ivan", "plan.md", "план для команды", vis="team"); u.accept("mac-ivan", [k1]); _, cur_t = u.pull("sotrudnik-x", 0)
k2 = ev("mac-ivan", "plan.md", "план, теперь личный"); lich = ev("mac-ivan", "tolko-moe.md", "только моё"); u.accept("mac-ivan", [k2, lich])
check("   карточка стала личной: новую версию команда не получает", u.pull("sotrudnik-x", cur_t)[0] == [])
fz = ev("mac-ivan", "plan.md", "", kind="forget"); fl = ev("mac-ivan", "tolko-moe.md", "", kind="forget"); u.accept("mac-ivan", [fz, fl])
got, _ = u.pull("sotrudnik-x", cur_t)
check("   «забыть» (personal) по карточке, что была командной, — команде отдан; текста и чужого в нём нет", [(e["id"], e["kind"], e["text"]) for e in got] == [(fz["id"], "forget", "")], got)
check("   «забыть» по карточке, которая командной не была, команде не отдаётся (ключ личной карточки не раскрыт)", all(e["key"] != "tolko-moe.md" for e in u.pull("sotrudnik-x", 0)[0]))
check("   личные версии той же карточки команда по-прежнему не получает", all(e["text"] != "план, теперь личный" for e in u.pull("sotrudnik-x", 0)[0]))

# ── 5. отзыв ──
u = uzel(); km = u.add_device("mac-ivan", "owner"); ks = u.add_device("server-ivan", "owner")
u.accept("mac-ivan", [ev("mac-ivan", "do.md", "до отзыва")])
check("5. отзыв живого устройства — да; повторный и неизвестного — нет", u.revoke("mac-ivan") is True and u.revoke("mac-ivan") is False and u.revoke("net-takogo") is False)
check("   отозванное: ключ больше не годится", u.auth("mac-ivan", km) is None and u.auth("server-ivan", ks) == "owner")
check("   отозванное не сдаёт и не получает", u.accept("mac-ivan", [ev("mac-ivan", "posle.md")]) == [] and u.pull("mac-ivan", 0) == ([], 0) and len(rows(u)) == 1)
check("   сданное до отзыва остаётся у остальных", [e["key"] for e in u.pull("server-ivan", 0)[0]] == ["do.md"])
d = {x["id"]: x for x in u.devices()}
check("   в списке владельца видно, что отозвано и когда", d["mac-ivan"]["revoked_at"] is not None and d["server-ivan"]["revoked_at"] is None)
try: u.add_device("mac-ivan", "owner"); ozhil = True
except ValueError: ozhil = False
check("   отозванное имя заново не заводится", not ozhil and u.auth("mac-ivan", km) is None)

# ── 6. настоящие устройства через узел (те же сценарии, что с узлом-папкой) ──
u = uzel(); u.add_device("mac", "owner"); u.add_device("server", "owner"); u.add_device("sotr", "team")
mac, srv, sotr = dev("mac"), dev("server"), dev("sotr", "team")
mac.set_vis("komanda.md", "team")                      # видимость поднимают ДО текста: прежние версии задним числом не уезжают
put(mac, "klient.md", card("Клиент X просил счёт до пятницы")); put(mac, "komanda.md", card("Правило команды: отчёт по пятницам"))
mac.scan(); put(mac, "dnevnik.md", card("только здесь")); mac.scan(); mac.set_vis("dnevnik.md", "local-only")
r1 = mac.sync(u); r2 = srv.sync(u); r3 = sotr.sync(u)
check("6. карточка доходит с устройства на устройство через узел", "Клиент X просил счёт" in (raw(srv, "klient.md") or "") and "отчёт по пятницам" in (raw(srv, "komanda.md") or ""), (r1, r2))
check("   local-only не уходит на узел", all(x["key"] != "dnevnik.md" for x in rows(u)) and raw(srv, "dnevnik.md") is None)
check("   сотрудник команды видит командное и не видит личного", "отчёт по пятницам" in (raw(sotr, "komanda.md") or "") and raw(sotr, "klient.md") is None)
sotr.forget("komanda.md"); ubral = raw(sotr, "komanda.md") is None; rz = sotr.sync(u); mac.sync(u); srv.sync(u)
check("   сотрудник сказал «забыть» общей карточке владельца: у владельца и на узле она цела", "отчёт по пятницам" in (raw(mac, "komanda.md") or "") and "отчёт по пятницам" in (raw(srv, "komanda.md") or "")
      and any(x["key"] == "komanda.md" and x["text"] for x in rows(u)) and all(x["kind"] != "forget" for x in rows(u)), rz)
check("   узел ответил отказом — у сотрудника карточка вернулась тем же обменом, в сводке строка «забывает её владелец»", ubral and "отчёт по пятницам" in (raw(sotr, "komanda.md") or "") and rz["rejected"] == ["komanda.md"]
      and any("komanda.md" in l and "владелец" in l for l in rz["news"]), rz)
st_ = sotr.state(); ne_otdano = [e for e in sotr.events() if e["device"] == "sotr" and e["id"] not in set(st_["sent"]) and e["vis"] != "local-only"]
check("   отклонённое «забыть» не висит неотправленным: в журнале его нет, слать нечего", ne_otdano == [] and all(e["kind"] != "forget" for e in sotr.events()) and sotr.to_send() == [], ne_otdano)
rz2 = sotr.sync(u)
check("   следующий обмен — тишина: ничего не шлётся, отказов нет, файл на месте", rz2["sent"] == 0 and rz2["rejected"] == [] and "отчёт по пятницам" in (raw(sotr, "komanda.md") or ""), rz2)
put(mac, "komanda.md", card("Правило команды: отчёт по четвергам")); mac.sync(u); sotr.sync(u)
check("   и дальше карточка у сотрудника живёт: правка владельца доходит", "по четвергам" in (raw(sotr, "komanda.md") or ""))
put(sotr, "svoya.md", card("заметка сотрудника")); sotr.sync(u); mac.sync(u); sotr.forget("svoya.md"); rz3 = sotr.sync(u); mac.sync(u)
check("   свою карточку сотрудник по-прежнему забывает: отказа нет, у владельца она пропала", rz3["rejected"] == [] and raw(sotr, "svoya.md") is None and raw(mac, "svoya.md") is None, rz3)
# отказ узла устройство принимает только по своему неотданному «забыть» и только с причиной «chuzhaya»
dz = dev("sotr-z", "team"); put(dz, "k1.md", card("первая")); put(dz, "k2.md", card("вторая")); dz.scan()
kart = [e for e in dz.events() if e["key"] == "k1.md"][0]; fz_ = dz.forget("k2.md"); do_ = len(dz.events())
check("   отказ с другой причиной — журнал не тронут", dz.otkloneno([{"id": fz_["id"], "otkaz": "drugoe"}]) == [] and len(dz.events()) == do_)
check("   отказ по id карточки (не «забыть») — журнал не тронут: узел не может так убрать у устройства карточку", dz.otkloneno([{"id": kart["id"], "otkaz": "chuzhaya"}]) == [] and len(dz.events()) == do_)
check("   мусор вместо отказов — без падения", dz.otkloneno(None) == [] and dz.otkloneno(["x", 5, {"id": 1}, {}]) == [] and len(dz.events()) == do_)
check("   настоящий отказ по своему неотданному «забыть» — события этой карточки убраны, другой карточки целы", dz.otkloneno([{"id": fz_["id"], "otkaz": "chuzhaya"}]) == ["k2.md"] and [e["key"] for e in dz.events()] == ["k1.md"])
# правка и «забыть» общей карточки одним обменом: стёртая своим «забыть» версия не должна уйти узлу пустой карточкой
u7 = uzel(); u7.add_device("mac", "owner"); u7.add_device("sotr", "team"); m7, s7 = dev("mac"), dev("sotr", "team")
m7.set_vis("obshch.md", "team"); put(m7, "obshch.md", card("текст владельца")); m7.sync(u7); s7.sync(u7)
put(s7, "obshch.md", card("правка сотрудника")); s7.scan(); s7.forget("obshch.md")
check("   правка + «забыть» до обмена: пустая (стёртая) версия карточки к отправке не идёт — только «забыть»", [(e["kind"], e["text"]) for e in s7.to_send()] == [("forget", "")], s7.to_send())
r7 = s7.sync(u7); m7.sync(u7)
check("   у владельца и на узле общая карточка цела: пустой «правкой» её не стёрли", "текст владельца" in (raw(m7, "obshch.md") or "") and all(x["text"] for x in rows(u7) if x["key"] == "obshch.md") and len(rows(u7)) == 1, rows(u7))
check("   сотруднику карточка вернулась с текстом владельца (свою правку он стёр сам, сказав «забыть»)", r7["rejected"] == ["obshch.md"] and "текст владельца" in (raw(s7, "obshch.md") or "") and s7.to_send() == [], r7)
# общую карточку владельца сотрудник не переписывает — дополняет своей записью
put(s7, "obshch.md", card("текст владельца\nи приписка сотрудника")); r8 = s7.sync(u7); m7.sync(u7)
check("   правка общей карточки сотрудником: узел отказал, у владельца и на узле текст владельца", "приписка" not in (raw(m7, "obshch.md") or "") and "текст владельца" in (raw(m7, "obshch.md") or "") and [x["device"] for x in rows(u7) if x["key"] == "obshch.md"] == ["mac"], rows(u7))
check("   у сотрудника общая карточка вернулась к версии владельца, а его правка сохранена отдельной записью с его меткой", r8["additions"] == [("obshch.md", "obshch.dop-sotr.md")] and "приписка" not in (raw(s7, "obshch.md") or "")
      and "текст владельца" in (raw(s7, "obshch.md") or "") and "приписка сотрудника" in (raw(s7, "obshch.dop-sotr.md") or ""), r8)
check("   в сводке — понятные слова: «переписывает её владелец — дополните», с именем записи", any("переписывает её владелец" in l and "дополните" in l and "obshch.dop-sotr.md" in l for l in r8["news"]), r8["news"])
check("   отклонённая правка не висит неотправленной: в журнале её нет", all(not (e["key"] == "obshch.md" and e["device"] == "sotr") for e in s7.events()))
r9 = s7.sync(u7); m7.sync(u7)
check("   следующим обменом дополнение уходит как запись сотрудника и приходит владельцу; общая карточка у владельца прежняя", r9["additions"] == [] and r9["sent"] == 1 and "приписка сотрудника" in (raw(m7, "obshch.dop-sotr.md") or "") and "приписка" not in (raw(m7, "obshch.md") or ""), r9)
put(s7, "obshch.md", card("текст владельца\nвторая попытка")); r10 = s7.sync(u7)
dp = raw(s7, "obshch.dop-sotr.md") or ""
check("   вторая попытка правки: дополнение дописано, первое не затёрто", "приписка сотрудника" in dp and "вторая попытка" in dp and r10["additions"] == [("obshch.md", "obshch.dop-sotr.md")], dp)
put(s7, "obshch.dop-sotr.md", dp + "\nи ещё мысль"); r11 = s7.sync(u7); m7.sync(u7)
check("   свою запись-дополнение сотрудник правит свободно: принято, у владельца обновилось", r11["additions"] == [] and "и ещё мысль" in (raw(m7, "obshch.dop-sotr.md") or ""), r11)
put(m7, "obshch.md", card("владелец переписал")); m7.sync(u7); s7.sync(u7)
check("   владелец общую карточку переписывает как раньше — у сотрудника новая версия", "владелец переписал" in (raw(s7, "obshch.md") or ""))
put(m7, "obshch.dop-sotr.md", card("владелец поправил запись сотрудника")); m7.sync(u7); s7.sync(u7)
put(s7, "obshch.dop-sotr.md", card("сотрудник снова правит свою бывшую")); r12 = s7.sync(u7)
check("   запись, которой коснулся владелец, сотрудник больше не переписывает — снова отказ и новое дополнение", r12["additions"] == [("obshch.dop-sotr.md", "obshch.dop-sotr.dop-sotr.md")] and "владелец поправил" in (raw(s7, "obshch.dop-sotr.md") or ""), r12)
u8 = uzel(); u8.add_device("mac", "owner"); u8.add_device("sotr", "team"); u8.add_device("sotr2", "team")
ow = ev("mac", "plan.md", "план владельца", vis="team"); u8.accept("mac", [ow]); pr = ev("sotr", "plan.md", "план, переписанный сотрудником", vis="team"); sv1 = ev("sotr", "moe.md", "моё", vis="team"); sv2 = ev("sotr", "moe.md", "моё, правка", vis="team")
check("   узел напрямую: правка чужой карточки — отказ «pravka»; своя новая и правка своей — приняты", u8.accept2("sotr", [pr, sv1, sv2]) == ([dict(sv1, seq=2), dict(sv2, seq=3)], [{"id": pr["id"], "otkaz": "pravka"}]) and len(rows(u8)) == 3)
check("   карточку другого сотрудника — тоже не переписать", u8.accept2("sotr2", [ev("sotr2", "moe.md", "чужое моё", vis="team")])[1][0]["otkaz"] == "pravka")
check("   владелец правит любую, в том числе запись сотрудника", len(u8.accept("mac", [ev("mac", "moe.md", "владелец правит", vis="team")])) == 1)
chuzhie = [e for e in s7.events() if e["device"] == "mac" and e["kind"] == "card"]; otdannye = [e for e in s7.events() if e["device"] == "sotr" and isinstance(e.get("seq"), int)]; n7 = len(s7.events())
check("   отказ «pravka» по id события владельца или по своей уже принятой записи — журнал устройства не тронут", chuzhie and otdannye and s7.otklonena_pravka([{"id": chuzhie[-1]["id"], "otkaz": "pravka"}, {"id": otdannye[-1]["id"], "otkaz": "pravka"}]) == [] and len(s7.events()) == n7)
dx = dev("sotr-x", "team"); put(dx, "a.md", card("а")); dx.scan(); ea = [e for e in dx.events()][0]; n_do = len(dx.events())
check("   отказ «pravka» устройство принимает только по своей неотданной карточке: чужой id и мусор журнал не трогают", dx.otklonena_pravka([{"id": "e" + "0" * 32, "otkaz": "pravka"}, {"id": ea["id"], "otkaz": "chuzhaya"}, "x", None]) == [] and len(dx.events()) == n_do and dx.otklonena_pravka(None) == [])
pust = ev("sotr", "obshch.md", "", vis="team"); probel = ev("sotr", "obshch.md", "  \n ", vis="team"); pm = ev("mac", "obshch.md", "", vis="team")
check("   узел сам не принимает карточку с пустым текстом — ни от сотрудника, ни от владельца; в отказы она не идёт", u7.accept2("sotr", [pust, probel]) == ([], []) and u7.accept2("mac", [pm]) == ([], []) and all(x["text"].strip() for x in rows(u7) if x["kind"] == "card"))
shapka = "---\nsource: owner\n---\n"
check("   одна шапка без содержания (и шапка с пробелами) — тоже пустая карточка: узел не принимает её и от владельца", u7.accept2("mac", [ev("mac", "obshch.md", shapka, vis="team"), ev("mac", "obshch.md", shapka + "  \n", vis="team")]) == ([], []) and u7.accept2("mac", [ev("mac", "obshch.md", shapka + "текст", vis="team")])[0] != [])
check("   настоящее «забыть» владельца по-прежнему стирает тексты (это не «пустая карточка»)", len(u7.accept("mac", [ev("mac", "obshch.md", "", vis="team", kind="forget")])) == 1 and all(x["text"] == "" for x in rows(u7) if x["key"] == "obshch.md"))
hp = P.Hub(os.path.join(T, "papka-otkaz")); dp = dev("sotr", "team"); put(dp, "a.md", card("текст")); rp = dp.sync(hp)
check("   узел-папка (без явных отказов) работает как раньше: поле rejected пустое", rp["rejected"] == [] and rp["sent"] == 1)
put(srv, "klient.md", card("Клиент X просил счёт до четверга", "owner")); srv.sync(u); mac.sync(u)
check("   правка на втором устройстве доходит до первого; на узле обе версии, старая не удалена", "до четверга" in raw(mac, "klient.md") and sum(1 for x in rows(u) if x["key"] == "klient.md") == 2)
mac.forget("klient.md"); mac.sync(u); srv.sync(u)
check("   «забыть» исполняется везде: файла нет на втором устройстве, на узле тексты пусты", raw(srv, "klient.md") is None and all(x["text"] == "" for x in rows(u) if x["key"] == "klient.md"))
mac.set_vis("obshchij.md", "team"); put(mac, "obshchij.md", card("общий план команды")); mac.sync(u); sotr.sync(u)
byl = raw(sotr, "obshchij.md")
mac.set_vis("obshchij.md", "personal"); put(mac, "obshchij.md", card("план, теперь только мой")); mac.sync(u); sotr.sync(u)
fe = mac.forget("obshchij.md"); mac.sync(u); sotr.sync(u)
check("   была командной → стала личной → забыта: «забыть» ушёл personal, а у сотрудника файл всё равно стёрт", byl is not None and "общий план" in byl and fe["vis"] == "personal" and raw(sotr, "obshchij.md") is None, (fe["vis"], raw(sotr, "obshchij.md")))
u.revoke("server"); put(mac, "novoe.md", card("после отзыва сервера")); mac.sync(u); r = srv.sync(u)
check("   отозванное устройство нового не получает и своё не сдаёт", raw(srv, "novoe.md") is None and r["sent"] == 0 and r["received"] == 0, r)
h = P.Hub(os.path.join(T, "papka")); m2, s2 = dev("mac"), dev("server")
put(m2, "a.md", card("одно и то же")); m2.sync(h); s2.sync(h)
uu = uzel(); uu.add_device("mac", "owner"); uu.add_device("server", "owner"); m3, s3 = dev("mac"), dev("server")
put(m3, "a.md", card("одно и то же")); m3.sync(uu); s3.sync(uu)
check("   узел-папка этапа 1 и узел SQLite дают устройствам один и тот же файл", raw(s2, "a.md") == raw(s3, "a.md") and raw(s3, "a.md") is not None)

# ── 7. два приёма одновременно: номера не повторяются и не теряются ──
u = uzel(); u.add_device("mac-ivan", "owner"); u.add_device("server-ivan", "owner")
def lej(d): [u.accept(d, [ev(d, "%s/%d.md" % (d, i))]) for i in range(40)]
th = [threading.Thread(target=lej, args=(d,)) for d in ("mac-ivan", "server-ivan")]; [t.start() for t in th]; [t.join() for t in th]
seqs = [x["seq"] for x in rows(u)]
check("7. два устройства сдают одновременно: 80 событий, номера 1..80 без повторов", seqs == list(range(1, 81)), (len(seqs), seqs[:5]))

# ── 8. команды владельца ──
import subprocess
UZ = os.path.join(tempfile.mkdtemp(dir=T), "uzel.db"); KD = tempfile.mkdtemp(dir=T)
def cmd(*a): return subprocess.run([sys.executable, os.path.join(H, "pamyat_uzel.py"), UZ, *a], capture_output=True, text=True)
r = cmd("devices")
check("8. список до создания узла: «узла нет», файл не создан", r.returncode == 2 and "узла нет" in r.stdout and not os.path.exists(UZ))
kf = os.path.join(KD, "mac.key"); r = cmd("add", "mac-ivan", "owner", "--key-file", kf)
klyuch = open(kf).read().strip() if os.path.exists(kf) else ""
check("   add: устройство заведено, ключ в новом файле 0600, на экране ключа нет", r.returncode == 0 and len(klyuch) >= 40 and stat.S_IMODE(os.stat(kf).st_mode) == 0o600 and klyuch not in r.stdout + r.stderr and "mac-ivan" in r.stdout, r.stdout + r.stderr)
check("   ключ из файла — рабочий, роль из реестра", U.Uzel(UZ).auth("mac-ivan", klyuch) == "owner")
r = cmd("add", "server-ivan", "team", "--key-file", kf)
check("   файл ключа уже есть — отказ, чужой файл цел, устройство не заведено", r.returncode == 1 and open(kf).read().strip() == klyuch and [d["id"] for d in U.Uzel(UZ).devices()] == ["mac-ivan"], r.stdout)
os.symlink(os.path.join(KD, "kuda.key"), os.path.join(KD, "ssylka.key")); r = cmd("add", "server-ivan", "team", "--key-file", os.path.join(KD, "ssylka.key"))
check("   файл ключа — ссылка: отказ, по ссылке не пишем", r.returncode == 1 and not os.path.exists(os.path.join(KD, "kuda.key")))
kf2 = os.path.join(KD, "dubl.key"); r = cmd("add", "mac-ivan", "team", "--key-file", kf2)
check("   занятое имя — отказ словами, пустой файл ключа за собой убран", r.returncode == 1 and "уже есть" in r.stdout and not os.path.exists(kf2), r.stdout)
kf3 = os.path.join(KD, "rol.key"); r = cmd("add", "novoe", "admin", "--key-file", kf3)
check("   негодная роль — отказ, файла ключа нет", r.returncode == 1 and not os.path.exists(kf3))
check("   add без --key-file — отказ: ключ на экран не печатается никогда", cmd("add", "novoe", "owner").returncode == 2 and cmd("add", "novoe", "owner", "--print").returncode == 2 and [d["id"] for d in U.Uzel(UZ).devices()] == ["mac-ivan"])
cmd("add", "sotrudnik-x", "team", "--key-file", os.path.join(KD, "s.key")); r = cmd("devices")
check("   devices: имена, роли словами, время; ни ключей, ни хешей", r.returncode == 0 and "mac-ivan · владелец" in r.stdout and "sotrudnik-x · команда" in r.stdout and klyuch not in r.stdout and U._sha(klyuch) not in r.stdout and "ОТОЗВАНО" not in r.stdout, r.stdout)
r = cmd("revoke", "mac-ivan"); r2 = cmd("revoke", "mac-ivan"); r3 = cmd("revoke", "net-takogo")
check("   revoke: отозвано — код 0; повторно и неизвестное — код 1 словами", r.returncode == 0 and "отозвано: mac-ivan" in r.stdout and r2.returncode == 1 and r3.returncode == 1 and "нет или оно уже отозвано" in r3.stdout)
check("   после revoke ключ не годится, в списке — ОТОЗВАНО", U.Uzel(UZ).auth("mac-ivan", klyuch) is None and "mac-ivan · владелец" in cmd("devices").stdout and "ОТОЗВАНО" in cmd("devices").stdout.split("\n")[0])
check("   неизвестная команда и без слов — справка, код 2", cmd("udalit-vse").returncode == 2 and subprocess.run([sys.executable, os.path.join(H, "pamyat_uzel.py")], capture_output=True).returncode == 2)
check("   revoke несуществующего узла файл не создаёт", subprocess.run([sys.executable, os.path.join(H, "pamyat_uzel.py"), os.path.join(KD, "net.db"), "revoke", "x"], capture_output=True).returncode == 2 and not os.path.exists(os.path.join(KD, "net.db")))

print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
