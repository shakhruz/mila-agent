#!/usr/bin/env python3
"""test_inbox_feed_senior.py [hook…] — the inbox hook shows replies from BOTH boxes, admin.jsonl and senior.jsonl, once each,
mid-session. Temporary homes only. → «итог N/N»"""
import json, os, shutil, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); FEED = sys.argv[1:] or [os.path.join(H, "telegram-inbox-feed.py")]
START = os.environ.get("SESSION_START") or os.path.join(H, "..", "templates", "home", ".claude", "hooks", "session-start.py")
ok = n = 0
def chk(im, u, x=""):
    global ok, n; n += 1; ok += bool(u); print(("✅ " if u else "❌ ") + im + ("" if u else "  ← " + repr(x)[-300:]))
def st(i, t, **k): return json.dumps(dict({"id": i, "ts": "2026-12-27T13:00:00+05:00", "kind": "note", "text": t}, **k), ensure_ascii=False)
class Dom:
    def __init__(s, **y):
        s.h = tempfile.mkdtemp(prefix="feed-"); s.i = s.h + "/work/inbox"; os.makedirs(s.i); os.makedirs(s.h + "/.claude/channels/telegram/inbound")
        for k, v in y.items(): s.pishu(k, v)
    def pishu(s, k, v): open("%s/%s.jsonl" % (s.i, k), "a", encoding="utf-8").write("\n".join(v) + "\n")
    def hod(s, f):
        r = subprocess.run([sys.executable, "-B", f], input="{}", capture_output=True, text=True, timeout=30, env={"HOME": s.h, "PATH": os.environ["PATH"], "LANG": "C.UTF-8"}); s.rc = r.returncode; return r.stdout
    def otm(s, k): p = "%s/%s.read" % (s.i, k); return open(p).read().split() if os.path.exists(p) else []
    def konec(s): shutil.rmtree(s.h, ignore_errors=True)
for f in FEED:
    print("—", os.path.basename(f))
    d = Dom(admin=[st("a1", "ОТВЕТ-АДМИН")], senior=[st("s1", "ОТВЕТ-СТАРШЕЙ", reply_to="q-7")]); o = d.hod(f)
    chk("старшая посреди сессии видна, с номером заявки", "ОТВЕТ-СТАРШЕЙ" in o and "на заявку q-7" in o and "senior.jsonl" in o, o); chk("администратор виден, как прежде", "ОТВЕТ-АДМИН" in o and "admin.jsonl" in o, o)
    o = d.hod(f); chk("второй ход — ни одного повтора", "ОТВЕТ" not in o, o); d.pishu("senior", [st("s2", "ВТОРОЙ")]); o = d.hod(f); chk("новый ответ — один", "ВТОРОЙ" in o and "ОТВЕТ-СТАРШЕЙ" not in o, o)
    chk("отметки прочитанного — каждая у своего ящика", d.otm("senior") == ["s1", "s2"] and d.otm("admin") == ["a1"]); chk("  права отметки 0600", os.path.exists(d.i + "/senior.read") and os.stat(d.i + "/senior.read").st_mode & 0o777 == 0o600); d.konec()
    d = Dom(senior=[st("s1", "ТОЛЬКО-СТАРШАЯ")]); o = d.hod(f); chk("ящика admin нет — старшая видна", "ТОЛЬКО-СТАРШАЯ" in o and d.rc == 0, o); d.konec()
    d = Dom(admin=[st("a1", "ТОЛЬКО-АДМИН")]); o = d.hod(f); chk("ящика senior нет — пустого заголовка нет", "ТОЛЬКО-АДМИН" in o and "старшей" not in o and d.rc == 0, o); d.konec()
    d = Dom(senior=["{битая", "5", "[1]", st("s 3", "ПРОБЕЛ-В-НОМЕРЕ"), st("s4", "ЦЕЛАЯ")]); o = d.hod(f); chk("битые и чужие строки не прячут целую", "ЦЕЛАЯ" in o and d.rc == 0, o); o = d.hod(f); chk("  номер с пробелом не повторяется каждый ход", "ПРОБЕЛ" not in o, o); d.konec()
    d = Dom(senior=[st("s%d" % i, "НОМЕР-%d." % i) for i in range(40)]); o = d.hod(f); chk("сорок старых: показаны десять свежих, про остальные — строка с верным файлом", "НОМЕР-39." in o and "НОМЕР-5." not in o and any("ещё 30" in x and "inbox/senior.jsonl" in x for x in o.split("\n")), o); o = d.hod(f); chk("  и больше не приходят", "НОМЕР" not in o, o); d.konec()
    if os.path.exists(START):
        d = Dom(senior=[st("s1", "НА-СТАРТЕ")]); a = d.hod(START); b = d.hod(f); chk("показано на старте сессии — в ходе не повторится", "НА-СТАРТЕ" in a and "НА-СТАРТЕ" not in b, (a, b)); d.pishu("senior", [st("s2", "В-ХОДЕ")]); b = d.hod(f); a = d.hod(START); chk("показано в ходе — на старте не повторится", "В-ХОДЕ" in b and "В-ХОДЕ" not in a, (b, a)); d.konec()
print("итог %d/%d" % (ok, n)); sys.exit(ok != n)
