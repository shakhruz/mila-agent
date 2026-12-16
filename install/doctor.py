#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Самодиагностика канала: почему бот молчит.

Когда канал не работает, человек видит тишину. Тишина одинакова во всех
случаях: нет токена, бот не добавлен в группу, включён режим приватности у
BotFather, забыт флаг запуска, умер демон, мост не читает журнал, права файлов
не те. Найти причину, не зная устройства, невозможно — а ставить это будут
люди, которые устройства не знают.

Сюда же входит учёт (records.py): базы разговоров и внешних трат проверяются
теми же тремя вопросами — есть ли файл, полна ли схема, растёт ли он. Учёт,
который перестал писать, выглядит как спокойный день.

Здесь проверяется каждое звено по очереди, и у каждой проверки есть ответ на
вопрос «что делать», а не только «плохо». Проверки идут от простого к сложному
и не прекращаются на первой ошибке: часто сломано не одно.

Ничего не чинит сам. Диагност, который лечит без спроса, — это не диагност.

  doctor.py            # проверить всё
  doctor.py --json     # для машины

Язык вывода — язык владельца: MILA_LANG, иначе "lang" из ~/work/owner.json, иначе LANG, иначе английский.
Строки — locales/<код>.json рядом (ru, en; нет строки — английская), новый язык — один файл.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mila_i18n  # noqa: E402 — рядом (install.sh кладёт в hooks вместе с locales/)

