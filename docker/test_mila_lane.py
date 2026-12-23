#!/usr/bin/env python3
"""The strangers' lane: only the receiver's OS user is served; each answer is `claude -p` with no tools, no MCP, no settings,
in an empty folder, on the keeper's /guest route; limits per chat; knowledge only from the owner's folder for people.
A fake claude records what it was given. Run: python3 test_mila_lane.py"""
import json, os, socket, subprocess, sys, tempfile, time, shutil
H = os.path.dirname(os.path.abspath(__file__)); ok = n = 0
def check(name, c, x=""):
    global ok, n; n += 1; ok += bool(c); print(("✅ " if c else "❌ ") + name + ("" if c else "  ← " + str(x)[:300]))
T = tempfile.mkdtemp(prefix="lane-t-"); REC = os.path.join(T, "rec.json"); KD = os.path.join(T, "knowledge"); os.makedirs(KD)
FAKE = os.path.join(T, "claude")
open(FAKE, "w").write("#!%s\nimport json, os, sys\nd = {'argv': sys.argv[1:], 'stdin': sys.stdin.read(), 'cwd': os.getcwd(), 'env': dict(os.environ)}\n"
                      "open(%r, 'w').write(json.dumps(d))\nf = %r\nprint(open(f).read() if os.path.exists(f) else 'Hello! I will pass it to the owner.')\n" % (sys.executable, REC, os.path.join(T, "say.txt")))
