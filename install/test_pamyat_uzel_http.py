#!/usr/bin/env python3
"""«Единая память», этап 2, шаг 2, часть 2 — сетевой вход /v1 узла и клиент устройства. Сервер поднимается в этом же процессе на
127.0.0.1 со случайным портом; наружу тест не ходит. Данные выдуманные. Usage: python3 test_pamyat_uzel_http.py"""
import atexit, http.client, json, os, shutil, sys, tempfile, threading, uuid
from http.server import ThreadingHTTPServer
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import pamyat_zhurnal as P
import pamyat_uzel as U
import pamyat_uzel_http as W
T = tempfile.mkdtemp(prefix="epam-http-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:500]))
clock = [1_000_000.0]
def now():
    clock[0] += 60; return clock[0]
LOG = []
def podnyat(uzel, **kw):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), W.handler(uzel, log=LOG.append, **kw)); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start(); atexit.register(srv.shutdown)
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]
def ev(device, key="a.md", text="текст", vis="personal", kind="card"):
    return {"v": 2, "id": "e" + uuid.uuid4().hex, "ts": now(), "device": device, "vis": vis, "kind": kind, "key": key, "text": text, "source": "owner"}
def raw(url, method, path, device=None, key=None, body=None, headers=None):
    u = url.split("//")[1]; c = http.client.HTTPConnection(u, timeout=10); h = dict(headers or {})
    if device is not None: h["X-Mila-Device"] = device
    if key is not None: h["Authorization"] = "Bearer " + key
    c.request(method, path, body=body.encode("utf-8") if isinstance(body, str) else body, headers=h); r = c.getresponse(); data = r.read(); c.close()
    try: return r.status, json.loads(data.decode("utf-8")) if data else None
    except ValueError: return r.status, data
def dev(name, vis="personal"):
    d = os.path.join(tempfile.mkdtemp(dir=T), name); os.makedirs(os.path.join(d, "memory")); return P.Device(os.path.join(d, "j"), os.path.join(d, "memory"), name, vis, now)
def card(text): return "---\nsource: owner\n---\n" + text
def put(d, key, text):
    p = os.path.join(d.mem, key); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(text)
def rd(d, key):
    p = os.path.join(d.mem, key); return open(p, encoding="utf-8").read() if os.path.isfile(p) else None

u = U.Uzel(os.path.join(T, "u.db"), now)
k_mac, k_srv, k_team = u.add_device("mac", "owner"), u.add_device("server", "owner"), u.add_device("sotr", "team")
srv, URL = podnyat(u, zaslon=W.Zaslon(limit=1000))

# ── 1. вход: кто пришёл ──
e1 = ev("mac", "lichnoe.md", "личное"); e2 = ev("mac", "obshchee.md", "общее", vis="team")
st, d = raw(URL, "POST", W.PUSH, "mac", k_mac, json.dumps({"events": [e1, e2]}), {"Content-Type": "application/json"})
check("1. push с верным ключом: 200, события приняты с номерами", st == 200 and [x["seq"] for x in d["accepted"]] == [1, 2], (st, d))
st, d = raw(URL, "GET", W.PULL + "?after=0", "server", k_srv)
check("   pull устройством владельца: оба события и курсор", st == 200 and [x["key"] for x in d["events"]] == ["lichnoe.md", "obshchee.md"] and d["cursor"] == 2, (st, d))
st, d = raw(URL, "GET", W.PULL + "?after=0", "sotr", k_team)
check("   pull сотрудником команды: только командное, личного текста в ответе нет", st == 200 and [x["key"] for x in d["events"]] == ["obshchee.md"] and "личное" not in json.dumps(d, ensure_ascii=False))
otkazy = [raw(URL, "GET", W.PULL, "mac", k_srv), raw(URL, "GET", W.PULL, "mac", ""), raw(URL, "GET", W.PULL, "net-takogo", k_mac), raw(URL, "GET", W.PULL, None, k_mac),
          raw(URL, "GET", W.PULL, "mac", None), raw(URL, "GET", W.PULL, "a b", k_mac), raw(URL, "GET", W.PULL, "mac", "x" * 300), raw(URL, "GET", W.PULL, "mac", None, None, {"Authorization": "Basic " + k_mac})]
