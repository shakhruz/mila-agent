#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Кормилец сессии: журнал плагина → stdin сессии Claude Code (stream-json).

Почему он нужен (проба 03.09 на хосте): в режиме `claude -p --input-format stream-json`
уведомления канала, которые мост server.ts доигрывает из журнала, НЕ начинают ход —
сессия молчит и после первого, и после второго события. Ход начинается только от
сообщения на stdin. Поэтому мост в сессии смотрит в пустой каталог (telegram-session),
а этот скрипт читает настоящий журнал receiver-демона и подаёт каждое входящее как
сообщение пользователя в конверте <channel …> — том же, что у хука
install/telegram-inbox-feed.py, с тем же экранированием против подделки конверта.

Курсор — свой (inbound/feeder-cursor), чтобы после рестарта ничего не потерять и
ничего не повторить. Секретов не печатает.
"""
import errno, hashlib, json, os, re, select, stat, sys, time

# Пути — через окружение. COMPANION_STATE — каталог состояния сессии (труба, журнал кормильца).
COMPANION_STATE = os.environ.get("COMPANION_STATE", os.path.expanduser("~/.mila-companion/state"))

STATE = os.environ.get("TELEGRAM_STATE_DIR", os.path.expanduser("~/.claude/channels/telegram"))
EV_LEGACY = os.path.join(STATE, "inbound", "events.jsonl")
IO_EV = os.path.join("/var/lib/mila/io" if os.path.isdir("/var/lib/mila/io") else os.path.expanduser("~/.claude/channels/telegram/io"), "events.jsonl")   # layout B (09.11)


def io_uid():
    """the receiver's own OS user (Mila Agent) — from /etc/passwd, not from the environment."""
    import pwd
    try: return pwd.getpwnam("mila-io").pw_uid
    except KeyError: return None


def events_path():
    """where the inbound journal is. Mila Agent: only the receiver's io/events.jsonl, and only if the folder and the file are
    mila-io's and not links (the link inbound/events.jsonl sits in a folder the session can write). Elsewhere: as before.
    A journal that is not the receiver's → a path that does not exist: nothing is fed."""
    uid = io_uid()
    if uid is None: return EV_LEGACY
    import stat as _st
    try:
        if any(_st.S_ISLNK(os.lstat(x).st_mode) or os.lstat(x).st_uid != uid for x in (os.path.dirname(IO_EV), IO_EV)):
            log_once("io-bad", "inbound journal is not the receiver's (owner or link) — not feeding", every=600); return IO_EV + ".refused"
    except OSError:
        return IO_EV + ".missing"
    return IO_EV
CUR = os.path.join(STATE, "inbound", "feeder-cursor")
SUSP = os.path.join(STATE, "inbound", "suspicious.jsonl")
FIFO = os.environ.get("COMPANION_FIFO", os.path.join(COMPANION_STATE, "session.in"))
LOG = os.environ.get("COMPANION_FEEDER_LOG", os.path.join(COMPANION_STATE, "feeder.log"))
INJECTION_MARKS = ("</channel", "<channel", "system-reminder", "</antml", "‹", "›", "＜", "＞")
# пока подписка в лимите (429 в транскрипте, время сброса известно и не прошло),
# входящие НЕ подаём — в режиме `claude -p` ход с 429 съедает сообщение безвозвратно.
# Курсор стоит, после сброса или перезапуска сессии (смена подписки) всё уходит по порядку.
sys.path.insert(0, os.environ.get("COMPANION_INSTALL_DIR", os.path.dirname(os.path.abspath(__file__))))


def load_limit_watch(dirs=None):
    """Датчик лимита берётся не «первым попавшимся», а тем, что умеет отпускать после смены входа.
    В образе дома лежит датчик на момент сборки, а обновления кладут свежий в ~/.claude/hooks: кормилец из образа
    раньше брал старый рядом с собой и после пересадки на другую подписку держал входящие до сброса.
    Порядок: ~/.claude/hooks, COMPANION_INSTALL_DIR, папка кормильца. Первый, у кого есть hold и creds_mtime;
    нет такого — первый, что вообще загрузился. → (модуль или None, откуда)."""
    import importlib.util
    if dirs is None:
        dirs = [os.path.join(os.path.expanduser("~"), ".claude", "hooks"), os.environ.get("COMPANION_INSTALL_DIR") or "",
                os.path.dirname(os.path.abspath(__file__))]
    first = (None, "")
    for d in dict.fromkeys(x for x in dirs if x):
        path = os.path.join(d, "limit_watch.py")
        if not os.path.isfile(path):
            continue
        try:
            spec = importlib.util.spec_from_file_location("limit_watch", path)
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        except Exception:
            continue
        if hasattr(mod, "hold") and hasattr(mod, "creds_mtime"):
            return mod, path
        if first[0] is None:
            first = (mod, path)
    return first


_lw, LW_FROM = load_limit_watch()
CLAUDE_DIR = os.path.expanduser("~/.claude")
SESSION_PID = os.environ.get("COMPANION_SESSION_PID", os.path.join(COMPANION_STATE, "session.pid"))


