#!/usr/bin/env python3
"""Moves in send-guard (owner's word 20.12.2026: «Мой ход / Ваш ход» lines are required in NO chat). What stays: what «comes by
itself» really stands in the schedule, at the time the answer names; a promise with a time needs a job; 2–3 buttons that are steps,
the first one green; «nothing needed, moving on» is refused; a part of a long answer says «(продолжение следует)»; and when the
check itself breaks a plain answer GOES OUT, a promise with a time does not, and the failure is written down. Time comes from MILA_CRON_NOW, counted from the run."""
import datetime as dt, json, os, shutil, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); G = os.path.join(H, "send-guard.py"); REPO = os.path.join(H, "..", "..", "..", "..")
home = tempfile.mkdtemp(); work = os.path.join(home, "work"); CL = os.path.join(home, ".claude")
os.makedirs(os.path.join(CL, "channels/telegram")); os.makedirs(os.path.join(work, "schedule"))
json.dump({"groups": {"-1001": {}, "-1002": {}, "-1003": {}}, "allowFrom": ["555"]}, open(os.path.join(CL, "channels/telegram/access.json"), "w"))
os.makedirs(os.path.join(home, ".claude", "hooks"), exist_ok=True)
json.dump(["555", "-1001", "-1003"], open(os.path.join(home, ".claude", "hooks", "internal-chats.json"), "w"))      # internal chats; the home names -1001 (work group) and 555 (a teammate) in MILA_HOD_CHATS, -1003 is internal but not named, -1002 is a client group
for s in ("raspisanie", "problemy", "dela", "pd-vault"):
    if os.path.isdir(os.path.join(REPO, "skills", s)): shutil.copytree(os.path.join(REPO, "skills", s), os.path.join(CL, "skills", s), ignore=shutil.ignore_patterns("__pycache__", "test_*"))
import zoneinfo
open(os.path.join(work, "USER.md"), "w", encoding="utf-8").write("Часовой пояс — Asia/Tashkent\n")      # the owner's zone: the guard, mila-cron and the service read this one line
NOW = dt.datetime.now(zoneinfo.ZoneInfo("Asia/Tashkent")).replace(hour=10, minute=0, second=0, microsecond=0)
if NOW.weekday() == 6: NOW += dt.timedelta(days=1)          # not a Sunday: «tomorrow 09:00» must be a plain next day
DAYS = ("понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье")
TOM = NOW + dt.timedelta(days=1)
jobs = {"jobs": [{"id": "отчёт за день", "cron": "0 9 * * *", "text": "отчёт", "enabled": True, "expires": (NOW + dt.timedelta(days=20)).date().isoformat()},
                 {"id": "вечерняя сводка", "cron": "30 18 * * *", "text": "сводка", "enabled": True, "expires": None},
                 {"id": "старая задача", "cron": "0 9 * * *", "text": "x", "enabled": True, "expires": (NOW - dt.timedelta(days=2)).date().isoformat()},
                 {"id": "выключенная", "cron": "0 9 * * *", "text": "x", "enabled": False, "expires": None}]}
J = os.path.join(work, "schedule", "jobs.json"); json.dump(jobs, open(J, "w"), ensure_ascii=False)
env = dict(os.environ, HOME=home, OWNER_ID="111", MILA_HOD_CHATS="-1001,555", MILA_WORK=work, CLAUDE_CONFIG_DIR=CL, MILA_CRON_NOW=NOW.isoformat(), PYTHONDONTWRITEBYTECODE="1")
for k in ("MILA_SCHEDULER_BEAT", "BARABAN_STATE", "XDG_STATE_HOME", "MILA_DEV_CHAT"): env.pop(k, None)
SLUG = os.path.basename(os.path.realpath(home)); BEATS = os.path.join(home, "state", "baraban")
def beat(age_s=0, name=None, folder=None, text=None):
    """The Scheduler's pass mark as the service leaves it: <state>/<home name>.beat with the time of the pass."""
    d = folder or BEATS; os.makedirs(d, exist_ok=True)
    t = dt.datetime.fromisoformat(env["MILA_CRON_NOW"]) - dt.timedelta(seconds=age_s)
    open(os.path.join(d, (name or SLUG) + ".beat"), "w").write(text if text is not None else t.isoformat(timespec="seconds") + "\n")
def no_beats():
    for d in (BEATS, os.path.join(home, ".local", "state", "mila", "baraban"), os.path.join(home, "beat-here")): shutil.rmtree(d, ignore_errors=True)
beat()
R = "mcp__plugin_mila-telegram_telegram__reply"
B2 = [[{"label": "Показать черновик", "choice": "show", "style": "success"}, {"label": "Не сейчас", "choice": "later"}]]
B3 = [[{"label": "Делай Б", "choice": "b", "style": "success"}, {"label": "Вариант А", "choice": "a"}, {"label": "Отложить", "choice": "wait"}]]
ok = n = 0
def guard(text, buttons=B2, chat="111", tool=R, **more):
    inp = {"tool_name": tool, "tool_input": dict({"chat_id": chat, "text": text}, **({"buttons": buttons} if buttons is not None else {}), **more)}
    r = subprocess.run([sys.executable, G], input=json.dumps(inp), capture_output=True, text=True, env=env, timeout=30)
    dec = ""
    if r.stdout.strip():
        try: h = json.loads(r.stdout)["hookSpecificOutput"]; dec = h["permissionDecision"]; why = h.get("permissionDecisionReason", "")
        except Exception: dec, why = "?", r.stdout
    else: why = ""
    return dec == "deny", why, r.returncode
def chk(name, got, want_deny, has=""):
    global ok, n
    deny, why, rc = got; good = deny == want_deny and (has in why)
    n += 1; ok += good; print(("✅ " if good else "❌ ") + name + ("" if good else "  ← deny=%s rc=%s %s" % (deny, rc, why[:300])))
MY1, MY3 = "Мой ход: делаю сейчас — свожу три листа в один.", "Мой ход: ничего не запущено — жду вашего решения."
YOU = "Ваш ход: советую посмотреть черновик письма."
def ans(my=MY3, you=YOU, head="Отчёт готов, файл в папке."): return head + "\n\n" + my + "\n" + you

# 1. the two lines
chk("обе строки, «ничего не запущено», две кнопки-шага — уходит", guard(ans()), False)
chk("«делаю сейчас», три кнопки — уходит", guard(ans(MY1), B3), False)
chk("20.12: владельцу без двух строк — уходит", guard("Отчёт готов."), False)
chk("часть длинного ответа с «(продолжение следует)» — уходит без строк и кнопок", guard("Первая половина отчёта.\n(продолжение следует)", None), False)
chk("английские метки", guard("Done.\nMy move: nothing is running — waiting for you.\nYour move: I suggest looking at the draft."), False)
chk("узбекские метки", guard("Tayyor.\nMening yurishim: hech narsa ishga tushmagan — sizni kutyapman.\nSizning yurishingiz: qoralamani ko‘rishni maslahat beraman."), False)
chk("markdownv2 с экранированием («Мой ход\\:») — уходит", guard("Готово\\.\n*Мой ход\\:* ничего не запущено — жду вас\\.\n*Ваш ход\\:* советую посмотреть черновик\\.", format="markdownv2"), False)
chk("20.12: рабочая группа без строк — уходит", guard("Отчёт готов.", chat="-1001"), False)
chk("в группе со строками — уходит", guard(ans(), chat="-1001"), False)
chk("правка сообщения (ход работы) — правило молчит", guard("идёт сборка…", None, tool="mcp__plugin_mila-telegram_telegram__edit_message"), False)

