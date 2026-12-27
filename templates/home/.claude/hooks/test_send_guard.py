#!/usr/bin/env python3
"""Тест сторожа отправки (send-guard.py). С onFailure: "block" (CC 2.1.295+) падение сторожа = ни одно сообщение не уходит,
поэтому сторож держим под тестом: каждый случай — exit 0 и решение «пропустить» или «deny» с причиной; не смог проверить — exit 2 и deny. Песочница: свой HOME."""
import json, os, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); G = os.path.join(H, "send-guard.py")
home = tempfile.mkdtemp(); os.makedirs(os.path.join(home, ".claude/channels/telegram"))
json.dump({"groups": {"-1001": {}}, "allowFrom": ["555"]}, open(os.path.join(home, ".claude/channels/telegram/access.json"), "w"))
env = dict(os.environ, HOME=home, OWNER_ID="111", MILA_DEV_CHAT="-1009")
ok = n = 0
def run(inp):
    r = subprocess.run([sys.executable, G], input=json.dumps(inp) if not isinstance(inp, str) else inp, capture_output=True, text=True, env=env, timeout=20)
    dec = ""
    if r.stdout.strip():
        try: dec = json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"]
        except Exception: dec = "?"
    return r.returncode, dec, r.stdout
def chk(name, inp, want):
    global ok, n; n += 1
    code, dec, out = run(inp); good = code == 0 and (dec == "deny") == (want == "deny")
    ok += good; print(("✅ " if good else "❌ ") + name + ("" if good else f"  (код {code}, решение {dec or 'пропуск'}: {out[:200]})"))