def limit_hold():
    """(держать, до когда, почему). Нет модуля — не держим."""
    if _lw is None:
        return False, None, "limit_watch недоступен"
    try:
        return _lw.hold(CLAUDE_DIR, SESSION_PID)
    except Exception as ex:
        return False, None, "датчик упал: %s" % type(ex).__name__


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s | %s\n" % (time.strftime("%F %T"), msg))
    except Exception:
        pass


_SAID = {}


def log_once(key, msg, every=60):
    """Ожидаемое состояние (сессии ещё нет) не должно раздувать журнал:
    одна строка не чаще раза в `every` секунд."""
    now = time.time()
    if now - _SAID.get(key, 0) >= every:
        _SAID[key] = now
        log(msg)


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from envelope import ATTRS, esc, meta_attrs, envelope as _envelope   # one envelope for the feeder and the hook


def envelope(p, m):
    if any(k in (p.get("content") or "").lower() for k in INJECTION_MARKS):
        try:
            with open(SUSP, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "by": "feeder", "meta": m}, ensure_ascii=False) + "\n")
        except Exception:
            pass
    return _envelope(p, m)


FEED_WAIT_S = int(os.environ.get("FEEDER_FEED_WAIT_S", "10"))


def feed(text):
    """Пишем ТОЛЬКО в живую трубу сессии.
    🔴 Проба 03.09: пока хозяин не вошёл в подписку, сессии нет и трубы нет —
    open(FIFO,"w") молча создавал ОБЫЧНЫЙ файл, курсор уходил вперёд, и первое
    «привет» пропадало навсегда. Теперь нет трубы → исключение: вызывающий не
    двигает курсор и повторит, когда сессия поднимется."""
    try:
        is_fifo = stat.S_ISFIFO(os.stat(FIFO).st_mode)
    except OSError:
        raise OSError("трубы сессии нет — сессия ещё не поднялась")
    if not is_fifo:
        raise OSError("session.in не труба — сессия ещё не поднялась")
    msg = {"type": "user", "message": {"role": "user", "content": text}}
    data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
    # Труба открывается БЕЗ ожидания. Обычное open(FIFO, "w") ждёт читателя вечно: сессия ушла на перезапуск — кормилец
    # повисает на старой трубе, и входящие стоят до перезапуска всего дома. Нет читателя — ошибка: курсор на месте, повтор.
    try:
        fd = os.open(FIFO, os.O_WRONLY | os.O_NONBLOCK)
    except OSError as e:
        if e.errno == errno.ENXIO:
            raise OSError("трубу сессии никто не читает — сессия перезапускается или ещё не поднялась")
        raise
    try:
        if not stat.S_ISFIFO(os.fstat(fd).st_mode):
            raise OSError("session.in не труба — сессия ещё не поднялась")
        off, t0 = 0, time.time()
        while off < len(data):
            try:
                off += os.write(fd, data[off:])
            except BlockingIOError:
                # труба полна: до первого байта ждём недолго и сдаёмся целиком; после него — дольше, оборванная строка хуже
                if time.time() - t0 > (FEED_WAIT_S if off == 0 else FEED_WAIT_S * 6):
                    raise OSError("труба сессии полна %d с — сессия не читает" % int(time.time() - t0))
                select.select([], [fd], [], 0.5)
    finally:
        os.close(fd)


# (D-NNNN): «fed» ещё не значит «сессия получила». Дважды за 23.09 сообщение
# ушло в трубу, но в транскрипте не появилось ни enqueue, ни user — клиент остался без ответа.
# Теперь каждое поданное ждёт подтверждения в транскрипте; нет его за DELIVERY_WAIT с — подаём
# повторно один раз, снова нет — пишем LOST в лог (его видит администратор).
#
# (D-NNNN часть 2): три беды прежней версии —
#   (а) check_delivery() сдавалась после ОДНОГО повтора — реального окна на «сессия занята
#       Bash-ходом 2-4 минуты» не хватало, LOST сыпались на живых доставках;
#   (б) _pending жил только в памяти процесса — рестарт кормильца (обновление образа,
#       перезапуск юнита) стирал незакрытые ожидания молча, без LOST и без повтора;
#   (в) _in_transcript() считала совпадением ЛЮБОЕ вхождение подстроки message_id — попадание
#       в вывод queue-operation enqueue/remove или в текст, который Bash вывел в терминал
#       (например, эхо самого входящего), засчитывалось как «доставлено».
# Теперь: неподтверждённые сообщения — в файле состояния (переживают рестарт), повтор —
# с нарастающим интервалом в сумме до MAX_PENDING_AGE секунд, а доставкой считается только
# запись транскрипта type="user", где message_id встречается в тексте, а не в tool_result.
import glob as _glob
PROJECTS = os.path.expanduser(os.environ.get("COMPANION_PROJECTS", "~/.claude/projects"))
DELIVERY_WAIT = int(os.environ.get("FEEDER_DELIVERY_WAIT", "90"))
MAX_PENDING_AGE = int(os.environ.get("FEEDER_MAX_PENDING_AGE", "900"))     # ~15 минут суммарно
QUEUED_MAX_AGE = int(os.environ.get("FEEDER_QUEUED_MAX_AGE", "3600"))      # в очереди живой сессии ждём до часа (долгий вызов)
RETRY_CAP = int(os.environ.get("FEEDER_RETRY_CAP", "300"))                 # потолок одного интервала
PENDING_FILE = os.environ.get("COMPANION_FEEDER_PENDING",
                               os.path.join(os.path.dirname(LOG) or ".", "feeder-pending.json"))


