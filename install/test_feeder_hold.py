#!/usr/bin/env python3
"""Кормилец не держит входящие зря: после пересадки на другую подписку и перезапуска дома входящие идут;
датчик лимита берётся тот, что умеет отпускать; труба без читателя не подвешивает; простой при живой сессии — сигнал.
Всё во временной папке: HOME, журнал, труба, pid сессии подменены. Usage: python3 test_feeder_hold.py"""
import atexit, importlib.util, json, os, shutil, signal, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); ok = n = 0
def chk(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:300]))
T = tempfile.mkdtemp(prefix="fh-"); os.environ["HOME"] = T
atexit.register(shutil.rmtree, T, True)
ST = os.path.join(T, ".claude", "channels", "telegram"); os.makedirs(os.path.join(ST, "inbound"))
CS = os.path.join(T, "state"); os.makedirs(CS); INBOX = os.path.join(T, "work", "inbox", "to-admin.jsonl"); os.makedirs(os.path.dirname(INBOX))
os.environ.update(TELEGRAM_STATE_DIR=ST, COMPANION_STATE=CS, COMPANION_INSTALL_DIR=HERE, CLAUDE_CONFIG_DIR=os.path.join(T, ".claude"),
                  MILA_SENIOR_INBOX=INBOX, MILA_AGENT="proba")
sys.path.insert(0, HERE)
def zagruzit():
    """Новый процесс кормильца: модуль с нуля, память пуста; файлы состояния — прежние."""
    spec = importlib.util.spec_from_file_location("feeder", os.path.join(HERE, "companion-feeder.py"))
    F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
    return F
EV = os.path.join(ST, "inbound", "events.jsonl")
def vhodyashchee(i): return json.dumps({"method": "notifications/claude/channel", "params": {"content": "привет %d" % i, "meta": {"chat_id": "1", "message_id": str(i)}}}) + "\n"
def uchetka(u): open(os.path.join(T, ".claude.json"), "w").write(json.dumps({"oauthAccount": {"accountUuid": u, "emailAddress": u + "@example.test"}}))
def pid(F, v): open(F.SESSION_PID, "w").write(str(v))

class Datchik:
    """Датчик лимита: держит до срока, как старый (сам после смены входа не отпускает)."""
    DEFAULT_TZ = "UTC"
    def __init__(self): self.at, self.inc, self.on = 1000.0, "five_hour:99999", True
    def hold(self, *a): return (self.on, 99999, "лимит до 08:00") if self.on else (False, None, "записей 429 в окне нет")
    def detect(self, *a): return {"hit": {"incident": self.inc, "at": self.at, "first_at": self.at}, "last_ok": None, "limited": self.on}
    def fmt_hm(self, *a): return "08:00"
def kormilec(d, clock):
    F = zagruzit(); fed = []
    F._lw = d; F.feed = lambda text: fed.append(text); F.log = lambda m: logs.append(m); F.log_once = lambda k, m, every=60: logs.append(m)
    return F, fed
logs = []

# ── 1. пересадка на другую подписку + перезапуск дома → входящие идут ─────────────────────────────────────────
open(EV, "w").write(vhodyashchee(1) + vhodyashchee(2)); size = os.path.getsize(EV)
d = Datchik(); uchetka("uchetka-A")
F, fed = kormilec(d, None); pid(F, 100)
cur, held = F.limit_step(0, now=2000.0)
chk("1. лимит: держу, в состоянии — учётка (отпечатком) и pid", held and json.load(open(F.LIMIT_STATE))["pid"] == 100 and len(json.load(open(F.LIMIT_STATE))["acct"]) == 16)
chk("   в состоянии нет ни почты, ни id учётки", "uchetka-A" not in open(F.LIMIT_STATE).read() and "example.test" not in open(F.LIMIT_STATE).read())
cur, held = F.limit_step(0, now=2010.0)
chk("   та же учётка, тот же pid — держу дальше", held)
uchetka("uchetka-B")                                    # пересадили на другую подписку
F, fed = kormilec(d, None)                              # перезапуск дома: память кормильца пуста
cur, held = F.limit_step(0, now=2100.0)
chk("   пересадка + перезапуск дома: отпущено, хотя датчик всё ещё говорит «лимит»", not held and d.hold()[0] is True, logs[-3:])
chk("   сессии сказано, сколько пропущено", len(fed) == 1 and "Пропущено" in fed[0] and ": 2 входящих" in fed[0], fed)
chk("   в журнале — почему отпущено", any("учётка сменилась" in m and "отпускаю" in m for m in logs))
cur, held = F.limit_step(0, now=2110.0)
chk("   следующий круг — не держу и «пропущено» второй раз не подаю", not held and len(fed) == 1)
F, fed = kormilec(d, None); cur, held = F.limit_step(0, now=2200.0)
chk("   ещё один перезапуск дома — по-прежнему не держу (отметка в файле)", not held and fed == [])
d.at = 2300.0                                            # новая подписка сама упёрлась в лимит: новый 429 после снятия
cur, held = F.limit_step(0, now=2310.0)
chk("   новый 429 после снятия — снова держу", held)

