#!/usr/bin/env python3
"""Кормилец не подаёт основной сессии чаты, которые ведёт маршрутизатор контекста по чату (router.json → chats).
Настоящий кормилец на временном доме: одно входящее из чата маршрутизатора, одно из обычного — в сессию приходит только
второе. Файла router.json нет или он кривой — подаётся всё, как прежде. Предохранители: маршрутизатор молчит (нет отметки
router.alive или она старше 5 мин) — подаётся сессии; хозяин и чаты команды не уходят в маршрутизатор никогда.
Люди и id выдуманные (Иван).
Usage: python3 install/test_feeder_routed.py"""
import atexit, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="fr-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def chk(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:250]))
def ev(chat, mid):
    return json.dumps({"ts": int(time.time() * 1000), "method": "notifications/claude/channel",
                       "params": {"content": "Иван: привет", "meta": {"chat_id": chat, "message_id": mid, "user": "Иван", "ts": "x"}}}, ensure_ascii=False) + "\n"
def run_feeder(router, alive=0, extra_env=None, access=None):
    h = tempfile.mkdtemp(dir=T); tg = os.path.join(h, ".claude", "channels", "telegram"); st = os.path.join(h, "state")
    os.makedirs(os.path.join(tg, "inbound")); os.makedirs(st); os.makedirs(os.path.join(h, ".claude", "projects", "w"))
    open(os.path.join(tg, "inbound", "events.jsonl"), "w").write(ev("-1001", "1") + ev("555000111", "2"))
    rf = os.path.join(h, "router.json")
    if router is not None: open(rf, "w").write(router)
    if alive is not None:                                   # отметка жизни маршрутизатора, alive — её возраст в секундах
        af = os.path.join(h, "router.alive"); open(af, "w").close(); os.utime(af, (time.time() - alive,) * 2)
    if access is not None: open(os.path.join(tg, "access.json"), "w").write(json.dumps(access))
    fifo = os.path.join(st, "session.in"); os.mkfifo(fifo); open(os.path.join(st, "session.pid"), "w").write("4242")
    got = []
    stop = time.time() + 7
    def reader():                       # кормилец открывает канал на каждое сообщение — читаю, пока не выйдет время
        while time.time() < stop:
            try:
                fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                break
            with os.fdopen(fd) as f:
                while time.time() < stop:
                    chunk = f.read()
                    if chunk: got.append(chunk)
                    else: time.sleep(0.05)
    t = threading.Thread(target=reader, daemon=True); t.start()
    env = dict(os.environ, HOME=h, TELEGRAM_STATE_DIR=tg, COMPANION_STATE=st, COMPANION_FIFO=fifo, COMPANION_FEEDER_LOG=os.path.join(st, "feeder.log"),
               COMPANION_SESSION_PID=os.path.join(st, "session.pid"), COMPANION_INSTALL_DIR=HERE, COMPANION_PROJECTS=os.path.join(h, ".claude", "projects"),
               COMPANION_ROUTED_CHATS=rf, COMPANION_OUR_BOTS=os.path.join(h, "none.json"))
    for k in ("OWNER_ID", "MILA_DEV_CHAT", "MILA_HOD_CHATS"): env.pop(k, None)
    env.update(extra_env or {})
    try: subprocess.run([sys.executable, "-I", os.path.join(HERE, "companion-feeder.py")], env=env, timeout=6, capture_output=True)
    except subprocess.TimeoutExpired: pass
    t.join(3)
    log = open(os.path.join(st, "feeder.log"), encoding="utf-8").read() if os.path.exists(os.path.join(st, "feeder.log")) else ""
    return "".join(got), log
fed, log = run_feeder(json.dumps({"chats": {"-1001": {"model": "claude-haiku-5-5"}}}))
chk("чат маршрутизатора (-1001) основной сессии не подан", 'chat_id=\\"-1001\\"' not in fed and "-1001" not in fed, fed[:200])
chk("обычный чат (555000111) подан как прежде", "555000111" in fed, fed[:200])
chk("в журнале кормильца — строка «ведёт маршрутизатор»", "routed chat=-1001" in log, log[-300:])
fed, log = run_feeder(None)
chk("нет router.json — подаётся всё, как прежде", "-1001" in fed and "555000111" in fed, fed[:200])
fed, log = run_feeder("{кривой")
chk("кривой router.json — подаётся всё (ничего не теряется)", "-1001" in fed and "555000111" in fed, fed[:200])
R2 = json.dumps({"chats": {"-1001": {}, "555000111": {}}})
fed, log = run_feeder(json.dumps({"chats": {"-1001": {}}}), alive=None)
chk("маршрутизатор молчит (нет отметки жизни) — чат подан сессии и строка «молчит» в журнале", "-1001" in fed and "маршрутизатор молчит" in log, (fed[:150], log[-200:]))
fed, log = run_feeder(json.dumps({"chats": {"-1001": {}}}), alive=600)
chk("отметка жизни старше 5 мин — чат подан сессии", "-1001" in fed, fed[:200])
fed, log = run_feeder(R2, extra_env={"OWNER_ID": "555000111"})
chk("хозяин (OWNER_ID) в списке — всё равно подан сессии; соседний чат — маршрутизатору", "555000111" in fed and "-1001" not in fed, fed[:200])
fed, log = run_feeder(R2, extra_env={"MILA_DEV_CHAT": "-1001"})
chk("чат команды (MILA_DEV_CHAT) в списке — подан сессии", "-1001" in fed and "555000111" not in fed, fed[:200])
fed, log = run_feeder(R2, extra_env={"MILA_HOD_CHATS": "-1002, 555000111"})
chk("чат из MILA_HOD_CHATS в списке — подан сессии", "555000111" in fed and "-1001" not in fed, fed[:200])
fed, log = run_feeder(R2, access={"allowFrom": ["555000111"]})
chk("хозяин из access.json (allowFrom) в списке — подан сессии", "555000111" in fed and "-1001" not in fed, fed[:200])
fed, log = run_feeder(R2, access={"owners": ["555000111"], "allowFrom": []})
chk("хозяин из access.json (owners) в списке — подан сессии", "555000111" in fed and "-1001" not in fed, fed[:200])
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