def _load_pending():
    """неподтверждённые сообщения переживают рестарт кормильца —
    без этого рестарт молча стирал ожидание, и LOST никогда не писался."""
    try:
        with open(PENDING_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save_pending():
    try:
        tmp = PENDING_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_pending, f, ensure_ascii=False)
        os.replace(tmp, PENDING_FILE)
    except Exception:
        pass


_pending = _load_pending()  # key -> {text, first_ts, last_ts, tries, backoff, chat, mid}


def _user_text_has(message, needle_plain):
    """доставка — только настоящий текст записи type="user"
    (наш конверт <channel …>), а не queue-operation enqueue/remove и не tool_result
    (вывод Bash может случайно содержать ту же подстроку message_id). `needle_plain` —
    подстрока в РАСПАКОВАННОМ (после json.loads) виде, т.е. с обычными кавычками."""
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return needle_plain in content
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                if needle_plain in str(block):
                    return True
                continue
            if block.get("type") == "tool_result":
                continue  # ответ инструмента (напр. Bash) — не текст канала, не считается
            txt = block.get("text")
            if txt is None:
                txt = json.dumps(block, ensure_ascii=False)
            if needle_plain in txt:
                return True
    return False


def _deep_has(obj, needle):
    """подстрока в любом строковом поле вложенной структуры (без JSON-экранирования)."""
    if isinstance(obj, str):
        return needle in obj
    if isinstance(obj, dict):
        return any(_deep_has(v, needle) for v in obj.values())
    if isinstance(obj, list):
        return any(_deep_has(v, needle) for v in obj)
    return False


def _in_transcript(mid, since):
    """→ "done" (сессия взяла: запись user или вложение queued_command), "queued" (Claude Code принял в очередь —
    queue-operation enqueue, — но ход ещё идёт: один долгий Bash держит очередь до конца вызова) или None."""
    # needle_raw — как подстрока message_id выглядит в СЫРЫХ байтах файла (JSON экранирует
    # кавычки внутри строки \"…\"), нужна только для быстрого grep по файлу целиком;
    # needle_plain — та же подстрока ПОСЛЕ json.loads (обычные кавычки), ею проверяем
    # уже распакованный message.content в _user_text_has.
    needle_raw = ('message_id=\\"%s\\"' % mid).encode()
    needle_plain = 'message_id="%s"' % mid
    for f in _glob.glob(os.path.join(PROJECTS, "*", "*.jsonl")):
        try:
            if os.path.getmtime(f) < since - 5:
                continue
            with open(f, "rb") as fh:
                fh.seek(max(0, os.path.getsize(f) - 4_000_000))
                tail = fh.read()
        except OSError:
            continue
        if needle_raw not in tail:
            continue
        queued = False
        for raw in tail.split(b"\n"):
            if needle_raw not in raw:
                continue
            try:
                rec = json.loads(raw.decode("utf-8", "replace"))
            except Exception:
                continue
            # пока сессия занята ходом, Claude Code вшивает входящее в текущий
            # ход вложением attachment/queued_command («пришло, пока работала»), а не отдельной
            # записью type=user. Прежняя проверка его не видела → refeed до 5 раз → дубли у агента.
            if rec.get("type") == "attachment":
                att = rec.get("attachment") or {}
                if isinstance(att, dict) and att.get("type") == "queued_command" and \
                        _deep_has(att, needle_plain):
                    return "done"
                continue
            # очередь Claude Code: принято со stdin, ход занят. Повтор отсюда даёт дубль: при выходе из вызова
            # все копии из очереди уходят в ход разом (рендер 8 мин — два enqueue одного события)
            if rec.get("type") == "queue-operation" and rec.get("operation") == "enqueue" and \
                    needle_plain in str(rec.get("content") or ""):
                queued = True
                continue
            if rec.get("type") != "user":
                continue
            if _user_text_has(rec.get("message") or {}, needle_plain):
                return "done"
        if queued:
            return "queued"
    return None


def session_pid():
    try:
        return int(open(SESSION_PID).read().strip() or 0)
    except (OSError, ValueError):
        return 0