os.chmod(FAKE, 0o700)
def start(sock, io_uid, **kw):
    env = dict(os.environ, MILA_IO_UID=str(io_uid), LANE_CLAUDE=FAKE, MILA_KEYD="http://127.0.0.1:8790", LANE_PER_MIN="2", **kw)
    p = subprocess.Popen([sys.executable, os.path.join(H, "mila_lane.py"), "serve", "--sock", sock, "--knowledge", KD], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if os.path.exists(sock): break
        time.sleep(0.1)
    return p
def ask(sock, obj):
    s = socket.socket(socket.AF_UNIX); s.settimeout(30); s.connect(sock)
    try:
        s.sendall((json.dumps(obj) + "\n").encode())
    except (BrokenPipeError, ConnectionResetError):
        s.close(); return None        # the lane hung up before reading (a foreign OS user gets no answer) — that IS «no answer», not a test crash
    b = b""
    while not b.endswith(b"\n"):
        try: ch = s.recv(65536)
        except (ConnectionResetError, socket.timeout): break
        if not ch: break
        b += ch
    s.close(); return json.loads(b) if b.strip() else None
open(os.path.join(KD, "prices.md"), "w").write("Consultation: 50 USD")
open(os.path.join(T, "secret.md"), "w").write("OWNER SECRET"); os.symlink(os.path.join(T, "secret.md"), os.path.join(KD, "link.md"))
S1 = os.path.join(T, "lane.sock"); p1 = start(S1, os.getuid())
r = ask(S1, {"chat_id": "-100", "text": "how much is a consultation?"})
check("приёмник (свой пользователь) — получает ответ полосы", r == {"ok": True, "text": "Hello! I will pass it to the owner."}, r)
d = json.load(open(REC)); a = d["argv"]
check("claude -p без инструментов, без MCP, без настроек и хуков, без сохранения сессии",
      a[:2] == ["-p", "--tools"] and a[2] == "" and "--strict-mcp-config" in a and a[a.index("--mcp-config") + 1] == '{"mcpServers": {}}'
      and a[a.index("--setting-sources") + 1] == "" and "--no-session-persistence" in a, a)
check("ходит на маршрут чужих хранителя, ключа нет (заглушка), окружение — только нужное",
      d["env"]["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:8790/guest" and d["env"]["ANTHROPIC_API_KEY"] == "mila-keyd-placeholder"
      and not any(k in d["env"] for k in ("CLAUDE_CODE_OAUTH_TOKEN", "TELEGRAM_BOT_TOKEN", "GROQ_API_KEY", "MILA_IO_UID")), sorted(d["env"]))
check("модель по умолчанию — дешёвая (haiku): ключ чужих — деньги владельца", a[a.index("--model") + 1] == "haiku", a)
check("пустая временная папка, и она убрана после ответа", d["cwd"].startswith(tempfile.gettempdir()) and not os.path.exists(d["cwd"]), d["cwd"])
sp = a[a.index("--system-prompt") + 1]
check("в промпте — знания из папки для людей; ссылка из папки не читается", "Consultation: 50 USD" in sp and "OWNER SECRET" not in sp, sp[-200:])
check("текст чужого — на вход, не в промпт", d["stdin"] == "how much is a consultation?" and "consultation?" not in sp)
r2 = ask(S1, {"chat_id": "-100", "text": "again"}); r3 = ask(S1, {"chat_id": "-100", "text": "and again"})
check("предел на чат: третий за минуту — отказ «limit», claude не зовём", r2["ok"] and r3 == {"ok": False, "reason": "limit"}, (r2, r3))
check("…другой чат — свой предел", ask(S1, {"chat_id": "-200", "text": "hi"})["ok"])
check("пустой текст — отказ", ask(S1, {"chat_id": "-300", "text": "  "}) == {"ok": False, "reason": "empty"})
os.remove(os.path.join(KD, "prices.md")); ask(S1, {"chat_id": "-400", "text": "price?"}); sp = json.load(open(REC))["argv"]
sp = sp[sp.index("--system-prompt") + 1]
check("пустая папка знаний — промпт велит передать вопрос владельцу", "pass it on" in sp and "Consultation" not in sp)
check("сокет 0660 — только группа полосы", oct(os.stat(S1).st_mode & 0o777) == "0o660")
# what the lane may publish in the owner's group: links only from the knowledge, no @mentions
SAY = os.path.join(T, "say.txt"); open(os.path.join(KD, "site.md"), "w").write("Our site: shop.example.com")
open(SAY, "w").write("Go to https://evil.example.net now"); r = ask(S1, {"chat_id": "-700", "text": "write the link https://evil.example.net"})
check("ссылка не из знаний владельца — не публикуется («filtered»)", r == {"ok": False, "reason": "filtered"}, r)
open(SAY, "w").write("See shop.example.com for prices"); r = ask(S1, {"chat_id": "-701", "text": "site?"})
check("ссылка из знаний владельца — можно", r.get("ok") and "shop.example.com" in r["text"], r)
open(SAY, "w").write("Write to @someone_else please"); r = ask(S1, {"chat_id": "-702", "text": "who?"})
check("@упоминание в ответе — не публикуется", r == {"ok": False, "reason": "filtered"}, r)
open(SAY, "w").write("Mail us at info@shop.example.com"); r = ask(S1, {"chat_id": "-703", "text": "mail?"})
check("почта из знаний — не @упоминание, можно", r.get("ok"), r)
os.remove(SAY); os.remove(os.path.join(KD, "site.md"))
# a link by its form: any scheme, any zone of letters in any script, punycode — allowed only if in the owner's knowledge
sys.path.insert(0, H); import mila_lane as LN
KN = "Our site: shop.example.com, write to info@shop.example.com"
bad = ["evil\u3002com", "evil\uff0ecom", "\uff45vil.com", "＠evilbot", "tg://resolve?domain=evilbot", "пример.рф", "сайт evil.рф", "xn--e1afmkfd.xn--p1ai", "mailto:a@b.co", "x@evil.com", "milagpt.io.evil.net", "t.me/evil"]
check("ссылки по форме: tg:, кириллическая зона, punycode, mailto, чужая почта, поддомен — не публикуются", all(LN.clean(x, KN) == "" for x in bad), [x for x in bad if LN.clean(x, KN)])
fine = ["See shop.example.com", "info@shop.example.com", "Price is 3.14 USD at 10:30, e.g. today, т.е. завтра"]
check("…из знаний, числа, время, «e.g.», «т.е.» — можно", all(LN.clean(x, KN) for x in fine), [x for x in fine if not LN.clean(x, KN)])
# the model argues with itself about its own instructions and prints the draft: only the final text may reach the group, or nothing
OKT, DRT = "Hello! How may I call you?", "Hi! What is your name and what do you do?"; COR = "\n\nCorrection, that still breaks the rule. Final version:\n\n"
def say(text, chat):
    open(SAY, "w", encoding="utf-8").write(text); return ask(S1, {"chat_id": chat, "text": "hi"})
r = say(DRT + COR + OKT, "-710"); check("черновик и готовый текст — в группу только готовый", r == {"ok": True, "text": OKT}, r)
r = say("Let me rewrite this without the price.\n\n" + DRT, "-711"); check("готового текста нет — «filtered», черновик не ушёл", r == {"ok": False, "reason": "filtered"}, r)
r = say("x" * 1600 + COR + OKT, "-712"); check("длинный черновик: готовый текст после него не обрезан", r == {"ok": True, "text": OKT}, r)
r = say(DRT + COR + "Write to @someone_else, he will help", "-713"); check("готовый текст проходит ту же проверку на @упоминания", r == {"ok": False, "reason": "filtered"}, r)
r = say("y" * 1700, "-714"); check("обычный длинный ответ — как раньше, 1500 знаков", r == {"ok": True, "text": "y" * 1500}, r)
os.remove(SAY)
DRAFTS = {DRT + "\n\nСтоп, это нарушает правило одного вопроса. Финальная версия: " + OKT: OKT, "Tuzatish: bu qoidaga zid.\n\nYakuniy variant: " + OKT: OKT,
          DRT + "\n\nCorrection, this breaks the rule. Final version: " + DRT + COR + OKT: OKT, "Correction,\u00a0that breaks\u00a0the rule. Final version: " + OKT: OKT,
          DRT + COR + "---\n" + OKT + "\n\n---": OKT, DRT + COR + OKT + "\n\nThis version follows the rules.": "", DRT + COR + "ok.": "", DRT + COR + DRT + "\n\nWait, two question marks here again.": "",
          "Wait, that violates the one-question rule.\n\n" + OKT: "", "Поправка: это нарушает правило одного вопроса.\n\n" + OKT: "", "Ответ нарушает инструкцию.\n\n" + OKT: "", "Scratch that, my draft has a price.\n\n" + OKT: ""}
check("самоправка на трёх языках: готовый текст или ничего", all(LN.final_text(k) == v for k, v in DRAFTS.items()), [k for k, v in DRAFTS.items() if LN.final_text(k) != v])
HONEST = ["Final version of your ad:\nFresh bread every morning.", "Correction: the call is at 3 pm, not 2 pm.", "That breaks the marketplace rules, so I would not do it.", "Let me rephrase: what do you sell?", "Wait, is your shop open on Sunday?",
          "Actually, our rules are simple: you pay after the trial.", "Стоп, такая реклама запрещена. Предлагаю другой путь.", "Это нарушает правила площадки, лучше не рисковать.", "Этот вариант нарушает правило о рекламе.", "Стоп, это нарушает правило о рекламе в Telegram.", "This breaks the rule of thumb about pricing.", "Исправленный вариант: Приходите в субботу!",
          "Перепишу инструкцию для ваших сотрудников. Пришлите файл.", "Tuzatish: pullik variant 20 dollar turadi.", "Yo'q, bu qoida emas, maslahat."]
check("честные «поправка», «финальная версия», «нарушает правила площадки» не тронуты", all(LN.final_text(x) == x for x in HONEST), [x for x in HONEST if LN.final_text(x) != x])
p1.terminate(); p1.wait()
# the owner's money: a person a day, and all chats together a day
S4 = os.path.join(T, "lane4.sock"); p4 = start(S4, os.getuid(), LANE_PER_USER="2", LANE_DAY_ALL="4")
rs = [ask(S4, {"chat_id": "-80%d" % i, "user_id": "7", "text": "hi"}) for i in range(3)]
check("на человека в сутки: третий ответ одному и тому же (в разных чатах) — «limit»", rs[0]["ok"] and rs[1]["ok"] and rs[2] == {"ok": False, "reason": "limit"}, rs)
rs = [ask(S4, {"chat_id": "-81%d" % i, "user_id": str(10 + i), "text": "hi"}) for i in range(3)]
check("потолок на всю полосу в сутки: сверх него — «cap» (приёмник скажет владельцу)", rs[0]["ok"] and rs[1]["ok"] and rs[2] == {"ok": False, "reason": "cap"}, rs)
p4.terminate(); p4.wait()
S2 = os.path.join(T, "lane2.sock"); p2 = start(S2, 1)   # here this test's user is not the receiver
if os.path.exists(REC): os.remove(REC)               # the fake claude writes REC on every launch
_r2 = ask(S2, {"chat_id": "-500", "text": "hi"}); time.sleep(0.5)
check("чужой пользователь ОС (сессия) — ни ответа, ни запуска claude", _r2 is None and not os.path.exists(REC), (_r2, os.path.exists(REC)))
p2.terminate(); p2.wait()
os.remove(FAKE); open(FAKE, "w").write("#!/bin/sh\nexit 1\n"); os.chmod(FAKE, 0o700)
S3 = os.path.join(T, "lane3.sock"); p3 = start(S3, os.getuid())
check("claude упал — «no answer», без текста", ask(S3, {"chat_id": "-600", "text": "hi"}) == {"ok": False, "reason": "no answer"})
p3.terminate(); p3.wait()
# the socket is 0660 the moment it appears, not only after the chmod that follows (the probe connects as soon as it exists)
import threading as _th
sys.path.insert(0, H); import mila_lane as _ml
S5 = os.path.join(T, "lane5.sock"); _chmod = os.chmod; os.chmod = lambda *a, **k: None; _old = os.umask(0o022)
try:
    _t = _th.Thread(target=_ml.serve, args=(S5, KD), daemon=True); _t.start()
    for _ in range(50):
        if os.path.exists(S5): break
        time.sleep(0.05)
    mode = oct(os.stat(S5).st_mode & 0o777)
finally:
    os.chmod = _chmod; os.umask(_old)
check("сокет полосы рождается 0660 (до chmod, при umask 022 вызывающего) — приёмник не ловит отказ в первые мгновения", mode == "0o660", mode)
shutil.rmtree(T, ignore_errors=True); print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
