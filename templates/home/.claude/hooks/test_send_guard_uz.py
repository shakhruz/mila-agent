#!/usr/bin/env python3
"""test_send_guard_uz.py [папка крюков] — обещания на узбекском и «через два дня». Чт 24.12.2026 10:00. Каждая фраза — три расписания: верный день, чужой день, пусто."""
import sys, os, json, shutil
sys.dont_write_bytecode = True; H = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(__file__)); T = os.path.join(H, "test_next_move.py"); sys.argv = ["x"]
exec(compile(open(T, encoding="utf-8").read().split("# 1. the two lines")[0].replace("__file__", repr(T)), T, "exec"), globals())
def rasp(c): json.dump({"jobs": [{"id": "otchet", "cron": c, "text": "x", "enabled": True, "expires": None}] if c else []}, open(J, "w"))
env["MILA_CRON_NOW"] = "2026-12-24T10:00:00+05:00"; beat()
O = [ # обещания: (фраза, верное расписание, чужое)
 ("Hisobotni ertaga soat 12:30 da yuboraman.", "30 12 * * 5", "30 12 * * 0"), ("Ҳисоботни эртага соат 12:30 да юбораман.", "30 12 * * 5", "30 12 * * 0"),
 ("Hisobotni seshanba kuni soat 12:30 da yuboraman.", "30 12 * * 2", "30 12 * * 0"), ("Ҳисоботни сешанба куни соат 12:30 да юбораман.", "30 12 * * 2", "30 12 * * 0"),
 ("Yakshanba kuni 12:30 da eslataman.", "30 12 * * 0", "30 12 * * 6"), ("Bugun soat 15:00 da qo‘ng‘iroq qilaman.", "0 15 * * 4", "0 15 * * 5"), ("Smetani indinga soat 9:00 da jo'natamiz.", "0 9 * * 6", "0 9 * * 5"),
 ("29-dekabr kuni soat 12 da yuboraman.", "0 12 * * 2", "0 12 * * 3"), ("Hisobotni 29.12 kuni soat 12:30 da yuboraman.", "30 12 * * 2", "30 12 * * 3"), ("Ertaga, soat 12:30 da yuboraman.", "30 12 * * 5", "30 12 * * 0"),
 ("Seshanba kungi uchrashuv haqida ertaga soat 12:30 da yozaman.", "30 12 * * 5", "30 12 * * 2"), ("Keyingi juma kuni soat 9:00 gacha tayyorlayman.", "0 9 1 1 *", "0 9 * * 0"),
 ("Ertaga soat 10:00 da smetani yuboraman, yakshanba kuni soat 12:30 da hisobotni yuboraman.", None, "0 10 * * 5"),
 ("Пришлю отчёт через два дня в 12:30.", "30 12 * * 6", "30 12 * * 0"), ("Пришлю отчёт через неделю в 12:30.", "30 12 * * 4", "30 12 * * 0"), ("Позвоню вам завтра в 12:30.", "30 12 * * 5", "30 12 * * 0"), ("We will send the report tomorrow at 12:30.", "30 12 * * 5", "30 12 * * 0"), ("Мы пришлём отчёт завтра в 12:30.", "30 12 * * 5", "30 12 * * 0")]
N = [ # не обещания: уходят и при пустом расписании
 "Uchrashuv soat 15:00 da, havolani yuboraman.", "Hisobotni tayyor bo'lganda yuboraman.", "Taxminan bir-ikki soatdan keyin yuboraman.", "Ertaga soat 12:30 da uchrashuv bor.", "Ertaga soat 12:30 da yuboring, iltimos.", "Ertaga soat 12:30 da yubormayman.",
 "Narxi 1250 ta uchun 12.50 dollar, hozir yozaman.", "Rahmat, hoziroq javob beraman.", "Yakshanba kuni dam olamiz.", "Mahsulot 24 soat ichida yetkaziladi.", "Эртага соат 12:30 да йиғилиш бор.", "Сайт на узбекском готов: «Biz haqimizda» и «Aloqa».", "Давайте сделаем завтра в 12:30?", "Он позвонит завтра в 12:30."]
bad = 0
def d(t, c): rasp(c); return guard(t, buttons=None, chat="-1002")[0]
for t, v, ch in O:
    r = (d(t, v) if v else None, d(t, ch), d(t, None)); u = r[0] in (False, None) and r[1] and r[2]; bad += not u; print("✅" if u else "❌", t, "" if u else "верный %s · чужой %s · пусто %s" % tuple("—" if x is None else "отказ" if x else "уйдёт" for x in r))
for t in N: x = d(t, None); bad += x; print("❌ лишний отказ:" if x else "✅", t)
shutil.rmtree(home, ignore_errors=True); print("итог %d/%d" % (len(O) + len(N) - bad, len(O) + len(N))); sys.exit(bad > 0)
