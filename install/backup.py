#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Бэкап того, что нельзя восстановить.

Код лежит в git, модель живёт у поставщика, а вот это — нигде: журнал
входящих, карточки чатов с договорённостями, реестр доступов, скиллы,
собранные из боевых ошибок, журнал расхода. Потерять сервер значит потерять
именно память, а не программу.

Начинаем со `status`, а не с самих бэкапов: сначала честный ответ на вопрос
«что и когда сохранено», потом уже сохранение. Бэкап, о котором никто не
знает, работает ли он, — это не бэкап, а надежда.

Секреты в архив НЕ попадают: токен бота и ключи остаются на машине. Архив
переживает и переезжает, а секрет, уехавший в архив, потом всплывает в
чужой копии.

  backup.py status          # что сохранено, когда, чего не хватает
  backup.py run             # создать архив
  backup.py run --to user@host:<archives>   # и отправить копию
  backup.py run --out DIR   # положить в конкретное место
  backup.py list            # какие архивы есть
  backup.py restore --file АРХИВ [--key КЛЮЧ] [--dry-run]   # на новой машине: разложить копию по местам
  backup.py pd-key --dest ПАПКА   # отдельная копия ключа хранилища личных данных — в отдельное место, не в архив
  backup.py verify [--file АРХИВ] [--key КЛЮЧ] [--write | --write-on 1-7]   # репетиция: восстановится ли последняя копия (во временном доме; --write — с настоящей записью)
"""
import argparse
import contextlib
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zlib
from datetime import date, datetime, timezone

CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude"))
STATE = os.environ.get("TELEGRAM_STATE_DIR",
                       os.path.join(CLAUDE_DIR, "channels", "telegram"))
DEFAULT_OUT = os.path.expanduser(os.environ.get("MILA_BACKUP_OUT") or "~/mila-backups")   # та же папка смотрит и mila doctor

# Что кладём. Каждая строка — ответ на вопрос «что нельзя восстановить, если
# машины не станет».
ITEMS = [
    ("skills",       os.path.join(CLAUDE_DIR, "skills"),
     "навыки — правила, собранные из боевых ошибок"),
    ("hooks",        os.path.join(CLAUDE_DIR, "hooks"),
     "хуки и инструменты комплекта"),
    ("settings",     os.path.join(CLAUDE_DIR, "settings.json"),
     "настройки сессии"),
    ("chats",        os.path.join(STATE, "chats"),
     "карточки чатов: назначение, участники, договорённости"),
    ("registry",     os.path.join(STATE, "CHATS.md"),
     "реестр подключённых чатов"),
    ("access",       os.path.join(STATE, "access.json"),
     "кто допущен и в каком режиме"),
    ("auth-log",     os.path.join(STATE, "auth-log.jsonl"),
     "журнал авторизаций — кто, когда, что решил"),
    ("journal",      os.path.join(STATE, "inbound", "events.jsonl"),
     "журнал входящих: вся переписка, пришедшая через канал"),
    ("usage",        os.path.join(CLAUDE_DIR, "usage-log.jsonl"),
     "журнал расхода"),
    ("prices",       os.path.join(CLAUDE_DIR, "prices.json"),
     "таблица цен"),
]

# Рабочая папка и память сессии — то, что Мила знает о деле и о человеке. Без них копия возвращает журналы и навыки,
# а на новой машине Мила ничего не помнит (репетиция восстановления: 0 из 5 проверочных файлов).
WORK = os.environ.get("MILA_WORK") or os.path.expanduser("~/work")
ITEMS += [
    ("work",         WORK,
     "рабочая папка: память, планы, документы, журнал дел"),
    ("memory",       os.path.join(CLAUDE_DIR, "projects"),
     "память сессии (projects/*/memory), без транскриптов"),
]
# Чего в каталогах не берём: служебное (собирается заново) и места, где лежат ключи.
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".cache", "venv", ".venv"}
KEY_DIRS = {"secrets", ".ssh", ".gnupg", ".aws"}
SKIPPED_SHOWN = 200   # сколько пропущенных называем в описи поимённо; счёт — полный


def max_file_bytes():
    """Потолок на один файл каталога (МБ, MILA_BACKUP_MAX_FILE_MB, по умолчанию 50): файл читается в память целиком,
    а видео и выгрузки в рабочей папке раздувают копию. Пропущенное не теряется молча — оно названо в описи."""
    try:
        return max(1, int(os.environ.get("MILA_BACKUP_MAX_FILE_MB", "50"))) * 1024 * 1024
    except ValueError:
        return 50 * 1024 * 1024


# Не кладём никогда. Не «забыли», а решили.
# Ключ хранилища личных данных (навык pd-vault). Само хранилище лежит в рабочей папке и в копию идёт,
# ключ — никогда: ключ рядом с хранилищем делает шифрование бессмысленным. Его держат отдельной копией в отдельном месте
# (backup.py pd-key --dest …); в общей копии — только предупреждение «ключ хранится отдельно». Значение ключа не печатается нигде.
PD_KEY = os.path.expanduser(os.environ.get("PD_KEY") or "~/.config/mila/pd.key")
PD_VAULT = os.path.expanduser(os.environ.get("PD_VAULT") or os.path.join(WORK, "state", "pd", "vault.enc"))
PD_MARK = ".pd-key-copy.json"   # отметка рядом с архивами: где лежит отдельная копия ключа и когда сделана (самого ключа в ней нет)
PD_WARN = "ключ хранилища личных данных в эту копию не входит — хранится отдельно; без него ярлыки ⟦…⟧ не раскрыть"

NEVER = [
    (PD_KEY, "ключ хранилища ПДн"),
    (os.path.join(STATE, ".env"), "токен бота"),
    (os.path.expanduser("~/.claude/.credentials.json"), "учётные данные"),
]

# Секрет живёт не только в файле с именем «.env». Он лежит внутри settings.json
# (блок env — штатное место ключа модели), внутри журнала входящих (человек
# прислал ключ в чат), внутри карточки чата, куда его переписали. Исключить
# файл по имени недостаточно: надо чистить содержимое.
KEY_WORDS = {"TOKEN", "SECRET", "SECRETS", "PASSWORD", "APIKEY"}
NOT_AFTER = {"HINT", "USED", "COUNT", "COUNTS"}


def is_key_name(name):
    """A field name that holds a key: the key word is a whole part of the name — parts split by «_», «-» and by a change of case
    (botToken, clientSecret, accessToken — JS configs); «secretary», TOKENS_USED, next_page_token, password_hint are not keys."""
    parts = [x for x in re.split(r"[_\-]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)) if x]
    up = [x.upper() for x in parts]
    joined = []   # «API» + «KEY» → «APIKEY» as one part
    for x in up:
        if x == "KEY" and joined and joined[-1] == "API": joined[-1] = "APIKEY"
        else: joined.append(x)
    for i, x in enumerate(joined):
        if x in KEY_WORDS:
            if x == "TOKEN" and i and joined[i - 1] == "PAGE": continue
            if any(y in NOT_AFTER for y in joined[i + 1:]): continue
            return True
    return False


SECRET_PATTERNS = [
    (re.compile(r"\bsk[-_][A-Za-z0-9][A-Za-z0-9_-]{18,}", re.I), "api-key"),
    (re.compile(r"\b(?:pk|rk|tok|glpat|dop_v1|npm|shpat|shpss)[-_]"
                r"[A-Za-z0-9][A-Za-z0-9_-]{18,}", re.I), "api-key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}", re.I), "github-token"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}", re.I), "slack-token"),
    (re.compile(r"\bSG\.[\w-]{16,}\.[\w-]{16,}"), "sendgrid"),
    (re.compile(r"\bAK" r"IA[0-9A-Z]{16}\b"), "aws-key-id"),
    (re.compile(r"\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+"), "jwt"),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"), "telegram-token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIV" r"ATE KEY-----[\s\S]*?"
                r"-----END [A-Z ]*PRIV" r"ATE KEY-----"), "private-key"),
    (re.compile(r"(?i)\b(pass(?:word)?|secret|api[_-]?key|access[_-]?token|"
                r"bearer)\b\s*[:=]\s*[\"']?([^\s\"',}]{8,})"), "assignment"),
    # audit 09.11 №16: a Groq key (gsk_…) — «sk_» needs a word boundary before it, which «gsk_» does not have
    (re.compile(r"\bgs" r"k_[A-Za-z0-9]{20,}"), "groq-key"),
    # …and an opaque value under a key-named field: «"<PROVIDER>_API_KEY": "…"» (no \b before «API» inside the name)
    # The key word must be a whole segment of the name between «_» (Quality 09.11: «secretary», TOKENS_USED, next_page_token,
    # password_hint are a client's data, not keys — the backup is the history, it must not quietly change it).
    # Any field or VAR= line is a candidate; is_key_name() decides by the name (the pattern alone cannot see «botToken»).
    (re.compile(r'("[A-Za-z][A-Za-z0-9_\-]*"\s*:\s*")([^"\s]{8,})(?=")'), "json-key-field"),
    (re.compile(r"(?m)^(\s*(?:export\s+)?[A-Za-z][A-Za-z0-9_]*\s*=\s*[\"']?)([^\s\"']{8,})"), "env-key"),
]
FIELD_RX = {rx for rx, kind in SECRET_PATTERNS if kind in ("json-key-field", "env-key")}
CUT_BY_FIELD = {}   # field name → how many values were cut: a false cut is seen in the report, not discovered later


NEVER_NAME_RX = re.compile(r"^(credentials.*\.json|secrets?.*\.(json|ya?ml)|.*token.*\.txt)$", re.I)


def _never_name(base):
    """Имена, которые в копию не кладутся и из копии не ставятся. Чистка по содержимому — первая линия; имя — вторая:
    файл с голым ключом одной строкой, без имени переменной, чистка может не узнать."""
    low = base.lower()
    return (low in (".env", ".credentials.json", ".netrc") or low.startswith(".env.") or low.endswith(".env") or ".env." in low   # prod.env.bak, github.env.bak-20261205: копии для отката
            or low.startswith("id_rsa") or low.startswith("id_ed25519") or low.endswith((".key", ".pem", ".p12", ".pfx"))
            or bool(NEVER_NAME_RX.match(low)))


IGNORE_FILE = ".mila-backup-ignore"


def ignore_patterns(src):
    """Исключения рабочей папки — файл .mila-backup-ignore в её корне: по строке на образец (как в shell: *, ?, [..]),
    «#» — заметка. Образец без «/» — имя файла или папки на любой глубине; с «/» (в том числе первым знаком: «/src») — путь от корня рабочей папки.
    Исходники и окружения, которые собираются заново, человек убирает из копии сам — и это видно в описи."""
    try:
        lines = open(os.path.join(src, IGNORE_FILE), encoding="utf-8").read().splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    return [l.strip().rstrip("/") for l in lines if l.strip() and not l.strip().startswith("#")][:200]


def ignored(rel, pats):
    rel = rel.replace(os.sep, "/")
    return any(fnmatch.fnmatchcase(rel, p.lstrip("/")) if "/" in p else fnmatch.fnmatchcase(rel.rsplit("/", 1)[-1], p) for p in pats)


def walk_files(src, key=None, skipped=None, avoid=()):
    """(абсолютный путь, путь внутри архива) для файла или всего каталога. В каталоге: служебные папки и папки с ключами
    не обходим, ссылки не берём, файл больше потолка и файл с секретным именем пропускаем. skipped — список, куда
    дописывается пропущенное ({"path", "bytes", "why"}); avoid — каталоги, которые нельзя брать (сама папка копий)."""
    if os.path.isfile(src):
        yield src, ""
        return
    limit = max_file_bytes()
    avoid = {os.path.realpath(a) for a in avoid if a}
    pats = ignore_patterns(src) if key == "work" else []

    def note(path, size, why):
        if skipped is not None:
            skipped.append({"path": "%s/%s" % (key or "", os.path.relpath(path, src)), "bytes": size, "why": why})

    for root, dirs, files in os.walk(src):
        depth = 0 if root == src else os.path.relpath(root, src).count(os.sep) + 1
        keep = []
        for d in sorted(dirs):
            full = os.path.join(root, d)
            if os.path.islink(full) or d in SKIP_DIRS or os.path.realpath(full) in avoid:
                continue
            if key == "memory" and depth == 1 and d != "memory":      # в проекте берём только его память, не транскрипты
                continue
            if d.lower() in KEY_DIRS:
                note(full, 0, "папка с ключами")
                continue
            if pats and ignored(os.path.relpath(full, src), pats):
                note(full, 0, "исключено в %s" % IGNORE_FILE)
                continue
            keep.append(d)
        dirs[:] = keep
        if key == "memory" and depth < 2:
            continue
        for name in sorted(files):
            p = os.path.join(root, name)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            if _never_name(name):
                note(p, 0, "секретное имя")
                continue
            if pats and ignored(os.path.relpath(p, src), pats):
                note(p, 0, "исключено в %s" % IGNORE_FILE)
                continue
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            if size > limit:
                note(p, size, "больше %d МБ" % (limit // (1024 * 1024)))
                continue
            yield p, os.path.relpath(p, src)


def has_secret(rx, text):
    """the archive check sees what scrub would cut — for field patterns only fields with a key's name (any JSON field is not a secret)."""
    if rx not in FIELD_RX:
        return rx.search(text) is not None
    for m in rx.finditer(text):
        if is_key_name(re.sub(r'^\s*(?:export\s+)?"?|"?\s*[:=].*$', "", m.group(1), flags=re.S)) and "[секрет вырезан]" not in m.group(0):
            return True
    return False