check("   чужой ключ, пустой, неизвестное устройство, без заголовков, негодное имя, длинный ключ, не Bearer — везде 401 с одним и тем же телом",
      all(s == 401 for s, _ in otkazy) and len({json.dumps(b, sort_keys=True) for _, b in otkazy}) == 1 and otkazy[0][1] == {"error": "unauthorized"}, otkazy)
st, d = raw(URL, "POST", W.PUSH, "sotr", k_team, json.dumps({"events": [ev("mac", "podlog.md", "от чужого имени"), ev("sotr", "lichnoe2.md", "личное от сотрудника")]}))
check("   push: событие от чужого имени и personal от сотрудника не приняты", st == 200 and d["accepted"] == [] and len(u.pull("server", 0)[0]) == 2)
u.revoke("server")
check("   отозванное устройство: тот же 401, что и неверный ключ", raw(URL, "GET", W.PULL, "server", k_srv) == (401, {"error": "unauthorized"}))

# ── 2. вход: что пришло ──
check("2. чужой путь — 404; путь узла без ключа — 401; никаких списков и подсказок", raw(URL, "GET", "/")[0] == 404 and raw(URL, "GET", "/v1/pamyat/devices", "mac", k_mac)[0] == 404 and raw(URL, "GET", "/v1/pamyat/pull/../../x", "mac", k_mac)[0] == 404)
check("   метод не тот — 405 (и для неизвестных методов)", raw(URL, "GET", W.PUSH, "mac", k_mac)[0] == 405 and raw(URL, "POST", W.PULL, "mac", k_mac, "{}")[0] == 405 and raw(URL, "DELETE", W.PULL, "mac", k_mac)[0] == 405 and raw(URL, "PUT", W.PUSH, "mac", k_mac, "{}")[0] == 405)
check("   не JSON, не объект, events не список — 400", [raw(URL, "POST", W.PUSH, "mac", k_mac, b)[0] for b in ("{не json", "[1,2]", '{"events": "строка"}', '{"x": 1}', "")] == [400] * 5)
st, _ = raw(URL, "POST", W.PUSH, "mac", k_mac, None, {"Content-Length": str(W.MAX_BODY + 1)})
check("   заявленное тело больше предела — 413, тело не читается", st == 413, st)
check("   длина не число — 400", raw(URL, "POST", W.PUSH, "mac", k_mac, None, {"Content-Length": "abc"})[0] == 400)
st, d = raw(URL, "GET", W.PULL + "?after=%D0%B0%D0%B1%D0%B2", "mac", k_mac)
check("   негодный курсор — как ноль, не падение", st == 200 and len(d["events"]) == 2)
check("   после всего сервер жив и отвечает", raw(URL, "GET", W.PULL + "?after=2", "mac", k_mac) == (200, {"events": [], "cursor": 2}))
zh = "\n".join(LOG)
check("   журнал сервера: метод, путь без параметров, код, устройство — ни ключей, ни текстов, ни параметров", "POST /v1/pamyat/push 200 mac" in zh and "GET /v1/pamyat/pull 401 -" in zh
      and all(k not in zh for k in (k_mac, k_srv, k_team)) and "личное" not in zh and "after=" not in zh and "общее" not in zh, zh[-400:])

# явный отказ узла — в ответе push
u.add_device("sotr2", "team"); k_t2 = u.add_device("server2", "owner")
obshch = ev("server2", "obshchaya-po-seti.md", "общая", vis="team"); raw(URL, "POST", W.PUSH, "server2", k_t2, json.dumps({"events": [obshch]}))
fz = ev("sotr", "obshchaya-po-seti.md", "", vis="team", kind="forget"); sv = ev("sotr", "svoya-po-seti.md", "своя", vis="team")
st, d = raw(URL, "POST", W.PUSH, "sotr", k_team, json.dumps({"events": [fz, sv]}))
check("   push: отказ узла назван в ответе явно — rejected с id и причиной; принятое — в accepted", st == 200 and [x["id"] for x in d["accepted"]] == [sv["id"]] and d["rejected"] == [{"id": fz["id"], "otkaz": "chuzhaya"}], d)
ct = W.UzelHTTP(URL, "sotr", k_team); fz2 = ev("sotr", "obshchaya-po-seti.md", "", vis="team", kind="forget")
check("   клиент: accept2 отдаёт (принятые, отклонённые); accept — только принятые; под чужим именем и без связи — пусто", ct.accept2("sotr", [fz2]) == ([], [{"id": fz2["id"], "otkaz": "chuzhaya"}]) and ct.accept("sotr", [fz2]) == []
      and ct.accept2("mac", [fz2]) == ([], []) and W.UzelHTTP("http://127.0.0.1:1", "sotr", k_team, timeout=2).accept2("sotr", [fz2]) == ([], []))

