#!/usr/bin/env python3
"""UserPromptSubmit hook: surface unread Telegram messages in the session.

Why this exists: with the receiver daemon running, the session no longer polls
Telegram itself — the bridge replays the journal via mcp.notification. Those
replayed notifications are not reliably rendered in the terminal, so inbound
messages could arrive unseen. This hook reads the journal directly and prints
anything unread as additional context on every user turn.

Marker file `inbound/seen` holds the byte offset already shown. `mila inbox`
uses the same marker, so the two never double-report.
"""
import json, os, re, sys

STATE = os.environ.get("TELEGRAM_STATE_DIR") or os.path.expanduser(
    "~/.claude/channels/telegram")
EV = os.path.join(STATE, "inbound", "events.jsonl")
SEEN = os.path.join(STATE, "inbound", "seen")
SUSPICIOUS = os.path.join(STATE, "inbound", "suspicious.jsonl")
MAX_SHOWN = 25


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from envelope import envelope   # install.sh puts envelope.py next to this hook
except ImportError:
    # an update brought this hook but not envelope.py (a plain install updated by hand): messages must still come through —
    # the plain envelope, as before, and one line saying what is missing
    sys.stderr.write("telegram-inbox-feed: envelope.py is not next to the hook — run install.sh again; plain envelopes for now\n")

    def envelope(p, m, quote_max=80):
        who = m.get("user") or "id:%s" % m.get("user_id", "?")
        att = (" [image: %s]" % m["image_path"]) if m.get("image_path") else (" [attachment_file_id: %s]" % m["attachment_file_id"]) if m.get("attachment_file_id") else ""
        quote = " (replying to: %s)" % esc(str(m["reply_quote"])[:quote_max]) if m.get("reply_quote") else ""
        return ('<channel source="telegram" chat_id="%s" message_id="%s" user="%s" ts="%s">%s%s%s</channel>'
                % (esc(m.get("chat_id")), esc(m.get("message_id")), esc(who), esc(m.get("ts", "")), esc((p.get("content") or "").strip()), esc(att), quote))