def check_delivery():
    now = time.time()
    changed = False
    for key, rec in list(_pending.items()):
        mid, chat = rec.get("mid"), rec.get("chat")
        seen = _in_transcript(mid, rec.get("first_ts", now))
        if seen == "done":
            _pending.pop(key, None)
            changed = True
            continue
        elapsed = now - rec.get("first_ts", now)
        if seen == "queued":
            if session_pid() == rec.get("pid", session_pid()):   # запись старого кормильца без pid — считаем той же сессией
                # в очереди той же сессии: ждём конца хода, не подаём повторно; LOST — только за QUEUED_MAX_AGE
                if elapsed >= QUEUED_MAX_AGE:
                    _pending.pop(key, None)
                    changed = True
                    log("LOST chat=%s msg=%s — в очереди сессии %d с, ход не взял" % (chat, mid, QUEUED_MAX_AGE))
                continue
            # сессию перезапустили, пока событие стояло в очереди: очередь умерла с ней — подаём в новую сразу,
            # и срок доставки считаем заново (иначе событие после долгой очереди ушло бы в LOST, а не в новую сессию)
            rec["backoff"] = 0
            rec["first_ts"] = now
            elapsed = 0
        if elapsed >= MAX_PENDING_AGE:
            _pending.pop(key, None)
            changed = True
            log("LOST chat=%s msg=%s — не дошло за %d с (%d попыток)" % (chat, mid, MAX_PENDING_AGE, rec.get("tries", 1)))
            continue
        backoff = rec.get("backoff", DELIVERY_WAIT)
        if now - rec.get("last_ts", now) < backoff:
            continue
        try:
            feed(rec["text"])
            rec["tries"] = rec.get("tries", 1) + 1
            rec["last_ts"] = now
            rec["pid"] = session_pid()
            rec["backoff"] = min(max(backoff, DELIVERY_WAIT) * 2, RETRY_CAP)
            _pending[key] = rec
            changed = True
            log("refed chat=%s msg=%s (в транскрипте не найдено за %d с, попытка %d)" % (chat, mid, backoff, rec["tries"]))
        except Exception as ex:
            log_once("refeed-failed", "повторная подача не прошла (%s)" % type(ex).__name__)
    if changed:
        _save_pending()


# сообщения НАШИХ ботов в общих группах доходят до модели, если адресованы этой Миле
# (@упоминание её бота или reply на её сообщение). Прежде фильтр user.endswith("_bot") глушил всех ботов.
# Защита от зацикливания: не больше COMPANION_BOT_PAIR_MAX (по умолчанию 20) поданных сообщений от одного бота за час.
OURS_FILE = os.environ.get("COMPANION_OUR_BOTS", os.path.expanduser("~/.mila-companion/our-bots.json"))
BOT_WINDOW = 3600
_own_cache = {"name": None, "ts": 0}
_pair_hits = {}   # бот-отправитель -> [время поданных сообщений]


def _pair_max():
    try:
        return int(os.environ.get("COMPANION_BOT_PAIR_MAX", "20"))
    except ValueError:
        return 20


def _our_bots():
    try:
        return {x.lower() for x in json.load(open(OURS_FILE, encoding="utf-8"))}
    except Exception:
        return set()


def _own_username():
    if os.environ.get("COMPANION_BOT_USERNAME"):
        return os.environ["COMPANION_BOT_USERNAME"].lstrip("@").lower()
    if _own_cache["name"] and time.time() - _own_cache["ts"] < 600:
        return _own_cache["name"]
    name = None
    try:
        rl = os.path.join(os.path.dirname(LOG), "receiver.log")
        import re as _re
        with open(rl, "rb") as f:
            f.seek(max(0, os.path.getsize(rl) - 200000))
            hits = _re.findall(r"polling as @([A-Za-z0-9_]+)", f.read().decode("utf-8", "replace"))
        name = hits[-1].lower() if hits else None
    except Exception:
        pass
    _own_cache.update(name=name, ts=time.time())
    return name


# Контекст по чату: чаты, которые ведёт маршрутизатор (своя короткая сессия на ход), основной сессии не подаются —
# иначе на одно сообщение ответили бы двое. Список — ключи «chats» в router.json маршрутизатора.
# Два предохранителя: (1) маршрутизатор молчит (отметки жизни router.alive рядом с router.json нет или она старше
# ROUTER_ALIVE_MAX) — подаю сессии сама, сообщение не теряется; (2) хозяин и чаты команды (OWNER_ID, owners/allowFrom
# access.json, MILA_DEV_CHAT, MILA_HOD_CHATS) не уходят в маршрутизатор никогда, даже если стоят в списке.
ROUTED_FILE = os.environ.get("COMPANION_ROUTED_CHATS", os.path.expanduser("~/work/chats/router.json"))
ROUTER_ALIVE_MAX = 300
_routed_cache = {"mtime": None, "chats": frozenset()}


def routed_chats(path=None):
    """chat_id, которые ведёт маршрутизатор. Файла нет или он кривой — пусто (всё как прежде, ничего не теряется)."""
    path = path or ROUTED_FILE
    try:
        mt = os.stat(path).st_mtime
    except OSError:
        return frozenset()
    if _routed_cache["mtime"] != mt:
        try:
            chats = (json.load(open(path, encoding="utf-8")) or {}).get("chats") or {}
            _routed_cache["chats"] = frozenset(str(c) for c in chats) if isinstance(chats, dict) else frozenset()
        except (OSError, ValueError, AttributeError):
            _routed_cache["chats"] = frozenset()
        _routed_cache["mtime"] = mt
    return _routed_cache["chats"]


def router_alive(path=None, now=time.time):
    """Маршрутизатор жив: отметка router.alive рядом с router.json не старше ROUTER_ALIVE_MAX секунд."""
    try:
        return now() - os.stat(os.path.join(os.path.dirname(path or ROUTED_FILE), "router.alive")).st_mtime <= ROUTER_ALIVE_MAX
    except OSError:
        return False


def never_routed():
    """Хозяин и чаты команды — их слышит только основная сессия."""
    ids = {os.environ.get("OWNER_ID", "")} | set((os.environ.get("MILA_DEV_CHAT", "") + "," + os.environ.get("MILA_HOD_CHATS", "")).split(","))
    try:
        a = json.load(open(os.path.join(STATE, "access.json"), encoding="utf-8"))
        for k in ("owners", "allowFrom"):
            if isinstance(a.get(k), list):
                ids |= {str(x) for x in a[k]}
    except Exception:
        pass
    return {x.strip() for x in ids if x and x.strip()}