# ── 2. новый pid при той же учётке — не отпускаю: проба сразу; отпускает её удачный ответ ─────────────────────
os.remove(F.LIMIT_STATE); d = Datchik(); uchetka("uchetka-A"); logs.clear()
F, fed = kormilec(d, None); pid(F, 100); F.limit_step(0, now=3000.0)
F, fed = kormilec(d, None); pid(F, 200)                  # дом перезапустили под тем же лимитом, учётка та же
cur, held = F.limit_step(0, now=3010.0)
chk("2. новый pid, учётка та же — держу; сессии НЕ сказано «подписка снова работает»", held and not any("Пропущено" in x or "снова работает" in x for x in fed), fed)
chk("   вместо этого — проба сразу, не дожидаясь срока пробы", fed == [F.LIMIT_PROBE_TEXT] and json.load(open(F.LIMIT_STATE))["pid"] == 200, fed)
cur, held = F.limit_step(0, now=3020.0)
chk("   тот же pid через 10 с — пробу не повторяю", held and len(fed) == 1)
pid(F, 300); cur, held = F.limit_step(0, now=3030.0)
chk("   ещё один перезапуск под лимитом — ещё одна проба, входящие по-прежнему стоят, курсор на месте", held and len(fed) == 2 and cur == 0)
d.on = False                                              # проба ответила: датчик видит удачный ход
cur, held = F.limit_step(0, now=3040.0)
chk("   удачная проба — отпущено, «пропущено» подано один раз", not held and sum("Пропущено" in x for x in fed) == 1)
os.remove(F.LIMIT_STATE) if os.path.exists(F.LIMIT_STATE) else None; d = Datchik(); F, fed = kormilec(d, None); pid(F, 0); F.limit_step(0, now=3200.0); pid(F, 300)
cur, held = F.limit_step(0, now=3210.0)
chk("   сессии не было, появилась — держу и подаю пробу", held and fed == [F.LIMIT_PROBE_TEXT])
os.remove(F.LIMIT_STATE); d = Datchik(); os.remove(os.path.join(T, ".claude.json")); F, fed = kormilec(d, None); pid(F, 100); F.limit_step(0, now=3300.0)
uchetka("uchetka-B"); cur, held = F.limit_step(0, now=3310.0)
chk("   учётка не была известна — её появление само не отпускает", held)
d.on = False; cur, held = F.limit_step(0, now=3400.0)
chk("   лимит снят по сроку — как раньше: не держу, «пропущено» подано", not held and any("Пропущено" in x for x in fed))

# ── 3. какой датчик берёт кормилец ──────────────────────────────────────────────────────────────────────────
obraz = os.path.join(T, "obraz"); hooks = os.path.join(T, ".claude", "hooks"); os.makedirs(obraz); os.makedirs(hooks)
open(os.path.join(obraz, "limit_watch.py"), "w").write("def hold(*a):\n    return (True, 1, 'старый')\nKTO = 'obraz'\n")
m, path = F.load_limit_watch([hooks, obraz])
chk("3. свежего в hooks нет — берётся тот, что есть (старый из образа)", m.KTO == "obraz" and path.startswith(obraz))
open(os.path.join(hooks, "limit_watch.py"), "w").write("def hold(*a):\n    return (False, None, 'свежий')\ndef creds_mtime(*a):\n    return None\nKTO = 'hooks'\n")
m, path = F.load_limit_watch([obraz, hooks])
chk("   старый стоит первым, свежий — вторым: берётся свежий (умеет отпускать после смены входа)", m.KTO == "hooks" and path.startswith(hooks))
open(os.path.join(hooks, "limit_watch.py"), "w").write("это не питон (")
m, path = F.load_limit_watch([hooks, obraz])
chk("   свежий не грузится — старый лучше, чем никакого", m is not None and m.KTO == "obraz")
chk("   нет ни одного — None, кормилец не падает", F.load_limit_watch([os.path.join(T, "pusto")]) == (None, ""))
chk("   настоящий датчик рядом с кормильцем — с creds_mtime", hasattr(zagruzit()._lw, "creds_mtime"))
os.remove(os.path.join(hooks, "limit_watch.py"))