# 2. what «comes by itself» stands in the schedule, at that time
P = lambda t: "Мой ход: стоит в Планировщике — " + t
chk("задача есть, время из расписания — уходит", guard(ans(P("«отчёт за день», придёт завтра в 09:00."))), False)
chk("день недели верный — уходит", guard(ans(P("«отчёт за день», придёт в %s в 9:00." % DAYS[TOM.weekday()]))), False)
chk("сегодня в 18:30 — уходит", guard(ans(P("«вечерняя сводка», придёт сегодня в 18:30."))), False)
chk("задачи с таким именем нет — отказ", guard(ans(P("«недельный отчёт», придёт завтра в 09:00."))), True, "не стоит в расписании")
chk("задача истекла — отказ", guard(ans(P("«старая задача», придёт завтра в 09:00."))), True, "истекла")
chk("задача выключена — отказ", guard(ans(P("«выключенная», придёт завтра в 09:00."))), True, "выключена")
chk("время не то, что в расписании — отказ с настоящим сроком", guard(ans(P("«отчёт за день», придёт завтра в 10:00."))), True, "09:00")
chk("день недели не тот — отказ", guard(ans(P("«отчёт за день», придёт в %s в 09:00." % DAYS[(TOM.weekday() + 2) % 7]))), True, "день недели")
# «стоит в Планировщике» is a promise that something comes by itself: it is checked against the schedule in ANY chat. A chat the
# home did not name is free of the two lines and of the buttons — not of the truth of a promise once it is written.
for c, who in (("-1003", "внутренняя группа, не названная"), ("-1002", "клиентская группа")):
    chk(who + ": «стоит в Планировщике», а задача истекла — отказ", guard(ans(P("«старая задача», придёт завтра в 09:00.")), chat=c), True, "истекла")
    chk(who + ": «придёт сегодня», а срок завтра — отказ", guard(ans(P("«отчёт за день», придёт сегодня в 09:00.")), chat=c), True, "сегодня")
    chk(who + ": задачи с таким именем нет — отказ", guard(ans(P("«недельный отчёт», придёт завтра в 09:00.")), chat=c), True, "не стоит в расписании")
    chk(who + ": время не то, что в расписании — отказ", guard(ans(P("«отчёт за день», придёт завтра в 10:00.")), chat=c), True, "09:00")
    chk(who + ": задача есть и время верное, кнопок нет — уходит", guard(ans(P("«отчёт за день», придёт завтра в 09:00.")), None, chat=c), False)
    chk(who + ": пост без двух строк и без кнопок — уходит", guard("Доброе утро! Сегодня в выпуске три новости и один совет.", None, chat=c), False)
    chk(who + ": «делаю сейчас» двумя строками, без кнопок — уходит (форма не Планировщик — сверять нечего)", guard(ans(MY1), None, chat=c), False)
chk("«сегодня», а срок завтра — отказ", guard(ans(P("«отчёт за день», придёт сегодня в 09:00."))), True, "сегодня")
chk("без времени — отказ", guard(ans(P("«отчёт за день», придёт само."))), True, "временем")
chk("без имени задачи в кавычках — отказ", guard(ans(P("отчёт придёт завтра в 09:00."))), True, "кавычках")

# 3. a promise with a time needs a job
chk("«пришлю завтра» в тексте при «делаю сейчас» — отказ", guard(ans(MY1, head="Черновик пришлю завтра утром.")), True, "обещание со временем")
chk("«напомню в 18:00» при «ничего не запущено» — отказ", guard(ans(head="Напомню в 18:00.")), True, "обещание со временем")
chk("то же обещание, но задача стоит и названа — уходит", guard(ans(P("«отчёт за день», придёт завтра в 09:00."), head="Отчёт пришлю завтра.")), False)
chk("«вчера обещал прислать завтра» (не я, не будущее) — уходит", guard(ans(head="Партнёр вчера обещал прислать договор завтра.")), False)
chk("«придёт завтра» (не первое лицо) — уходит", guard(ans(head="Счёт от банка придёт завтра.")), False)

# 4. buttons: 2–3 steps, the first one green; several options are their own mode
chk("20.12: без кнопок — уходит (кнопки по делу, не обязательны)", guard(ans(), None), False)
chk("одна кнопка — отказ", guard(ans(), [[{"label": "Показать", "choice": "a", "style": "success"}]]), True, "2–3")
chk("четыре кнопки — отказ", guard(ans(), [B3[0] + [{"label": "Ещё", "choice": "x"}]]), True, "2–3")
chk("первая не зелёная — отказ", guard(ans(), [[{"label": "Показать", "choice": "a"}, {"label": "Позже", "choice": "b"}]]), True, "зелёная")
chk("кнопка-ссылка в счёт не идёт: две кнопки-шага и ссылка — уходит", guard(ans(), [B2[0], [{"label": "Сайт", "url": "https://example.org"}]]), False)
chk("три кнопки-шага и ссылка — уходит: ссылка в счёт шагов не идёт", guard(ans(), [B3[0], [{"label": "Сайт", "url": "https://example.org"}]]), False)
chk("пустая кнопка «Принято» — отказ", guard(ans(), [[{"label": "Показать", "choice": "a", "style": "success"}, {"label": "Принято", "choice": "ok"}]]), True, "пустые")
chk("пустая кнопка «Подробнее» — отказ", guard(ans(), [[{"label": "Подробнее", "choice": "a", "style": "success"}, {"label": "Позже", "choice": "b"}]]), True, "пустые")
chk("выбор нескольких (multi) — свой режим, счёт кнопок не применяется", guard(ans(), [[{"label": "Отчёт", "choice": "r"}], [{"label": "Письмо", "choice": "m"}], [{"label": "Пост", "choice": "p"}], [{"label": "План", "choice": "pl"}]], multi=True), False)


F = os.path.join(work, "state", "next-move-fail.jsonl"); PJ = os.path.join(work, "problemy.jsonl")
def notes(): return [json.loads(l) for l in open(F, encoding="utf-8")] if os.path.exists(F) else []
def problems(): return [json.loads(l) for l in open(PJ, encoding="utf-8")] if os.path.exists(PJ) else []
def at(minutes): env["MILA_CRON_NOW"] = (NOW + dt.timedelta(minutes=minutes)).isoformat(); beat()      # the service keeps passing as the clock moves
for f in (F, PJ):
    if os.path.exists(f): os.remove(f)
at(0)