def route_skip(chat):
    """True — чат ведёт живой маршрутизатор, основной сессии не подаю. Иначе (не в списке, хозяин/команда, маршрутизатор
    молчит) — False, подаю как прежде; про молчащий маршрутизатор — строка журнала."""
    chat = str(chat)
    if chat not in routed_chats() or chat in never_routed():
        return False
    if not router_alive():
        log_once("router-silent-%s" % chat, "routed chat=%s — маршрутизатор молчит, подаю сама" % chat, every=600)
        return False
    return True


def gate_message(p, m, own=None, ours=None):
    """True — подать в сессию. Люди — всегда (как прежде); боты — только наши и адресованные."""
    user = (m.get("user") or "")
    chat = str(m.get("chat_id"))
    if not user.endswith("_bot"):
        return True
    own = (own or _own_username() or "").lower()
    ours = ours if ours is not None else _our_bots()
    u = user.lower()
    if not own or u == own or u not in ours:
        return False
    text = (p.get("content") or "").lower()
    addressed = ("@" + own) in text or (m.get("reply_to_user") or "").lower() == own
    if not addressed:
        return False
    now = time.time()
    hits = [t for t in _pair_hits.get(u, []) if now - t < BOT_WINDOW]
    if len(hits) >= _pair_max():
        _pair_hits[u] = hits
        log("bot-loop-guard @%s: %d сообщений за час — не подаю" % (u, len(hits)))
        return False
    hits.append(now)
    _pair_hits[u] = hits
    return True


# ── ─────────────────────────────────────────
# Пока вход потерян («Not logged in»), каждый поданный ход съеден, а проверка доставки считает его доставленным
# (текст человека в транскрипте есть). Поэтому: 1) при первом обнаружении — курсор назад, к входящим за время простоя;
# 2) держу входящие, раз в PROBE_S подаю пробу — удачный ответ на неё = вход вернулся; 3) после — строка «пропущено за
# простой: N» и всё по порядку; 4) один раз на простой — 🔴 строка: во флоте администратору (MILA_SENIOR_INBOX),
# вне флота (ноутбук, контейнер) — хозяину в Telegram. Флот — только явным признаком: задан MILA_SENIOR_INBOX или
# MILA_FLEET=1. Папка ~/work/inbox не признак: её создаёт и Сейф при первом ключе.
LOGIN_STATE = os.path.join(COMPANION_STATE, "login-state.json")
PROBE_S = int(os.environ.get("FEEDER_LOGIN_PROBE_S", "600"))
REWIND_SLACK = 180
SENIOR_INBOX = os.environ.get("MILA_SENIOR_INBOX", os.path.expanduser("~/work/inbox/to-admin.jsonl"))


def in_fleet():
    return bool(os.environ.get("MILA_SENIOR_INBOX")) or os.environ.get("MILA_FLEET") == "1"


def owner_chat():
    """chat_id хозяина: первый из owners, иначе первый из allowFrom (access.json плагина). Нет — None."""
    try:
        a = json.load(open(os.path.join(STATE, "access.json"), encoding="utf-8"))
    except Exception:
        return None
    for k in ("owners", "allowFrom"):
        v = a.get(k) or []
        if isinstance(v, list) and v:
            return str(v[0])
    return None


def bot_token():
    """Токен бота: окружение важнее файла — так же, как его читает плагин."""
    tok = os.environ.get("TELEGRAM_BOT_TOKEN")
    if tok:
        return tok.strip()
    try:
        for line in open(os.path.join(STATE, ".env"), encoding="utf-8"):
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip().strip("\"'") or None
    except OSError:
        pass
    return None


def alert_owner(since, waiting):
    """Вне флота: одна строка хозяину в Telegram. Сессия без входа сама не напишет — шлёт кормилец напрямую."""
    tok, chat = bot_token(), owner_chat()
    if not (tok and chat and _lw and hasattr(_lw, "send_telegram")):
        log("login: строку хозяину не отправить (нет токена, хозяина в access.json или limit_watch)")
        return False
    text = ("🔴 Вход в Claude потерян с %s — я не отвечаю. Ждут %d сообщений, держу их и отвечу после входа. "
            "Нужен вход: в терминале, где работает Мила, наберите claude, затем /login." % (since, waiting))
    try:
        ok = bool(_lw.send_telegram(tok, chat, [("text", text)]))
    except Exception:
        ok = False
    log("login: строка хозяину %s" % ("ушла" if ok else "не ушла"))
    return ok
PROBE_TEXT = "[система] Проверка входа после «Not logged in»: ответь одним словом SKIP. В Telegram не пиши."


def auth_down():
    """→ detect_auth() или None (модуля нет / датчик упал)."""
    if _lw is None or not hasattr(_lw, "detect_auth"):
        return None
    try:
        return _lw.detect_auth(CLAUDE_DIR)
    except Exception:
        return None


def _load_login():
    try:
        return json.load(open(LOGIN_STATE, encoding="utf-8"))
    except Exception:
        return {}