# ── 3. заслон от перебора ключа ──
u3 = U.Uzel(os.path.join(T, "u3.db"), now); k3 = u3.add_device("mac", "owner"); t = [0.0]
z = W.Zaslon(limit=3, window=60, now=lambda: t[0]); _, URL3 = podnyat(u3, zaslon=z)
kody = [raw(URL3, "GET", W.PULL, "mac", "neverno%d" % i)[0] for i in range(4)]
check("3. три неверных ключа — 401, четвёртая попытка — 429", kody == [401, 401, 401, 429], kody)
check("   пока заслон закрыт, и верный ключ с этого адреса получает 429 (перебор не узнаёт, что угадал)", raw(URL3, "GET", W.PULL, "mac", k3)[0] == 429)
t[0] = 61
check("   окно прошло — верный ключ снова работает", raw(URL3, "GET", W.PULL, "mac", k3)[0] == 200)
zz = W.Zaslon(limit=2, window=10, now=lambda: t[0]); zz.miss("a"); zz.miss("a"); zz.miss("b")
check("   счёт — по адресам отдельно", zz.closed("a") and not zz.closed("b"))
old_cap = W.MAX_ADDRS; W.MAX_ADDRS = 20; zc = W.Zaslon(limit=2, window=60, now=lambda: t[0]); t[0] = 100
zc.miss("zakryt"); zc.miss("zakryt"); [zc.miss("staryj-%d" % i) for i in range(10)]
t[0] = 170; zc.miss("zakryt"); zc.miss("zakryt"); [zc.miss("svezhij-%d" % i) for i in range(9)]            # 20 адресов: 10 с истёкшим окном
zc.miss("novyj")
check("   память заслона полна: уходят адреса с истёкшим окном, закрытый остаётся закрытым, новый считается", zc.closed("zakryt") and len(zc.bad) <= 20 and "staryj-0" not in zc.bad and "svezhij-0" in zc.bad and "novyj" in zc.bad, sorted(zc.bad)[:6])
[zc.miss("potok-%d" % i) for i in range(200)]
check("   поток новых адресов (перебор с множества адресов) не сбрасывает счёт тому, кто уже под 429; память в пределе", zc.closed("zakryt") and len(zc.bad) <= 20, len(zc.bad))
W.MAX_ADDRS = old_cap
check("   порт по умолчанию — свой, не занятый соседней службой; чтение запроса с пределом времени", W.PORT == 8794 and W.serve.__defaults__[1] == W.PORT and W.READ_TIMEOUT == 30)
import socket, time as _tm
old_rt = W.READ_TIMEOUT; W.READ_TIMEOUT = 1; um = U.Uzel(os.path.join(T, "um.db"), now); _, URLM = podnyat(um); W.READ_TIMEOUT = old_rt
sk = socket.create_connection(("127.0.0.1", int(URLM.rsplit(":", 1)[1])), timeout=10); sk.sendall(b"POST /v1/pamyat/push HTTP/1.1\r\nHost: x\r\n")   # заголовки не дописаны
t0 = _tm.time(); sk.settimeout(8)
try: ostalos = sk.recv(100)
except socket.timeout: ostalos = None
check("   медленный клиент: запрос не дописан — сервер сам закрывает соединение по пределу времени", ostalos == b"" and _tm.time() - t0 < 6, (ostalos, _tm.time() - t0))
sk.close()
hd = lambda v: {"X-Real-IP": v}
check("   за своим прокси: адрес из X-Real-IP — только при --trust-proxy и только с этой машины", W._adres("127.0.0.1", hd("203.0.113.7"), True) == "203.0.113.7"
      and W._adres("127.0.0.1", hd("203.0.113.7"), False) == "127.0.0.1" and W._adres("198.51.100.9", hd("203.0.113.7"), True) == "198.51.100.9")
