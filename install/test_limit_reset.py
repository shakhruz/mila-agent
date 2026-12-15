"""limit_watch: время сброса из текста лимита модели «resets Dec 2, 2am (TZ)» (с запятой) и дата в «лимит до …».
Без сети и без настоящих транскриптов: одна синтетическая строка лимита во временной папке.
Usage: python3 install/test_limit_reset.py"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timezone, timedelta
H = os.path.dirname(os.path.abspath(__file__))
s = importlib.util.spec_from_file_location("limit_watch", os.path.join(H, "limit_watch.py"))
lw = importlib.util.module_from_spec(s); s.loader.exec_module(lw)
TZ = "Asia/Tashkent"; T5 = timezone(timedelta(hours=5))
ok = bad = 0


def chk(name, cond, extra=""):
    global ok, bad
    if cond:
        ok += 1; print("✅", name)
    else:
        bad += 1; print("❌", name, "|", extra)


hit = datetime(2026, 11, 27, 12, 53, tzinfo=T5).timestamp()
want = datetime(2026, 12, 2, 2, 0, tzinfo=T5).timestamp()
for text in ("You've hit your Fable limit · resets Dec 2, 2am (Asia/Tashkent). Switch to another model",
             "You've hit your limit · resets December 2, 2am (Asia/Tashkent)",
             "You've hit your limit · resets Dec 2, 2:00am (Asia/Tashkent)"):
    r, tz = lw.parse_reset_text(text, hit)
    chk("с запятой: «%s» → 02.12 02:00" % text.split("resets ")[1][:22], r == want and tz == TZ, (r, tz))
r, _ = lw.parse_reset_text("You've hit your weekly limit · resets Sep 2 at 10am (Asia/Tashkent)", hit)
chk("прежняя форма «Sep 2 at 10am» — как была (год следующий)", r == datetime(2027, 9, 2, 10, 0, tzinfo=T5).timestamp(), r)
r, _ = lw.parse_reset_text("You've hit your session limit · resets 2:10pm (Asia/Tashkent)", hit)
chk("только время — сегодня 14:10", r == datetime(2026, 11, 27, 14, 10, tzinfo=T5).timestamp(), r)
r, _ = lw.parse_reset_text("resets Dex 2, 2am (Asia/Tashkent)", hit)
chk("не разобрали — None, не выдумываем", r is None, r)


def hold_with(text, now, settings=None):
    d = tempfile.mkdtemp(); p = os.path.join(d, "projects", "x"); os.makedirs(p)
    if settings is not None:
        open(os.path.join(d, "settings.json"), "w").write(settings if isinstance(settings, str) else json.dumps(settings))
    row = {"type": "assistant", "timestamp": datetime.fromtimestamp(hit, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
           "isApiErrorMessage": True, "error": "rate_limit",
           "message": {"model": "<synthetic>", "content": [{"type": "text", "text": text}]}}
    open(os.path.join(p, "s.jsonl"), "w").write(json.dumps(row) + "\n")
    pidf = os.path.join(d, "session.pid"); open(pidf, "w").write("7"); os.utime(pidf, (hit - 600, hit - 600))
    real = lw.time.time
    try:
        lw.time.time = lambda: now
        return lw.hold(d, pidf, {})
    finally:
        lw.time.time = real


now = hit + 1800
h = hold_with("You've hit your Fable limit · resets Dec 2, 2am (Asia/Tashkent)", now)
chk("без resetsAt лимит модели всё равно держит (время из текста)", h[0] is True and h[1] == want, h)
chk("сброс не сегодня — «лимит до 02.12 02:00», с датой", h[2] == "лимит до 02.12 02:00", h[2])
h = hold_with("You've hit your session limit · resets 2:10pm (Asia/Tashkent)", now)
chk("сброс сегодня — «лимит до 14:10», без даты", h[0] is True and h[2] == "лимит до 14:10", h)
# лимит одной модели, а дом уже переведён на другую — входящие не держим (случай: сторож модели перевёл на Opus, кормилец держал до сброса Fable)
FABLE = "You've hit your Fable limit · resets Dec 2, 2am (Asia/Tashkent)"
h = hold_with(FABLE, now, {"model": "claude-opus-5-5"})
chk("лимит Fable, в settings.json — claude-opus-5-5 → не держу, причина названа", h[0] is False and h[1] is None and h[2] == "лимит модели fable, дом работает на claude-opus-5-5 — отпускаю", h)
for m in ("claude-fable-5-2", "fable", "Fable[1m]", "claude-FABLE-5-2"):
    h = hold_with(FABLE, now, {"model": m})
    chk("лимит Fable, дом на той же модели (%s) → держу" % m, h[0] is True and h[1] == want, h)
for imya, st in (("модель в настройках не задана", {"env": {}}), ("поле model не строка", {"model": 5}), ("settings.json битый", "{бит"), ("settings.json нет", None), ("model пустая", {"model": "  "})):
    h = hold_with(FABLE, now, st)
    chk("лимит Fable, %s — какая модель сейчас, не знаю → держу, как прежде" % imya, h[0] is True, h)
for m in ("default", "best", "opusplan", "auto", "my-router", "opus-or-fable"):
    h = hold_with(FABLE, now, {"model": m})
    chk("лимит Fable, в настройках псевдоним «%s» — какая модель работает, неизвестно → держу" % m, h[0] is True, h)
for m in ("sonnet[1m]", "claude-haiku-5-5", "OPUS"):
    h = hold_with(FABLE, now, {"model": m})
    chk("лимит Fable, дом на другой названной модели (%s) → отпускаю" % m, h[0] is False, h)
h1 = hold_with(FABLE, now, {"model": "mythos"}); h2 = hold_with(FABLE.replace("Fable", "Mythos"), now, {"model": "claude-fable-5-2"}); h3 = hold_with(FABLE.replace("Fable", "Mythos"), now, {"model": "claude-opus-5-5"})
chk("Fable и Mythos — одна модель: лимит Fable держит дом на mythos, лимит Mythos — дом на claude-fable-5-2; дом на Opus при лимите Mythos — отпускаю", h1[0] is True and h2[0] is True and h3[0] is False, (h1, h2, h3))
chk("лимит модели с незнакомым именем («Foo limit») при доме на Opus — не знаю, чей он → держу", hold_with(FABLE.replace("Fable", "Foo"), now, {"model": "claude-opus-5-5"})[0] is True)
for text in ("You've hit your session limit · resets 2:10pm (Asia/Tashkent)", "You've hit your weekly limit · resets Dec 2, 2am (Asia/Tashkent)", "You've hit your limit · resets Dec 2, 2am (Asia/Tashkent)"):
    h = hold_with(text, now, {"model": "claude-opus-5-5"})
    chk("лимит ВСЕЙ подписки («%s») при любой модели → держу" % text.split(" · ")[0][14:], h[0] is True, h)
chk("чей лимит: Fable → fable, Opus 5 → opus 5; session, weekly, без имени, не лимит — пусто", [lw.limit_model(x) for x in ("You've hit your Fable limit · resets 2am", "You've reached your Opus 5 limit. Run /usage-credits", "You've hit your session limit", "You've hit your weekly limit", "You've hit your limit", "привет", None)] == ["fable", "opus 5", "", "", "", "", ""])
# «Тихо: последнее входящее в …» — вчерашнее входящее идёт с датой, сегодняшнее — только временем
def ts(d, h, m): return datetime(2026, 3, d, h, m, tzinfo=T5).timestamp()      # a fixed day far from any run of this test: «now» must come from the argument
def tiho(li, now): return lw.message_silent({"last_inbound": li, "unanswered_min": 95}, TZ, now)[0][1]
chk("тихо: входящее сегодня — «в 08:45», без даты", "входящее в 08:45 без ответа 95 мин" in tiho(ts(11, 8, 45), ts(11, 10, 20)), tiho(ts(11, 8, 45), ts(11, 10, 20)))
chk("тихо: входящее вчера вечером — с датой «10.03 23:40»", "входящее в 10.03 23:40 без ответа" in tiho(ts(10, 23, 40), ts(11, 1, 15)), tiho(ts(10, 23, 40), ts(11, 1, 15)))
chk("тихо: день по поясу хозяина, не UTC (00:30 и 02:00 одного дня в Ташкенте)", "входящее в 00:30 без ответа" in tiho(ts(11, 0, 30), ts(11, 2, 0)))
chk("тихо: без now берётся текущее время — давнее входящее с датой", "входящее в 10.03 23:40" in lw.message_silent({"last_inbound": ts(10, 23, 40), "unanswered_min": 5}, TZ)[0][1])
print(f"итог {ok}/{ok + bad}")
sys.exit(1 if bad else 0)