R = "mcp__plugin_mila-telegram_telegram__reply"
chk("хозяину обычный текст — уходит", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Квиз готов. Включить на экране?"}}, "pass")
chk("чужому чату — стоп", {"tool_name": R, "tool_input": {"chat_id": "999", "text": "привет"}}, "deny")
chk("в разрешённую группу — уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Готово."}}, "pass")
chk("извинение хозяину — стоп (закон 7)", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Извините, я не успела"}}, "deny")
# apology filter and the problem journal: a number opens the way only if the journal holds it, open or closed today
import datetime as _dt
_w = os.path.join(home, "work"); os.makedirs(_w, exist_ok=True); _J = os.path.join(_w, "problemy.jsonl"); _now = _dt.datetime.now().astimezone()
def _row(n, step, days_ago=0, **kw):
    r = {"n": n, "ts": (_now - _dt.timedelta(days=days_ago)).isoformat(timespec="seconds"), "шаг": step}
    if step == "найдено": r.update({"что": "отчёт ушёл без числа проверок", "улика": "msg:abc:15"})
    r.update(kw); return json.dumps({k: v for k, v in r.items() if v is not None}, ensure_ascii=False) + "\n"
_AP = lambda num: {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Виновата, отчёт ушёл без числа. %s: причина — число из памяти." % num}}
chk("извинение с номером P-0001, журнала нет — стоп", _AP("P-0001"), "deny")
chk("извинение с номером другой формы — стоп (номер сам ничего не открывает)", _AP("X-0123"), "deny")
open(_J, "w", encoding="utf-8").write(_row("P-0001", "найдено", 3) + "битая строка\n" + _row("P-0002", "найдено", 9) + _row("P-0002", "закрыто", 1)
                                      + _row("P-0003", "найдено", 2) + _row("P-0003", "закрыто", 0) + _row("P-0004", "найдено", 9) + _row("P-0004", "закрыто", 5) + _row("P-0004", "повтор", 0)
                                      + _row("P-0005", "закрыто", 0) + _row("P-0006", "найдено", 0, улика=None) + _row("P-0007", "найдено", 0, улика="он сказал")
                                      + _row("P-0008", "найдено", 0, что="  "))
chk("отчёт об открытой проблеме P-0001 из журнала — уходит", _AP("P-0001"), "pass")
chk("номера P-0099 в журнале нет — стоп", _AP("P-0099"), "deny")
chk("P-0002 закрыта вчера — стоп", _AP("P-0002"), "deny")
chk("P-0003 закрыта сегодня — уходит", _AP("P-0003"), "pass")
chk("P-0004 закрыта и повторилась — открыта, уходит", _AP("P-0004"), "pass")
chk("P-0005: строка «закрыто» без «найдено» — стоп", _AP("P-0005"), "deny")
chk("номер открытой проблемы внутри чужого слова — стоп", _AP("код" + "P-0001"), "deny")
chk("P-0006: «найдено» без улики (строка руками) — стоп", _AP("P-0006"), "deny")
chk("P-0007: улика текстом, а не указателем — стоп", _AP("P-0007"), "deny")
chk("P-0008: пустое «что» — стоп", _AP("P-0008"), "deny")
_to = lambda chat: {"tool_name": R, "tool_input": {"chat_id": chat, "text": "Виновата, отчёт ушёл без числа. P-0001: причина — число из памяти."}}
chk("отчёт с открытым номером в группу — стоп: отчёт о проблеме идёт хозяину", _to("-1001"), "deny")
chk("отчёт с открытым номером в личку другого разрешённого человека — стоп", _to("555"), "deny")
_env_keep = env; env = {k: v for k, v in env.items() if k != "OWNER_ID"}
chk("OWNER_ID не задан — номер ничего не открывает и в разрешённой личке", _to("555"), "deny")
env = _env_keep
chk("извинение без номера при живом журнале — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Извините, я не успела"}}, "deny")
os.remove(_J); os.makedirs(_J)
chk("вместо журнала папка — стоп, сторож не падает", _AP("P-0001"), "deny")
os.rmdir(_J)
chk("ключ провайдера в тексте — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "ключ " + "sk-" + "abcdefghijklmnopqrstuv"}}, "deny")   # фальшивка склеивается — сканер ядра чист
chk("серверный путь — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "файл /srv/x"}}, "deny")
# a widget is a message too: its code, data and caption are checked like a text
W = "mcp__plugin_mila-telegram_telegram__widget"; WD = "mcp__plugin_mila-telegram_telegram__widget_data"
HTML = "<div>Пульт</div><script>TelegramWidget.ready()</script>"
chk("виджет хозяину, чистый — уходит", {"tool_name": W, "tool_input": {"chat_id": "111", "html": HTML, "chat_data": "{\"n\": 1}", "caption": "Пульт дня"}}, "pass")
chk("виджет чужому чату — стоп", {"tool_name": W, "tool_input": {"chat_id": "999", "html": HTML}}, "deny")
chk("ключ провайдера в коде виджета — стоп", {"tool_name": W, "tool_input": {"chat_id": "111", "html": HTML + "<!-- " + "sk-" + "abcdefghijklmnopqrstuv -->"}}, "deny")
chk("серверный путь в данных виджета — стоп", {"tool_name": W, "tool_input": {"chat_id": "111", "html": HTML, "chat_data": "{\"file\": \"" + "/srv/" + "mila/x\"}"}}, "deny")
chk("ключ провайдера в подписи виджета — стоп (подпись — то, что человек видит в чате)", {"tool_name": W, "tool_input": {"chat_id": "111", "html": HTML, "caption": "ключ " + "sk-" + "abcdefghijklmnopqrstuv"}}, "deny")
chk("подпись виджета чужому: получатель проверяется", {"tool_name": W, "tool_input": {"chat_id": "999", "html": HTML, "caption": "Пульт"}}, "deny")
chk("серверный путь в подписи виджета — стоп", {"tool_name": W, "tool_input": {"chat_id": "111", "html": HTML, "caption": "файлы в " + "/srv/" + "mila/x"}}, "deny")
chk("ключ в новых данных виджета (widget_data) — стоп", {"tool_name": WD, "tool_input": {"chat_id": "111", "message_id": "5", "chat_data": "{\"k\": \"" + "sk-" + "abcdefghijklmnopqrstuv\"}"}}, "deny")
chk("обычные новые данные виджета — уходят", {"tool_name": WD, "tool_input": {"chat_id": "111", "message_id": "5", "chat_data": "{\"n\": 2}"}}, "pass")
chk("другой инструмент — не мешает", {"tool_name": "Bash", "tool_input": {"command": "ls"}}, "pass")
def chk_closed(name, inp):   # fail closed: сторож не смог проверить → exit 2 + deny, сообщение не уходит
    global ok, n; n += 1
    code, dec, out = run(inp); good = code == 2 and dec == "deny"
    ok += good; print(("✅ " if good else "❌ ") + name + ("" if good else f"  (код {code}, решение {dec or 'пропуск'}: {out[:200]})"))
chk_closed("мусор на входе — блок (exit 2), непроверенное не уходит", "не json")
chk_closed("вход — не объект JSON — блок (exit 2)", "[1, 2]")
chk_closed("ошибка внутри сторожа (tool_input — список) — блок (exit 2), не пропуск", {"tool_name": R, "tool_input": ["x"]})
code, dec, out = run({"tool_name": "Bash", "tool_input": {"command": "ls"}}); n += 1; ok += code == 0 and not out.strip()
print(("✅ " if code == 0 and not out.strip() else "❌ ") + "не наш инструмент — exit 0, без решения")
# a forum topic's name is seen by the whole group: checked for keys and chats like a message; no name (list/close) — nothing leaves
TP = "mcp__plugin_mila-telegram_telegram__topic"
chk("тема с ключом в названии — стоп", {"tool_name": TP, "tool_input": {"chat_id": "-1001", "action": "create", "name": "Релиз " + "sk-" + "abcdefghijklmnopqrstuv"}}, "deny")
chk("переименование темы с серверным путём — стоп", {"tool_name": TP, "tool_input": {"chat_id": "-1001", "action": "rename", "thread_id": "7", "name": "логи /srv/x"}}, "deny")
chk("тема в неподключённом чате — стоп", {"tool_name": TP, "tool_input": {"chat_id": "999", "action": "create", "name": "Запуск"}}, "deny")
chk("обычное название темы — уходит", {"tool_name": TP, "tool_input": {"chat_id": "-1001", "action": "create", "name": "Запуск сайта"}}, "pass")
code, dec, out = run({"tool_name": TP, "tool_input": {"chat_id": "-1001", "action": "list"}}); n += 1; ok += code == 0 and not out.strip()
print(("✅ " if code == 0 and not out.strip() else "❌ ") + "topic list (без названия) — exit 0, без решения")
# чаты одного дела (агентство: группа клиента Acme → рабочий чат)
ev = os.path.join(home, ".claude/channels/telegram/inbound"); os.makedirs(ev, exist_ok=True)
with open(os.path.join(ev, "events.jsonl"), "w") as f:
    for cid, title, user in (("-1001", "Agency Work", "anna_ag"), ("-1002", "Acme x Agency", "acme_travel"), ("-1003", "Другой клиент Zina", "zina_c")):
        f.write(json.dumps({"params": {"meta": {"chat_id": cid, "chat_title": title, "user": user}}}) + "\n")
json.dump({"groups": {"-1001": {}, "-1002": {}, "-1003": {}}, "allowFrom": []}, open(os.path.join(home, ".claude/channels/telegram/access.json"), "w"))
T = "Запрос из Acme: @acme_travel просит билеты Ташкент — Стамбул на 20.10, двое."
chk("без списка одного дела: название и @тег группы клиента в Agency Work — стоп (как было)", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": T}}, "deny")
os.makedirs(os.path.join(home, ".claude/hooks"), exist_ok=True)
json.dump([["-1002", "-1001"]], open(os.path.join(home, ".claude/hooks/same-case-chats.json"), "w"))
chk("со списком одного дела (Acme + Agency Work) — уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": T}}, "pass")
chk("третий клиент — по-прежнему чужое дело: стоп", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Как у Zina дела? @zina_c писала"}}, "deny")
chk("и в обратную сторону одного дела: из Agency Work в Acme — уходит", {"tool_name": R, "tool_input": {"chat_id": "-1002", "text": "Agency Work подтвердил: билеты будут к вечеру"}}, "pass")
# города и своё имя клиента — не чужая тайна: чат «Samarkand x Agency» не делает слово «Samarkand» чужим делом
with open(os.path.join(ev, "events.jsonl"), "a") as f:
    f.write(json.dumps({"params": {"meta": {"chat_id": "-1004", "chat_title": "Samarkand x Agency", "user": "sam_t"}}}) + "\n")
    f.write(json.dumps({"params": {"meta": {"chat_id": "-1005", "chat_title": "Lunatour x Agency", "user": "luna_p"}}}) + "\n")
chk("город из названия другого чата («Samarkand») — уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Завтра едем в Samarkand, встреча в 10."}}, "pass")
chk("«Lunatour» из названия другого чата — чужое имя: стоп", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Lunatour просит скидку"}}, "deny")
json.dump(["Lunatour"], open(os.path.join(home, ".claude/hooks/own-brand.json"), "w"))
chk("«Lunatour» в own-brand.json (своё имя клиента) — уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Lunatour просит скидку"}}, "pass")
open(os.path.join(home, ".claude/hooks/own-brand.json"), "w").write("{битый")
chk("own-brand.json битый — имени нет в стоп-списке, стоп как было", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Lunatour просит скидку"}}, "deny")
os.remove(os.path.join(home, ".claude/hooks/own-brand.json"))
# без OWNER_ID адресат проверяется по access.json (allowFrom + группы); без access.json — не проверяется
env.pop("OWNER_ID", None)
json.dump({"groups": {"-1001": {}}, "allowFrom": ["555"]}, open(os.path.join(home, ".claude/channels/telegram/access.json"), "w"))
chk("без OWNER_ID: чужой чат — стоп по access.json", {"tool_name": R, "tool_input": {"chat_id": "999", "text": "привет"}}, "deny")
chk("без OWNER_ID: допущенный из allowFrom — уходит", {"tool_name": R, "tool_input": {"chat_id": "555", "text": "Готово."}}, "pass")
os.remove(os.path.join(home, ".claude/channels/telegram/access.json"))
chk("без OWNER_ID и без access.json — не знаю, кому можно: стоп", {"tool_name": R, "tool_input": {"chat_id": "999", "text": "Готово."}}, "deny")
open(os.path.join(home, ".claude/channels/telegram/access.json"), "w").write("{битый")
chk("без OWNER_ID и битый access.json — стоп, не пропуск", {"tool_name": R, "tool_input": {"chat_id": "555", "text": "Готово."}}, "deny")
os.remove(os.path.join(home, ".claude/channels/telegram/access.json"))
# номер карты собираем в коде (Луна), чтобы в репо не лежал «номер»
import random
def _pan(prefix="8600", L=16):
    d = [int(c) for c in prefix] + [random.randint(0, 9) for _ in range(L - len(prefix) - 1)]
    t = sum((x * 2 - 9 if x * 2 > 9 else x * 2) if i % 2 == 0 else x for i, x in enumerate(reversed(d)))
    return "".join(map(str, d)) + str((10 - t % 10) % 10)
env["OWNER_ID"] = "111"
json.dump({"groups": {"-1001": {}}, "allowFrom": ["555"]}, open(os.path.join(home, ".claude/channels/telegram/access.json"), "w"))
# files: only own files inside the home or temp, never keys or the agent's wiring, no key inside a text file
_w = os.path.join(home, "work"); os.makedirs(os.path.join(_w, "secrets"), exist_ok=True)
open(os.path.join(_w, "report.pdf"), "wb").write(b"%PDF-1.4 fake")
open(os.path.join(_w, "notes.txt"), "w").write("ключ " + "sk" + "-" + "a1b2c3d4e5f6g7h8i9j0k1l2" + "\n")
open(os.path.join(_w, "secrets", "x.env"), "w").write("A=1\n"); open(os.path.join(_w, ".env"), "w").write("A=1\n")
chk("файл из дома — уходит", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Отчёт", "files": [os.path.join(_w, "report.pdf")]}}, "pass")
chk("файл .env — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(_w, ".env")]}}, "deny")
chk("файл из secrets/ — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(_w, "secrets", "x.env")]}}, "deny")
chk("access.json агента — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(home, ".claude/channels/telegram/access.json")]}}, "deny")
chk("файл вне дома (/etc/hosts) — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": ["/etc/hosts"]}}, "deny")
_nav = os.path.join(_w, "shturman", "login"); os.makedirs(_nav, exist_ok=True); open(os.path.join(_nav, "qr.png"), "wb").write(b"\x89PNG\x00")
_ma = os.path.join(home, ".mila" + "-auth"); os.makedirs(_ma, exist_ok=True); open(os.path.join(_ma, "x.bin"), "wb").write(b"\x00")
open(os.path.join(_w, "shturman-shema.png"), "wb").write(b"\x89PNG\x00"); open(os.path.join(_w, "acc.session"), "wb").write(b"\x00"); open(os.path.join(_w, "acc.session-journal"), "wb").write(b"\x00")
chk("код входа Штурмана хозяину — уходит", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Код входа", "files": [os.path.join(_nav, "qr.png")]}}, "pass")
chk("код входа Штурмана в группу — стоп", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Код входа", "files": [os.path.join(_nav, "qr.png")]}}, "deny")
chk("файл из папки входа Милы — стоп, даже хозяину", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(_ma, "x.bin")]}}, "deny")
chk("файл сессии (.session и .session-journal) — стоп, даже хозяину", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(_w, "acc.session")]}}, "deny")
chk("   и журнал сессии", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(_w, "acc.session-journal")]}}, "deny")
chk("картинка с «shturman» в имени, не из папки входа — в группу уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Схема", "files": [os.path.join(_w, "shturman-shema.png")]}}, "pass")
chk("текстовый файл с ключом внутри — стоп",{"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(_w, "notes.txt")]}}, "deny")
os.symlink("/etc/hosts", os.path.join(_w, "link.txt"))
chk("симлинк из дома наружу — стоп (по настоящему пути)", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "вот", "files": [os.path.join(_w, "link.txt")]}}, "deny")
P19 = _pan("4", 19); P = _pan(); PS = " ".join(P[i:i + 4] for i in range(0, 16, 4)); PD = "-".join(P[i:i + 4] for i in range(0, 16, 4))
chk("карта в группу (с пробелами) — стоп", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Новые за сутки: письмо — карта " + PS}}, "deny")
chk("карта в группу (с дефисами, 19 цифр) — стоп", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "карта " + "-".join(P19[i:i + 4] for i in range(0, 19, 4))}}, "deny")
n += 1; code, dec, out = run({"tool_name": R, "tool_input": {"chat_id": "111", "text": "Оплата с карты " + PD + " прошла", "reply_to": 7}})
ti = (json.loads(out)["hookSpecificOutput"].get("updatedInput") or {}) if out.strip() else {}
good = dec == "allow" and ti.get("text") == "Оплата с карты ****" + P[-4:] + " прошла" and ti.get("reply_to") == 7 and P not in out
ok += good; print(("✅ " if good else "❌ ") + "карта хозяину — уходит с маской ****1234, остальные поля целы" + ("" if good else "  " + out[:200]))
bad = P[:-1] + str((int(P[-1]) + 1) % 10)
chk("номер карты в данных виджета хозяину — стоп (маски в виджете нет)", {"tool_name": W, "tool_input": {"chat_id": "111", "html": HTML, "chat_data": "{\"card\": \"" + P + "\"}"}}, "deny")
chk("16 цифр без Луны (номер заказа) — уходит как есть", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "заказ " + bad}}, "pass")
chk("телефон +998 90 123 45 67 и 12 цифр — не карта", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "звоните +998 90 123 45 67, ИНН 123456789012"}}, "pass")
chk("карта + другая причина хозяину — стоп (маска не прячет ошибку)", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "карта " + P + " и файл /srv/x"}}, "deny")
OUR = _pan("9860")
json.dump({"groups": {"-1001": {}}, "allowFrom": ["555"], "cardAllow": [OUR]}, open(os.path.join(home, ".claude/channels/telegram/access.json"), "w"))
chk("CARD-ALLOW: наши реквизиты (access.json cardAllow) в группу — уходят", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Перевод на карту " + " ".join(OUR[i:i + 4] for i in range(0, 16, 4))}}, "pass")
chk("CARD-ALLOW: чужая карта при заданном cardAllow — всё равно стоп", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "карта " + P}}, "deny")
def _lunn(d): return sum((int(c) * 2 - 9 if int(c) > 4 else int(c) * 2) if i % 2 else int(c) for i, c in enumerate(reversed(d))) % 10 == 0
def _s_100(da):                                          # 16 цифр, которые вместе с «100» проходят Луна как карта из 19, — или не проходят
    while True:
        x = _pan("4")
        if _lunn(x + "100") is da: return x