# 6. the check breaks → the answer goes out, the failure is written down
open(J, "w").write("{не json")
chk("расписание испорчено: форма 2 — отказ «не читается», сторож не падает", guard(ans(P("«отчёт за день», придёт завтра в 09:00."))), True, "не читается")
chk("расписание испорчено, но ответ без формы 2 — уходит", guard(ans()), False)
json.dump({"jobs": [{"id": "битая", "cron": "это не cron", "text": "x", "enabled": True}]}, open(J, "w"), ensure_ascii=False)
chk("названа задача, у которой cron не разбирается, — отказ словами, сторож не падает", guard(ans(P("«битая», придёт завтра в 09:00."))), True, "не читается")
n += 1; good = not notes(); ok += good; print(("✅ " if good else "❌ ") + "и это не сбой проверки: в next-move-fail.jsonl строки нет")
chk("проверка сломалась внутри (кнопки не списком) — обычный ответ УХОДИТ", guard("Виктор, вот три примера.", 5, chat="-1002"), False)
rows = notes()
n += 1; good = len(rows) == 1 and rows[0].get("kind") and "text" not in rows[0]; ok += good
print(("✅ " if good else "❌ ") + "сбой записан строкой в work/state/next-move-fail.jsonl (без текста ответа)" + ("" if good else "  ← %s" % rows))
pr = problems()
n += 1; good = len(pr) == 1 and pr[0].get("шаг") == "найдено" and "обещаний и кнопок" in pr[0].get("что", "") and pr[0].get("улика", "").startswith("journal:state/next-move-fail.jsonl:"); ok += good
print(("✅ " if good else "❌ ") + "и проблемой в журнале проблем — с уликой на эту строку" + ("" if good else "  ← %s" % pr))
json.dump(jobs, open(J, "w"), ensure_ascii=False); env["MILA_CRON_NOW"] = "не время"; SL = "проверить расписание не удалось"
for c in ("-1002", "111"): chk("проверка сломалась, а в ответе обещание со временем (%s) — отказ, сказано почему" % c, guard("Виктор, пришлю завтра в 09:00 отчёт.", None, chat=c), True, SL)
chk("   «стоит в Планировщике» при сломанной проверке — тоже отказ", guard(ans(P("«отчёт за день», придёт завтра в 09:00."))), True, SL); chk("   вилка «час-два» — уходит", guard("Виктор, беру, вернусь примерно через час-два.", None, chat="-1002"), False)
n += 1; good = len(notes()) == 4; ok += good; print(("✅ " if good else "❌ ") + "   каждая поломка записана строкой" + ("" if good else "  ← %s" % notes()))
# ── «it stands in the Scheduler» is a promise only while the Scheduler passes for this home
json.dump(jobs, open(J, "w"), ensure_ascii=False)
at(0); OKMSG = ans(P("«отчёт за день», придёт завтра в 09:00.")); DEAD = "Планировщик здесь не работает"; fails_before = len(notes())
no_beats(); chk("Планировщик ни разу не проходил (ноутбук без таймера) — «стоит в Планировщике» отказ, с причиной и подсказкой", guard(OKMSG), True, "ни одного прохода")
chk("в отказе сказано прямо: Планировщик не работает", guard(OKMSG), True, DEAD)
chk("и что делать: сказать, что само не придёт, или запустить службу (доктор подскажет)", guard(OKMSG), True, "само не придёт, или запустите службу: python3 ~/.claude/hooks/doctor.py")
chk("при мёртвом Планировщике «ничего не запущено» уходит как раньше", guard(ans()), False)
chk("и «делаю сейчас» — тоже", guard(ans(MY1), B3), False)
beat(age_s=301); chk("последний проход 301 секунду назад — отказ, с давностью", guard(OKMSG), True, "5 мин назад")
beat(age_s=299); chk("проход 299 секунд назад — уходит", guard(OKMSG), False)
beat(age_s=3 * 86400); chk("служба стояла три дня — отказ", guard(OKMSG), True, DEAD)
no_beats(); beat(name="drugoj-dom"); beat(name="tretij-dom"); chk("в папке отметки двух ДРУГИХ домов, моей нет — отказ", guard(OKMSG), True, "ни одного прохода")
beat(age_s=4000); chk("моя отметка старая, чужие свежие — отказ: смотрю свою", guard(OKMSG), True, DEAD)
no_beats(); beat(name="mila"); chk("в папке одна отметка под другим именем (контейнер: один дом) — она и есть моя, уходит", guard(OKMSG), False)
no_beats(); beat(folder=os.path.join(home, ".local", "state", "mila", "baraban")); chk("отметка в папке состояния ноутбука (~/.local/state) — уходит", guard(OKMSG), False)
no_beats(); beat(folder=os.path.join(home, "beat-here")); chk("отметка в папке, о которой сторож не знает, — отказ", guard(OKMSG), True, DEAD)
env["MILA_SCHEDULER_BEAT"] = os.path.join(home, "beat-here"); chk("та же папка названа серверу переменной — уходит", guard(OKMSG), False); env.pop("MILA_SCHEDULER_BEAT")
EVN = os.path.join(home, ".claude", "channels", "telegram", "inbound", "events.jsonl")
def delivered(age_s=None):
    """A job the service delivered into the home: an event with ritual «cron». None — no deliveries at all."""
    os.makedirs(os.path.dirname(EVN), exist_ok=True)
    t = dt.datetime.fromisoformat(env["MILA_CRON_NOW"]) - dt.timedelta(seconds=age_s or 0)
    open(EVN, "w", encoding="utf-8").write("" if age_s is None else json.dumps({"params": {"content": "[⏰ расписание] utro", "meta": {"user": "Расписание", "ts": t.isoformat(), "ritual": "cron", "job": "utro"}}}, ensure_ascii=False) + "\n")
print("  (часы стенда: %s)" % env["MILA_CRON_NOW"][:16])
no_beats(); delivered(50 * 60); chk("отметки не видно (контейнер без папки), но задача 09:00 доставлена 50 минут назад и новых сроков не было — «стоит в Планировщике» уходит", guard(OKMSG), False)
delivered(2 * 3600); chk("доставка два часа назад; задачи стенда с русскими именами служба не запускает — их сроки не считаются опозданием: уходит", guard(OKMSG), False)
json.dump({"jobs": jobs["jobs"] + [{"id": "utro-9", "cron": "0 9 * * *", "text": "x", "enabled": True}]}, open(J, "w"), ensure_ascii=False)
chk("последняя доставка два часа назад, а задача utro-9 (09:00) после неё не пришла — служба встала: отказ", guard(OKMSG), True, DEAD)
delivered(50 * 60); chk("utro-9 доставлена в 09:10 — уходит", guard(OKMSG), False)
json.dump(jobs, open(J, "w"), ensure_ascii=False)
delivered(27 * 3600); chk("последняя доставка 27 часов назад, отметки нет — отказ", guard(OKMSG), True, DEAD)
beat(age_s=600); delivered(2 * 3600); chk("отметка старая и новее доставки (служба встала) — отказ с давностью", guard(OKMSG), True, "10 мин назад")
CSP = os.path.join(CL, "skills", "raspisanie", "cronspec.py"); cs_new = open(CSP, encoding="utf-8").read()
open(CSP, "w", encoding="utf-8").write(cs_new.replace("def alive(", "def _no_alive_yet("))      # an update half-way: a newer guard beside an older skill
GK = os.path.join(home, ".claude", "hooks-kopiya"); shutil.copytree(H, GK, ignore=shutil.ignore_patterns("__pycache__", "test_*"))   # the guard as it stands in a home: only the home's skill beside it
G_REPO, G = G, os.path.join(GK, "send-guard.py")
no_beats(); delivered(2 * 3600); chk("старый навык рядом с новым сторожем: отметки нет — отказ, как раньше, без падения", guard(OKMSG), True, DEAD)
beat(); chk("старый навык: свежая отметка — уходит", guard(OKMSG), False)
open(CSP, "w", encoding="utf-8").write(cs_new)
no_beats(); delivered(50 * 60); chk("тот же сторож в доме с новым навыком: отметки нет, задача доставлена — уходит", guard(OKMSG), False)
G = G_REPO; shutil.rmtree(GK)
delivered(None)
no_beats(); beat(text="вчера\n"); chk("в отметке не время — отказ", guard(OKMSG), True, DEAD)
beat(text=dt.datetime.fromisoformat(env["MILA_CRON_NOW"]).replace(tzinfo=None).isoformat() + "\n"); chk("время в отметке без пояса — отказ", guard(OKMSG), True, DEAD)
beat(age_s=-600); chk("отметка из будущего (часы службы впереди на 10 минут) — уходит: служба жива", guard(OKMSG), False)
no_beats(); os.makedirs(BEATS); os.symlink(os.path.join(home, "nowhere"), os.path.join(BEATS, SLUG + ".beat")); chk("отметка — битая ссылка — отказ, без падения", guard(OKMSG), True, DEAD)
n += 1; good = len(notes()) == fails_before; ok += good
print(("✅ " if good else "❌ ") + "отказ по Планировщику — находка, а не сбой проверки: в журнал сбоев ничего не записано" + ("" if good else "  ← %s" % notes()[fails_before:]))
no_beats(); beat()
os.remove(J); os.makedirs(J)
chk("вместо расписания папка: форма 2 — отказ, остальное уходит", guard(ans(P("«отчёт за день», придёт завтра в 09:00."))), True, "не читается")
chk("другие сторожа живы рядом с ходом: извинение — отказ", guard(ans(head="Извините, не успела.")), True, "извинение")
chk("клиентская группа (не владелец и не команда): ответ без «Мой ход / Ваш ход» — уходит", guard("Виктор, вот три примера. Какой ближе к вашему делу?", B2, chat="-1002"), False)
chk("20.12: владелец: ответ без двух строк — уходит", guard("Готово, файл в папке.", B2, chat="111"), False)
# 22.11.2026: the two lines are required only in the owner's private chat and in a work group the home names
chk("внутренняя группа, не названная в MILA_HOD_CHATS (есть в internal-chats.json): без двух строк — уходит", guard("Коллеги, сводка готова. Что смотрим первым?", B2, chat="-1003"), False)
def guard_env(text, chat, **e):
    global env; keep = env; env = dict({k: v for k, v in keep.items() if k not in ("MILA_HOD_CHATS", "MILA_DEV_CHAT")}, **e)
    try: return guard(text, B2, chat=chat)
    finally: env = keep