def scrub(text):
    """Вырезать секреты из текста. Возвращает (очищенный текст, сколько)."""
    hits = 0

    def cut(m):
        nonlocal hits
        if m.re in FIELD_RX:
            name = re.sub(r'^\s*(?:export\s+)?"?|"?\s*[:=].*$', "", m.group(1), flags=re.S)
            if not is_key_name(name): return m.group(0)   # not a key's name — the client's data stays as it is
            CUT_BY_FIELD[name] = CUT_BY_FIELD.get(name, 0) + 1
        hits += 1
        # У правила про присваивание маскируем только значение, иначе из
        # архива исчезнет и само имя поля — а по нему потом ищут.
        if m.re.groups >= 2 and m.group(2):
            return m.group(0).replace(m.group(2), "[секрет вырезан]")
        return "[секрет вырезан]"

    for rx, _kind in SECRET_PATTERNS:
        text = rx.sub(cut, text)
    return text, hits


def human_size(n):
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024:
            return "%.0f %s" % (n, unit) if unit != "Б" else "%d Б" % n
        n /= 1024.0
    return "%.1f ТБ" % n


def path_size(p, key=None, avoid=()):
    """Сколько байт уйдёт в копию: тем же обходом, что и сама копия (пропущенное не считается)."""
    total = 0
    for f, _rel in walk_files(p, key, None, avoid):
        try:
            total += os.path.getsize(f)
        except OSError:
            pass
    return total