def _save_login(st):
    try:
        tmp = LOGIN_STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(st, f)
        os.replace(tmp, LOGIN_STATE)
    except Exception:
        pass


def _event_ts(e):
    t = e.get("ts")
    if isinstance(t, (int, float)):
        return t / 1000.0 if t > 1e11 else float(t)
    m = ((e.get("params") or {}).get("meta") or {}).get("ts")
    if _lw is not None and m:
        try: return _lw.iso_to_epoch(m)
        except Exception: return None
    return None


def rewind_to(cursor, since, last_ok=None):
    """Смещение первого входящего не раньше since−REWIND_SLACK среди уже поданных (до курсора); нет таких — курсор как был.
    Не раньше последнего удачного хода: всё, что пришло до него, уже получило ответ — второй ответ не нужен."""
    since = max(since - REWIND_SLACK, (last_ok or 0) + 1)
    pos = 0
    try:
        with open(events_path(), "rb") as f:
            for raw in f:
                if pos >= cursor:
                    break
                try:
                    e = json.loads(raw.decode("utf-8", "replace"))
                except Exception:
                    e = None
                if e and e.get("method") == "notifications/claude/channel":
                    t = _event_ts(e)
                    if t and t >= since:
                        return pos
                pos += len(raw)
    except OSError:
        pass
    return cursor


def channel_events_after(cursor):
    n = 0
    try:
        with open(events_path(), "rb") as f:
            f.seek(cursor)
            for raw in f:
                if b'"notifications/claude/channel"' in raw:
                    n += 1
    except OSError:
        pass
    return n


def alert_senior(au, waiting):
    """Одна 🔴 строка на простой: вход потерян, сколько входящих ждёт. Флот — администратору (нет её ящика — только
    журнал кормильца); вне флота — хозяину в Telegram."""
    since = _lw.fmt_hm(au["since"], _lw.DEFAULT_TZ) if _lw else "?"
    text = ("🔴 Вход потерян с %s (ответ сессии «Not logged in»): ждут %d входящих, держу их и подам после входа. Нужен /login." % (since, waiting))
    log("login: " + text)
    if not in_fleet():
        return alert_owner(since, waiting)
    d = os.path.dirname(SENIOR_INBOX)
    if not os.path.isdir(d):
        return False
    rec = {"id": "%s-login-%d" % (time.strftime("%Y-%m-%dT%H:%M"), int(au["since"])), "ts": time.strftime("%Y-%m-%dT%H:%M%z"),
           "kind": "alert", "status": "open", "agent": os.environ.get("MILA_AGENT", ""), "text": text}
    try:
        with open(SENIOR_INBOX, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def login_step(cursor, now=None):
    """Один шаг сторожа входа. → (cursor, держать_ли). Вызывается в цикле перед подачей."""
    now = now or time.time()
    st = _load_login(); au = auth_down()
    try:
        pid = int(open(SESSION_PID).read().strip() or 0)
    except Exception:
        pid = 0
    if au and au.get("down"):
        inc = int(au["since"])
        if st.get("incident") != inc:   # первое обнаружение этого простоя
            new = rewind_to(cursor, au["since"], au.get("last_ok"))
            if new < cursor:
                log("login: курсор назад %d → %d — входящие за простой подам заново" % (cursor, new))
                cursor = new
                try:
                    with open(CUR, "w") as f: f.write(str(cursor))
                except Exception:
                    pass
                _pending.clear(); _save_pending()   # их доставку не ждём — подадим заново
            st = {"incident": inc, "since": au["since"], "probe_at": now, "pid": pid, "alerted": alert_senior(au, channel_events_after(cursor))}
            _save_login(st)
        elif now - st.get("probe_at", 0) >= PROBE_S or (pid and pid != st.get("pid")):   # рестарт сессии (вошли заново) — проба сразу
            st["pid"] = pid
            try:
                feed(PROBE_TEXT); st["probe_at"] = now; _save_login(st); log("login: проба входа подана")
            except Exception as ex:
                log_once("login-probe", "login: проба не подана (%s)" % type(ex).__name__)
        log_once("login-hold", "login: вход потерян — держу входящие, курсор на месте", every=300)
        return cursor, True
    if st.get("incident"):   # вход вернулся
        n = channel_events_after(cursor)
        if n:
            since = _lw.fmt_hm(st.get("since") or now, _lw.DEFAULT_TZ) if _lw else "?"
            try:
                feed("[система] Вход вернулся. Пропущено за простой с %s: %d входящих — подаю по порядку. Каждому человеку — "
                     "подтверждение «Принято, №…» (tasks-discipline), без упрёков и оправданий; перед ответом сверь последний свой ответ в том чате — уже ответила, второй раз не отвечай." % (since, n))
                log("login: вход вернулся — пропущено %d, подаю" % n)
            except Exception as ex:
                log_once("login-pre", "login: строка «пропущено» не подана (%s) — повторю" % type(ex).__name__)
                return cursor, True
        _save_login({})
    return cursor, False


# ── (клиент обновил подписку в 10:30, а кормилец держал до «resets 2pm») ───────────
# При лимите подписки — так же, как при потере входа: курсор назад к входящим, съеденным ходами 429; проба «ответь SKIP» раз в
# PROBE_S и сразу после рестарта сессии; удачный ход = лимит снят раньше срока → «пропущено за простой: N» и всё по порядку.
LIMIT_STATE = os.path.join(COMPANION_STATE, "limit-state.json")
LIMIT_PROBE_TEXT = "[система] Проверка подписки после лимита: ответь одним словом SKIP. В Telegram не пиши."


def _load_limit():
    try:
        return json.load(open(LIMIT_STATE, encoding="utf-8"))
    except Exception:
        return {}


def _save_limit(st):
    try:
        tmp = LIMIT_STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(st, f)
        os.replace(tmp, LIMIT_STATE)
    except Exception:
        pass


def limit_detect():
    if _lw is None:
        return None
    try:
        return _lw.detect(CLAUDE_DIR)
    except Exception:
        return None


def account_id():
    """Отпечаток учётки Claude, под которой сейчас вход (oauthAccount в .claude.json), или "" — если её не узнать.
    Только отпечаток: ни почта, ни id наружу и в состояние не попадают."""
    for p in dict.fromkeys([os.path.join(os.path.expanduser("~"), ".claude.json"), os.path.join(CLAUDE_DIR, ".claude.json")]):
        try:
            a = (json.load(open(p, encoding="utf-8")) or {}).get("oauthAccount") or {}
        except Exception:
            continue
        key = a.get("accountUuid") or a.get("emailAddress") if isinstance(a, dict) else None
        if key:
            return hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:16]
    return ""


