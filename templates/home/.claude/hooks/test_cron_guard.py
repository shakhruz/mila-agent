#!/usr/bin/env python3
"""cron-guard.py: a saved cron is refused with a pointer to the Scheduler, a session cron passes. Usage: python3 test_cron_guard.py"""
import json, os, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); G = os.path.join(H, "cron-guard.py")
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:300]))
def run(obj, raw=None):
    r = subprocess.run([sys.executable, "-I", G], input=raw if raw is not None else json.dumps(obj, ensure_ascii=False), capture_output=True, text=True)
    try: d = json.loads(r.stdout) if r.stdout.strip() else None
    except ValueError: d = "не json"
    return r.returncode, d, r.stdout + r.stderr
def otkaz(d): return isinstance(d, dict) and d["hookSpecificOutput"]["permissionDecision"] == "deny" and d["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
Z = lambda **kw: {"tool_name": "CronCreate", "tool_input": dict({"cron": "17 9 * * *", "prompt": "Утренняя сводка: клиент X ждёт счёт"}, **kw)}

rc, d, out = run(Z(durable=True))
check("1. CronCreate с durable: true — отказ: решение deny, код 0", rc == 0 and otkaz(d), out)
r = d["hookSpecificOutput"]["permissionDecisionReason"] if otkaz(d) else ""
check("   в отказе — почему (не переживает обновления и смены входа) и что делать: mila_cron.py add; на эту сессию — без durable", "не переживает обновления" in r and "mila_cron.py add" in r and "без durable" in r, r)
check("   текст задачи в отказ не попадает", "клиент X" not in out and "сводка" not in out)
check("2. durable строкой («true», «True», «1») — тоже отказ", all(otkaz(run(Z(durable=v))[1]) for v in ("true", "True", " TRUE ", "1", "yes")))
for imya, z in (("без durable", Z()), ("durable: false", Z(durable=False)), ("durable: «false»", Z(durable="false")), ("durable: null", Z(durable=None)), ("durable: 0", Z(durable=0)), ("разовый на эту сессию", Z(recurring=False))):
    rc, d, out = run(z)
    check("3. крон на эту сессию (%s) — пропущен молча: код 0, вывода нет" % imya, rc == 0 and d is None and out == "", out)
for imya, z in (("другой инструмент с durable", {"tool_name": "Bash", "tool_input": {"command": "x", "durable": True}}), ("CronDelete", {"tool_name": "CronDelete", "tool_input": {"id": "a", "durable": True}}), ("CronList", {"tool_name": "CronList", "tool_input": {}})):
    rc, d, out = run(z)
    check("4. не CronCreate (%s) — не моё: пропущен" % imya, rc == 0 and d is None, out)
for imya, raw in (("пустой ввод", ""), ("не json", "{бит"), ("список", "[1]"), ("tool_input не словарь", json.dumps({"tool_name": "CronCreate", "tool_input": "durable"}))):
    rc, d, out = run(None, raw=raw)
    check("5. ввод, который не прочесть (%s) — пропускаю, не падаю" % imya, rc == 0 and d is None and "Traceback" not in out, out)
src = open(G, encoding="utf-8").read()
check("6. сторож ничего не пишет на диск и никуда не ходит", not any(x in src for x in ("open(", "urllib", "socket", "subprocess", "os.system")))
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