def _du(p):
    """Объём файла или каталога как есть на диске (без правил копии) — для строки «исключено … X»."""
    if os.path.isfile(p):
        return os.path.getsize(p)
    total = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def archives(out_dir):
    try:
        names = [n for n in os.listdir(out_dir) if n.endswith((".tar.gz", ".tar.gz.cms"))]
    except OSError:
        return []
    rows = []
    for n in names:
        p = os.path.join(out_dir, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        rows.append((n, st.st_size, st.st_mtime))
    # по времени, не по имени: в имени — имя машины, и после переименования хоста (или копий с двух машин) сортировка
    # по имени считала бы «старой» самую новую копию — ротация удаляла бы её первой
    return sorted(rows, key=lambda r: (r[2], r[0]))


def remote_latest(target):
    """Последний архив на той стороне: имя и возраст в часах.

    Локальный список ничего не говорит о копии за пределами машины, а именно
    она защищает от потери машины. Сменился ключ — scp молча перестал ходить,
    а `status` месяц отвечал «🟢 Свежий», глядя на локальный каталог.
    """
    import shlex
    import subprocess
    if not target or ":" not in target:
        return None
    host, remote_dir = target.split(":", 1)
    r = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host,
         "cd %s 2>/dev/null && ls -1t mila-*.tar.gz mila-*.tar.gz.cms 2>/dev/null | head -1"
         % shlex.quote(remote_dir)],
        capture_output=True, text=True)
    if r.returncode != 0:
        return ("недоступен", None, (r.stderr or "").strip()[:80])
    name = r.stdout.strip()
    if not name:
        return ("пусто", None, "")
    age = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", host,
         "cd %s && date -r %s +%%s 2>/dev/null || stat -f %%m %s"
         % (shlex.quote(remote_dir), shlex.quote(name), shlex.quote(name))],
        capture_output=True, text=True).stdout.strip()
    hours = None
    if age.isdigit():
        hours = (time.time() - int(age)) / 3600.0
    return (name, hours, "")


def _inside(path, parent):
    path, parent = os.path.realpath(path), os.path.realpath(parent)
    return path == parent or path.startswith(parent.rstrip(os.sep) + os.sep)


def pd_key_state(out_dir):
    """Что с ключом хранилища личных данных. → (код, строка для человека).
    'net' — хранилища и ключа нет, говорить не о чем; 'ok' — отдельная копия есть и совпадает с ключом на машине;
    'net_klyucha', 'net_kopii', 'net_na_meste', 'ne_ta' — красные случаи. Значение ключа не печатается."""
    if not os.path.exists(PD_VAULT) and not os.path.exists(PD_KEY):
        return "net", ""
    if not os.path.isfile(PD_KEY):
        return "net_klyucha", ("🔴 Хранилище личных данных есть, а ключа на машине нет (%s): ярлыки не раскрыть — положите ключ из отдельной копии." % PD_KEY)
    try:
        mark = json.load(open(os.path.join(out_dir, PD_MARK), encoding="utf-8"))
        kopiya, kogda = mark["file"], str(mark.get("when", ""))[:10]
        if not isinstance(kopiya, str):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        return "net_kopii", ("🔴 Ключ хранилища личных данных в копию не входит, а отдельной копии ключа нет: не станет машины — ярлыки не раскрыть.\n"
                             "   Сделать: backup.py pd-key --dest <отдельное место: другой диск, носитель, сейф>")
    try:
        tot = open(kopiya, "rb").read() == open(PD_KEY, "rb").read()
    except OSError:
        return "net_na_meste", ("🔴 Отдельная копия ключа хранилища личных данных не читается там, где была: %s (носитель не подключён?) — проверьте или сделайте заново: backup.py pd-key --dest …" % kopiya)
    if not tot:
        return "ne_ta", ("🔴 Отдельная копия ключа хранилища личных данных не совпадает с ключом на машине: %s — ключ сменился, сделайте копию заново: backup.py pd-key --dest …" % kopiya)
    return "ok", "🟢 Ключ хранилища личных данных хранится отдельно: %s (копия от %s, сверена с ключом на машине)." % (kopiya, kogda or "?")