def limit_step(cursor, now=None):
    """Один шаг сторожа лимита. → (cursor, держать_ли). Держит по limit_hold(); сверху — откат, проба, «пропущено».
    Удержание снимается раньше срока, если лимит уже не про эту сессию: сменилась учётка (пересадка на другую подписку).
    Новый pid при той же учётке — не повод отпускать (сессию могли перезапустить под тем же лимитом): только проба сразу,
    и отпускает уже её удачный ответ. Новый 429 после снятия — снова держим."""
    now = now or time.time()
    held, until, why = limit_hold()
    st = _load_limit()
    try:
        pid = int(open(SESSION_PID).read().strip() or 0)
    except Exception:
        pid = 0
    if held:
        det = limit_detect() or {}
        hit = det.get("hit") or {}
        inc = str(hit.get("incident") or "limit")
        if st.get("released") == inc and (hit.get("at") or 0) <= st.get("released_at", 0):
            held = False                                    # этот лимит уже отпущен (учётка/pid), нового 429 после этого не было
        elif st.get("incident") == inc:
            acct = account_id()
            reason = "учётка сменилась" if st.get("acct") and acct and acct != st["acct"] else ""
            if reason:
                log("limit: %s — отпускаю входящие раньше срока (%s)" % (reason, why))
                st["released"], st["released_at"] = inc, now
                _save_limit(st)
                held = False
    if held:
        if st.get("incident") != inc:   # новый простой лимита
            since = hit.get("first_at") or now
            new = rewind_to(cursor, since, det.get("last_ok"))
            if new < cursor:
                log("limit: курсор назад %d → %d — входящие, съеденные ходами 429, подам заново" % (cursor, new))
                cursor = new
                try:
                    with open(CUR, "w") as f: f.write(str(cursor))
                except Exception:
                    pass
                _pending.clear(); _save_pending()
            st = {"incident": inc, "since": since, "probe_at": now, "pid": pid, "why": why, "acct": account_id()}
            _save_limit(st)
        elif now - st.get("probe_at", 0) >= PROBE_S or (pid and pid != st.get("pid")):
            st["pid"] = pid                 # новый pid сессии — проба сразу, не дожидаясь PROBE_S
            if not st.get("acct"):
                st["acct"] = account_id()
            try:
                feed(LIMIT_PROBE_TEXT); st["probe_at"] = now; _save_limit(st); log("limit: проба снятия лимита подана")
            except Exception as ex:
                log_once("limit-probe", "limit: проба не подана (%s)" % type(ex).__name__)
        log_once("limit-hold", "лимит подписки — держу входящие (%s), курсор на месте, проба раз в %d с" % (why, PROBE_S), every=300)
        return cursor, True
    if st.get("incident"):   # лимит снят — по сроку или раньше (пробой)
        n = channel_events_after(cursor)
        if n:
            since = _lw.fmt_hm(st.get("since") or now, _lw.DEFAULT_TZ) if _lw else "?"
            try:
                feed("[система] Подписка снова работает. Пропущено за простой с %s: %d входящих — подаю по порядку. Каждому человеку — "
                     "подтверждение «Принято, №…» (tasks-discipline), без упрёков и оправданий; перед ответом сверь последний свой ответ в том чате — "
                     "уже ответила, второй раз не отвечай." % (since, n))
                log("limit: лимит снят — пропущено %d, подаю" % n)
            except Exception as ex:
                log_once("limit-pre", "limit: строка «пропущено» не подана (%s) — повторю" % type(ex).__name__)
                return cursor, True
        # простой закрыт; отметка «отпущен» остаётся, пока hold() ещё называет тот же лимит
        _save_limit({k: st[k] for k in ("released", "released_at") if k in st})
    return cursor, False