LOC = mila_i18n.load(os.environ.get("MILA_LOCALES") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales"))


def _lang():
    """Язык вывода: MILA_LANG → язык владельца (~/work/owner.json) → LANG/LC_ALL → en."""
    owner = None
    try:
        with open(os.environ.get("OWNER_JSON") or os.path.expanduser("~/work/owner.json"), encoding="utf-8") as f:
            owner = json.load(f).get("lang")
    except (OSError, ValueError, AttributeError):
        pass
    env = [(os.environ.get(k) or "").split(".")[0] for k in ("LC_ALL", "LANG")]
    return mila_i18n.pick(LOC, os.environ.get("MILA_LANG"), owner if isinstance(owner, str) else None, [e for e in env if e and e not in ("C", "POSIX")])


LANG = _lang()


def T(key):
    return mila_i18n.t(LOC, LANG, key)

STATE = os.environ.get("TELEGRAM_STATE_DIR",
                       os.path.expanduser("~/.claude/channels/telegram"))
ENV_FILE = os.path.join(STATE, ".env")
ACCESS = os.path.join(STATE, "access.json")
INBOUND = os.path.join(STATE, "inbound")
EVENTS = os.path.join(INBOUND, "events.jsonl")
CURSOR = os.path.join(INBOUND, "cursor")
CHATS_DIR = os.path.join(STATE, "chats")

OK, WARN, BAD = "ok", "warn", "bad"
INFO = "info"   # neither good nor bad: a state to be said plainly (not born yet)


class Report:
    def __init__(self):
        self.rows = []

    def add(self, level, name, detail, fix=""):
        self.rows.append({"level": level, "name": name, "detail": detail, "fix": fix})

    @property
    def bad(self):
        return [r for r in self.rows if r["level"] == BAD]

    @property
    def warn(self):
        return [r for r in self.rows if r["level"] == WARN]


def read_token():
    """Токен из окружения важнее файла — так же, как его читает сервер."""
    tok = os.environ.get("TELEGRAM_BOT_TOKEN")
    if tok:
        return tok.strip(), T("doctor.read_token.1")
    try:
        for line in open(ENV_FILE, encoding="utf-8"):
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"\''), ENV_FILE
    except OSError:
        pass
    return None, None


def api(token, method, timeout=12):
    url = (os.environ.get("TELEGRAM_API_ROOT") or "https://api.telegram.org") + "/bot%s/%s" % (token, method)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        # Токен не должен утечь в текст ошибки — его вырезаем всегда.
        msg = str(e).replace(token, "<token>") if token else str(e)
        return {"ok": False, "error": msg}


def running(pattern):
    """[(pid, командная строка)] — кроссплатформенно.

    `pgrep -fa` отдаёт командную строку на Linux и молча игнорирует -a на
    macOS, возвращая одни pid. Диагност, написанный на Linux, на macOS
    отвечал «код: неизвестно» и «сессия не найдена» при живых процессах —
    то есть врал ровно в том, ради чего его писали. Спрашиваем pid у pgrep,
    а команду у ps: так работает везде.
    """
    try:
        out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", pattern],   # только свои процессы: демон соседнего дома — не мой
                             capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return []
    pids = [p for p in out.split() if p.isdigit() and p != str(os.getpid())]
    rows = []
    for pid in pids:
        try:
            cmd = subprocess.run(["ps", "-p", pid, "-o", "command="],
                                 capture_output=True, text=True, timeout=8).stdout.strip()
        except Exception:
            cmd = ""
        if cmd and "pgrep" not in cmd:
            rows.append((pid, cmd))
    return rows


def check_token(rep):
    token, src = read_token()
    if not token:
        rep.add(BAD, T("doctor.token.1"), T("doctor.token.2"),
                T("doctor.token.3"))
        return None
    if not re.match(r"^\d{8,12}:[A-Za-z0-9_-]{30,}$", token):
        rep.add(BAD, T("doctor.token.1"), T("doctor.token.5") % len(token),
                T("doctor.token.6"))
        return None

    me = api(token, "getMe")
    if not me.get("ok"):
        # `%` связывает крепче, чем `or`: раньше выражение сводилось к
        # («…: %s» % error) or description, поэтому description не читался
        # никогда, а на живом отказе печаталось «None». «Unauthorized» и
        # «Conflict: terminated by other getUpdates» лечатся противоположно —
        # клиент выпускал новый токен там, где надо было убить второй процесс.
        rep.add(BAD, T("doctor.token.1"), T("doctor.token.8")
                % (me.get("description") or me.get("error") or T("doctor.token.9")),
                T("doctor.token.10"))
        return None
    u = me["result"]
    rep.add(OK, T("doctor.token.11"), T("doctor.token.12")
            % (u.get("username"), u.get("first_name"), src))
    return token


def check_privacy(rep, token):
    """Режим приватности решает, дойдут ли сообщения из групп вообще."""
    me = api(token, "getMe")
    u = me.get("result") or {}
    can_read = u.get("can_read_all_group_messages")
    if can_read is True:
        rep.add(OK, T("doctor.privacy.1"), T("doctor.privacy.2"))
    elif can_read is False:
        rep.add(WARN, T("doctor.privacy.1"),
                T("doctor.privacy.4"),
                T("doctor.privacy.5"))
    else:
        rep.add(WARN, T("doctor.privacy.1"), T("doctor.privacy.7"), "")


def check_access(rep):
    try:
        a = json.load(open(ACCESS, encoding="utf-8"))
    except FileNotFoundError:
        rep.add(WARN, T("doctor.access.1"), T("doctor.access.2"),
                T("doctor.access.3"))
        return
    except json.JSONDecodeError as e:
        rep.add(BAD, T("doctor.access.1"), T("doctor.access.5") % e,
                T("doctor.access.6"))
        return

    allow = a.get("allowFrom") or []
    owners = a.get("owners") or []
    groups = a.get("groups") or {}
    policy = a.get("dmPolicy", "pairing")

    if not allow:
        rep.add(WARN, T("doctor.access.7"), T("doctor.access.8"),
                T("doctor.access.9"))
    else:
        rep.add(OK, T("doctor.access.7"), T("doctor.access.11") % (len(allow), policy))

    if policy == "pairing" and allow:
        rep.add(WARN, T("doctor.access.7"), T("doctor.access.13"),
                T("doctor.access.14"))

    if len(allow) > 1 and not owners:
        rep.add(WARN, T("doctor.access.15"), T("doctor.access.16") % len(allow),
                T("doctor.access.17"))
    elif owners:
        rep.add(OK, T("doctor.access.15"), T("doctor.access.19") % (len(owners), len(allow)))

    rep.add(OK if groups else WARN, T("doctor.access.20"),
            T("doctor.access.21") % len(groups),
            "" if groups else T("doctor.access.22"))

    loud = [g for g, p in groups.items()
            if isinstance(p, dict) and p.get("requireMention") is False
            and not p.get("readOnly") and not p.get("observe")]
    if loud:
        rep.add(WARN, T("doctor.access.20"),
                T("doctor.access.24") % len(loud),
                T("doctor.access.25"))


def own_receivers(lines):
    """Только демон ЭТОГО дома: pid из <state>/receiver.pid; без файла — по TELEGRAM_STATE_DIR в окружении процесса.
    Соседняя Мила под тем же пользователем — не моя (у неё свой каталог состояния)."""
    try:
        mine = open(os.path.join(STATE, "receiver.pid")).read().strip()
    except OSError:
        mine = ""
    if mine and any(pid == mine for pid, _ in lines):
        return [(pid, cmd) for pid, cmd in lines if pid == mine]
    st = os.path.realpath(STATE); out = []
    for pid, cmd in lines:
        env = _proc_env(pid)
        if env is None:
            continue   # whose daemon this is cannot be told, and a daemon of this home always leaves receiver.pid: without it — not mine
        if os.path.realpath(env.get("TELEGRAM_STATE_DIR") or os.path.join(env.get("HOME") or os.path.expanduser("~"), ".claude/channels/telegram")) == st:
            out.append((pid, cmd))
    return out


def own_home(pid):
    """Процесс этого дома: HOME в его окружении — мой (соседняя Мила под тем же пользователем живёт в своём HOME).
    Окружение не прочитать (macOS) — считаю своим, как раньше."""
    env = _proc_env(pid)
    if env is None:
        return None   # unknown: the caller says so instead of a green or a red line
    return os.path.realpath(env.get("HOME") or "") == os.path.realpath(os.path.expanduser("~"))


def check_daemon(rep):
    """Демон и сессия не должны опрашивать Telegram одновременно."""
    lines = own_receivers(running("receiver.ts"))
    if not lines:
        rep.add(WARN, T("doctor.daemon.1"), T("doctor.daemon.2"),
                T("doctor.daemon.3"))
        return
    if len(lines) > 1:
        rep.add(BAD, T("doctor.daemon.1"), T("doctor.daemon.5") % len(lines),
                T("doctor.daemon.6"))
        return
    pid, cmd = lines[0]
    m = re.search(r"(\S+receiver\.ts)", cmd)
    src = m.group(1) if m else T("doctor.daemon.7")
    rep.add(OK, T("doctor.daemon.1"), T("doctor.daemon.9") % (pid, src))


def check_journal(rep):
    if not os.path.exists(EVENTS):
        rep.add(WARN, T("doctor.journal.1"), T("doctor.journal.2"), T("doctor.journal.3"))
        return
    size = os.path.getsize(EVENTS)
    age = time.time() - os.path.getmtime(EVENTS)
    rep.add(OK, T("doctor.journal.1"), T("doctor.journal.5")
            % (size, int(age // 60)))

    try:
        cur = int(open(CURSOR).read().strip() or 0)
    except Exception:
        cur = 0
    behind = size - cur
    if behind > 0:
        rep.add(WARN, T("doctor.journal.6"), T("doctor.journal.7") % behind,
                T("doctor.journal.8"))
    else:
        rep.add(OK, T("doctor.journal.6"), T("doctor.journal.10"))


def check_state_place(rep):
    """The channel folder comes from TELEGRAM_STATE_DIR. When that variable points outside this home's Claude folder, every line
    below is about ANOTHER home's channel (a trial install started from a living Mila's shell inherits her variable)."""
    if not os.environ.get("TELEGRAM_STATE_DIR"):
        return
    claude = os.path.realpath(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))
    st = os.path.realpath(STATE)
    if st != claude and not st.startswith(claude + os.sep):
        rep.add(WARN, T("doctor.state.1"), T("doctor.state.2") % STATE, T("doctor.state.3"))


def acl_readers(path):
    """Named readers of a file given by an access list (ACL), when that is ALL the list does: every named entry is read-only and
    the owning group and everyone else have nothing. → the list of names, or None (no getfacl, no named entries, or the list lets
    somebody write — then the plain rule about extra bits stands). With an ACL the group bits of the mode are the list's mask,
    not the group's rights: «660» on such a file does not mean the group may write."""
    try:
        out = subprocess.run(["getfacl", "-cp", path], capture_output=True, text=True, timeout=8)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    names = []
    for line in out.stdout.splitlines():
        line = line.split("#")[0].strip()
        if not line: continue
        parts = line.split(":")
        if len(parts) != 3: return None
        kind, who, perm = parts
        if kind in ("user", "group") and who:
            if perm[:3] != "r--": return None          # a named entry that may write or execute: not «readers»
            names.append(who if kind == "user" else "group " + who)
        elif kind == "group" and not who:
            if perm[:3] != "---": return None          # the owning group itself has rights
        elif kind == "other":
            if perm[:3] != "---": return None
    return names or None


def check_perms(rep):
    """Кто может писать в журнал — говорит голосом Telegram."""
    targets = (
        (STATE, 0o700), (INBOUND, 0o700), (CHATS_DIR, 0o700),
        (EVENTS, 0o600), (ENV_FILE, 0o600), (ACCESS, 0o600),
        (os.path.join(STATE, "auth-log.jsonl"), 0o600),
        (os.path.join(STATE, "permission-log.jsonl"), 0o600),
        (os.path.join(STATE, "permissions.json"), 0o600),
    )
    for path, want in targets:
        if not os.path.exists(path):
            continue
        st = os.stat(path)
        mode = st.st_mode & 0o777
        name = os.path.basename(path) or path
        # Сравнивать числом нельзя: 0444 меньше 0600, а читать токен всему
        # миру оно разрешает. Смотреть надо на биты, которых быть не должно.
        extra = mode & ~want
        readers = acl_readers(path) if path == EVENTS and extra and not (extra & 0o007) else None
        if readers:
            # the journal is read by named readers through an access list (a server's own watcher): said in yellow with the names,
            # not in red — the token and the access list never get this allowance
            rep.add(WARN, T("doctor.perms.1"), T("doctor.perms.7") % (name, mode, ", ".join(readers)[:120]), T("doctor.perms.8"))
        elif extra:
            rep.add(BAD, T("doctor.perms.1"), T("doctor.perms.2") % (name, mode, extra),
                    T("doctor.perms.3") % (want, path))
        elif st.st_uid != os.getuid():
            rep.add(BAD, T("doctor.perms.1"), T("doctor.perms.5")
                    % (name, st.st_uid),
                    T("doctor.perms.6")
                    % path)
        else:
            rep.add(OK, T("doctor.perms.1"), "%s — %o" % (name, mode))


TURNS_LABEL = "com.milagpt.turns-collect"
TURNS_UNIT = "mila-turns-collect.timer"


def timer_installed():
    """(стоит ли, чем именно, мой ли). Спрашиваем ту службу, что есть на машине. Имя службы одно на пользователя: у двух Мил под
    одним пользователем служба одна, и смотрит она в дом той, что ставилась последней. «Мой» — когда в описании службы стоит путь
    к turns_collect.py ЭТОГО дома; описание не прочитать — None (не знаю)."""
    mine = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "hooks", "turns_collect.py")
    try:
        if sys.platform == "darwin":
            r = subprocess.run(["launchctl", "list", TURNS_LABEL],
                               capture_output=True, text=True, timeout=8)
            text, how = r.stdout, "launchd " + TURNS_LABEL
        else:
            r = subprocess.run(["systemctl", "--user", "is-enabled", TURNS_UNIT],
                               capture_output=True, text=True, timeout=8)
            how = "systemd " + TURNS_UNIT
            text = subprocess.run(["systemctl", "--user", "cat", TURNS_UNIT.replace(".timer", ".service")],
                                  capture_output=True, text=True, timeout=8).stdout if r.returncode == 0 else ""
        if r.returncode != 0:
            return False, how, None
        paths = re.findall(r"(/[^\s\"';]*turns_collect\.py)", text)
        if not paths:
            return True, how, None
        return True, how, any(os.path.realpath(x) == os.path.realpath(mine) for x in paths)
    except Exception:
        return False, "", None


def check_turns_timer(rep):
    """Часовой сбор: стоит ли таймер и отработал ли он за последние два часа.

    Две проверки, а не одна: загруженный таймер, который падает на старте,
    выглядит здоровым в любом списке служб, а отметка о сборе без таймера
    означает, что кто-то собрал руками один раз и на этом успокоился.
    """
    on, how, mine = timer_installed()
    if on and mine is False:
        # a service with this name is loaded, but it collects ANOTHER home (two Milas under one user): for this home there is no timer
        rep.add(WARN, T("doctor.turns_timer.1"), T("doctor.turns_timer.13") % how, T("doctor.turns_timer.14"))
        on = False
    elif on:
        rep.add(OK, T("doctor.turns_timer.1"), T("doctor.turns_timer.2") % how)
    else:
        rep.add(WARN, T("doctor.turns_timer.1"), T("doctor.turns_timer.4"),
                T("doctor.turns_timer.5"))

    try:
        import records
        path = os.path.join(records.RECORDS_DIR, "turns-collect-last.json")
        with open(path, encoding="utf-8") as f:
            last = json.load(f)
    except (OSError, ValueError, ImportError):
        if on:
            rep.add(WARN, T("doctor.turns_timer.6"), T("doctor.turns_timer.7"),
                    T("doctor.turns_timer.8")
                    % os.path.expanduser("~/.claude"))
        return

    age_h = (time.time() - (last.get("finished_ts") or 0)) / 3600.0
    detail = (T("doctor.turns_timer.9")
              % (str(last.get("finished_at"))[:19].replace("T", " "),
                 last.get("took_sec") or 0, last.get("seen") or 0,
                 last.get("written") or 0))
    if age_h > 2:
        rep.add(WARN, T("doctor.turns_timer.6"), T("doctor.turns_timer.11") % (age_h, detail),
                T("doctor.turns_timer.12"))
    else:
        rep.add(OK, T("doctor.turns_timer.6"), detail)


def check_scheduler(rep):
    """Планировщик: если задачи стоят, служба должна проходить по этому дому каждую минуту.

    Задача в расписании без работающей службы — обещание, которое не сбудется, и выглядит оно точно так же, как
    обещание, которое сбудется. Отличить можно по одному: оставляет ли служба свежую отметку прохода.
    """
    work = os.path.expanduser(os.environ.get("MILA_WORK") or "~/work")
    try:
        with open(os.path.join(work, "schedule", "jobs.json"), encoding="utf-8") as f:
            jobs = [j for j in (json.load(f).get("jobs") or []) if isinstance(j, dict) and j.get("enabled", True)]
    except (OSError, ValueError, AttributeError):
        jobs = []
    if not jobs:
        rep.add(OK, T("doctor.scheduler.1"), T("doctor.scheduler.2"))
        return
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.path.join(here, "..", "skills", "raspisanie"), os.path.expanduser("~/.claude/skills/raspisanie")):
        if os.path.isfile(os.path.join(base, "cronspec.py")) and base not in sys.path:
            sys.path.insert(0, base)
    try:
        import cronspec
        dom = os.path.dirname(os.path.realpath(work))
        if hasattr(cronspec, "alive"):
            ok, at, by = cronspec.alive(dom)
        else:                         # an older skill beside a newer doctor (an update half-way): the pass mark alone, as before
            at = cronspec.last_beat(dom); by = "beat" if at is not None else None
            ok = at is not None and time.time() - at.timestamp() <= cronspec.BEAT_FRESH
    except ImportError:
        ok, at, by = False, None, None
    if ok and by == "delivery":      # the pass mark is not visible from this home (a container without the folder), but jobs arrive
        rep.add(OK, T("doctor.scheduler.1"), T("doctor.scheduler.7") % at.astimezone().strftime("%d.%m %H:%M"))
    elif ok:
        rep.add(OK, T("doctor.scheduler.1"), T("doctor.scheduler.3") % at.astimezone().strftime("%H:%M"))
    else:
        when = T("doctor.scheduler.6") if at is None else at.astimezone().strftime("%d.%m %H:%M")
        rep.add(WARN, T("doctor.scheduler.1"), T("doctor.scheduler.4") % (len(jobs), when), T("doctor.scheduler.5"))


BACKUP_UNIT, BACKUP_LABEL = "mila-backup.timer", "com.milagpt.backup"


def _platform():
    """Чей менеджер служб спрашивать: sys.platform; MILA_PLATFORM=darwin|linux — для тестов, чтобы ветка launchd проверялась и на Linux."""
    return os.environ.get("MILA_PLATFORM") or sys.platform


def backup_timer_installed():
    """Стоит ли ночной таймер копии (install.sh ставит его): systemd --user is-enabled или launchctl list. Ошибка — False."""
    try:
        if _platform() == "darwin":
            r = subprocess.run(["launchctl", "list", BACKUP_LABEL], capture_output=True, text=True, timeout=8)
        else:
            r = subprocess.run(["systemctl", "--user", "is-enabled", BACKUP_UNIT], capture_output=True, text=True, timeout=8)
        return r.returncode == 0
    except Exception:
        return False


FULL_MAX_DAYS = 8   # тот же порог, что в backup.py status


def backup_timer_full():
    """Настроена ли в ночной задаче полная репетиция: читаем тот же файл, что пишет install.sh (служба systemd или plist launchd).
    True — в команде есть verify с --write-on или --write; False — файл есть, а полной репетиции в нём нет (таймер поставлен
    до её появления); None — файла нет или он не читается: сказать нечего."""
    home = os.path.expanduser("~")
    p = (os.path.join(home, "Library", "LaunchAgents", BACKUP_LABEL + ".plist") if _platform() == "darwin"
         else os.path.join(home, ".config", "systemd", "user", "mila-backup.service"))
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            text = f.read(65536)
    except OSError:
        return None
    if _platform() == "darwin":      # plist: команда может быть одной строкой или разбита на аргументы — читаем значения подряд
        text = " ".join(re.findall(r"<string>(.*?)</string>", text, re.S))
    return bool(re.search(r"backup\.py\s+verify\b[^\n<'&;|]*--write(?:-on\s+[1-7]\b|(?![-\w]))", text))


def _full_rehearsal_age(out):
    """Отметка последней удачной полной репетиции (.last-full-verify.json рядом с архивами) → (сколько суток назад, «ДД.ММ ЧЧ:ММ»);
    отметки нет или она нечитаема → (None, None): полной репетиции ещё не было."""
    try:
        with open(os.path.join(out, ".last-full-verify.json"), encoding="utf-8") as f:
            ft = time.mktime(time.strptime(json.load(f)["t"][:19], "%Y-%m-%dT%H:%M:%S"))
    except (OSError, ValueError, KeyError, TypeError):
        return None, None
    return (time.time() - ft) / 86400.0, time.strftime("%d.%m %H:%M", time.localtime(ft))


def check_backup(rep):
    """Копия дома: есть ли свежий архив и репетировалось ли восстановление (отметка `backup verify` рядом с архивами).

    Копия, которую никто не пробовал открыть, — надежда, а не копия; и копия без ночного расписания — тоже: её делают руками
    раз, а потом забывают. Поэтому строка смотрит на три вещи: возраст последнего архива, итог последней репетиции и есть ли
    в Планировщике задача про копию.
    """
    out = os.path.expanduser(os.environ.get("MILA_BACKUP_OUT") or "~/mila-backups")
    try:
        names = sorted(n for n in os.listdir(out) if n.endswith((".tar.gz", ".tar.gz.cms")))
    except OSError:
        names = []
    work = os.path.expanduser(os.environ.get("MILA_WORK") or "~/work")
    try:
        with open(os.path.join(work, "schedule", "jobs.json"), encoding="utf-8") as f:
            jobs = [j for j in (json.load(f).get("jobs") or []) if isinstance(j, dict) and j.get("enabled", True)]
    except (OSError, ValueError, AttributeError):
        jobs = []
    scheduled = backup_timer_installed() or any(re.search(r"backup(\.py)?\s+(run|verify)|mila backup", str(j.get("text", "")), re.I) for j in jobs)
    hint = "" if scheduled else T("doctor.backup.13")
    if not names:
        rep.add(WARN, T("doctor.backup.1"), T("doctor.backup.2"), T("doctor.backup.3") + ("" if scheduled else " " + hint))
        return
    latest = max(names, key=lambda n: os.path.getmtime(os.path.join(out, n)))
    last = os.path.getmtime(os.path.join(out, latest))
    age_h = (time.time() - last) / 3600.0
    when = time.strftime("%d.%m %H:%M", time.localtime(last))
    held = sum(os.path.getsize(os.path.join(out, n)) for n in names)
    size_s = " · " + T("doctor.backup.15") % (len(names), "%.1f GB" % (held / 1024 ** 3) if held >= 1024 ** 3 else "%.0f MB" % (held / 1024 ** 2))
    try:
        with open(os.path.join(out, ".last-verify.json"), encoding="utf-8") as f:
            m = json.load(f)
        vt = time.mktime(time.strptime(m["t"][:19], "%Y-%m-%dT%H:%M:%S")); v_age_h = (time.time() - vt) / 3600.0; verdict = m.get("verdict")
    except (OSError, ValueError, KeyError, TypeError):
        m, v_age_h, verdict = None, None, None
    if age_h > 48:
        rep.add(WARN, T("doctor.backup.1"), T("doctor.backup.4") % (when, age_h) + size_s, T("doctor.backup.5") + ("" if scheduled else " " + hint))
        return
    if m is None:
        rep.add(WARN, T("doctor.backup.1"), T("doctor.backup.6") % when + size_s, T("doctor.backup.7") + ("" if scheduled else " " + hint))
        return
    vwhen = time.strftime("%d.%m %H:%M", time.localtime(vt))
    if verdict == "red":
        rep.add(BAD, T("doctor.backup.1"), T("doctor.backup.8") % (vwhen, (m.get("line") or "")[:90]) + size_s, T("doctor.backup.9"))
        return
    # Полная репетиция (с записью во временный дом) — раз в неделю; проба каждую ночь зелёная, а полная может молча не состояться
    # (машина спала в воскресенье, копия упала). Её отметку пишет backup.py; старше FULL_MAX_DAYS суток — красная строка.
    full_days, fwhen = _full_rehearsal_age(out)
    if full_days is not None and (full_days < 0 or full_days > FULL_MAX_DAYS):
        rep.add(BAD, T("doctor.backup.1"), T("doctor.backup.16") % (max(0, int(full_days)), fwhen) + size_s, T("doctor.backup.17"))
        return
    if m.get("archive") != latest:
        rep.add(WARN, T("doctor.backup.1"), T("doctor.backup.14") % (latest, m.get("archive") or "—", vwhen) + size_s, T("doctor.backup.7") + ("" if scheduled else " " + hint))
        return
    if v_age_h > 48:
        rep.add(WARN, T("doctor.backup.1"), T("doctor.backup.10") % (when, vwhen) + size_s, T("doctor.backup.7") + ("" if scheduled else " " + hint))
        return
    # Полной репетиции ещё не было. Таймер её делает — подождём воскресенья (зелёная с пометкой). Таймер стоит, но поставлен
    # до её появления (в команде нет --write-on) — она не случится никогда: жёлтая, с тем, что сделать.
    if full_days is None and backup_timer_full() is False:
        rep.add(WARN, T("doctor.backup.1"), T("doctor.backup.19") % (when, vwhen) + size_s, T("doctor.backup.20"))
        return
    rep.add(OK, T("doctor.backup.1"), T("doctor.backup.11") % (when, vwhen) + ("" if verdict == "green" else " " + T("doctor.backup.12"))
            + (" · " + T("doctor.backup.18") if full_days is None else "") + size_s, "" if scheduled else hint)


def check_records(rep):
    """Учёт: обе базы на месте, схема полная, пишутся и не пустеют.

    Молчащий учёт выглядит точно так же, как учёт, которому нечего записать.
    Отличить их можно только по трём вещам: есть ли файл, растёт ли он, и не
    пропали ли колонки. Все три проверяем здесь, потому что заметить пропажу
    самому невозможно — отчёт по пустой базе выглядит как спокойный день.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    st = None
    for d in (os.path.join(os.path.expanduser("~"), ".claude", "hooks"), here):
        if os.path.exists(os.path.join(d, "records.py")):
            sys.path.insert(0, d)
            try:
                import records
                st = records.state()
            except Exception as e:
                rep.add(BAD, T("doctor.records.1"), T("doctor.records.2") % e,
                        T("doctor.records.3"))
                return
            break
    if st is None:
        rep.add(WARN, T("doctor.records.1"), T("doctor.records.5"),
                T("doctor.records.6"))
        return

    t, e = st["turns"], st["external"]

    if not t["exists"]:
        rep.add(WARN, T("doctor.records.7"), T("doctor.records.8"),
                T("doctor.records.9"))
    elif t["error"]:
        rep.add(BAD, T("doctor.records.7"), t["error"],
                T("doctor.records.11"))
    elif t["missing_columns"]:
        rep.add(BAD, T("doctor.records.7"),
                T("doctor.records.13") % ", ".join(t["missing_columns"]),
                T("doctor.records.14"))
    else:
        age = ""
        if t["last_ts"]:
            hours = (time.time() - t["last_ts"]) / 3600.0
            age = T("doctor.records.15") % hours
        rep.add(OK, T("doctor.records.7"), "%d %s%s"
                % (t["rows"], records.plural(t["rows"], T("doctor.records.17"), T("doctor.records.18"), T("doctor.records.19")), age))
        if t["rows"] and t["last_ts"] and time.time() - t["last_ts"] > 36 * 3600:
            rep.add(WARN, T("doctor.records.7"), T("doctor.records.21"),
                    T("doctor.records.22"))
        if t["mode"] and t["mode"] & ~0o600:
            rep.add(BAD, T("doctor.records.7"), T("doctor.records.24") % t["mode"],
                    T("doctor.records.25") % t["path"])

    if not e["exists"]:
        rep.add(WARN, T("doctor.records.26"), T("doctor.records.27"),
                T("doctor.records.28"))
    elif e["error"]:
        rep.add(BAD, T("doctor.records.26"), e["error"], T("doctor.records.30"))
    else:
        rep.add(OK, T("doctor.records.26"),
                "%d %s%s" % (e["rows"],
                             records.plural(e["rows"], T("doctor.records.32"), T("doctor.records.33"), T("doctor.records.34")),
                             "" if e["rows"] else T("doctor.records.35")))

    check_turns_timer(rep)

    if st["shrunk"]:
        rep.add(BAD, T("doctor.records.1"), T("doctor.records.37") % "; ".join(st["shrunk"]),
                T("doctor.records.38"))

    if st["text_policy"] != "full":
        rep.add(WARN, T("doctor.records.39"),
                T("doctor.records.40") % st["text_policy"],
                T("doctor.records.41"))

    # Эталон обновляем ПОСЛЕ проверки: иначе усохшая база тут же становится
    # новой нормой и претензии больше никогда не будет.
    try:
        import records as _r
        _r.save_watermark(st)
    except Exception:
        pass


def _proc_env(pid):
    """Окружение процесса своего пользователя (/proc/<pid>/environ) → dict или None (нет доступа / не Linux)."""
    try:
        raw = open("/proc/%s/environ" % pid, "rb").read().split(b"\0")
        return dict(x.decode("utf-8", "replace").split("=", 1) for x in raw if b"=" in x)
    except OSError:
        pass
    # macOS: no /proc. `ps -E` prints the environment of the user's own processes after the command; only the two names the
    # doctor needs are taken out of it. Nothing found — None: «whose process this is» stays unknown, and unknown is never «mine».
    try:
        out = subprocess.run(["ps", "-p", str(pid), "-wwE", "-o", "command="], capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return None
    env = {}
    for k in ("TELEGRAM_STATE_DIR", "HOME"):
        m = re.search(r"(?:^|\s)%s=(\S+)" % k, out)
        if m: env[k] = m.group(1)
    return env if "HOME" in env else None


def check_switches(rep, daemon_env="auto", home=None):
    """
    «включено в настройке, но не работает». Каждая строка — что включено, чего не хватает, что сделать."""
    home = home or os.path.expanduser("~")
    try:
        a = json.load(open(ACCESS, encoding="utf-8"))
    except (OSError, ValueError):
        a = {}
    cc = ((a.get("guestDm") or {}).get("cc") or {}) if (a.get("guestDm") or {}).get("enabled") else {}
    if cc.get("enabled"):
        if daemon_env == "auto":
            lines = running("receiver.ts")
            daemon_env = _proc_env(lines[0][0]) if lines else None
        if daemon_env is None:
            rep.add(WARN, T("doctor.switches.1"), T("doctor.switches.2"),
                    T("doctor.switches.3"))
        elif daemon_env.get("MILAT_GUEST_CC") != "1":
            rep.add(BAD, T("doctor.switches.1"), T("doctor.switches.5"),
                    T("doctor.switches.6"))
        else:
            rep.add(OK, T("doctor.switches.1"), T("doctor.switches.8"))
        for key, what in (("keyFile", T("doctor.switches.9")), ("systemPromptFile", T("doctor.switches.10"))):
            f = cc.get(key)
            if not f or not os.path.isfile(f):
                rep.add(BAD, T("doctor.switches.1"), T("doctor.switches.12") % (what, f or T("doctor.switches.13")), T("doctor.switches.14") % key)
        if cc.get("knowledgeDir") and not os.path.isdir(cc["knowledgeDir"]):
            rep.add(WARN, T("doctor.switches.1"), T("doctor.switches.16") % cc["knowledgeDir"], T("doctor.switches.17"))
        if cc.get("cardToRazbor") and not cc.get("handoffFile"):
            rep.add(BAD, T("doctor.switches.1"), T("doctor.switches.19"),
                    T("doctor.switches.20"))
        st = cc.get("students")
        if isinstance(st, dict) and not (st.get("systemPromptFile") and st.get("knowledgeDir")):
            rep.add(WARN, T("doctor.switches.21"), T("doctor.switches.22"), T("doctor.switches.23"))
    try:
        j = json.load(open(os.path.join(home, ".claude", "jev.json"), encoding="utf-8"))
    except (OSError, ValueError):
        j = {}
    if j.get("mode") in ("shadow", "main") and not j.get("url"):
        rep.add(WARN, "Jev", T("doctor.switches.24") % j["mode"], T("doctor.switches.25"))
    try:
        u = json.load(open(os.path.join(home, ".claude", "mila-update.json"), encoding="utf-8"))
    except (OSError, ValueError):
        u = None
    if u is not None and u.get("channel", "stable") != "manual" and not u.get("owner_chat"):
        rep.add(WARN, T("doctor.switches.26"), T("doctor.switches.27"),
                T("doctor.switches.28"))


def check_flag(rep):
    """Подключён ли канал к сессии.

    Искать флаг в командной строке `claude` бесполезно: под шаблон «claude»
    попадают все процессы, у которых в пути есть каталог .claude — демон,
    отправитель, сам MCP-сервер. Точный признак другой: если канал подключён,
    Claude Code ЗАПУСТИЛ mcp-сервер плагина. Нет процесса — нет канала,
    сколько бы флагов ни было в команде.
    """
    # Живой сервер выглядит как «bun server.ts» — без единого упоминания
    # канала: рабочий каталог задан отдельно, в команде его не видно.
    # Поэтому смотрим на две улики: сам server.ts и запускающую его строку
    # «bun run --cwd <плагин> ... start», где имя канала как раз есть.
    cand = running("server.ts") + [(pid, cmd) for pid, cmd in running("--cwd") if "telegram" in cmd and "start" in cmd]
    whose = [own_home(pid) for pid, _ in cand]   # MCP соседнего дома — не канал этой сессии
    if any(w is True for w in whose):
        rep.add(OK, T("doctor.flag.1"), T("doctor.flag.2"))
        return
    sess = [(pid, cmd) for pid, cmd in running("claude") if re.search(r"/(claude)(\s|$)", cmd)]
    swhose = [own_home(pid) for pid, _ in sess]
    if any(w is None for w in whose + swhose) and not any(w is True for w in swhose):
        # processes are there, but whose they are cannot be told (another Mila may live under this user): say exactly that
        rep.add(WARN, T("doctor.flag.1"), T("doctor.flag.9"), T("doctor.flag.10"))
        return
    sessions = [cmd for (pid, cmd), w in zip(sess, swhose) if w is True]
    if sessions:
        rep.add(BAD, T("doctor.flag.1"), T("doctor.flag.4"),
                T("doctor.flag.5"))
    else:
        rep.add(WARN, T("doctor.flag.1"), T("doctor.flag.7"),
                T("doctor.flag.8"))


def main():
    ap = argparse.ArgumentParser(description=T("doctor.main.1"))
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    rep = Report()
    # Not born yet: no token anywhere and nobody paired. That is the ordinary state between the install and `mila onboard`,
    # not a breakage: one plain line says what to do, and the checks that only make sense for a living channel are not run.
    unborn = not read_token()[0] and not os.path.exists(ACCESS)
    check_state_place(rep)
    if unborn:
        rep.add(INFO, T("doctor.unborn.1"), T("doctor.unborn.2"), T("doctor.unborn.3"))
    else:
        token = check_token(rep)
        if token:
            check_privacy(rep, token)
        check_access(rep)
        check_daemon(rep)
        check_journal(rep)
    check_perms(rep)
    check_records(rep)
    check_scheduler(rep)
    check_backup(rep)
    check_switches(rep)
    if not unborn:
        check_flag(rep)

    if args.as_json:
        json.dump({"rows": rep.rows, "bad": len(rep.bad), "warn": len(rep.warn), "unborn": unborn},
                  sys.stdout, ensure_ascii=False, indent=1)
        print()
        return 1 if rep.bad else 0

    mark = {OK: "🟢", WARN: "🟡", BAD: "🔴", INFO: "⚪"}
    print(T("doctor.main.2") % STATE)
    print()
    for r in rep.rows:
        print("%s %s %s" % (mark[r["level"]], pad(r["name"], 18), r["detail"]))
        if r["fix"]:
            for i, chunk in enumerate(wrap(r["fix"], 66)):
                print("   %s %s" % ("→" if i == 0 else " ", chunk))
    print()
    if unborn and not rep.bad:
        print(T("doctor.main.6"))
    elif rep.bad:
        print(T("doctor.main.3") % len(rep.bad))
    elif rep.warn:
        print(T("doctor.main.4") % len(rep.warn))
    else:
        print(T("doctor.main.5"))
    return 1 if rep.bad else 0


def cells(s):
    """Ширина на экране: иероглиф и полноширинный знак — две клетки."""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def pad(s, width):
    """Дополнить до ширины на экране (китайский вывод ровный, как русский)."""
    return s + " " * max(0, width - cells(s))


def wrap(text, width):
    """Перенос по клеткам; слово шире строки (китайский без пробелов) режется по знакам."""
    out, line = [], ""
    for w in text.split():
        while cells(w) > width:                       # длинный кусок без пробелов — по знакам
            room = width - cells(line) - (1 if line else 0)
            cut, n = "", 0
            for ch in w:
                if n + cells(ch) > max(room, 1):
                    break
                cut, n = cut + ch, n + cells(ch)
            asc = lambda c: c.isascii() and (c.isalnum() or c in "@_./-")
            if cut and len(cut) < len(w) and asc(cut[-1]) and asc(w[len(cut)]):   # не рвать @имя, путь, слово латиницей
                k = len(cut)
                while k and asc(cut[k - 1]):
                    k -= 1
                cut = cut[:k] or cut
            if not cut:
                out.append(line); line = ""; continue
            out.append((line + " " + cut).strip()); line = ""; w = w[len(cut):]
        if line and cells(line) + 1 + cells(w) > width:
            out.append(line); line = w
        else:
            line = (line + " " + w).strip()
    if line:
        out.append(line)
    return out


if __name__ == "__main__":
    sys.exit(main())