for da in (True, False):
    x = _s_100(da); n += 1; code, dec, out = run({"tool_name": R, "tool_input": {"chat_id": "111", "text": "Карта " + " ".join(x[i:i + 4] for i in range(0, 16, 4)) + " 100 USD"}})
    good = dec == "allow" and (json.loads(out)["hookSpecificOutput"]["updatedInput"]["text"] == "Карта ****" + x[-4:] + " 100 USD")
    ok += good; print(("✅ " if good else "❌ ") + "сумма сразу после номера («… 100 USD»), номер с «100» %s Луна — номер маской, сумма цела" % ("проходит" if da else "не проходит") + ("" if good else "  " + out[:200]))
# подпись к фото (caption) проверяется так же, как текст; маска — в своём поле, текст не смешивается
chk("ключ провайдера в caption — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Готово", "caption": "ключ " + "sk-" + "abcdefghijklmnopqrstuv"}}, "deny")
# пароль, вписанный в команду, без префикса провайдера — сканеры его не видят (разбор утечек через «больше не спрашивать»)
chk("пароль базы в команде — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Запустите: PGPASS" + "WORD=Zx9qLm2w psql -h db"}}, "deny")
chk("пароль ssh в команде — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "sshpass -p 'Qw7rTy' ssh root@host"}}, "deny")
chk("mysql -pПАРОЛЬ — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "mysql -u app -pS3cretPw shop"}}, "deny")
chk("Bearer-токен в заголовке — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "curl -H 'Authorization: Bea" + "rer abcDEF123456ghiJKL' https://x"}}, "deny")
chk("ссылка на переменную, не пароль — пропуск", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "PGPASS" + "WORD=$DB_PASS psql; mysql -u app -p shop"}}, "allow")
chk("серверный путь в caption — стоп", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Альбом", "caption": "файлы в " + "/srv/" + "mila/x"}}, "deny")
n += 1; code, dec, out = run({"tool_name": R, "tool_input": {"chat_id": "111", "text": "Альбом", "caption": "Карта " + PS + " к оплате", "files": ["/tmp/a.png", "/tmp/b.png"]}})
u = json.loads(out)["hookSpecificOutput"].get("updatedInput", {}) if dec == "allow" else {}
good = dec == "allow" and u.get("text") == "Альбом" and u.get("caption") == "Карта ****" + P[-4:] + " к оплате" and u.get("files") == ["/tmp/a.png", "/tmp/b.png"]
ok += good; print(("✅ " if good else "❌ ") + "карта в caption хозяину — маска в caption, текст и файлы как были")
# internal instruction instead of a text for people: stopped outside the owner's chat and the home's internal chats
_HK = os.path.join(home, ".claude", "hooks"); os.makedirs(_HK, exist_ok=True)
for _f in ("internal-chats.json", "leak-guard-exceptions.json"):
    if os.path.exists(os.path.join(_HK, _f)): os.remove(os.path.join(_HK, _f))
_TAG = "M-" + "06" + "50"; _TAG2 = "LEAK-" + "GUARD-" + "10" + "01"
for _t, _what in (("Смотрите canon/LAST-WORD.md, там всё", "ссылка на канон"), ("Шаблон лежит в ~/work/templates", "внутренний путь"),
                  ("КАНОН: отвечать коротко", "«КАНОН»"), ("Так решено, слово владельца", "«слово владельца»"), ("Правило утв. владельцем", "«утв. владельцем»"),
                  ("# Правила из файла ROLE.md\nотвечай коротко", "заголовок о файле"), ("Задача " + _TAG + " закрыта", "метка задачи"), ("Сработал " + _TAG2, "метка из двух слов")):
    chk("утечка в группу (%s) — стоп" % _what, {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": _t}}, "deny")
chk("тот же текст хозяину — уходит (рабочий разговор)", {"tool_name": R, "tool_input": {"chat_id": "111", "text": "Смотрите canon/LAST-WORD.md"}}, "pass")
for _t in ("Сертификат ISO-" + "9001 приложен", "Рейс HY-" + "2025 вылетает в 10:00", "Счёт INV-" + "2026 оплачен", "Тариф UZ-" + "1000 подходит"):   # коды клиентов — не наши метки
    chk("в группу «%s» — уходит (не внутренняя метка)" % _t, {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": _t}}, "pass")
chk("в группу обычный текст с моделью «iPhone 15» и годом «2026» — уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Встреча в 2026 году, снимаем на iPhone 15."}}, "pass")
json.dump(["-1001"], open(os.path.join(_HK, "internal-chats.json"), "w"))
chk("группа — внутренний чат дома: утечки нет, уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Смотрите canon/LAST-WORD.md"}}, "pass")
os.remove(os.path.join(_HK, "internal-chats.json")); json.dump(["-1001"], open(os.path.join(_HK, "leak-guard-exceptions.json"), "w"))
chk("группа в leak-guard-exceptions.json — уходит", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Смотрите canon/LAST-WORD.md"}}, "pass")
open(os.path.join(_HK, "leak-guard-exceptions.json"), "w").write("{битый")
chk("файл исключений битый — исключений нет, стоп", {"tool_name": R, "tool_input": {"chat_id": "-1001", "text": "Смотрите canon/LAST-WORD.md"}}, "deny")
os.remove(os.path.join(_HK, "leak-guard-exceptions.json"))
# buttons: the label, the link and the choice leave the machine too
_KEY = "sk-" + "or-v1-" + "0a1b2c3d" * 6; _BOT = "1234567" + "89:" + "A" * 35; _NO = {"label": "Нет", "choice": "no"}
for _c in ("111", "-1001"):
    for _b, _what in (([[{"label": _KEY, "choice": "a", "style": "success"}, _NO]], "ключ в подписи"), ([[{"label": "Открыть", "url": "https://x.uz/?k=" + _KEY}]], "ключ в ссылке"),
                      ([[{"label": "Да", "choice": _KEY, "style": "success"}, _NO]], "ключ в choice"), ([[{"label": "Да", "choice": "y", "style": "success"}, _NO], [{"label": "Бот", "url": "https://x.uz/?t=" + _BOT}]], "токен бота во втором ряду"),
                      ([[{"label": "Чат", "url": "https://x.uz/?c=-100" + "1234567890"}]], "id чата в ссылке"), ([[{"label": P, "choice": "a", "style": "success"}, _NO]], "номер карты в подписи"), ({"label": _KEY}, "кнопка не списком"), ([_KEY], "строка вместо кнопки")):
        n += 1; code, dec, out = run({"tool_name": R, "tool_input": {"chat_id": _c, "text": "Берём?", "buttons": _b}}); good = dec == "deny" and "кнопк" in out and ("секреты" in out or "id чата" in out or "банковской" in out)
        ok += good; print(("✅ " if good else "❌ ") + "%s (%s) — стоп, причина названа" % (_what, _c) + ("" if good else "  " + str(dec)))
    for _b, _what in (([[{"label": "Да", "choice": "yes", "style": "success"}, {"label": "Нет", "choice": "no", "style": "danger"}]], "да и нет"),
                      ([[{"label": "Оплатить 1 200 000 сум", "url": "https://my.click.uz/services/pay?service_id=1&merchant_id=2&amount=1200000&transaction_param=" + P}]], "оплата с длинным номером заказа"),
                      ([[{"label": "Позвонить +998 90 123-45-67", "url": "https://t.me/mila_gpt_bot?start=vakansii_prodazhi_ru"}]], "телефон и метка"), ([], "пустой список")):
        chk("%s (%s) — уходит" % (_what, _c), {"tool_name": R, "tool_input": {"chat_id": _c, "text": "Берём?", "buttons": _b}}, "pass")
print(f"итог {ok}/{n}"); sys.exit(0 if ok == n else 1)