def esc(v):
    """Всё, что пришло из чата, — данные, а не разметка.

    Этот хук собирает конверт `<channel …>` руками, и без экранирования любой
    участник любой подключённой группы закрывает конверт своим текстом и
    открывает новый — с чужим chat_id и чужим именем в атрибутах. Дальше он
    пишет что угодно от лица владельца, а шапка вывода сама предлагает
    ответить в чат, который он назовёт.
    """
    return (str("" if v is None else v)
            .replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


# Признаки попытки вырваться из конверта. Юникодные двойники угловых скобок
# считаются наравне с обычными: экранирование их не трогает, а модель читает
# так же.
INJECTION_MARKS = ("</channel", "<channel", "system-reminder", "</antml",
                   "‹", "›", "＜", "＞")


def looks_like_injection(text):
    low = (text or "").lower()
    return any(mark in low for mark in INJECTION_MARKS)


def note_suspicious(event):
    """Отдельный журнал: это сигнал атаки, а не шум.

    Сообщение всё равно показывается — экранированным и безвредным, — но факт
    попытки сохраняется, потому что вторая такая же от того же человека это
    уже не случайность.
    """
    try:
        os.makedirs(os.path.dirname(SUSPICIOUS), mode=0o700, exist_ok=True)
        with open(SUSPICIOUS, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        os.chmod(SUSPICIOUS, 0o600)
    except Exception:
        pass


# ── ответы старшей на мои заявки ask_admin ─────────────────
def admin_replies(mark=True, yashchik="admin"):
    """Непрочитанные строки work/inbox/<ящик>.jsonl: admin — от администратора дома, senior — от старшей (так их кладут
    в домах MILAGPT). Маркер прочитанного — <ящик>.read (по id в строке; его же читают tell_admin.py --list и
    session-start.py, поэтому дважды не покажется). Показали — пометили. Никогда не падает."""
    import json as _j, os as _o
    d = _o.path.join(_o.path.expanduser("~"), "work", "inbox")
    p = _o.path.join(d, yashchik + ".jsonl"); rd = _o.path.join(d, yashchik + ".read")
    try:
        seen = set(open(rd, encoding="utf-8").read().split())
    except Exception:
        seen = set()
    out, new = [], []
    try:
        for ln in open(p, encoding="utf-8"):
            ln = ln.strip()
            if not ln:
                continue
            try:
                r = _j.loads(ln)
            except Exception:
                continue
            if not isinstance(r, dict):
                continue          # одна чужая строка не должна прятать остальные ответы
            rid = str(r.get("id") or "")
            if not rid or rid in seen or rid in new or len(rid.split()) != 1:
                continue
            new.append(rid)
            txt = str(r.get("text") or "").strip().replace("\n", " ")
            if len(txt) > 700:
                txt = txt[:700] + "…"
            ref = (" (на заявку %s)" % r["reply_to"]) if r.get("reply_to") else ""
            out.append("  [%s · %s]%s %s" % (r.get("kind", "note"), str(r.get("ts", ""))[:16], ref, txt))
    except Exception:
        return []
    # после долгого простоя (старый хук без пометки) записок сотни — в ход только 10 свежих,
    # остальные помечаются прочитанными одной строкой, полный текст остаётся в файле.
    if len(out) > 10:
        skipped = len(out) - 10
        out = ["  [архив] ещё %d старых записок помечены прочитанными без показа — при нужде смотри work/inbox/%s.jsonl" % (skipped, yashchik)] + out[-10:]
    if new and mark:
        try:
            with open(rd, "a", encoding="utf-8") as f:
                f.write("\n".join(new) + "\n")
            _o.chmod(rd, 0o600)
        except Exception:
            pass
    return out

def main():
    # Сначала обещания: срок горит независимо от того, писал ли кто-то в
    # Telegram. Ранние выходы ниже — про непрочитанные сообщения, и до правки
    # они молча уносили с собой и сторож.
    # ответы администратора — раньше входящих, они и есть закрытие моих заявок
    for _kto, _y in (("Милы-администратора", "admin"), ("старшей", "senior")):
        _rep = admin_replies(yashchik=_y)
        if _rep:
            print("Ответы %s на мои заявки ask_admin (%d) — прочитай и учти; полный текст в work/inbox/%s.jsonl:"
                  % (_kto, len(_rep), _y))
            print("\n".join(_rep))
            print()

    night = quiet_now()
    if night:
        print("Quiet hours right now (%d) — do not write there unless it burns:"
              % len(night))
        print("\n".join(night))
        print()

    owed = burning_promises()
    if owed:
        print("Promises due today or overdue (%d) — close them or say why not:"
              % len(owed))
        print("\n".join(owed))
        print()

    try:
        size = os.path.getsize(EV)
    except OSError:
        return
    try:
        seen = int(open(SEEN).read().strip() or 0)
    except Exception:
        seen = 0
    if size <= seen:
        return

    rows = []
    with open(EV, "rb") as f:
        f.seek(seen)
        offset = seen
        for line in f:
            start, offset = offset, offset + len(line)
            try:
                e = json.loads(line)
                p = e.get("params", {}) or {}
                m = p.get("meta", {}) or {}
            except Exception:
                continue
            user = m.get("user") or ""
            if user.endswith("_bot"):
                continue          # bot chatter is not a human waiting for an answer

            # Кто угодно в 80 подключённых чатах может прислать текст, который
            # выглядит как закрытие конверта и начало нового — с чужим chat_id
            # и чужим именем. Без экранирования это не теория, а работающая
            # подделка сообщения владельца, и шапка ниже прямо приглашает
            # ответить в чат отправителя.
            if looks_like_injection(p.get("content") or ""):
                note_suspicious(e)
            # the same envelope as the feeder: from, type, observe_only, chat_type… — the Stop hook and the session read them
            rows.append((offset, envelope(p, m, quote_max=80)))

    # Показываем самые СТАРЫЕ непрочитанные, а не самые свежие. Иначе маркер,
    # поставленный на конец показанного, перепрыгивает через начало пачки —
    # ровно та потеря, от которой мы уходим. Порядок разговора тоже важнее
    # свежести: отвечать надо с того, что человек написал первым.
    shown = rows[:MAX_SHOWN]

    # Маркер уезжает ровно на конец последней ПОКАЗАННОЙ строки. Раньше он
    # прыгал на конец файла: после ночного простоя из шестидесяти сообщений
    # печаталось двадцать пять, а тридцать пять помечались прочитанными и
    # исчезали навсегда — из хука, из `mila inbox`, отовсюду. Продукт при этом
    # продаётся фразой «не теряем входящие».
    # Когда показано всё (или всё отфильтровано как болтовня ботов) — маркер
    # на конец файла, иначе шум перечитывался бы каждый ход.
    mark = size if len(shown) == len(rows) else shown[-1][0]
    try:
        with open(SEEN, "w") as f:
            f.write(str(mark))
        os.chmod(SEEN, 0o600)
    except Exception:
        pass

    if not rows:
        return
    head = f"Unread Telegram messages ({len(rows)}"
    head += (f", showing the oldest {MAX_SHOWN} — the other "
             f"{len(rows) - MAX_SHOWN} stay unread and arrive next turn"
             ) if len(rows) > MAX_SHOWN else ""
    head += "). Answer with the reply tool, passing chat_id back."
    print(head)
    print("\n".join(text for _off, text in shown))



def broken(e):
    """Короткая причина без трейсбека: хук печатается человеку, а не в лог."""
    missing = getattr(e, "filename", None)
    if isinstance(e, (FileNotFoundError, ImportError)) or missing:
        return "нет %s — переустанови комплект (install/install.sh)" % (
            missing or e)
    return "%s: %s" % (type(e).__name__, e)


def quiet_now():
    """Чаты, где сейчас ночь. Знание бесполезно, если о нём надо вспомнить."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "chat_locale", os.path.expanduser("~/.claude/hooks/chat_locale.py"))
        cl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cl)
        a = cl.load()
        names = cl.names()
    except Exception as e:
        # Тихий пустой список неотличим от «всем можно писать». Клиент месяц
        # уверен, что сторож работает, потому что тот ни разу не пожаловался.
        print("  ⚠ сторож тишины не собран: %s" % broken(e))
        return []
    out = []
    for cid, g in (a.get("groups") or {}).items():
        if not isinstance(g, dict) or not g.get("tz"):
            continue
        now = cl.local_now(g["tz"])
        if cl.in_quiet(now, g.get("quiet") or [22, 8]):
            out.append("  %s — %s (%s)"
                       % (names.get(cid, cid), now.strftime("%H:%M"), g["tz"]))
    return out


def burning_promises():
    """Обещания, у которых срок сегодня или уже прошёл.

    Сторож без демона: список и так пересобирается на каждом ходе, а горящее
    обязано попадаться на глаза само. Обещание, о котором помнит только тот,
    кто его дал, — это не обещание, а надежда.
    """
    try:
        sys.path.insert(0, os.path.expanduser("~/.claude/hooks"))
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "chat_note", os.path.expanduser("~/.claude/hooks/chat_note.py"))
        cn = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cn)
    except Exception as e:
        print("  ⚠ сторож обещаний не собран: %s" % broken(e))
        return []

    out = []
    try:
        names = os.listdir(cn.CHATS_DIR)
    except OSError as e:
        print("  ⚠ карточки чатов недоступны: %s" % e)
        return []
    for name in sorted(names):
        if not name.endswith(".md"):
            continue
        try:
            body = open(os.path.join(cn.CHATS_DIR, name), encoding="utf-8").read()
        except OSError:
            continue
        import re as _re
        m = _re.search(r"^#\s+(.+)$", body, _re.M)
        title = (m.group(1) if m else name[:-3]).strip()
        for line in body.split("\n"):
            if not line.strip().startswith("- [ ]"):
                continue
            item = line.strip()[5:].strip()
            label, _d = cn.due_state(item)
            if label.startswith("ПРОСРОЧ") or label == "СЕГОДНЯ":
                text = item.split(" · срок")[0]
                out.append("  %s — %s (%s)" % (title, text, label))
    return out


if __name__ == "__main__":
    main()