# ── Входящие стоят при живой сессии: сигнал, а не тишина ─────────────────────────────────────────────────────────
# Что бы ни держало (лимит, вход, сессия не читает трубу) — если есть неподанные входящие дольше STALL_S, а процесс
# сессии жив, это не «ждём» — это поломка. Одна строка администратору (вне флота — хозяину), повтор не чаще STALL_S.
STALL_S = int(os.environ.get("FEEDER_STALL_S", "1800"))
_stall = {"since": None, "cursor": None, "alerted": 0}


def session_alive():
    pid = session_pid()
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True         # процесс есть, но не наш (другой пользователь) — жив


def stall_step(cursor, size, now=None, why=""):
    """Зовётся каждый круг. Курсор двинулся или подавать нечего — счётчик сброшен. → True, если сигнал ушёл в этот раз."""
    now = now or time.time()
    if size <= cursor:
        _stall.update(since=None, cursor=None); return False
    if _stall["cursor"] != cursor or _stall["since"] is None:
        _stall.update(since=now, cursor=cursor); return False
    if now - _stall["since"] < STALL_S or now - _stall["alerted"] < STALL_S or not session_alive():
        return False
    _stall["alerted"] = now
    mins = int((now - _stall["since"]) // 60)
    try:
        waiting = channel_events_after(cursor)
    except Exception:
        waiting = 0
    text = ("🔴 Входящие стоят %d мин при живой сессии: ждут %d, курсор %d из %d.%s Сессия жива, а кормилец не подаёт — "
            "посмотрите feeder.log; обычно помогает перезапуск дома." % (mins, waiting, cursor, size, (" Причина: %s." % why) if why else ""))
    log("stall: " + text)
    if not in_fleet():
        tok, chat = bot_token(), owner_chat()
        try:
            return bool(tok and chat and _lw and _lw.send_telegram(tok, chat, [("text", text)]))
        except Exception:
            return False
    try:
        if not os.path.isdir(os.path.dirname(SENIOR_INBOX)):
            return False
        rec = {"id": "%s-stall-%d" % (time.strftime("%Y-%m-%dT%H:%M"), cursor), "ts": time.strftime("%Y-%m-%dT%H:%M%z"),
               "kind": "alert", "status": "open", "agent": os.environ.get("MILA_AGENT", ""), "text": text}
        with open(SENIOR_INBOX, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def main():
    try:
        cursor = int(open(CUR).read().strip() or 0)
    except Exception:
        cursor = 0
    log("feeder start, cursor=%d, pending=%d, limit_watch=%s%s" % (cursor, len(_pending), LW_FROM or "нет",
        "" if (_lw is None or hasattr(_lw, "creds_mtime")) else " (старый: после смены входа сам не отпустит)"))
    while True:
        try:
            size = os.path.getsize(events_path())
        except OSError:
            time.sleep(1); continue
        if size < cursor:          # журнал ротирован/усечён — начинаем сначала
            cursor = 0
        if size == cursor:
            stall_step(cursor, size)
            if _pending:
                check_delivery()
            time.sleep(1); continue
        with open(events_path(), "rb") as f:
            f.seek(cursor)
            chunk = f.read(size - cursor)
        nl = chunk.rfind(b"\n")
        if nl < 0:
            time.sleep(0.5); continue
        cursor, lheld = login_step(cursor)   # потерян вход — держу, назад курсор, проба, «пропущено»
        if lheld:
            stall_step(cursor, size, why="вход потерян")
            time.sleep(5)
            continue
        if size < cursor:
            continue
        cursor, held = limit_step(cursor)   # держу, откат, проба раз в PROBE_S, «пропущено»
        if held:
            stall_step(cursor, size, why="лимит подписки")
            time.sleep(5)
            continue
        stall_step(cursor, size, why="сессия не принимает")
        if _pending:
            check_delivery()
        complete = chunk[:nl + 1]
        pos = cursor
        for raw in complete.split(b"\n")[:-1]:
            ln = len(raw) + 1
            try:
                e = json.loads(raw.decode("utf-8", "replace")) if raw.strip() else None
            except Exception:
                e = None
            if e and e.get("method") == "notifications/claude/channel":
                p = e.get("params") or {}
                m = p.get("meta") or {}
                if route_skip(m.get("chat_id")):
                    log_once("routed-%s" % m.get("chat_id"), "routed chat=%s — ведёт маршрутизатор, основной сессии не подаю" % m.get("chat_id"), every=3600)
                elif gate_message(p, m):
                    try:
                        _txt = envelope(p, m)
                        feed(_txt)
                        log("fed chat=%s msg=%s" % (m.get("chat_id"), m.get("message_id")))
                        if m.get("message_id"):
                            _now = time.time()
                            _pending["%s:%s" % (m.get("chat_id"), m.get("message_id"))] = {
                                "text": _txt, "first_ts": _now, "last_ts": _now, "tries": 1,
                                "backoff": DELIVERY_WAIT, "chat": m.get("chat_id"), "mid": m.get("message_id"),
                                "pid": session_pid()}
                            _save_pending()
                    except Exception as ex:
                        log_once("feed-failed", "сессия не принимает (%s) — жду, курсор на месте"
                                 % type(ex).__name__)
                        time.sleep(2)
                        break
            pos += ln
            try:
                with open(CUR, "w") as f:
                    f.write(str(pos))
            except Exception:
                pass
        cursor = pos


if __name__ == "__main__":
    main()