# ── 4. труба сессии без читателя не подвешивает ─────────────────────────────────────────────────────────────
F = zagruzit(); os.mkfifo(F.FIFO)
def s_budilnikom(fn, sek=5):
    def stop(*a): raise TimeoutError("повис")
    signal.signal(signal.SIGALRM, stop); signal.alarm(sek)
    try: return fn()
    finally: signal.alarm(0)
t0 = time.time()
try: s_budilnikom(lambda: F.feed("привет")); r = "подано"
except TimeoutError: r = "повис"
except OSError as e: r = "ошибка: %s" % e
chk("4. труба есть, читателя нет — ошибка сразу, а не вечное ожидание", r.startswith("ошибка") and "никто не читает" in r and time.time() - t0 < 2, r)
got = []
def chitatel():
    with open(F.FIFO, "rb") as f: got.append(f.readline())
th = threading.Thread(target=chitatel, daemon=True); th.start(); time.sleep(0.3)
s_budilnikom(lambda: F.feed("привет, Иван")); th.join(3)
chk("   читатель есть — строка дошла целиком, одной записью JSON", got and json.loads(got[0].decode("utf-8")) == {"type": "user", "message": {"role": "user", "content": "привет, Иван"}}, got)
os.remove(F.FIFO); open(F.FIFO, "w").close()
try: F.feed("x"); r = "подано"
except OSError as e: r = str(e)
chk("   session.in — обычный файл: ошибка, в файл ничего не записано", "не труба" in r and os.path.getsize(F.FIFO) == 0, r)
os.remove(F.FIFO)
try: F.feed("x"); r = "подано"
except OSError as e: r = str(e)
chk("   трубы нет — ошибка, файл не создан", "трубы сессии нет" in r and not os.path.exists(F.FIFO), r)

# ── 5. входящие стоят при живой сессии — сигнал администратору ──────────────────────────────────────────────
F = zagruzit(); logs.clear(); F.log = lambda m: logs.append(m); pid(F, os.getpid())
def inbox(): return [json.loads(l) for l in open(INBOX, encoding="utf-8")] if os.path.exists(INBOX) else []
chk("5. только что встали — сигнала нет", F.stall_step(0, size, now=10000.0, why="лимит подписки") is False and inbox() == [])
chk("   29 минут — сигнала нет", F.stall_step(0, size, now=10000.0 + 29 * 60) is False and inbox() == [])
chk("   31 минута при живой сессии — сигнал", F.stall_step(0, size, now=10000.0 + 31 * 60, why="лимит подписки") is True and len(inbox()) == 1)
rec = inbox()[0]
chk("   в сигнале: сколько минут, сколько ждёт, причина; kind=alert, кто", "31 мин" in rec["text"] and "ждут 2" in rec["text"] and "лимит подписки" in rec["text"]
    and rec["kind"] == "alert" and rec["agent"] == "proba", rec)
chk("   в сигнале нет текста входящих", "привет" not in json.dumps(rec, ensure_ascii=False))
chk("   через 5 минут — не повторяю", F.stall_step(0, size, now=10000.0 + 36 * 60) is False and len(inbox()) == 1)
chk("   ещё через полчаса всё стоит — повторяю", F.stall_step(0, size, now=10000.0 + 62 * 60) is True and len(inbox()) == 2)
chk("   курсор двинулся — счёт простоя с нуля: через 29,5 мин после сдвига сигнала нет", F.stall_step(100, size, now=10000.0 + 63 * 60) is False
    and F.stall_step(100, size, now=10000.0 + 92.5 * 60) is False and len(inbox()) == 2)
chk("   а через 31 мин после сдвига — есть", F.stall_step(100, size, now=10000.0 + 94 * 60) is True and len(inbox()) == 3)
chk("   всё подано — счёт сброшен", F.stall_step(size, size, now=10000.0 + 200 * 60) is False and F._stall["since"] is None)
F = zagruzit(); F.log = lambda m: None; pid(F, 2 ** 22 + 12345)       # такого процесса нет
F.stall_step(0, size, now=20000.0); k = len(inbox())
chk("   сессии нет (pid мёртв) — не сигналю: это не «держит при живой сессии»", F.stall_step(0, size, now=20000.0 + 40 * 60) is False and len(inbox()) == k)
os.remove(F.SESSION_PID); F.stall_step(0, size, now=30000.0)
chk("   pid-файла нет — не сигналю", F.stall_step(0, size, now=30000.0 + 40 * 60) is False and len(inbox()) == k)

print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