def cmd_pd_key(out_dir, dest):
    """Отдельная копия ключа хранилища личных данных — в отдельное место, не в архив и не туда, что идёт в архив.
    Существующую копию заменяет (ключ мог смениться). Значение ключа не печатает."""
    if not dest:
        print("pd-key: нужен --dest (отдельное место для копии ключа: другой диск, носитель, сейф)", file=sys.stderr)
        return 2
    if os.path.islink(PD_KEY) or not os.path.isfile(PD_KEY):
        print("🔴 pd-key: ключа хранилища личных данных нет (%s) — копировать нечего" % PD_KEY, file=sys.stderr)
        return 1
    dest = os.path.realpath(os.path.expanduser(dest))
    net = None
    if _inside(dest, out_dir):
        net = "это папка архивов — ключ лёг бы рядом с копией хранилища"
    elif _inside(dest, os.path.dirname(PD_KEY)):
        net = "это та же папка, где лежит сам ключ, — не отдельное место"
    else:
        for k, src, _w in ITEMS:
            if _inside(dest, src):          # и когда папки раздела ещё нет: появится — уедет в копию
                net = "это место само идёт в общую копию (раздел «%s»)" % k
                break
    if net:
        print("🔴 pd-key: сюда копию ключа не кладу: %s. Нужно отдельное место." % net, file=sys.stderr)
        return 1
    try:
        os.makedirs(dest, mode=0o700, exist_ok=True)
        klyuch = open(PD_KEY, "rb").read()
        path = os.path.join(dest, "mila-pd-%s.key" % os.uname().nodename.split(".")[0])
        tmp = path + ".part"
        if os.path.lexists(tmp):
            os.remove(tmp)
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(klyuch)
        os.replace(tmp, path)
        if open(path, "rb").read() != klyuch:
            raise OSError("записанное не совпало с ключом")
        os.makedirs(out_dir, mode=0o700, exist_ok=True)
        mark = os.path.join(out_dir, PD_MARK)
        with open(os.open(mark + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump({"file": path, "when": datetime.now(timezone.utc).astimezone().isoformat()}, f, ensure_ascii=False)
        os.replace(mark + ".part", mark)
    except OSError as e:
        print("🔴 pd-key: копия ключа не записана: %s" % (e.strerror or e), file=sys.stderr)
        return 1
    print("🟢 отдельная копия ключа хранилища личных данных: %s (права 600, сверена). Значение ключа не печатаю." % path)
    print("   Это место должно пережить потерю машины: носитель унесите, диск — не тот, где архивы.")
    return 0


def cmd_status(out_dir, target=None):
    print("Что нельзя восстановить, если машины не станет")
    print()
    missing = []
    total = 0
    for key, path, why in ITEMS:
        if os.path.exists(path):
            size = path_size(path, key, (out_dir,))
            total += size
            miss = []
            for _f in walk_files(path, key, miss, (out_dir,)):
                pass
            print("  🟢 %-10s %8s  %s%s" % (key, human_size(size), why, " · пропускается: %d" % len(miss) if miss else ""))
            own = [x for x in miss if x["why"].startswith("исключено в ")]
            if own:   # что человек сам убрал из копии — числом и объёмом: видно, чего в копии нет
                vol = sum(_du(os.path.join(path, x["path"].split("/", 1)[1])) for x in own)
                print("     исключено по %s: %d, %s" % (IGNORE_FILE, len(own), human_size(vol)))
        else:
            missing.append(key)
            print("  ⚪ %-10s %8s  %s" % (key, "нет", why))
    print()
    print("  Всего к сохранению: %s" % human_size(total))
    print()

    print("Не сохраняется намеренно")
    for path, what in NEVER:
        mark = "есть на машине" if os.path.exists(path) else "нет"
        print("  · %-22s %s" % (what, mark))
    print("  Секрет, уехавший в архив, потом всплывает в чужой копии.")
    pd_line = pd_key_state(out_dir)[1]
    if pd_line:
        print(pd_line)
    print()

    rows = archives(out_dir)
    if not rows:
        print("🔴 Архивов нет ни одного. Никакая история пока не сохранена.")
        print("   Создать: backup.py run")
        return 1

    name, size, mtime = rows[-1]
    age_h = (time.time() - mtime) / 3600.0
    when = datetime.fromtimestamp(mtime).strftime("%d.%m %H:%M")
    print("Архивы: %d, последний %s (%s, %s) · занимают %s"
          % (len(rows), name, human_size(size), when, human_size(archives_bytes(out_dir))))
    print(_verify_status_line(out_dir, max(rows, key=lambda r: r[2])[0]))
    print(_full_status_line(out_dir))
    plain = [n for n, _s, _m in rows if n.endswith(".tar.gz")]
    if plain and any(n.endswith(".tar.gz.cms") for n, _s, _m in rows):
        print("🟡 Открытых копий (без шифрования, остались с прошлого): %d — backup.py их не трогает, удаляет их сам владелец." % len(plain))
    if age_h > 48:
        print("🔴 Последнему архиву %.0f часов. Всё, что случилось после, "
              "существует в одном экземпляре." % age_h)
        return 1
    bad = False
    if age_h > 24:
        print("🟡 Последнему локальному архиву %.0f часов." % age_h)
    else:
        print("🟢 Локальный свежий.")

    if not target:
        print()
        print("⚠ Копии за пределами машины нет. Это защита от ошибки, но не от")
        print("  потери машины — задай адрес: backup.py run --to user@host:/path")
        print("  (или переменную MILA_BACKUP_TARGET).")
        return 0

    name, hours, err = remote_latest(target)
    if name == "недоступен":
        print("🔴 Сервер копий не отвечает: %s" % (err or target))
        bad = True
    elif name == "пусто":
        print("🔴 На сервере копий нет ни одного архива: %s" % target)
        bad = True
    elif hours is None:
        print("🟡 На сервере есть %s, возраст определить не удалось." % name)
    elif hours > 48:
        print("🔴 Копии на сервере %.0f часов: %s" % (hours, name))
        bad = True
    else:
        print("🟢 Копия на сервере свежая: %s (%.0f ч)" % (name, hours))
    return 1 if bad else 0


def _reserve_bytes():
    """Запас свободного места, который копия обязана оставить на диске (МБ, MILA_BACKUP_RESERVE_MB, по умолчанию 1024)."""
    try:
        return max(0, int(os.environ.get("MILA_BACKUP_RESERVE_MB", "1024"))) * 1024 * 1024
    except ValueError:
        return 1024 * 1024 * 1024


def _min_free_bytes(total):
    """Сколько диска копия обязана оставить людям ПОСЛЕ записи: 10 % диска или 5 ГБ — что больше; не меньше MILA_BACKUP_RESERVE_MB.
    MILA_BACKUP_MIN_FREE_MB задаёт порог явно (0 — только запас; тесты во временных папках)."""
    env = os.environ.get("MILA_BACKUP_MIN_FREE_MB")
    if env is not None:
        try:
            return max(_reserve_bytes(), max(0, int(env)) * 1024 * 1024)
        except ValueError:
            pass
    return max(_reserve_bytes(), int(total * 0.10), 5 * 1024 ** 3)


def space_check(out_dir, items=None, disk_usage=None, copies=1):
    """Хватит ли места: данные без сжатия (верхняя граница архива) + то, что должно остаться людям (10 % диска или 5 ГБ).
    → (можно, нужно, свободно). Считается пик — в момент записи старые копии ещё лежат, ротация идёт после удачной записи.
    28.11 общий диск сервера заполнила копия без такой проверки — копия не должна сама уронить машину."""
    data = sum(path_size(src, k, (out_dir,)) for k, src, _w in (ITEMS if items is None else items) if os.path.exists(src))
    du = (disk_usage or shutil.disk_usage)(out_dir)
    need = data * copies + _min_free_bytes(getattr(du, "total", 0))   # с шифрованием на время записи лежат и открытый, и зашифрованный
    free = du.free
    return free >= need, need, free


def archives_bytes(out_dir):
    """Сколько места занимают копии в папке (архивы и .cms)."""
    return sum(size for _n, size, _m in archives(out_dir))


def encrypt(path, cert):
    """Архив → path.cms (CMS, AES-256-CBC, открытым сертификатом клиента; закрытый ключ — только у клиента, не здесь).
    -stream: память не растёт с размером архива (без него openssl держит ~2× архива). CBC, а не GCM: openssl ниже 3.0
    на машине клиента GCM в CMS не умеет. Расшифровка (decrypt) держит в памяти ~2,5× архива — для пробы восстановления.
    Открытый архив удаляется. Сбой — зашифрованный недописанный удалён, открытый тоже: копию без шифрования
    не оставляю и не отправляю. → путь .cms или None."""
    out = path + ".cms"
    tmp = out + ".part"
    try:
        r = subprocess.run(["openssl", "cms", "-encrypt", "-stream", "-binary", "-aes-256-cbc", "-outform", "DER",
                            "-in", path, "-out", tmp, cert], capture_output=True, text=True, timeout=3600)
        if r.returncode != 0 or not os.path.getsize(tmp):
            raise OSError((r.stderr or "openssl").strip().splitlines()[-1][:160] if r.stderr else "openssl")
        with open(tmp, "rb") as f:
            if f.read(262)[257:262] == b"ustar":              # проверка: это не открытый tar
                raise OSError("на выходе открытый архив")
        os.chmod(tmp, 0o600)
        os.replace(tmp, out)
        return out
    except (OSError, subprocess.SubprocessError) as e:
        print("🔴 шифрование не удалось: %s — копию не оставляю" % e, file=sys.stderr)
        for p in (tmp, out):
            try:
                os.remove(p)
            except OSError:
                pass
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def cmd_decrypt(src, key, out):
    """Для пробы восстановления: path.cms + закрытый ключ клиента → открытый архив."""
    tmp = out + ".part"
    r = subprocess.run(["openssl", "cms", "-decrypt", "-binary", "-inform", "DER", "-in", src, "-inkey", key, "-out", tmp],
                       capture_output=True, text=True)
    if r.returncode != 0:
        try:
            os.remove(tmp)                                       # openssl оставляет пустой файл и при отказе
        except OSError:
            pass
        print("🔴 не расшифровалось (не тот ключ или файл повреждён)", file=sys.stderr)
        return 1
    # С чужим ключом openssl не всегда отказывает: вместо ключа он подставляет случайный (защита от подбора), и примерно
    # раз на несколько сотен попыток мусор проходит проверку набивки — код 0 и файл из шума. Копия — всегда .tar.gz:
    # нет подписи gzip в начале — это не расшифровка.
    # Вторая ступень: первый заголовок tar внутри gzip (читается начало файла, не весь архив) — шум с удачной подписью её не пройдёт.
    try:
        with open(tmp, "rb") as f:
            gzip_li = f.read(2) == b"\x1f\x8b"
        if gzip_li:
            with tarfile.open(tmp, "r|gz") as t:
                gzip_li = t.next() is not None
    except (OSError, EOFError, tarfile.TarError, zlib.error):
        gzip_li = False
    if not gzip_li:
        try:
            os.remove(tmp)
        except OSError:
            pass
        print("🔴 не расшифровалось (не тот ключ или файл повреждён)", file=sys.stderr)
        return 1
    os.chmod(tmp, 0o600)
    os.replace(tmp, out)
    print("🟢 %s" % out)
    return 0


def _open_copy(src, key):
    """Копия к чтению: .tar.gz как есть; .cms — расшифрованная закрытым ключом клиента во временную папку (0700).
    Возвращает (путь к открытому архиву, временная папка или None, код ошибки или 0)."""
    if not src.endswith(".cms"):
        return src, None, 0
    if not key:
        return None, None, 2
    tmpdir = tempfile.mkdtemp(prefix="mila-restore-")            # убирается вызывающим
    plain = os.path.join(tmpdir, "a.tar.gz")
    with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):
        rc = cmd_decrypt(src, key, plain)
    if rc != 0:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return None, None, rc
    return plain, tmpdir, 0


def _restore_into(src, where, single, side, dry_run):
    """Разложить открытый архив по местам `where` (раздел → путь). Общая часть restore и verify.
    Возвращает словарь: done (положено/на месте/расхождений/отказов), checked, total (файлов в описи или None — копия без сумм),
    lost (есть в описи, нет в архиве); при негодном архиве — {"error": строка}."""
    done = {"placed": 0, "same": 0, "conflict": 0, "refused": 0}
    try:
        tar = tarfile.open(src, "r:gz")
        members = tar.getmembers()
    except (tarfile.TarError, OSError, EOFError) as e:
        return {"error": "архив не читается: %s" % e}
    with tar:
        if "mila/MANIFEST.json" not in [m.name for m in members]:
            return {"error": "это не копия mila backup (нет mila/MANIFEST.json). Архив выгрузки ставит mila restore"}
        try:
            man = json.load(tar.extractfile("mila/MANIFEST.json"))
            sums = man.get("files") if isinstance(man, dict) else None
        except (ValueError, KeyError, AttributeError):
            return {"error": "опись копии не читается — не ставлю ничего"}
        if not isinstance(sums, dict):
            sums = None                                      # копия старого вида, без сумм: ставим, но говорим об этом
        checked = 0
        seen = set()
        for m in members:
            parts = m.name.split("/")
            if m.name == "mila/MANIFEST.json" or m.isdir():
                continue
            seen.add(m.name)
            k = parts[1] if len(parts) > 1 else ""
            rel = "/".join(parts[2:])
            if (not m.isfile() or parts[0] != "mila" or k not in where or ".." in parts or "" in parts
                    or (k in single) != (rel == "") or _never_name(os.path.basename(m.name))):
                done["refused"] += 1
                print("  отказ (чужой раздел, ссылка или небезопасный путь): %s" % m.name, file=sys.stderr)
                continue
            dst = os.path.join(where[k], rel) if rel else where[k]
            data = tar.extractfile(m).read()
            if sums is not None:
                if sums.get(m.name) != hashlib.sha256(data).hexdigest():      # файла нет в описи или он не тот, что записан
                    done["refused"] += 1
                    print("  отказ (не сходится с описью копии): %s" % m.name, file=sys.stderr)
                    continue
                checked += 1
            if os.path.lexists(dst):
                if os.path.isfile(dst) and not os.path.islink(dst) and open(dst, "rb").read() == data:
                    done["same"] += 1
                    continue
                done["conflict"] += 1
                if not dry_run:
                    cf = os.path.join(side, k, rel) if rel else os.path.join(side, k)
                    os.makedirs(os.path.dirname(cf), mode=0o700, exist_ok=True)
                    with open(os.open(cf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                        f.write(data)
                continue
            done["placed"] += 1
            if not dry_run:
                os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
                with open(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700 if m.mode & 0o100 else 0o600), "wb") as f:
                    f.write(data)
                os.utime(dst, (m.mtime, m.mtime))
    lost = sorted(set(sums) - seen) if sums is not None else []
    return {"done": done, "checked": checked, "total": len(sums) if sums is not None else None, "lost": lost,
            "pd_key": bool(isinstance(man, dict) and man.get("pd_key"))}


def cmd_restore(src, key=None, dry_run=False):
    """Копия → дом на новой машине. Берёт архив этой же команды (.tar.gz или .cms с закрытым ключом клиента),
    раскладывает по тем же местам, откуда он собран. Существующий файл не перезаписывается: совпал — пропуск,
    отличается — версия из копии ложится рядом, в mila-restore/<время>/conflicts/. Открытый архив от .cms на диске не остаётся."""
    src, tmpdir, rc = _open_copy(src, key)
    if rc == 2:
        print("🔴 restore: копия зашифрована — нужен --key (закрытый ключ клиента)", file=sys.stderr)
        return 2
    if rc:
        return rc
    try:
        where = {k: p for k, p, _w in ITEMS}
        single = {k for k, p, _w in ITEMS if os.path.splitext(p)[1] and k not in ("work", "memory")}   # разделы-файлы: settings.json, CHATS.md…
        side = os.path.join(CLAUDE_DIR, "mila-restore", datetime.now().strftime("%Y%m%d-%H%M%S"), "conflicts")
        r = _restore_into(src, where, single, side, dry_run)
        if "error" in r:
            print("🔴 restore: %s" % r["error"], file=sys.stderr)
            return 1
        done, lost = r["done"], r["lost"]
        print("%s восстановление%s: положено %d, уже на месте %d, расхождений %d, отказов %d"
              % ("🟢" if not done["refused"] and not lost else "🟡", " (проба, на диск не писала)" if dry_run else "",
                 done["placed"], done["same"], done["conflict"], done["refused"]))
        if r["total"] is None:
            print("   опись без сумм (копия старого вида) — сверка файлов с описью пропущена")
        else:
            print("   целость по описи: %d из %d%s" % (r["checked"], r["total"], "" if not lost else " · в архиве нет: %d (%s%s)"
                  % (len(lost), ", ".join(lost[:3]), " …" if len(lost) > 3 else "")))
            print("   (суммы лежат в самой копии и не подписаны: это проверка целости — битый диск, недокачка, — не подлинности)")
        if done["conflict"] and not dry_run:
            print("   расхождения не тронуты; версии из копии — %s" % side)
        print("   в копии нет секретов — введите заново: токен бота, вход в Claude, ключи сервисов; затем mila doctor")
        if r.get("pd_key") and not os.path.isfile(PD_KEY):
            print("   🟡 в копии есть хранилище личных данных, а ключ хранится отдельно: положите его из отдельной копии в %s (права 600) — иначе ярлыки не раскрыть" % PD_KEY)
        return 0 if not done["refused"] and not lost else 1
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)


VERIFY_FRESH_H = 26   # копия старше — жёлтая строка: ночная копия не состоялась
VERIFY_MARK = ".last-verify.json"   # отметка последней репетиции рядом с архивами: status показывает, когда копия «восстановилась бы»


FULL_MARK = ".last-full-verify.json"   # отметка последней удачной ПОЛНОЙ репетиции (с записью во временный дом)
FULL_SIGN = "записано во временный дом"   # признак в первой строке вердикта: запись была, на диске сошлось
FULL_MAX_DAYS = 8   # полная репетиция раз в неделю (ночной таймер, вс); старше — она молча пропала: машина спала или run упал


def _verify_mark(out_dir, verdict, name, line, mark=None):
    """Отметка рядом с архивами (0600): когда, какой вердикт, какая копия. status читает её; нет отметки — репетиции не было."""
    try:
        os.makedirs(out_dir, mode=0o700, exist_ok=True)
        p = os.path.join(out_dir, mark or VERIFY_MARK)
        with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump({"t": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"), "verdict": verdict,
                       "archive": name, "line": line[:300]}, f, ensure_ascii=False)
    except OSError:
        pass


def _verify_status_line(out_dir, latest=None):
    """Строка для status: последняя репетиция восстановления — когда и чем кончилась. Репетировалась не последняя копия
    (ночью run сделал новую, а verify не прошёл) — жёлтая строка: человек читает «восстановилась бы» про последнюю копию."""
    try:
        m = json.load(open(os.path.join(out_dir, VERIFY_MARK), encoding="utf-8"))
        t = datetime.fromisoformat(m["t"])
        age_h = (datetime.now(timezone.utc) - t.astimezone(timezone.utc)).total_seconds() / 3600.0
    except (OSError, ValueError, KeyError, TypeError):
        return "⚪ Репетиции восстановления не было: backup.py verify (ночью, после run)"
    mark = {"green": "🟢", "yellow": "🟡", "red": "🔴"}.get(m.get("verdict"), "⚪")
    word = {"green": "восстановилась бы", "yellow": "восстановилась бы, с оговоркой", "red": "НЕ восстановилась бы"}.get(m.get("verdict"), "итог неизвестен")
    stale = " · репетиция старше 48 ч" if age_h > 48 else ""
    name = m.get("archive") or "—"
    if latest and name != latest and m.get("verdict") != "red":   # красная репетиция важнее несовпадения имени: её показываем всегда
        return "🟡 Последняя копия %s ещё не репетирована; последняя репетиция — по %s, %s (%s). Запустить: backup.py verify" % (latest, name, t.strftime("%d.%m %H:%M"), word)
    other = " · это не последняя копия (%s не репетирована)" % latest if latest and name != latest else ""
    return "%s Последняя репетиция %s: копия %s %s (%s)%s%s" % (mark, t.strftime("%d.%m %H:%M"), name, word, m.get("line", "")[:80], stale, other)


def _full_status_line(out_dir, now=None):
    """Строка для status: когда последний раз копия была по-настоящему записана во временный дом и сошлась.
    Проба без записи идёт каждую ночь и зелёная — а полная может молча не состояться неделями; старше FULL_MAX_DAYS — красная."""
    try:
        m = json.load(open(os.path.join(out_dir, FULL_MARK), encoding="utf-8"))
        t = datetime.fromisoformat(m["t"])
        days = ((now or datetime.now(timezone.utc)) - t.astimezone(timezone.utc)).total_seconds() / 86400.0
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "⚪ Полной репетиции (с записью во временный дом) ещё не было: backup.py verify --write — ночной таймер делает её по воскресеньям"
    when = t.strftime("%d.%m %H:%M"); name = str(m.get("archive") or "—")[:120]
    if days < 0 or days > FULL_MAX_DAYS:
        return "🔴 Полной репетиции не было %d сут. (последняя %s, копия %s) — недельная не состоялась. Запустить: backup.py verify --write" % (max(0, int(days)), when, name)
    return "🟢 Последняя полная репетиция %s: копия %s записана во временный дом и сошлась" % (when, name)


def write_today(write_on, today=None):
    """--write-on N: сегодня ли день полной репетиции. Запись гигабайт каждую ночь — лишний износ и место; раз в неделю — в самый раз.
    День — по часам машины; MILA_BACKUP_TODAY=ГГГГ-ММ-ДД — для проверки."""
    if not write_on:
        return False
    if today is None:
        raw = os.environ.get("MILA_BACKUP_TODAY")
        try:
            today = date.fromisoformat(raw) if raw else date.today()
        except ValueError:
            today = date.today()
    return today.isoweekday() == int(write_on)


def cmd_verify(out_dir, file=None, key=None, write=False):
    """Как _verify_inner, плюс отметка рядом с архивами: первая строка вердикта и цвет — status их покажет."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = _verify_inner(out_dir, file, key, write)
    text = buf.getvalue()
    sys.stdout.write(text)
    first = (text.strip().splitlines() or [""])[0]
    verdict = "green" if first.startswith("🟢") else "yellow" if first.startswith("🟡") else "red"
    name = os.path.basename(os.path.expanduser(file)) if file else (first.split("копия ", 1)[1].split(" ", 1)[0] if "копия " in first else "")
    _verify_mark(out_dir, verdict, name, first)
    if rc == 0 and verdict in ("green", "yellow") and FULL_SIGN in first:      # настоящая запись состоялась и сошлась
        _verify_mark(out_dir, verdict, name, first, FULL_MARK)
    return rc


def _archive_bytes(path):
    """Сколько места займёт копия разложенной: сумма размеров файлов в архиве (без сжатия)."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            return sum(m.size for m in tar.getmembers() if m.isfile())
    except (tarfile.TarError, OSError, EOFError):
        return 0


def _check_written(home, where):
    """После настоящей записи: каждый файл во временном доме читается и его sha256 сходится с описью копии.
    Проба без записи этого не доказывает — права, место, длинные пути проверяются только настоящей записью."""
    bad = []; n = 0
    try:
        man = json.load(open(os.path.join(home, "MANIFEST.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return 0, ["опись не сохранилась рядом с временным домом"]
    for arch_name, digest in (man.get("files") or {}).items():
        parts = arch_name.split("/")
        k = parts[1] if len(parts) > 1 else ""; rel = "/".join(parts[2:])
        if k not in where:
            continue
        dst = os.path.join(where[k], rel) if rel else where[k]
        try:
            if hashlib.sha256(open(dst, "rb").read()).hexdigest() != digest:
                bad.append(arch_name)
        except OSError:
            bad.append(arch_name)
        n += 1
    return n, bad


def _verify_inner(out_dir, file=None, key=None, write=False):
    """Репетиция восстановления: восстановится ли копия, на которую рассчитывают. Берёт последнюю копию из папки
    (или --file), раскладывает её в пустой временный дом ПРОБОЙ — на диск ничего не пишет, свой дом не трогает —
    и сверяет каждый файл с описью. Первая строка — вердикт: 🟢 восстановится · 🟡 есть что сказать · 🔴 не восстановится
    (код 1 — тогда строка хозяину). Зашифрованную копию без ключа на этой машине не открыть: проверяется только то,
    что файл цел как CMS; содержимое проверяет клиент своим ключом: verify --key."""
    if file:
        src = os.path.expanduser(file)
        if not os.path.isfile(src):
            print("🔴 копии нет: %s" % src)
            return 1
    else:
        rows = archives(out_dir)
        if not rows:
            print("🔴 копий нет ни одной в %s — восстанавливать нечего. Создать: backup.py run" % out_dir)
            return 1
        src = os.path.join(out_dir, max(rows, key=lambda r: r[2])[0])
    name = os.path.basename(src)
    st = os.stat(src)
    age_h = (time.time() - st.st_mtime) / 3600.0
    about = "%s (%s, %s, %.0f ч)" % (name, human_size(st.st_size), datetime.fromtimestamp(st.st_mtime).strftime("%d.%m %H:%M"), age_h)
    notes = []
    if age_h > VERIFY_FRESH_H:
        notes.append("копии %.0f часов — ночная копия не состоялась" % age_h)
    if st.st_size == 0:
        print("🔴 копия %s: файл пустой — не восстановится" % about)
        return 1

    if src.endswith(".cms") and not key:
        r = subprocess.run(["openssl", "cms", "-cmsout", "-inform", "DER", "-noout", "-in", src], capture_output=True, text=True)
        if r.returncode != 0:
            print("🔴 копия %s: зашифрованный файл повреждён — не восстановится (%s)" % (about, (r.stderr.strip().splitlines() or ["openssl"])[-1][:120]))
            return 1
        print("🟡 копия %s: зашифрована ключом клиента — файл цел, содержимое здесь не проверить%s"
              % (about, "; " + "; ".join(notes) if notes else ""))
        print("   проверка у клиента, его ключом: backup.py verify --file %s --key <закрытый ключ>" % name)
        return 0

    plain, tmpdir, rc = _open_copy(src, key)
    if rc:
        print("🔴 копия %s: не расшифровалась — не тот ключ или файл повреждён" % about)
        return 1
    home = tempfile.mkdtemp(prefix="mila-verify-")               # пустой дом: всё из копии должно «лечь»; без --write на диск не пишем
    written = None
    try:
        where = {k: os.path.join(home, k, os.path.basename(p)) for k, p, _w in ITEMS}
        single = {k for k, p, _w in ITEMS if os.path.splitext(p)[1] and k not in ("work", "memory")}
        dry = True
        if write:   # VERIFY-WRITE: настоящая запись во временный дом — только если после неё на диске останется положенное людям
            need_b = _archive_bytes(plain); du = shutil.disk_usage(home)
            if du.free - need_b >= _min_free_bytes(du.total):
                dry = False
            else:
                notes.append("места для полной репетиции нет (нужно %s, свободно %s) — выполнена проба без записи" % (human_size(need_b + _min_free_bytes(du.total)), human_size(du.free)))
        with open(os.devnull, "w") as dn, contextlib.redirect_stderr(dn):   # отказы — в счёт, не на экран
            r = _restore_into(plain, where, single, os.path.join(home, "conflicts"), dry)
        if not dry and "error" not in r:
            try:
                with tarfile.open(plain, "r:gz") as tar:
                    open(os.path.join(home, "MANIFEST.json"), "wb").write(tar.extractfile("mila/MANIFEST.json").read())
            except (tarfile.TarError, OSError, KeyError):
                pass
            written = _check_written(home, where)
    finally:
        shutil.rmtree(home, ignore_errors=True)
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
    if "error" in r:
        print("🔴 копия %s: не восстановится — %s" % (about, r["error"]))
        return 1
    done, lost = r["done"], r["lost"]
    bad = []
    if done["refused"]:
        bad.append("отказов %d (файл не сходится с описью или путь небезопасный)" % done["refused"])
    if lost:
        bad.append("в архиве нет %d из описи (%s%s)" % (len(lost), ", ".join(lost[:3]), " …" if len(lost) > 3 else ""))
    if r["total"] is None:
        notes.append("опись без сумм (копия старого вида) — целость файлов не проверить")
    if written is not None and written[1]:
        bad.append("после настоящей записи не сошлись с описью %d (%s%s)" % (len(written[1]), ", ".join(written[1][:3]), " …" if len(written[1]) > 3 else ""))
    if bad:
        print("🔴 копия %s: не восстановится целиком — %s" % (about, "; ".join(bad)))
        return 1
    print("%s копия %s: восстановится — файлов %d, по описи %s%s%s"
          % ("🟡" if notes else "🟢", about, done["placed"], "%d из %d" % (r["checked"], r["total"]) if r["total"] is not None else "—",
             "; записано во временный дом %d, на диске сошлись все" % written[0] if written is not None else "",
             "; " + "; ".join(notes) if notes else ""))
    print("   (%s; целость по описи — не подлинность)" % ("полная репетиция: временный дом записан, проверен и убран" if written is not None else "проба во временном доме, на диск не писала"))
    return 0


def cmd_run(out_dir, target=None, keep=3, encrypt_to=None):
    os.makedirs(out_dir, mode=0o700, exist_ok=True)
    stamp = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d-%H%M%S")
    host = os.uname().nodename.split(".")[0]
    path = os.path.join(out_dir, "mila-%s-%s.tar.gz" % (host, stamp))
    tmp = path + ".part"

    manifest = {"created": datetime.now(timezone.utc).astimezone().isoformat(),
                "host": host, "items": [], "excluded": [w for _p, w in NEVER]}
    if os.path.exists(PD_VAULT):            # в общей копии — только предупреждение
        manifest["pd_key"] = PD_WARN

    if encrypt_to and not os.path.isfile(encrypt_to):
        print("🔴 нет сертификата клиента для шифрования: %s — копию не делаю" % encrypt_to, file=sys.stderr)
        return 1
    fits, need, free = space_check(out_dir, copies=2 if encrypt_to else 1)
    if not fits:
        held = archives_bytes(out_dir)
        print("🔴 мало места для копии: нужно %s (данные без сжатия + что должно остаться людям: 10 %% диска или 5 ГБ), свободно %s — копию не делаю"
              % (human_size(need), human_size(free)), file=sys.stderr)
        if held:
            print("   старые копии в %s занимают %s (держим %d): уменьшить --keep или убрать лишнее из копии файлом %s" % (out_dir, human_size(held), keep, IGNORE_FILE), file=sys.stderr)
        return 1

    added = 0
    cleaned = 0
    skipped = []
    sums = {}          # путь в архиве → sha256 того, что записано: восстановление сверяет каждый файл с описью
    try:
        with tarfile.open(tmp, "w:gz") as tar:
            for key, src, why in ITEMS:
                if not os.path.exists(src):
                    continue

                # Каждый файл — через вычищенный поток, и одиночный, и лежащий в
                # глубине каталога. Исключить по имени мало: ключ модели штатно
                # лежит внутри settings.json, ключ, присланный клиентом, — внутри
                # журнала, а переписанный руками — внутри карточки чата. Раньше всё
                # это уезжало по scp под подписью «секреты исключены».
                for abs_path, rel in walk_files(src, key, skipped, (out_dir,)):
                    if _never_name(os.path.basename(abs_path)):
                        continue
                    try:
                        raw = open(abs_path, "rb").read()
                    except OSError as e:   # файл без права чтения — не «диск кончился»: называем и идём дальше
                        skipped.append({"path": "%s/%s" % (key, rel), "bytes": 0, "why": "не читается: %s" % e.strerror})
                        continue
                    try:
                        text = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        pass          # двоичное не чистим и не читаем
                    else:
                        text, hits = scrub(text)
                        raw = text.encode("utf-8")
                        cleaned += hits
                    info = tarfile.TarInfo(
                        os.path.join("mila", key, rel) if rel
                        else os.path.join("mila", key))
                    info.size = len(raw)
                    info.mode = 0o700 if os.access(abs_path, os.X_OK) else 0o600   # a hook or a script must stay runnable after a restore
                    info.mtime = int(os.path.getmtime(abs_path))
                    tar.addfile(info, io.BytesIO(raw))
                    sums[info.name] = hashlib.sha256(raw).hexdigest()
                manifest["items"].append({"key": key, "source": src,
                                          "bytes": path_size(src, key, (out_dir,)), "why": why})
                added += 1

            manifest["secrets_removed"] = cleaned
            manifest["skipped_total"] = len(skipped)
            manifest["skipped"] = skipped[:SKIPPED_SHOWN]
            manifest["files"] = sums
            info = tarfile.TarInfo("mila/MANIFEST.json")
            blob = json.dumps(manifest, ensure_ascii=False, indent=1).encode()
            info.size = len(blob)
            tar.addfile(info, io.BytesIO(blob))
    except OSError as e:   # диск кончился посреди записи — недописанный архив не оставляю
        try:
            os.remove(tmp)
        except OSError:
            pass
        print("🔴 копия не записана: %s — недописанный архив удалён" % e, file=sys.stderr)
        return 1

    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    size = os.path.getsize(path)
    print("🟢 %s" % path)
    print("   %s · частей: %d · вырезано секретов: %d"
          % (human_size(size), added, cleaned))
    if skipped:        # пропущенное не теряется молча: счёт и первые имена — здесь, список — в описи архива
        print("   пропущено файлов и папок: %d (список — mila/MANIFEST.json): %s%s"
              % (len(skipped), "; ".join("%s — %s" % (x["path"], x["why"]) for x in skipped[:3]), " …" if len(skipped) > 3 else ""))
    if CUT_BY_FIELD:   # by field name: a client's field cut by mistake shows here
        print("   по именам полей: " + ", ".join("%s ×%d" % kv for kv in sorted(CUT_BY_FIELD.items())))

    # Проверяем то, что записали: архив, который не открывается, хуже, чем
    # его отсутствие — на него рассчитывают. И проверяем содержимое: раньше
    # здесь стояла строка «секреты исключены» — обещание, а не улика.
    try:
        found = []
        with tarfile.open(path) as tar:
            names = tar.getnames()
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                fh = tar.extractfile(member)
                if fh is None:
                    continue
                try:
                    body = fh.read().decode("utf-8")
                except UnicodeDecodeError:
                    continue
                for rx, kind in SECRET_PATTERNS:
                    if has_secret(rx, body):
                        found.append("%s (%s)" % (member.name, kind))
                        break
        print("   проверен: %d записей читаются, просмотрено на секреты"
              % len(names))
    except Exception as e:
        print("🔴 архив не открывается: %s" % e, file=sys.stderr)
        return 1

    if found:
        # Не предупреждение, а отказ: архив с секретом внутри поедет по scp на
        # чужой хост и будет лежать там тридцать копий.
        print("🔴 в архиве остались секреты — удаляю его:", file=sys.stderr)
        for f in found[:5]:
            print("     %s" % f, file=sys.stderr)
        os.remove(path)
        return 1

    if encrypt_to:
        path = encrypt(path, encrypt_to)
        if not path:
            return 1
        print("   зашифрован: %s · %s" % (os.path.basename(path), human_size(os.path.getsize(path))))
    pd_line = pd_key_state(out_dir)[1]      # копия есть, а раскрыть ярлыки после неё будет нечем — говорю сразу
    if pd_line:
        print(pd_line)
    ok = True
    if target:
        ok = ship(path, target)
    # Ротацию делаем только после удачной отправки: иначе неудачная серия
    # съест локально последнюю копию, которая успела уехать.
    if ok:
        rotate_local(out_dir, keep)
    else:
        print("   локальные архивы не ротирую — копия не уехала")
    return 0 if ok else 1


def ship(path, target, keep_remote=30):
    """Отправка архива за пределы машины.

    Архив, лежащий на той же машине, защищает от ошибки и не защищает от
    потери машины — а это разные вещи, и клиенту надо говорить, какую из
    двух он купил. Здесь вторая: копия уезжает по ssh на другой хост.

    target — «user@host:/path». Ключ должен быть уже настроен: пароль в
    скрипте бэкапа означает, что бэкап однажды остановится и никто не заметит.
    """
    import shlex, subprocess
    if ":" not in target:
        print("цель должна быть вида user@host:/path", file=sys.stderr)
        return False
    host, remote_dir = target.split(":", 1)

    r = subprocess.run(
        ["scp", "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20",
         path, target],
        capture_output=True, text=True)
    if r.returncode != 0:
        print("🔴 отправка не удалась: %s" % (r.stderr.strip() or r.returncode),
              file=sys.stderr)
        return False

    name = os.path.basename(path)
    remote_file = os.path.join(remote_dir, name)
    # Проверяем ТАМ, а не здесь: «scp вернул ноль» и «файл лежит целым» —
    # разные утверждения, и расходятся они молча.
    local_size = os.path.getsize(path)
    check = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", host,
         "stat -c %%s %s 2>/dev/null || stat -f %%z %s" % (
             shlex.quote(remote_file), shlex.quote(remote_file))],
        capture_output=True, text=True)
    remote_size = (check.stdout.strip() or "0").split()[0]
    if not remote_size.isdigit() or int(remote_size) != local_size:
        print("🔴 на сервере файл другого размера (%s против %d) — не считаю "
              "отправленным" % (remote_size, local_size), file=sys.stderr)
        return False
    print("   отправлено: %s · сверен размер" % target)

    # Владельца выравниваем по каталогу: файл, положенный root'ом в каталог
    # обычного пользователя, тот не сможет ни прочитать, ни удалить — а
    # восстанавливаются из бэкапа обычно не под root.
    subprocess.run(
        ["ssh", "-o", "BatchMode=yes", host,
         "owner=$(stat -c %%U %s) && chown $owner:$owner %s 2>/dev/null || true"
         % (shlex.quote(remote_dir), shlex.quote(remote_file))],
        capture_output=True, text=True)

    # Ротация на той стороне: без неё диск сервера тихо заполнится за год.
    subprocess.run(
        ["ssh", "-o", "BatchMode=yes", host,
         "cd %s && ls -1t mila-*.tar.gz mila-*.tar.gz.cms 2>/dev/null | tail -n +%d | xargs -r rm -f"
         % (shlex.quote(remote_dir), keep_remote + 1)],
        capture_output=True, text=True)
    return True


def rotate_local(out_dir, keep=3):
    """Локально держим три последние копии (с рабочей папкой и памятью одна копия — гигабайты); остальное живёт на сервере."""
    rows = archives(out_dir)
    for name, _size, _mtime in rows[:-keep] if len(rows) > keep else []:
        try:
            os.remove(os.path.join(out_dir, name))
            print("   удалён старый: %s" % name)
        except OSError:
            pass


def cmd_list(out_dir):
    rows = archives(out_dir)
    if not rows:
        print("Архивов нет: %s" % out_dir)
        return 1
    print("Архивы в %s" % out_dir)
    print()
    for name, size, mtime in rows:
        print("  %-42s %8s  %s"
              % (name, human_size(size),
                 datetime.fromtimestamp(mtime).strftime("%d.%m.%Y %H:%M")))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Бэкап памяти агента")
    ap.add_argument("command", nargs="?", default="status",
                    choices=["status", "run", "list", "decrypt", "restore", "verify", "pd-key"])
    ap.add_argument("--out", default=DEFAULT_OUT, help="куда складывать архивы")
    ap.add_argument("--to", default=os.environ.get("MILA_BACKUP_TARGET"),
                    help="куда отправить копию: user@host:/path "
                         "(или переменная MILA_BACKUP_TARGET)")
    ap.add_argument("--keep", type=int, default=3,
                    help="сколько архивов держать локально (по умолчанию 3: копия с рабочей папкой — гигабайты)")
    ap.add_argument("--encrypt-to", default=os.environ.get("MILA_BACKUP_ENCRYPT_TO"),
                    help="сертификат клиента (PEM): архив шифруется им, открытый не хранится и не отправляется")
    ap.add_argument("--file", help="decrypt, restore, verify: какой архив взять (.cms или .tar.gz)")
    ap.add_argument("--key", help="decrypt, restore, verify: закрытый ключ клиента (PEM)")
    ap.add_argument("--dry-run", action="store_true", help="restore: показать счёт, на диск не писать")
    ap.add_argument("--write", action="store_true", help="verify: полная репетиция — настоящая запись во временный дом (место проверяется), потом сверка и уборка")
    ap.add_argument("--write-on", type=int, choices=range(1, 8), metavar="1-7",
                    help="verify: полная репетиция (как --write) только в этот день недели (1 — пн … 7 — вс), в остальные дни — проба без записи; так ставит ночной таймер")
    ap.add_argument("--dest", help="decrypt: куда положить открытый архив; pd-key: отдельное место для копии ключа хранилища личных данных")
    args = ap.parse_args()

    out = os.path.expanduser(args.out)
    if args.command == "status":
        return cmd_status(out, args.to)
    if args.command == "run":
        return cmd_run(out, args.to, args.keep, args.encrypt_to)
    if args.command == "decrypt":
        if not (args.file and args.key and args.dest):
            print("decrypt: нужны --file, --key, --dest", file=sys.stderr)
            return 2
        return cmd_decrypt(args.file, args.key, args.dest)
    if args.command == "restore":
        if not args.file:
            print("restore: нужен --file (и --key для .cms)", file=sys.stderr)
            return 2
        return cmd_restore(os.path.expanduser(args.file), args.key, args.dry_run)
    if args.command == "pd-key":
        return cmd_pd_key(out, args.dest)
    if args.command == "verify":
        return cmd_verify(out, args.file, args.key, args.write or write_today(args.write_on))
    return cmd_list(out)


if __name__ == "__main__":
    sys.exit(main())