check("   негодный или пустой X-Real-IP — адрес соединения", W._adres("127.0.0.1", hd("не адрес"), True) == "127.0.0.1" and W._adres("127.0.0.1", {}, True) == "127.0.0.1" and W._adres("::1", hd("2001:db8::5"), True) == "2001:db8::5")

# ── 4. клиент устройства ──
for plohoj in ("http://example.test/uzel", "ftp://example.test", "https://", "https://user:parol@example.test", "https://example.test/?a=1", "example.test"):
    try: W.UzelHTTP(plohoj, "mac", "klyuch"); otkaz = False
    except ValueError: otkaz = True
    check("4. адрес узла %r — отказ до сети" % plohoj, otkaz)
check("   https на чужой адрес и http на эту машину — годятся", W.UzelHTTP("https://example.test/uzel/", "mac", "k").base == "https://example.test/uzel" and W.UzelHTTP("http://localhost:1", "mac", "k") is not None)
for dv, kl in (("a b", "k"), ("mac", ""), ("mac", "   "), (None, "k")):
    try: W.UzelHTTP(URL, dv, kl); otkaz = False
    except ValueError: otkaz = True
    check("   имя или ключ негодны (%r, %r) — отказ" % (dv, kl), otkaz)
c = W.UzelHTTP(URL, "mac", k_mac)
check("   клиент не сдаёт и не берёт под чужим именем", c.accept("sotr", [ev("sotr")]) == [] and c.pull("sotr", 5) == ([], 5))
check("   неверный ключ — пусто и курсор на месте, без падения", W.UzelHTTP(URL, "mac", "neverno").pull("mac", 1) == ([], 1) and W.UzelHTTP(URL, "mac", "neverno").accept("mac", [ev("mac")]) == [])
check("   узел недоступен — пусто и курсор на месте", W.UzelHTTP("http://127.0.0.1:1", "mac", k_mac, timeout=2).pull("mac", 7) == ([], 7))
# сервер-обманщик: переход на другой адрес и мусор в ответе
videl = []
import http.server
class Obman(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        videl.append((self.path, self.headers.get("Authorization")))
        if self.path.startswith("/kuda"):
            self.send_response(200); self.end_headers(); self.wfile.write(b'{"events": [], "cursor": 99}'); return
        if self.path.startswith("/musor"):
            self.send_response(200); self.end_headers(); self.wfile.write(b"<html>"); return
        if self.path.startswith("/kursor-stroka"):
            self.send_response(200); self.end_headers(); self.wfile.write(b'{"events": [], "cursor": "99"}'); return
        if self.path.startswith("/sobytiya-stroka"):
            self.send_response(200); self.end_headers(); self.wfile.write(b'{"events": "x", "cursor": 99}'); return
        if self.path.startswith("/spisok"):
            self.send_response(200); self.end_headers(); self.wfile.write(b'[1, 2]'); return
        self.send_response(302); self.send_header("Location", "http://127.0.0.1:%d/kuda" % self.server.server_address[1]); self.end_headers()
    do_POST = do_GET
ob = ThreadingHTTPServer(("127.0.0.1", 0), Obman); ob.daemon_threads = True; threading.Thread(target=ob.serve_forever, daemon=True).start(); atexit.register(ob.shutdown)
OB = "http://127.0.0.1:%d" % ob.server_address[1]
r = W.UzelHTTP(OB, "mac", k_mac).pull("mac", 3)
check("   переход (redirect) не выполняется: ключ на другой адрес не ушёл, курсор на месте", r == ([], 3) and all(not p.startswith("/kuda") for p, _ in videl), (r, videl))
check("   курсор не числом или события не списком — ответ не принят, курсор на месте", W.UzelHTTP(OB + "/kursor-stroka", "mac", k_mac).pull("mac", 3) == ([], 3) and W.UzelHTTP(OB + "/sobytiya-stroka", "mac", k_mac).pull("mac", 3) == ([], 3))
n0 = len(videl); co = W.UzelHTTP(OB + "/kuda", "mac", k_mac)
check("   под чужим именем клиент в сеть не идёт вовсе (ни сдать, ни взять)", co.accept("sotr", [ev("sotr")]) == [] and co.pull("sotr", 5) == ([], 5) and len(videl) == n0 and co.pull("mac", 5) == ([], 99) and len(videl) == n0 + 1, videl[n0:])
check("   мусор и не-объект в ответе — пусто, курсор на месте", W.UzelHTTP(OB + "/musor", "mac", k_mac).pull("mac", 3) == ([], 3) and W.UzelHTTP(OB + "/spisok", "mac", k_mac).pull("mac", 3) == ([], 3))

# ── 5. настоящие устройства через сеть ──
u5 = U.Uzel(os.path.join(T, "u5.db"), now); km, ks, kt = u5.add_device("mac", "owner"), u5.add_device("server", "owner"), u5.add_device("sotr", "team")
_, URL5 = podnyat(u5)
mac, srvd, sotr = dev("mac"), dev("server"), dev("sotr", "team")
hm, hs, ht = W.UzelHTTP(URL5, "mac", km), W.UzelHTTP(URL5, "server", ks), W.UzelHTTP(URL5, "sotr", kt)
mac.set_vis("komanda.md", "team"); put(mac, "klient.md", card("Клиент X просил счёт до пятницы")); put(mac, "komanda.md", card("Правило команды: отчёт по пятницам"))
put(mac, "dnevnik.md", card("только здесь")); mac.scan(); mac.set_vis("dnevnik.md", "local-only")
r1 = mac.sync(hm); r2 = srvd.sync(hs); r3 = sotr.sync(ht)
check("5. карточка доходит с устройства на устройство по сети", "Клиент X просил счёт" in (rd(srvd, "klient.md") or "") and r1["sent"] == 2 and r2["received"] == 2, (r1, r2))
check("   local-only по сети не уходит; сотрудник видит только командное", rd(srvd, "dnevnik.md") is None and "отчёт по пятницам" in (rd(sotr, "komanda.md") or "") and rd(sotr, "klient.md") is None)
mac.forget("klient.md"); mac.sync(hm); srvd.sync(hs)
check("   «забыть» по сети исполняется на втором устройстве", rd(srvd, "klient.md") is None)
put(sotr, "komanda.md", card("Правило команды, переписанное сотрудником")); rp = sotr.sync(ht); mac.sync(hm)
check("   по сети: правка общей карточки сотрудником — отказ дошёл, правка стала его дополнением, у владельца текст прежний", rp["additions"] == [("komanda.md", "komanda.dop-sotr.md")] and "отчёт по пятницам" in (rd(sotr, "komanda.md") or "") and "переписанное" in (rd(sotr, "komanda.dop-sotr.md") or "") and "переписанное" not in (rd(mac, "komanda.md") or ""), rp)
sotr.forget("komanda.md"); rz = sotr.sync(ht); mac.sync(hm)
check("   по сети: сотрудник сказал «забыть» общей карточке владельца — отказ дошёл, карточка у него вернулась, у владельца цела", rz["rejected"] == ["komanda.md"] and "отчёт по пятницам" in (rd(sotr, "komanda.md") or "") and "отчёт по пятницам" in (rd(mac, "komanda.md") or "") and sotr.to_send() == [], rz)
u5.revoke("server"); put(mac, "novoe.md", card("после отзыва")); mac.sync(hm); r = srvd.sync(hs)
check("   отозванное устройство по сети ничего не получает и не сдаёт", rd(srvd, "novoe.md") is None and r["sent"] == 0 and r["received"] == 0, r)
r = mac.sync(W.UzelHTTP("http://127.0.0.1:1", "mac", km, timeout=2))
check("   узел недоступен: обмен не падает, своё остаётся неотданным до следующего круга", r["sent"] == 0 and r["received"] == 0)

print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