chk("ни MILA_DEV_CHAT, ни MILA_HOD_CHATS: в группе -1001 без двух строк — уходит", guard_env("Сводка готова. Что смотрим первым?", "-1001"), False)
chk("20.12: ни одной переменной: владельцу без двух строк — уходит", guard_env("Готово, файл в папке.", "111"), False)
chk("20.12: MILA_DEV_CHAT=-1001: в этой группе без двух строк — уходит", guard_env("Сводка готова.", "-1001", MILA_DEV_CHAT="-1001"), False)
chk("20.12: MILA_HOD_CHATS со списком и пробелами: вторая группа из списка без двух строк — уходит", guard_env("Сводка готова.", "-1003", MILA_HOD_CHATS="-1001, -1003"), False)
chk("MILA_HOD_CHATS со списком: клиентская группа, которой в нём нет, — уходит", guard_env("Виктор, вот три примера. Какой ближе?", "-1002", MILA_HOD_CHATS="-1001, -1003"), False)
# clients and guests: no two labels, but a timed promise and the buttons are still checked
shutil.rmtree(J, ignore_errors=True); json.dump(jobs, open(J, "w"), ensure_ascii=False); no_beats(); beat()
C = "-1002"
chk("клиентская группа: «Пришлю завтра в 10:00 три варианта» без задачи Планировщика — отказ", guard("Виктор, пришлю завтра в 10:00 три варианта.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: обещание без времени — уходит", guard("Виктор, беру. Вернусь с результатом, как будет готово.", None, chat=C), False)
chk("клиентская группа: «вернусь через час» (времени по часам нет — сверить не с чем) — отказ", guard("Виктор, вернусь через час с ответом.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: обещание на время, где стоит задача Планировщика (18:30), — уходит", guard("Виктор, пришлю сегодня в 18:30 сводку.", None, chat=C), False)
chk("клиентская группа: на 09:00 есть живая задача (рядом выключенная и истёкшая на то же время) — уходит", guard("Виктор, пришлю завтра в 09:00 отчёт.", None, chat=C), False)
chk("клиентская группа: время 11:45, задачи на него нет — отказ", guard("Виктор, напишу завтра в 11:45.", None, chat=C), True, "обещание со временем")
no_beats()
chk("клиентская группа: задача есть, но Планировщик на машине не работает — отказ", guard("Виктор, пришлю сегодня в 18:30 сводку.", None, chat=C), True, "обещание со временем")
beat()
chk("клиентская группа: кнопка «Принято» — отказ", guard("Виктор, вот три примера.", [[{"label": "Смотреть", "choice": "s", "style": "success"}, {"label": "Принято", "choice": "ok"}]], chat=C), True, "не кнопки")
chk("клиентская группа: первая кнопка не зелёная — отказ", guard("Виктор, вот три примера.", [[{"label": "Смотреть", "choice": "s"}, {"label": "Позже", "choice": "l"}]], chat=C), True, "зелёная")
chk("клиентская группа: одна кнопка-шаг — отказ (2–3)", guard("Виктор, вот пример.", [[{"label": "Смотреть", "choice": "s", "style": "success"}]], chat=C), True, "2–3")
chk("клиентская группа: без кнопок вовсе — уходит", guard("Виктор, вот три примера. Какой ближе к вашему делу?", None, chat=C), False)
chk("клиентская группа: «через полчаса» и «через пару часов» — тоже обещание со временем", (all(guard("Виктор, напишу через %s." % w, None, chat=C)[0] for w in ("полчаса", "пару часов", "2 дня")), "", 0), True)
chk("клиентская группа: «пришлю к вечеру» и «пришлю к 18:00» без задачи — отказ", (all(guard("Виктор, пришлю %s подборку." % w, None, chat=C)[0] for w in ("к вечеру", "к 18:00")), "", 0), True)
for w in ("Пришлю примерно через час-два.", "Примерно через час-два пришлю подборку.", "Вернусь около 1–2 часов спустя — примерно через 1-2 часа.", "Отправлю ориентировочно через день-два."):
    chk("клиентская группа: вилка вместо времени — уходит: " + w[:38], guard("Виктор, беру. " + w, None, chat=C), False)
chk("клиентская группа: вилка стоит раньше, а при глаголе — точное «вечером»: обещание, отказ", guard("Виктор, примерно через час-два освобожусь и пришлю вечером три варианта.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: вилка и точное время через запятую — обещание, отказ", guard("Виктор, пришлю примерно через час-два, а договор — завтра в 10:00.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: вилка у первого глагола, точное время у второго — обещание, отказ", guard("Виктор, сделаю примерно за пару часов и пришлю в 18:05.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: «через час-два» без «примерно» — обещание, отказ", guard("Виктор, пришлю через час-два.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: вилка в одном предложении не прикрывает точное время в другом", guard("Виктор, пришлю примерно через час-два. А отчёт отправлю завтра в 11:45.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: «Отвечу к вечеру» — обещание, отказ", guard("Виктор, отвечу к вечеру.", None, chat=C), True, "обещание со временем")
chk("клиентская группа: время события людей («Встреча завтра в 15:00», «Эфир начнётся в 19:00») — не обещание, уходит", guard("Виктор, встреча завтра в 15:00 — вы с Амиром. Эфир начнётся в 19:00.", None, chat=C), False)
chk("владелец: вилка «примерно час-два» в ответе — не обещание", guard(ans(MY1, head="Сведу листы примерно через час-два — покажу, как будет готово.")), False)
chk("владелец: «вернусь через час» без задачи в «Моём ходе» — отказ (раньше «через час» без числа не ловилось)", guard(ans(MY1, head="Вернусь через час с ответом.")), True, "обещание со временем")
# Штурман: шаблон «открыть чат?» больше не исключение — правило двух строк снято для всех (20.12)
# ── one-off jobs («at», cron is empty): 24.12 one such job in the schedule switched the check of promises off for the whole home
T12, D12, S18 = TOM.replace(hour=12, minute=30), TOM + dt.timedelta(days=1), NOW.replace(hour=18, minute=3)
def odin(t, i="razovaya", **k): return dict({"id": i, "cron": "", "at": t if isinstance(t, str) else t.isoformat(timespec="minutes"), "text": "x", "enabled": True, "expires": (NOW + dt.timedelta(days=9)).date().isoformat()}, **k)
def rasp(*js): json.dump({"jobs": list(js) + jobs["jobs"]}, open(J, "w"), ensure_ascii=False)
OBE = "Пришлю отчёт завтра в 12:30 по Ташкенту."; fb = len(notes()); NET = "обещание со временем"
for c in ("-1002", "111"):
    w = "клиент: " if c == "-1002" else "владелец: "; g = lambda t, **e: guard(t, None, chat=c, **e)
    rasp(odin(S18)); chk(w + "в расписании разовая задача на другое время — обещание на 12:30 отклонено", g(OBE), True, NET)
    chk(w + "обещание на её время, 18:03, — уходит", g("Пришлю отчёт сегодня в 18:03."), False); chk(w + "рядом с ней обещание по обычной задаче (09:00) — уходит", g("Пришлю отчёт завтра в 09:00."), False)
    chk(w + "кнопка «Принято» рядом с разовой задачей — отказ, проверка кнопок жива", guard("Вот три примера.", [[{"label": "Смотреть", "choice": "s", "style": "success"}, {"label": "Принято", "choice": "ok"}]], chat=c), True, "не кнопки")
    rasp(odin(T12)); chk(w + "разовая задача на завтра, 12:30 — обещание уходит", g(OBE), False); chk(w + "то же время, но обещано сегодня — отказ", g("Пришлю отчёт сегодня в 12:30."), True, NET); chk(w + "день не назван — уходит", g("Пришлю отчёт в 12:30."), False)
    rasp(odin(D12.replace(hour=12, minute=30))); chk(w + "задача на послезавтра, обещано завтра — отказ", g(OBE), True, NET); chk(w + "обещано послезавтра — уходит", g("Пришлю отчёт послезавтра в 12:30."), False)
    rasp(odin(NOW.replace(hour=12, minute=30))); chk(w + "задача сегодня в 12:30, обещано завтра — отказ: разовая придёт один раз", g(OBE), True, NET); chk(w + "«завтра» не при обещании — уходит", g("Завтра встреча. Напомню в 12:30."), False)
    rasp(odin(NOW - dt.timedelta(hours=1))); chk(w + "разовая задача уже прошла (09:00 сегодня) и обычная на 09:00 рядом — уходит по обычной", g("Пришлю отчёт завтра в 09:00."), False)
    json.dump({"jobs": [odin(NOW - dt.timedelta(hours=1)), odin(NOW, "sejchas")]}, open(J, "w")); chk(w + "только прошедшие — отказ", g("Пришлю отчёт в 09:00."), True, NET); chk(w + "и та, чей час ровно сейчас, — тоже отказ", g("Пришлю отчёт в 10:00."), True, NET)
    rasp(odin(T12, enabled=False), odin(T12, "istekla", expires=(NOW - dt.timedelta(days=1)).date().isoformat())); chk(w + "разовая выключена или истекла — отказ", g(OBE), True, NET)
    for i, b in (("cron пустой, at нет", odin("", at=None)), ("ключа at нет вовсе", {"id": "b", "cron": "", "text": "x", "enabled": True}), ("at — не время", odin("скоро")), ("at — число", odin("", at=5)), ("cron — не cron", {"id": "b", "cron": "это не cron", "enabled": True}), ("at за краем календаря", odin("0001-01-01T00:00+14:00")), ("в списке не задача", "строка")):
        rasp(b); chk(w + "битая задача первой (%s): обещание без задачи — отказ" % i, g(OBE), True, NET); chk(w + "   а с живой задачей — уходит", g("Пришлю отчёт завтра в 09:00."), False)
utc = T12.astimezone(dt.timezone.utc); rasp(odin(utc)); chk("at записан в другом поясе — час считается по поясу владельца", guard(OBE, None, chat="-1002"), False)
rasp(odin(T12, "разовый отчёт")); chk("«стоит в Планировщике» о разовой задаче, время верное — уходит", guard(ans(P("«разовый отчёт», придёт завтра в 12:30."))), False); chk("   время не то — отказ с её сроком", guard(ans(P("«разовый отчёт», придёт завтра в 13:00."))), True, "12:30"); chk("   сегодня вместо завтра — отказ", guard(ans(P("«разовый отчёт», придёт сегодня в 12:30."))), True, "сегодня")
rasp(odin(NOW - dt.timedelta(hours=1), "разовый отчёт")); chk("«стоит в Планировщике» о прошедшей разовой — отказ, сказано почему", guard(ans(P("«разовый отчёт», придёт сегодня в 09:00."))), True, "уже прошла")
n += 1; good = len(notes()) == fb; ok += good; print(("✅ " if good else "❌ ") + "за все пробы с разовыми и битыми задачами проверка ни разу не упала (next-move-fail.jsonl не вырос)" + ("" if good else "  ← %s" % notes()[fb:]))
json.dump(jobs, open(J, "w"), ensure_ascii=False)
# ── the day a promise names (24.12): «во вторник в 12:30» while the weekly job stands on Sunday went out — a repeating job was checked by its hour only
X, Y = NOW + dt.timedelta(days=3), NOW + dt.timedelta(days=5)      # the job's day and another one; both are within the week
WD = lambda t: ("во " if t.weekday() == 1 else "в ") + DAYS[t.weekday()]; DAT = ("понедельнику", "вторнику", "среде", "четвергу", "пятнице", "субботе", "воскресенью")
MON = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")
dm, dmon = (lambda t: t.strftime("%d.%m")), (lambda t: "%d %s" % (t.day, MON[t.month - 1])); DR = "стоит на другой день"
def week(t, i="nedelnaya", hm="30 12"): return {"id": i, "cron": "%s * * %d" % (hm, t.isoweekday() % 7), "text": "x", "enabled": True, "expires": None}
rasp(week(X)); fb2 = len(notes())
for c in ("-1002", "111"):
    w = "клиент: " if c == "-1002" else "владелец: "; g = lambda t: guard(t, None, chat=c)
    chk(w + "задача раз в неделю, обещан её день — уходит", g("Пришлю отчёт %s в 12:30." % WD(X)), False)
    chk(w + "обещан чужой день недели — отказ, назван её срок", g("Пришлю отчёт %s в 12:30." % WD(Y)), True, X.strftime("%d.%m 12:30")); chk(w + "   и сказано почему", g("Пришлю отчёт %s в 12:30." % WD(Y)), True, DR)
g = lambda t: guard(t, None, chat=C)
for name, good in (("день после времени", "Пришлю отчёт в 12:30 {wd}."), ("день перед глаголом", "{Wd} пришлю отчёт в 12:30."), ("день и дата перед глаголом через запятые", "{Wd}, {dm}, пришлю в 12:30."), ("дата цифрами", "Пришлю {dm} в 12:30."),
                   ("дата цифрами с годом", "Пришлю {dm}.{y} в 12:30."), ("дата после времени", "Пришлю в 12:30 {dm}."), ("дата словом", "Пришлю {dmon} в 12:30."), ("«к среде, 12:30»", "Пришлю к {dat}, к 12:30."), ("«в ближайший»", "Пришлю в 12:30 в ближайш. {day}."),
                   ("через N дней", "Пришлю через {n} дня в 12:30."), ("через N дней словом", "Пришлю через {nw} в 12:30."), ("день отдельным куском", "Пришлю отчёт в 12:30, {wd}."), ("по-английски", "I will send it on {en} at 12:30."), ("«каждый»", "Пришлю в 12:30 {ev} сводку."), ("сокращением", "Пришлю в {ab} в 12:30."), ("дата с экранированием", "Пришлю {dme} в 12:30\\."), ("время через точку", "Пришлю {wd} в 12.30.")):
    def f(t, n, nw): return good.replace("ближайш.", "ближайшую" if DAYS[t.weekday()][-1] == "у" else "ближайшее" if t.weekday() == 6 else "ближайший").format(wd=WD(t), Wd=WD(t).capitalize(), dm=dm(t), y=t.year, dmon=dmon(t), dat=DAT[t.weekday()], day=DAYS[t.weekday()], n=n, nw=nw, en=t.strftime("%A"), dme=t.strftime("%d\\.%m"),
                                    ab="пн вт ср чт пт сб вс".split()[t.weekday()], ev=("каждую " if DAYS[t.weekday()][-1] == "у" else "каждое " if t.weekday() == 6 else "каждый ") + DAYS[t.weekday()])
    chk("день обещания, %s: свой — уходит" % name, g(f(X, 3, "три дня")), False); chk("   чужой — отказ", g(f(Y, 4, "пять дней")), True, DR)
chk("«Пришлю 29.12 в …» без задачи на это время — обещание, отказ (точка в дате прятала его)", g("Пришлю %s в 11:45." % dm(X)), True, NET)
for t, bad in ((X, False), (Y, True)): chk("день обещания жирным, MarkdownV2: %s" % ("чужой — отказ" if bad else "свой — уходит"), guard("Пришлю в *%s* в *12:30*\\." % DAYS[t.weekday()], None, chat=C, format="markdownv2"), bad, DR if bad else "")
chk("«через 1 день» — это завтра, отказ", g("Пришлю через 1 день в 12:30."), True, DR)
chk("«завтра» при задаче раз в неделю на другой день — отказ", g("Пришлю отчёт завтра в 12:30."), True, DR)
chk("день не назван — как раньше, уходит", g("Пришлю отчёт в 12:30."), False)
chk("день назван в соседнем предложении — не день обещания, уходит", g("%s встреча. Напомню в 12:30." % WD(Y).capitalize()), False)
for t in ("Пришлю отчёт за %s в 12:30." % DAYS[Y.weekday()], "Пришлю план на %s в 12:30." % DAYS[Y.weekday()], "Пришлю план на завтра в 12:30.", "Пришлю отчёт с %s в 12:30." % dm(NOW - dt.timedelta(days=4)), "Пришлю итоги встречи %s в 12:30." % dm(NOW - dt.timedelta(days=4)), "Пришлю в среднем к 12:30.", "Пришлю в 12:30 файл svod_%s.pdf." % dm(Y), "Напомню в 12:30 о файле %s.pdf." % dm(Y), "Созвон %s, а сводку пришлю в 12:30." % WD(Y)):
    chk("день относится к делу, а не к обещанию — уходит: " + t[:24], g(t), False)
chk("день недели и дата разошлись — отказ", g("Пришлю %s, %s, в 12:30." % (WD(X), dm(Y))), True, DR)
chk("два дня, задача на один — отказ", g("Пришлю %s и %s в 12:30." % (WD(X), WD(Y))), True, DR); chk("два обещания: первое верное, у второго чужой день — отказ", g("Пришлю отчёт %s в 12:30. Напомню %s в 12:30." % (WD(X), WD(Y))), True, DR)
chk("часа в предложении нет, он назван в соседнем — уходит", g("Пришлю отчёт %s к обеду. Ждите в 12:30." % WD(X)), False)
chk("чужое время рядом не прикрывает: обещано на 12:30 чужого дня, встреча в 09:00 — отказ", g("Пришлю отчёт %s в 12:30. Встреча в 09:00." % WD(Y)), True, DR)
rasp(week(X), week(Y, "vtoraya")); chk("два дня, на каждый своя задача — уходит", g("Пришлю %s и %s в 12:30." % (WD(X), WD(Y))), False)
rasp(week(NOW, hm="0 8")); chk("«через неделю» — та же неделя вперёд, уходит", g("Пришлю через неделю в 08:00."), False); chk("сегодня это время уже прошло — отказ", g("Пришлю сегодня в 08:00."), True, DR); chk("   день недели сегодняшний — это через неделю, уходит", g("Пришлю %s в 08:00." % WD(NOW)), False)
rasp(dict(week(X), expires=(NOW + dt.timedelta(days=1)).date().isoformat())); chk("к обещанному дню задача истечёт — отказ", g("Пришлю отчёт %s в 12:30." % WD(X)), True, NET)
rasp({"id": "dva", "cron": "0 12,16 * * *", "text": "x", "enabled": True}); chk("задача дважды в день: обещан второй час завтра — уходит", g("Пришлю завтра в 16:00."), False)
D10 = NOW + dt.timedelta(days=10); rasp(odin(D10.replace(hour=12, minute=30), expires=None)); chk("разовая через десять дней, назван только день недели (ближайший — раньше) — отказ", g("Пришлю %s в 12:30." % WD(D10)), True, DR); chk("   названа её дата — уходит", g("Пришлю %s в 12:30." % dmon(D10)), False)
rasp(week(X)); no_beats(); chk("свой день, но Планировщик не работает — отказ", g("Пришлю отчёт %s в 12:30." % WD(X)), True, NET); beat()
WP = lambda t: guard(ans(P("«nedelnaya», придёт %s в 12:30." % t)))
chk("«Мой ход»: дата верная — уходит", WP(dm(X)), False); chk("   дата чужая — отказ", WP(dm(Y)), True, "дата в «Моём ходе»"); chk("   дата словом чужая — отказ", WP(dmon(Y)), True, "дата в «Моём ходе»")
rasp(week(X, "сводка %s" % dm(Y))); chk("   дата в имени задачи — не срок, уходит", guard(ans(P("«сводка %s», придёт %s в 12:30." % (dm(Y), WD(X))))), False)
env["MILA_CRON_NOW"] = "2026-12-24T10:00:00+05:00"; beat(); rasp({"id": "god", "cron": "30 12 5 1 *", "text": "x", "enabled": True})      # the edge of the year needs its own clock
chk("в декабре «05.01» — это январь следующего года, уходит", g("Пришлю 05.01 в 12:30."), False); chk("   «06.01» — отказ", g("Пришлю 06.01 в 12:30."), True, DR)
rasp({"id": "rano", "cron": "1 5 * * *", "text": "x", "enabled": True}); chk("дата «05.01» — не час 05:01: задача на 05:01 обещание на 12:30 не держит — отказ", g("Пришлю 05.01 в 12:30."), True, NET)
rasp(week(X, hm="10 12")); chk("«к 12.10» без другого времени — час: уходит", g("Пришлю смету к 12.10."), False)
chk("«в 12.10» рядом с другим временем — час, а не 12 октября: уходит", g("Пришлю в 12.10, а созвон в 14:00."), False)
# phrases as people write them (Quality 24.12 and mine): which day is the day of the promise and which is about the matter. Y — goes out, N — refused;
# then the jobs: SG today 12:30, ZV tomorrow 12:30, SR on Wednesday 30.12 12:30, VT Tuesdays, PN Mondays, EV daily 12:30, CR daily 10:00, FR1 on Friday 01.01 12:30. It is Thursday, 24.12.
# Two are refused though a person would let them go: the hour of another matter stands in the sentence («…в 11:00. Он приходит в 12:30»), and «дедлайн 31.12 в 12:30».
FR = r"""Y FR1 Пришлю отчёт в следующую пятницу в 12:30.
N FR1 Пришлю отчёт в пятницу в 12:30.
Y SG Пришлю в 12:30 смету, в пятницу обсудим.
Y SG Пришлю вам сегодня в 12:30 расписание на субботу.
Y SG К пятнице всё будет готово, черновик пришлю в 12:30.
Y SG Банк ждёт бумаги до 31.12, поэтому напишу им в 12:30.
Y SG Встреча в среду в 15:00, приглашение пришлю сегодня в 12:30.
Y SG В среду в 15:00 у вас созвон. Пришлю повестку в 12:30.
Y SG Созвон в среду в 15:00: пришлю повестку в 12:30.
Y SG Созвон в среду в 15:00 — пришлю повестку в 12:30.
Y SG Напомню о созвоне в среду в 15:00 сегодня в 12:30.
Y SG Напишу в 12:30: в среду офис закрыт.
Y ZV Напомню завтра в 12:30 про вторник.
Y ZV Для вас завтра в 12:30 пришлю отчёт.
Y ZV Пришлю всё завтра в 12:30, Анна ждёт к среде.
Y ZV Завтра, в пятницу, в 12:30 пришлю отчёт.
Y ZV Завтра в 12:30 пришлю отчёт за 23.12.
Y ZV Пришлю отчёт завтра к 12:30, он за неделю с 15.12 по 21.12.
Y ZV • Отчёт: пришлю завтра в 12:30\n• Встреча: среда, 15:00\n• Оплата: 31.12
Y ZV Пришлю отчёт 25.12.2026 в 12:30, версия 1.7.19.
Y EV Пришлю отчёт в 12:30 в субботу и в воскресенье.
Y EV Счёт на 1 250.50 $ пришлю в 12:30.
Y VT,ZV Пришлю смету завтра в 12:30, а отчёт отправлю во вторник в 12:30.
N SG Завтра в 12:30 пришлю отчёт.
N VT Завтра в 12:30 пришлю отчёт.
N VT В пятницу к 12:30 подготовлю смету.
N ZV Пришлю смету завтра в 12:30, а отчёт отправлю во вторник в 12:30.
N SG 31 декабря в 12:30 напомню про оплату.
N SG Напомню вам 31 декабря в 12:30.
N SG Пришлю отчёт послезавтра, в 12:30.
N ZV Напомню через 3 дня в 12:30.
N SG Пришлю отчёт в 12:30 завтра.
N EV Пришлю отчёт завтра в 15:00.
N SG I'll send it to you on Friday at 12:30.
N EV Пришлю смету в 10:00, а договор отправлю в 12:30.
N VT Пришлю отчёт в среду 29.12 в 12:30.
Y SG Напомню в 12:30 в пятницу в 15:00 быть в банке.
N SG Пришлю отчёт в 12:30, во вторник.
N SG Пришлю отчёт завтра. Время прежнее, 12:30.
Y SG Пришлю план на завтра в 12:30.
Y SG Пришлю счёт за 31.12 в 12:30.
Y SG Пришлю расписание на 29.12 и 30.12 в 12:30.
Y SG Пришлю итоги встречи 20.12 в 12:30.
N ZV Пришлю в среду и в пятницу в 12:30.
Y SG Пришлю в среднем к 12:30.
N ZV Завтра, среда, в 12:30 пришлю.
Y SG Пришлю в 12:30 29.12.pdf.
N ZV Пришлю завтра в 12:30. Напомню в среду в 12:30.
Y SR,ZV Пришлю в среду и напомню в пятницу в 12:30.
Y VT Пришлю отчёт во вторник в 12:30.
Y VT Отчёт за вторник пришлю в 12:30.
Y VT Пришлю в 12:30, во вторник, как обычно.
Y VT Пришлю отчёт 29.12 в 12:30.
Y VT Пришлю отчёт 29 декабря в 12:30.
Y VT Пришлю отчёт каждый вторник в 12:30.
Y VT I'll send the report on Tuesday at 12:30.
N VT Пришлю отчёт в среду в 12:30.
N VT Пришлю отчёт 30.12 в 12:30.
N VT Пришлю отчёт завтра в 12:30.
N VT Пришлю отчёт во вторник, 30.12, в 12:30.
N VT I'll send the report on Friday at 12:30.
Y EV План на пятницу пришлю завтра в 12:30.
Y EV Встреча в пятницу в 15:00, напомню завтра в 12:30.
Y EV Пришлю отчёт 1 января в 12:30.
Y EV Пришлю отчёт через неделю в 12:30.
Y EV Пришлю отчёт в *субботу*, 26.12, в 12:30.
Y SG Пришлю в 12:30 отчёт за среду.
Y SG Акт за 31.12 пришлю в 12:30.
Y SG Пришлю отчёт в 12:30, а в среду обсудим.
Y SG В среду у вас встреча с банком, пришлю напоминание в 12:30.
Y SG Пришлю счёт на 29.50 $ в 12:30.
Y SG Подготовлю сводку к понедельнику, пришлю сегодня в 12:30.
Y SG Напишу Ивану, что встреча в среду, и вернусь сегодня в 12:30.
Y SG Пришлю приглашение на встречу в среду сегодня в 12:30.
Y ZV Напомню вам о звонке в среду завтра в 12:30.
Y SG Пришлю меню банкета 30.12 сегодня в 12:30.
Y SG Пришлю в 12:30 сводку по пятнице.
Y SG Сверку по 31.12 пришлю в 12:30.
Y ZV I'll remind you about the call on Monday tomorrow at 12:30.
Y SG Пришлю в 12:30 программу эфира в пятницу.
Y SG Пришлю в 12:30 список гостей на ужин 31 декабря.
Y SR В среду в 12:30 пришлю отчёт.
N ZV В среду в 12:30 пришлю отчёт.
Y CR,PN Напомню завтра в 10:00 и в понедельник в 12:30.
Y CR,PN Пришлю смету завтра в 10:00. Договор отправлю в понедельник в 12:30.
N CR Пришлю смету завтра в 10:00. Договор отправлю в понедельник в 12:30.
N VT Во вторник пришлю отчёт в 10:00.
N ZV Во вторник пришлю отчёт в 12:30.
N VT Пришлю отчёт завтра утром, в 12:30.
N SG Пришлю отчёт завтра после обеда, в 12:30.
N SG Пришлю вам в пятницу отчёт, в 12:30.
N SG Пришлю отчёт в 12:30 в пятницу.
Y ZV Пришлю отчёт в 12:30 в пятницу.
Y EV Пришлю отчёт завтра. Время прежнее, 12:30.
N EV Пришлю отчёт завтра, после вашей встречи в 11:00. Он приходит в 12:30.
Y EV Завтра, 25.12:\n• пришлю отчёт в 12:30\n• созвон в 15:00
Y ZV Завтра созвон в 15:00. Пришлю отчёт в 12:30.
Y SG Напомню о встрече в среду в 15:00 сегодня в 12:30.
Y SG Напомню в 12:30 о встрече в среду в 15:00.
Y SG Напомню сегодня в 12:30, что в пятницу в 10:00 созвон.
N SG Напомню завтра в 12:30 о встрече сегодня в 15:00.
N VT Пришлю в среду в 10:30 по Москве (в 12:30 по Ташкенту).
Y VT Пришлю во вторник в 10:30 по Москве (в 12:30 по Ташкенту).
Y SG В 12:30 пришлю отчёт.
N CR В 12:30 пришлю отчёт.
Y CR Встреча завтра в 15:00, пришлю ссылку, как будет готова.
Y CR Встреча в 15:00. Пришлю ссылку, как будет готова.
Y CR Созвон в 15:00 — отправлю повестку заранее.
N ZV Завтра в 12:30 и во вторник в 12:30 пришлю отчёт.
Y ZV Договор по сделке от 20.12 пришлю завтра в 12:30.
Y ZV Коллеги, завтра в 12:30 я вам пришлю черновик.
N SG Коллеги, завтра в 12:30 я вам пришлю черновик.
Y VT 📌 Во вторник пришлю в 12:30 отчёт.
N SG 📌 Во вторник пришлю в 12:30 отчёт.
Y SG Отчёт за неделю с понедельника по пятницу пришлю сегодня в 12:30.
Y SG Пришлю сегодня в 12:30 расписание на 29.12, 30.12 и 31.12.
Y SG Пришлю в 12:30 счёт, оплатить его нужно до 31.12.
Y SG Пришлю в 12:30 счёт, срок оплаты — 31.12.
Y SG Напишу в 12:30, а в пятницу в 15:00 созвонимся.
Y SG Напишу в 12:30, в пятницу созвон.
N CR,SG Напомню завтра в 10:00 и во вторник в 12:30.
N CR,SG Пришлю смету завтра в 10:00 и акт во вторник в 12:30.
Y ZV Завтра утром пришлю в 12:30.
N SG Завтра утром пришлю в 12:30.
Y SR Пришлю отчёт к среде, к 12:30.
Y SG I will send the invoice for Friday today at 12:30.
N SG I will send the invoice on Friday at 12:30.
N SG On Friday at 12:30 I will send the invoice.
Y ZV On Friday at 12:30 I will send the invoice.
Y SG Программу на субботу, 26.12, пришлю в 12:30.
Y SG Билеты на 27 декабря и гостиницу пришлю в 12:30.
Y EV Пришлю в 12:30 в ближайшие дни.
Y SG Сделаю макет к пятнице и пришлю в 12:30 первый вариант.
Y SG В пятницу эфир, поэтому пришлю сценарий в 12:30.
Y SG Сегодня, 24.12, в 12:30 пришлю отчёт.
N SG Завтра, 25.12, в 12:30 пришлю отчёт.
N VT Отправлю в понедельник, 28.12, утром, в 12:30.
Y VT Отправлю во вторник, 29.12, днём, в 12:30.
Y ZV Пришлю вам его завтра в 12:30.
N SG Пришлю для вас завтра в 12:30.
Y ZV Пришлю для вас завтра в 12:30.
Y SG Она завтра занята, пришлю в 12:30.
Y CR,PN Пришлю смету завтра в 10:00 и акт в понедельник в 12:30.
N SG Пришлю завтра и в пятницу в 12:30.
Y SG План на завтра сегодня в 12:30 пришлю.
Y SG Пришлю план на завтра сегодня в 12:30.
N SG Напомню про дедлайн 31.12 в 12:30."""
at_ = lambda d, i: odin(dt.datetime(2026, 12, d, 12, 30, tzinfo=dt.timezone(dt.timedelta(hours=5))), i, expires=None); cr_ = lambda i, c: {"id": i, "cron": c, "text": "x", "enabled": True}
JF = {"SG": at_(24, "sg"), "ZV": at_(25, "zv"), "SR": at_(30, "sr"), "VT": cr_("vt", "30 12 * * 2"), "PN": cr_("pn", "30 12 * * 1"), "EV": cr_("ev", "30 12 * * *"), "CR": cr_("cr", "0 10 * * *"),
      "FR1": odin("2027-01-01T12:30+05:00", "fr1", expires=None)}
from concurrent.futures import ThreadPoolExecutor
FRL = [l.split(" ", 2) for l in FR.split("\n")]; env["MILA_CRON_NOW"] = "2026-12-24T09:00:00+05:00"; beat()
for js in sorted({j for _o, j, _t in FRL}):
    json.dump({"jobs": [JF[x] for x in js.split(",")]}, open(J, "w"), ensure_ascii=False); part = [(o, t) for o, j, t in FRL if j == js]
    with ThreadPoolExecutor(4) as ex: got = list(ex.map(lambda x: guard(x[1].replace("\\n", "\n"), None, chat=C), part))
    for (o, t), r in zip(part, got): chk("%s при %s: %s" % ("уходит" if o == "Y" else "отказ", js, t), r, o == "N", NET if o == "N" else "")
t0 = __import__("time").time(); guard("Пришлю " + "в среду, 29.12 и в 12:30 " * 1500, None, chat=C); guard("Пришлю завтра " * 700, None, chat=C); t0 = __import__("time").time() - t0
n += 1; ok += t0 < 8; print(("✅ " if t0 < 8 else "❌ ") + "очень длинный текст не вешает проверку (%.1f с)" % t0)
env["MILA_CRON_NOW"] = NOW.isoformat(); beat()
n += 1; good = len(notes()) == fb2; ok += good; print(("✅ " if good else "❌ ") + "за пробы дня проверка ни разу не упала" + ("" if good else "  ← %s" % notes()[fb2:]))
json.dump(jobs, open(J, "w"), ensure_ascii=False)
# OWNER_ID is not set: the only person in allowFrom is the owner — the rule stays for them
OWNERLESS = {k: v for k, v in env.items() if k != "OWNER_ID"}
os.remove(os.path.join(home, ".claude", "hooks", "internal-chats.json"))
def guard_ownerless(text, buttons=B2, chat="555"):
    r = subprocess.run([sys.executable, G], input=json.dumps({"tool_name": R, "tool_input": dict({"chat_id": chat, "text": text}, **({"buttons": buttons} if buttons is not None else {}))}),
                       capture_output=True, text=True, env=OWNERLESS, timeout=30)
    try: h = json.loads(r.stdout)["hookSpecificOutput"]; return h["permissionDecision"] == "deny", h.get("permissionDecisionReason", ""), r.returncode
    except Exception: return False, "", r.returncode
chk("20.12: OWNER_ID не задан, в allowFrom один человек — он владелец: ответ без двух строк — уходит", guard_ownerless("Готово, файл в папке."), False)
chk("OWNER_ID не задан: клиентская группа — без двух строк уходит", guard_ownerless("Виктор, вот три примера.", None, chat="-1002"), False)
shutil.rmtree(home, ignore_errors=True)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
