#!/usr/bin/env python3
"""bot-send: ключи и токены человеку не уходят — личное, рассылка, кнопки, заявка. Без сети. Usage: python3 test_bot_send_sekrety.py [папка]"""
import json, os, shutil, subprocess, sys, tempfile
from datetime import datetime
D = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, D); import bot_send as B
R = []; TMP = tempfile.mkdtemp(); OUT = []
def T(name, ok, info=""): R.append(bool(ok)); print("✅" if ok else "🔴", name, "" if ok else info)
def api(m, p): OUT.append(p); return {"ok": True, "result": {"message_id": len(OUT)}}
b = B.BotSend("X", TMP, lambda u: True, api=api, now=lambda: datetime(2026, 12, 25, 12, 0, tzinfo=B.TZ), sleep=lambda s: None)
H = "0a1b2c3d" * 8
BAD = {"ключ OpenRouter": "sk-" + "or-v1-" + H, "ключ Anthropic": "sk-" + "ant-api03-Ab1_" + H[:40] + "-xYz", "ключ Stripe": "sk_" + "live_" + H[:24],
       "токен бота": "123456789:" + "AAbbCCddEEffGGhhIIjjKKllMMnnOOppQQr", "токен GitHub": "gh" + "p_" + H[:36], "ключ AWS": "AK" + "IA" + "ABCDEFGH12345678",
       "заголовок": "Authorization: Bearer " + H[:32]}
GOOD = ["Добрый день, ждём вас завтра", "Сайт: https://primer.example/sk-" "remont-kvartir-tashkent", "Каталог https://primer.example/sk-" "stroy-2026-novostrojki-goroda",
        "Встреча 25.12.2026 в 14:00, зал 3", "Заказ 123456789: доставка завтра", "Бронь PK-204, рейс HY-601", "Перевод 1 500 000 сум", "Карта 4111 1111 1111 1111"]
try:
    for n, v in BAD.items():
        OUT.clear(); r = b.send("555", "Вот: " + v); T("текст, " + n, not OUT and not r["ok"] and v not in str(r), str(OUT)[:80])
        OUT.clear(); r = b.send("555", "Вход", [[{"label": "Открыть", "url": "https://primer.example/?k=" + v.replace(" ", "%20").replace(":", "%3A")}]]); T("ссылка кнопки, " + n, not OUT and not r["ok"], str(OUT)[:80])
        OUT.clear(); r = b.preview(["555", "556"], "Новость " + v); T("рассылка, " + n, "error" in r and r["n"] == 0 and v not in str(r), str(r)[:80])
    OUT.clear(); r = b.send("555", "Оплата", [[{"label": "4111 1111 1111 1111", "url": "https://primer.example/"}]]); T("карта в подписи кнопки", not OUT and not r["ok"])
    j = open(b.journal).read(); T("в журнале отказ есть, самих ключей нет", "не отправляю" in j and not any(v in j for v in BAD.values()))
    for g in GOOD:
        OUT.clear(); r = b.send("555", g); T("уходит: " + g[:45], r["ok"] and len(OUT) == 1, str(r))
        T("рассылка: " + g[:45], b.preview(["555"], g).get("n") == 1)
    OUT.clear(); r = b.send("555", "Оплата", [[{"label": "Оплатить", "url": "https://pay.example/4111111111111111"}]]); T("длинный номер в ссылке оплаты уходит", r["ok"])
    def zayavka(text, *more):
        w = tempfile.mkdtemp(dir=TMP)
        e = {"HOME": w, "MILA_WORK": w, "PATH": os.environ["PATH"]}
        q = subprocess.run([sys.executable, os.path.join(D, "request_send.py"), "personal", "--operator", "oper", "--to", "555", "--card", "c", "--choice", "send_ok", "--text", text, *more], capture_output=True, text=True, env=e)
        f = os.path.join(w, "outbox", "bot-send"); return q, os.listdir(f) if os.path.isdir(f) else []
    K = BAD["ключ OpenRouter"]
    q, f = zayavka("Ключ " + K); T("заявка с ключом не пишется, ключа в ответе нет", q.returncode and not f and K not in q.stdout + q.stderr and "ключ" in q.stderr, q.stderr[-200:])
    q, f = zayavka("Вход", "--buttons", json.dumps([[{"label": "Открыть", "url": "https://primer.example/?k=" + K}]])); T("заявка с ключом в кнопке не пишется", q.returncode and not f, q.stdout)
    q, f = zayavka("Добрый день"); T("обычная заявка пишется", q.returncode == 0 and len(f) == 1, q.stderr[-200:])
    q, f = zayavka("Вход", "--buttons", "{не json"); T("кривые кнопки: прежний отказ", q.returncode and "не JSON" in q.stderr and not f, q.stderr[-200:])
finally: shutil.rmtree(TMP)
print("итог %d/%d" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
