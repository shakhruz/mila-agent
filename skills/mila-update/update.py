#!/usr/bin/env python3
"""update.py — навык mila-update: версия ядра Милы, сверка с релизом, обновление с бэкапом и откатом.

  update.py status                       — какая версия стоит, когда и откуда; последние записи журнала
  update.py check [--src DIR|--tag v1.1] — есть ли релиз новее; без --tag берёт последний тег репо
  update.py diff  [--src DIR|--tag v1.0] [--json] — что изменится: новое / обновится / ваша правка (не трогаю) / как есть
  update.py apply [--src DIR|--tag v1.0] --yes "<чьё да и где>" [--take a,b] — бэкап → обновление → версия и журнал;
                                         «отличается» и «ваша правка» берутся только по --take, остальное — в mila-update/new/<tag>/
  update.py rollback                     — вернуть всё, как было до последнего обновления
  update.py install-skill DIR --from "<кто прислал>" [--yes "<да хозяина>"] [--allow-missing] — навык от Милы-администратора, с бэкапом
                                         и журналом; SKILL.md называет scripts/… или др. файлы, которых нет в папке — отказ со списком
  update.py installed                    — список моих навыков: ядро / личные (для рекомендации из каталога)
  update.py catalog [--who хозяин,оператор] [--card ИМЯ] [--offered ИМЯ --answer …] — навыки каталога, которых у меня нет, без недавно предложенных;
                                         --card — текст карточки хозяину; --offered — ответ хозяина в журнал
  update.py nightly [--dry-run] — ночной шаг: канал → есть новее (без отозванных) → сухой прогон → (auto: бэкап, крон-копия,
                                         apply, health, при провале авто-откат) или (не auto: карточка «есть обновление» хозяину)
  update.py config [--set channel=stable|canary|manual] [--set auto=true|false|patch] [--set owner_chat=ID] — настройки (~/.claude/mila-update.json)
  update.py health                       — проверка здоровья после обновления (команда из release.json или встроенная)
  update.py slot                         — смещение ночного запуска в минутах (0–119) по имени дома, чтобы Милы не шли разом

Ядро — публичный git-репозиторий (по умолчанию github.com/shakhruz/mila-agent; свой форк — MILA_CORE_REPO или "repo" в
~/.claude/mila-update.json). Каналы: stable — теги vX.Y.Z (без -rc, без отозванных из yanked.json), canary — ветка main.
Нет доступа — навык не падает: одна строка хозяину.
Что обновляется и что никогда — release.json релиза + неприкосновенный список ниже (он сильнее манифеста).
Пути: {claude}=~/.claude (CLAUDE_CONFIG_DIR), {work}=~/work (MILA_WORK), {home}=~. Только stdlib."""
import argparse, fnmatch, glob, hashlib, json, os, re, shutil, stat, subprocess, sys, tarfile, tempfile, time

# раскатка с хоста — MILA_HOME=/srv/…/<slug>/home (дом Милы вместо ~), запуск от root,
# MILA_CHOWN=uid[:gid] — после записи всё, что тронули (и папка mila-update), отдаётся хозяину дома.
HOME = os.environ.get("MILA_HOME") or os.path.expanduser("~")
CLAUDE = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
WORK = os.environ.get("MILA_WORK") or os.path.join(HOME, "work")
DEFAULT_REPO = "https://github.com/shakhruz/mila-agent.git"   # открытое ядро: ключ не нужен
CONFIG = os.path.join(CLAUDE, "mila-update.json")
DEFAULT_CATALOG = "https://milagpt.io/navyki/catalog.json"   # КАТАЛОГ-НАВЫКОВ-2810: каталог навыков, страница — milagpt.io/navyki/
DEFAULT_CFG = {"channel": "stable", "auto": False, "repo": DEFAULT_REPO, "owner_chat": "", "catalog_url": DEFAULT_CATALOG}   # auto=false: ставит только по «да» хозяина


def load_cfg():
    try: c = json.load(open(CONFIG, encoding="utf-8"))
    except FileNotFoundError: c = {}
    except Exception as e:   # журнала ещё нет (загрузка модуля) — вслух в stderr, настройки по умолчанию
        print("mila-update: mila-update.json не прочитан (%s) — беру настройки по умолчанию" % str(e)[:120], file=sys.stderr); c = {}
    return dict(DEFAULT_CFG, **(c if isinstance(c, dict) else {}))


CFG = load_cfg()
REPO = os.environ.get("MILA_CORE_REPO") or CFG["repo"] or DEFAULT_REPO
NO_ACCESS = "Не удалось связаться с репозиторием ядра: проверьте сеть или адрес (MILA_CORE_REPO / \"repo\" в mila-update.json)."
GIT_ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0")   # закрытый репо без ключа — не спрашивать пароль, а сразу отказ
STATE = os.path.join(CLAUDE, "mila-update")
VERSION = os.path.join(STATE, "version.json")
JOURNAL = os.path.join(STATE, "journal.jsonl")
BACKUPS = os.path.join(STATE, "backups")
# Неприкосновенное: не пишется НИКОГДА, даже если манифест релиза скажет иное (защита от ошибки в релизе).
NEVER = ["{work}/NOW.md", "{work}/USER.md", "{work}/CLIENTS.md", "{work}/DECISIONS.md", "{work}/CLAUDE.md",
         "{work}/memory", "{work}/journal", "{work}/BACKLOG.md", "{work}/AUTO-POOL.md", "{work}/PERMISSIONS.md",
         "{claude}/settings.json", "{claude}/channels", "{claude}/projects", "{home}/secrets", "{work}/.env", "{work}/rituals",
         "{work}/canon/TEAM-CONTACTS.md", "{work}/state", "{claude}/.credentials.json", "{home}/.claude.json", "{claude}/mila-update.json"]
SECRET = re.compile(r"(^|/)(secrets?|\.ssh|channels)(/|$)|\.env$|\.key$|token|passw|access\.json$", re.I)


def P(t): return t.replace("{claude}", CLAUDE).replace("{work}", WORK).replace("{home}", HOME)


def never(path):
    rp = os.path.realpath(path)
    return bool(SECRET.search(rp)) or any(rp == os.path.realpath(P(n)) or rp.startswith(os.path.realpath(P(n)) + os.sep) for n in NEVER)


def sha(path):
    """sha256 файла или папки (папка — по относительным путям и содержимому, без __pycache__ и .bak-*)."""
    h = hashlib.sha256()
    if os.path.isdir(path):
        for root, dirs, files in sorted(os.walk(path)):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__" and ".bak-" not in d)
            for f in sorted(files):
                if f.endswith(".pyc"): continue
                fp = os.path.join(root, f); h.update(os.path.relpath(fp, path).encode()); h.update(open(fp, "rb").read())
    elif os.path.isfile(path):
        h.update(open(path, "rb").read())
    else:
        return None
    return h.hexdigest()[:16]


RUN_TOUCHED = set()   # что тронул ЭТОТ запуск — только отсюда chown, журналу в доме не верим


def jlog(rec):
    RUN_TOUCHED.update(p for p in rec.get("touched", []) if isinstance(p, str))
    os.makedirs(STATE, exist_ok=True)
    rec = dict({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, **rec)
    open(JOURNAL, "a").write(json.dumps(rec, ensure_ascii=False) + "\n")


ADMIN_INBOX = os.environ.get("MILA_SENIOR_INBOX") or os.path.join(WORK, "inbox", "to-admin.jsonl")


def tell_admin_hooks_left(names, version, newdir):
    """A hook the update left as it stands (edited in this home) keeps the home on its own guard while the release brings a new
    one. One line to the administrator's inbox of this home, so it does not pass in silence. The folder must already exist
    (a home without the channel gets nothing written); the same way guard_check.py speaks. → True when the line is written."""
    names = [str(n) for n in names if n][:20]
    if not names or not os.path.isdir(os.path.dirname(ADMIN_INBOX)): return False
    rec = {"id": "%s-hooks-left" % time.strftime("%Y-%m-%dT%H:%M:%S"), "ts": time.strftime("%Y-%m-%dT%H:%M%z"), "kind": "alert", "status": "open",
           "agent": os.environ.get("MILA_AGENT", ""),
           "text": "Обновление до %s: крючок остался местным: %s. Дом живёт со своей правкой, новый из выпуска лежит рядом: %s"
                   % (str(version or "?")[:20], ", ".join(names), newdir)}
    try:
        fd = os.open(ADMIN_INBOX, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except OSError as e:
        soft_err("hooks-left", e); return False


def soft_err(where, e):
    """Сбой, после которого идём дальше, — не молча: строка в журнал. Сам журнал не пишется — не падаем."""
    try: jlog({"event": "error", "where": where, "error": ("%s: %s" % (type(e).__name__, e))[:200]})
    except Exception: pass


def here_path(p):
    """путь из version.json — к нынешнему дому. Обновление с хоста (MILA_HOME) пишет пути хоста
    (<host>/<slug>/home/.claude/…), изнутри дома это /home/…/.claude/… — без пересчёта mila-update не узнаёт
    свои файлы и считает всё «отличается» (раскатка v1.6.1 28.10: 45 навыков ядра v1.5.1 — «чужие»)."""
    if not isinstance(p, str) or not p.startswith("/"): return p
    for base in (CLAUDE, WORK, HOME):
        b = base.rstrip("/") + "/"
        if p.startswith(b) or p == base: return p
    for mark, base in (("/.claude/", CLAUDE), ("/work/", WORK), ("/.local/", os.path.join(HOME, ".local"))):
        i = p.rfind(mark) if mark == "/.claude/" else p.find(mark)
        if i >= 0: return os.path.join(base, p[i + len(mark):])
    return p


def load_version():
    try: v = json.load(open(VERSION))
    except FileNotFoundError: return {}
    except Exception as e: soft_err("load_version", e); return {}
    if isinstance(v, dict) and isinstance(v.get("files"), dict):
        v["files"] = {here_path(k): s for k, s in v["files"].items()}
    return v


def no_access(detail=""):
    """Нет адреса ядра или нет доступа: не ошибка навыка — одна строка хозяину, код 0."""
    print(json.dumps({"no_access": True, "message": NO_ACCESS, **({"detail": detail[-200:]} if detail else {})}, ensure_ascii=False))
    jlog({"event": "no_access", "repo_set": bool(REPO)}); sys.exit(0)


def vkey(t):
    n = [int(x) for x in re.findall(r"\d+", t)]
    return tuple((n + [0, 0, 0])[:max(3, len(n))])


STABLE_TAG = re.compile(r"^v\d+\.\d+(\.\d+)?$")   # v1.0, v1.1.0; v1.2.0-rc1 в stable не попадает


def tags(stable=False):
    if not REPO: no_access()
    try:
        r = subprocess.run(["git", "ls-remote", "--tags", "--refs", REPO], capture_output=True, text=True, timeout=60, env=GIT_ENV)
    except subprocess.TimeoutExpired:
        no_access("нет ответа от репо ядра")
    if r.returncode: no_access(r.stderr)
    ts = [l.split("refs/tags/")[1] for l in r.stdout.splitlines() if "refs/tags/v" in l]
    if stable: ts = [t for t in ts if STABLE_TAG.match(t)]
    return sorted(ts, key=vkey)


def head_sha(ref="main"):
    try:
        r = subprocess.run(["git", "ls-remote", REPO, "refs/heads/" + ref], capture_output=True, text=True, timeout=60, env=GIT_ENV)
    except subprocess.TimeoutExpired:
        no_access("нет ответа от репо ядра")
    if r.returncode: no_access(r.stderr)
    return r.stdout.split()[0] if r.stdout.strip() else None


def fetch(tag):
    d = tempfile.mkdtemp(prefix="mila-core-")
    if not REPO: no_access()
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", tag, REPO, d], capture_output=True, text=True, timeout=300, env=GIT_ENV)
    if r.returncode and re.search(r"Authentication|could not read Username|Repository not found|403|401|Permission denied|Could not resolve|unable to access", r.stderr, re.I): no_access(r.stderr)
    if r.returncode: sys.exit(json.dumps({"error": "релиз не скачался", "tag": tag, "detail": r.stderr[-300:]}, ensure_ascii=False))
    return d


def yanked():
    """Отозванные релизы: yanked.json в корне main — список тегов или {"yanked": [{"tag": "v1.2.0", "reason": "..."}]}.
    Нет файла или main не скачался — пусто (но nightly тогда пишет предупреждение)."""
    d = tempfile.mkdtemp(prefix="mila-yank-")
    try:
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", REPO, d], capture_output=True, text=True, timeout=120, env=GIT_ENV)
        if r.returncode: return set(), False
        try: j = json.load(open(os.path.join(d, "yanked.json"), encoding="utf-8"))
        except FileNotFoundError: return set(), True
        except Exception as e: soft_err("yanked.json", e); return set(), False
        rows = j.get("yanked", []) if isinstance(j, dict) else j
        return {(x.get("tag") if isinstance(x, dict) else x) for x in rows if x}, True
    finally:
        shutil.rmtree(d, ignore_errors=True)


def source(a):
    """Папка релиза: --src (локальная копия, для проверки и для сервера) или скачанный тег."""
    if a.src: return os.path.abspath(a.src)
    t = a.tag or (tags() or [None])[-1]
    if not t: sys.exit(json.dumps({"error": "в репо нет релизов (тегов v*)"}, ensure_ascii=False))
    return fetch(t)


class ManifestRefused(Exception):
    """Манифест релиза выходит за пределы дома — отказ ВСЕГО манифеста (цепочка поставки), а не «зону молча отбросить»."""


def _inside(path, base):
    rp, rb = os.path.realpath(path), os.path.realpath(base)
    return rp == rb or rp.startswith(rb + os.sep)


def _bad_src(path, root):
    """Файл релиза: не вне папки релиза, не симлинк, не жёсткая ссылка (lstat, st_nlink == 1); у папки — то же для всего внутри."""
    if not _inside(path, root): return "вне папки релиза"
    todo = [path]
    if os.path.isdir(path) and not os.path.islink(path):
        for r, ds, fs in os.walk(path):
            todo += [os.path.join(r, n) for n in ds + fs]
    for p in todo:
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode): return "символическая ссылка: " + os.path.relpath(p, root)
        if stat.S_ISREG(st.st_mode) and st.st_nlink != 1: return "жёсткая ссылка: " + os.path.relpath(p, root)
    return None


# Единственные места ВНЕ {claude}/{work}, куда честный релиз вправе положить файл: запускатель «mila» (точные пути; список зашит в скрипт и сильнее манифеста).
LAUNCHER_DST = ("{home}/.local/bin/mila",)   # только путь из release.json ядра (Разработка 26.10: остальные два были предположением — лишняя дверь вне дома)


def _bad_dst(dst):
    """Цель: внутри дома Милы ({claude} или {work}); ни один уровень пути от дома до файла не символическая ссылка."""
    for base in (CLAUDE, WORK):
        nd, nb = os.path.normpath(dst), os.path.normpath(base)
        if nd == nb or nd.startswith(nb + os.sep):
            cur = nb
            for part in nd[len(nb):].split(os.sep):
                if not part: continue
                cur = os.path.join(cur, part)
                if os.path.islink(cur): return "символическая ссылка на пути: " + cur
            return None
    nd = os.path.normpath(dst)
    if nd in {os.path.normpath(P(x)) for x in LAUNCHER_DST}:      # запускатель: ни один уровень от домашней папки (и сам файл) не символическая ссылка
        cur = os.path.normpath(HOME)
        for part in nd[len(cur):].split(os.sep):
            if not part: continue
            cur = os.path.join(cur, part)
            if os.path.islink(cur): return "символическая ссылка на пути запускателя: " + cur
        return None
    return "вне дома Милы: " + nd


def plan(src):
    """Пары (что, откуда, куда, вид) по манифесту релиза; запретное (список NEVER) отбрасывается; выход за дом — ManifestRefused."""
    m = json.load(open(os.path.join(src, "release.json")))
    pairs, bad = [], []
    for z in m.get("zones", []):
        if ".." in str(z.get("src", "")).split("/") or ".." in str(z.get("dst", "")).split("/"):
            bad.append("«..» в зоне «%s»" % z.get("what")); continue
        skip = z.get("skip", [])
        for s in sorted(glob.glob(os.path.join(src, z["src"]))):
            name = os.path.basename(s.rstrip("/"))
            if any(fnmatch.fnmatch(name, k) for k in skip) or name == "__pycache__": continue
            if z["kind"] == "dir" and not os.path.isdir(s): continue
            if z["kind"] == "file" and not os.path.isfile(s): continue
            dst = P(z["dst"]).replace("*", name)
            if never(dst): continue
            why = _bad_src(s, src) or _bad_dst(dst)
            if why:
                bad.append("%s → %s: %s" % (z.get("what"), name, why)); continue
            pairs.append({"what": z["what"], "name": name, "src": s, "dst": dst, "kind": z["kind"], "tpl": z["dst"].replace("*", name)})
    if bad: raise ManifestRefused("; ".join(bad[:20]))
    return m, pairs


def preflight():
    """Нет доступа к дому Милы — честный отказ, а не «новое» по всем навыкам (пилот 21.10: diff от mila-home видел «новое»,
    потому что не мог пройти в чужой дом)."""
    for d in (CLAUDE, os.path.dirname(CLAUDE)):
        if os.path.exists(d) and not os.access(d, os.R_OK | os.X_OK):
            sys.exit(json.dumps({"error": "нет доступа к %s — запускайте от хозяина дома или от root с MILA_CHOWN=uid" % d}, ensure_ascii=False))
    try:
        os.listdir(CLAUDE) if os.path.isdir(CLAUDE) else None
    except PermissionError:
        sys.exit(json.dumps({"error": "нет доступа к %s — запускайте от хозяина дома или от root с MILA_CHOWN=uid" % CLAUDE}, ensure_ascii=False))


def inside_home(p):
    """Путь лежит внутри дома Милы (по realpath и commonpath, не startswith: /home/mila2 не внутри /home/mila). Симлинк судим по
    месту самой ссылки, не по цели."""
    home = os.path.realpath(HOME)
    try:
        rp = os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p)) if os.path.islink(p) else os.path.realpath(p)
        return os.path.commonpath([rp, home]) == home and rp != home
    except (ValueError, OSError):
        return False


def fleet_chown():
    """MILA_CHOWN=uid[:gid]: тронутое последней записью журнала (и при откате — то, что вернули), папку mila-update и созданных
    по пути родителей внутри дома — хозяину. Без переменной — ничего."""
    spec = os.environ.get("MILA_CHOWN", "").strip()
    if not spec: return
    uid, _, gid = spec.partition(":"); uid = int(uid); gid = int(gid or uid)
    paths = set(RUN_TOUCHED) | {STATE}   #: только то, что тронул этот запуск, не journal.jsonl из дома
    home = os.path.realpath(HOME)
    def own(p):
        # внутри дома; жёсткая ссылка (nlink>1) — пропуск: lchown сменил бы владельца общего inode, напр. /etc/shadow
        if not inside_home(p): return
        try:
            st = os.lstat(p)
            if not os.path.islink(p) and not os.path.isdir(p) and st.st_nlink > 1: return
            os.lchown(p, uid, gid)
        except FileNotFoundError: pass
    for p in paths:
        if not os.path.lexists(p) or not inside_home(p): continue
        own(p)
        if os.path.isdir(p) and not os.path.islink(p):
            for root, dirs, files in os.walk(p):   # os.walk по симлинкам-папкам не ходит
                for x in dirs + files: own(os.path.join(root, x))
        q = os.path.dirname(os.path.realpath(p))   # созданные родители внутри дома (skills/, hooks/, work/…)
        while q != home and os.path.commonpath([q, home]) == home:
            try:
                if os.stat(q).st_uid != uid: own(q)
            except FileNotFoundError: pass
            q = os.path.dirname(q)


def past_versions(src, pole="files"):
    """known-hashes.json релиза: место назначения → sha256 прошлых версий ядра (tools/known_hashes.py). Нет или кривой — пусто."""
    try: d = json.load(open(os.path.join(src, "known-hashes.json"), encoding="utf-8"))
    except FileNotFoundError: return {}
    except Exception as e: soft_err("known-hashes", e); return {}
    f = d.get(pole) if isinstance(d, dict) else None
    if not isinstance(f, dict): return {}
    return {k: {h for h in v if isinstance(h, str) and re.fullmatch(r"[0-9a-f]{16}", h)} for k, v in f.items() if isinstance(k, str) and isinstance(v, list)}   # хеши как у sha(): 16 знаков


def compare(src):
    preflight()
    m, pairs = plan(src)
    known = load_version().get("files", {})   # хэши того, что ставили мы в прошлый раз
    past = past_versions(src)                 # хэши всех прошлых версий ядра — «наша прошлая версия», даже если ставили не обновлением
    hot = past_versions(src, "hot")           # срочные поправки команды: ставили мы, но мимо обновления
    stubs = guard_stubs()                     # заглушки на месте сломанных сторожей — наши файлы
    rows = []
    for p in pairs:
        new, cur = sha(p["src"]), sha(p["dst"])
        if cur is None: st = "новое"
        elif cur == new: st = "как есть"
        elif known.get(p["dst"]) == cur: st = "обновится"           # стоит наша прошлая версия — хозяин не правил
        elif stubs.get(p["dst"]) == cur: st = "обновится"           # стоит заглушка сломанного сторожа — возвращаю релизный сторож
        elif cur in hot.get(p.get("tpl"), ()): st = "обновится"     # стоит срочная поправка команды — это не правка хозяина
        elif p["dst"] not in known and cur in past.get(p.get("tpl"), ()): st = "обновится"   # только первая сверка: прошлая версия ядра, поставленная не обновлением; откат хозяина (файл в version.json) — «ваша правка»
        elif p["dst"] not in known: st = "отличается"                           # первая сверка: у Милы может быть НОВЕЕ релиза — не беру без --take
        else: st = "ваша правка"                                    # хозяин правил нашу версию — не затираю, новую кладу в mila-update/new/
        rows.append(dict(p, state=st, new=new, cur=cur))
    return m, rows


def manual_since_update():
    """ручные вставки администратора после последнего обновления — из журнала Милы."""
    out = []
    try:
        for l in open(JOURNAL, encoding="utf-8"):
            try: r = json.loads(l)
            except ValueError: continue
            if r.get("event") == "update": out = []
            elif r.get("event") == "manual": out.append(r)
    except OSError:
        pass
    return out


def cmd_manual(a):
    """update.py manual --what <путь[,путь]> --why "<почему>" --by "<кто>" — ручная вставка (только авария): строка в журнал Милы.
    Пути — внутри дома; sha на момент вставки, чтобы следующее обновление сказало «затрёт / сохранит»."""
    if not (a.what and a.why and a.by):
        sys.exit(json.dumps({"error": "нужны --what, --why и --by: ручная вставка без причины и автора не записывается"}, ensure_ascii=False))
    paths = []
    for w in a.what.split(","):
        p = os.path.realpath(P(w.strip()) if "{" in w else w.strip())
        if not inside_home(p):
            sys.exit(json.dumps({"error": "путь вне дома Милы: %s" % w.strip()}, ensure_ascii=False))
        paths.append({"path": p, "sha": sha(p)})
    jlog({"event": "manual", "what": paths, "why": a.why[:300], "by": a.by[:80]})
    print(json.dumps({"ok": True, "manual": len(paths), "since_update": len(manual_since_update())}, ensure_ascii=False))


def manual_fate(rows):
    """Что сделает обновление с ручными вставками: {"zatryot": [...], "sohranit": [...]} по путям (сама вставка или внутри папки зоны)."""
    zat, soh = [], []
    for m in manual_since_update():
        for w in m.get("what") or []:
            p = w.get("path", "")
            r = next((r for r in rows if p == os.path.realpath(r["dst"]) or p.startswith(os.path.realpath(r["dst"]) + os.sep)), None)
            if r is None: continue
            (zat if r["state"] in ("обновится", "новое") else soh).append(os.path.relpath(p, HOME))
    return {"zatryot": sorted(set(zat)), "sohranit": sorted(set(soh))}


def cmd_status(a):
    v = load_version(); last = []
    if os.path.exists(JOURNAL): last = [json.loads(l) for l in open(JOURNAL).read().splitlines()[-5:]]
    man = manual_since_update()
    print(json.dumps({"version": v.get("version") or "не записана (до mila-update)", "tag": v.get("tag"), "installed_at": v.get("installed_at"),
                      "source": v.get("source"), "manual_since_update": len(man),
                      "manual_last": [{"ts": m.get("ts"), "by": m.get("by"), "why": m.get("why")} for m in man[-3:]],
                      "journal_last": last}, ensure_ascii=False, indent=1))


def cmd_check(a):
    v = load_version(); ts = tags(stable=True); cur = v.get("tag"); ya, ok = yanked()
    ts = [t for t in ts if t not in ya]
    newer = [t for t in ts if not cur or not re.match(r"^v\d", cur) or vkey(t) > vkey(cur)]
    print(json.dumps({"installed": cur or "нет", "latest": ts[-1] if ts else None, "newer": newer, "yanked": sorted(ya),
                      "installed_yanked": cur in ya if cur else False}, ensure_ascii=False))


def summary(rows):
    out = {}
    for r in rows: out.setdefault(r["state"], []).append(r["name"])
    return out


def cmd_diff(a):
    src = source(a)
    try: m, rows = compare(src)
    except ManifestRefused as e: sys.exit(json.dumps({"error": "манифест релиза отклонён целиком — зона вне дома или подозрительная ссылка", "detail": str(e)}, ensure_ascii=False))
    if a.json: print(json.dumps({"release": m.get("version"), "rows": [{k: r[k] for k in ("what", "name", "dst", "state")} for r in rows]}, ensure_ascii=False, indent=1)); return
    print(json.dumps({"release": m.get("version"), "tag": m.get("tag"), "itog": {k: len(v) for k, v in summary(rows).items()},
                      "obnovitsya": summary(rows).get("обновится", []), "novoe": summary(rows).get("новое", []),
                      "vasha_pravka": summary(rows).get("ваша правка", []),
                      "otlichaetsya": summary(rows).get("отличается", []),   # первая сверка: сравнить, брать по --take
                      "ne_trogayu": "NOW, USER, CLIENTS, DECISIONS, CLAUDE.md, memory, journal, BACKLOG, настройки, ключи, личные навыки"}, ensure_ascii=False, indent=1))


def backup(paths, tag):
    os.makedirs(BACKUPS, exist_ok=True)
    base = os.path.join(BACKUPS, time.strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"\W", "_", tag or "x"))
    b, k = base + ".tgz", 1
    while os.path.exists(b):      # two steps within one second: the second must not overwrite the first one's backup —
        k += 1; b = "%s-%d.tgz" % (base, k)      # a rollback finds its step by this name
    with tarfile.open(b, "w:gz") as t:
        for p in paths:
            if os.path.exists(p): t.add(p, arcname=p.lstrip("/"))
    return b


def _home_json(p, limit=1 << 20):
    """JSON из дома Милы для снимка: только обычный файл внутри дома, без перехода по ссылке, до 1 МБ; иначе None."""
    if not inside_home(p): return None   # ссылку на сам файл режет O_NOFOLLOW ниже
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit: return None
        return json.loads(os.read(fd, limit).decode("utf-8", "replace"))
    except ValueError:
        return None
    finally:
        os.close(fd)


def _snap_now():
    """Снимок перед обновлением — то, что обновление трогать не должно, но без чего Мила глохнет: задания расписания (mila-cron),
    кроны сессии (state/crons.json), хуки settings.json (только события и имена файлов — env с ключами не берём), навыки (sha SKILL.md).
    Без значений и текстов задач — только ключи и отпечатки. health после обновления сверяет: ничего из снимка не пропало."""
    def h(x): return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    jobs = _home_json(os.path.join(WORK, "schedule", "jobs.json")) or {}
    crons = _home_json(os.path.join(WORK, "state", "crons.json"))
    cfg = _home_json(os.path.join(CLAUDE, "settings.json")) or {}
    def script(cmd):   # имя файла хука — первый токен с .py/.sh/.mjs/.ts/.js («…/send-guard.py --strict» → send-guard.py)
        return next((os.path.basename(t) for t in str(cmd).split() if re.search(r"\.(py|sh|mjs|ts|js)$", t)), str(cmd).split()[-1] if str(cmd).split() else "")
    hooks = sorted({"%s:%s" % (ev, script(hk.get("command", "")))
                    for ev, lst in ((cfg.get("hooks") or {}) if isinstance(cfg, dict) else {}).items() if isinstance(lst, list)
                    for e in lst if isinstance(e, dict) for hk in (e.get("hooks") or []) if isinstance(hk, dict)})
    skills = {}
    sd = os.path.join(CLAUDE, "skills")
    for n in sorted(os.listdir(sd)) if os.path.isdir(sd) and not os.path.islink(sd) else []:
        f = os.path.join(sd, n, "SKILL.md")
        if os.path.isfile(f) and not os.path.islink(f) and inside_home(f):
            skills[n] = hashlib.sha256(open(f, "rb").read()).hexdigest()[:12]
    return {"jobs": sorted(str(j.get("id")) for j in (jobs.get("jobs") or []) if isinstance(j, dict)) if isinstance(jobs, dict) else [],
            "crons": sorted(h({"cron": c.get("cron"), "prompt": c.get("prompt")}) for c in crons if isinstance(c, dict)) if isinstance(crons, list) else [],
            "hooks": hooks, "skills": skills}


def snapshot(tag):
    """Снимок (_snap_now) в файл 600 рядом с бэкапами; путь — в журнал обновления и в version.json."""
    snap = dict({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "before": load_version().get("tag"), "to": tag}, **_snap_now())
    os.makedirs(BACKUPS, exist_ok=True)
    base = os.path.join(BACKUPS, time.strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"\W", "_", tag or "x") + "-snapshot")
    for i in range(100):   # два apply в одну секунду с тем же тегом — второй снимок рядом, не поверх
        out = base + ("-%d" % i if i else "") + ".json"
        try:
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600); break
        except FileExistsError:
            continue
    else:
        return None
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    return out


SNAP_FRESH = 900   # с; health в этом окне после apply сверяет снимок строго
NOTES = []


def snapshot_lost(path):
    """Что из снимка пропало после обновления: задания, кроны, хуки, навыки. Пусто — всё на месте."""
    try: old = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError, TypeError): return []
    cur = _snap_now()
    out = []
    for k, label in (("jobs", "задания расписания"), ("crons", "кроны сессии"), ("hooks", "хуки settings.json")):
        gone = sorted(set(old.get(k) or []) - set(cur.get(k) or []))
        if gone: out.append("после обновления пропали %s: %d (%s)" % (label, len(gone), ", ".join(gone[:3])))
    # навык пропал — только если нет и папки: переименованный релизом оставляет под старым именем алиас (папка без SKILL.md)
    gone = sorted(n for n in set(old.get("skills") or {}) - set(cur.get("skills") or {}) if not os.path.isdir(os.path.join(CLAUDE, "skills", n)))
    if gone: out.append("после обновления пропали навыки: %s" % ", ".join(gone[:5]))
    return out


def readable(p, deep=True):
    """что записал apply —
    читаемо для группы и прочих: файлы go+r, каталоги go+rx. Ссылки не трогаем, лишних прав на запись не даём."""
    def one(q):
        try:
            st = os.lstat(q)
            if stat.S_ISLNK(st.st_mode): return
            add = 0o055 if stat.S_ISDIR(st.st_mode) else 0o044
            if (st.st_mode & add) != add: os.chmod(q, stat.S_IMODE(st.st_mode) | add)
        except OSError:
            pass
    if not os.path.lexists(p): return
    one(p)
    if deep and os.path.isdir(p) and not os.path.islink(p):
        for root, dirs, files in os.walk(p):
            for n in dirs + files: one(os.path.join(root, n))


def put(src, dst, kind):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if kind == "dir":
        if os.path.exists(dst): shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    else:
        shutil.copy2(src, dst)


def is_internal():
    """Мила самой команды (её рождает администратор по своему чек-листу, знакомство с хозяином ей не нужно) —
    "internal": true в mila-update.json или MILA_INTERNAL=1 при раскатке. Гейт новорождённой к ней не относится."""
    return "config" if CFG.get("internal") is True else "env" if os.environ.get("MILA_INTERNAL") == "1" else ""


def newborn_block(where=""):
    """новорождённая до конца знакомства (нет «знакомство: пройдено» в USER.md) живёт на малом запасе с 7 навыками —
    26 навыков ядра ей сейчас лишние и жгут топливо. Обновление — после знакомства (и подписки)."""
    u = os.path.join(WORK, "USER.md")
    if not os.path.isfile(u): return ""
    t = open(u, encoding="utf-8", errors="replace").read()
    if re.search(r"знакомство:\s*пройдено", t): return ""
    how = is_internal()
    if how:   # обход видно в журнале: администратор ловит internal у клиентской Милы
        jlog({"event": "newborn_gate_skipped", "reason": "internal", "source": how, "where": where})
        return ""
    return "знакомство ещё не пройдено — обновление ядра после него (USER.md «знакомство: пройдено»)"


ONFAIL_MIN = (2, 1, 295)   # с этой версии Claude Code знает "onFailure" у хука (шаблон и test_send_guard: CC 2.1.295+)
ONFAIL_GUARDS = ("send-guard.py", "done-guard.py", "secret-guard.py", "shell-guard.py")   # сторожа PreToolUse: при своём сбое вызов запрещают
ONFAIL_TIMEOUT = 20   # секунд: сторож работает десятки миллисекунд; без срока зависший сторож держит вызов 600 с (срок Claude Code по умолчанию)


def cc_version():
    """Версия Claude Code этой Милы: env MILA_CC_VERSION (раскатка с хоста от root — там свой claude), иначе `claude --version`.
    Не узнали — None (ключ не дописываем: старая CC могла бы отбросить весь хук сторожа)."""
    v = os.environ.get("MILA_CC_VERSION", "")
    if not v:
        try:
            v = subprocess.run(["claude", "--version"], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            v = ""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def guard_id(x): return x["event"] + ":" + x["key"]


def known_guards():
    """Сторожа, которых обновление уже видело подключёнными в этом доме (version.json → guards: «событие:key»)."""
    g = load_version().get("guards")
    return {s for s in g if isinstance(s, str)} if isinstance(g, list) else set()


def release_guards(src):
    try: g = json.load(open(os.path.join(src, "release.json"), encoding="utf-8")).get("guards") or []
    except (OSError, ValueError): return []
    return [x for x in g if isinstance(x, dict) and isinstance(x.get("event"), str) and isinstance(x.get("key"), str) and isinstance(x.get("hook"), dict)
            and isinstance(x["hook"].get("command"), str) and isinstance(x.get("file"), str) and ".." not in x["file"].split("/")] if isinstance(g, list) else []


def required_guards(src):
    """Сторожа безопасности (release.json → guards_required, список key): обязательны — снятого обновление возвращает и говорит об этом в плане.
    Остальные — сторожа удобства: снятого хозяином не возвращаю."""
    try: r = json.load(open(os.path.join(src, "release.json"), encoding="utf-8")).get("guards_required") or []
    except (OSError, ValueError): return set()
    return {k for k in r if isinstance(k, str)} if isinstance(r, list) else set()


def old_guard_warning(src, left):
    """A safety guard (guards_required) this update left as it stands: the files are installed and "ok" is true, yet the protection
    of the release does not work in this home. → one line for the top of the answer, or "" when every safety guard is the release's."""
    req = required_guards(src)
    names = sorted(r["name"] for r in left if any(r["dst"].replace(os.sep, "/").endswith("/" + k) for k in req))
    if not names: return ""
    return "Сторож безопасности остался прежним: %s. Защита из этого выпуска в доме не действует. Взять его (своя правка дома уйдёт в копию): тот же apply с --take %s" % (", ".join(names), ",".join(names))


GUARD_COPIES = os.path.join(STATE, "guards")


def keep_guard_copies(src, rows):
    """Копия каждого обязательного сторожа (guards_required) из релиза — в ~/.claude/mila-update/guards/<имя> (600) и её sha256.
    Нужна, чтобы сломанный сторож можно было вернуть к релизному виду без сети. Копия лежит вне hooks/ и никем не исполняется.
    Это защита от опечатки и сбоя, не от умысла: копию и её sha пишет тот же пользователь, что и сам сторож.
    → {key: sha256} только тех, чья копия записана и компилируется."""
    must, out = required_guards(src), {}
    by_dst = {r["dst"]: r for r in rows}
    for x in release_guards(src):
        if x["key"] not in must: continue
        r = by_dst.get(P(x["file"]))
        if not r or r.get("kind") != "file" or os.path.islink(r["src"]) or not os.path.isfile(r["src"]): continue
        try:
            data = open(r["src"], "rb").read(); compile(data.decode("utf-8"), r["src"], "exec")
        except (OSError, SyntaxError, ValueError): continue
        dst = os.path.join(GUARD_COPIES, os.path.basename(x["file"])); tmp = dst + ".new"
        try:
            os.makedirs(GUARD_COPIES, mode=0o700, exist_ok=True)
            if os.path.islink(GUARD_COPIES) or not inside_home(dst): continue
            try: os.unlink(tmp)
            except FileNotFoundError: pass
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try: os.fchmod(fd, 0o600); os.write(fd, data)
            finally: os.close(fd)
            os.replace(tmp, dst)
        except OSError: continue
        out[x["key"]] = hashlib.sha256(data).hexdigest()
    return out


def guard_controls(src):
    """Положительный контроль обязательных сторожей из релиза ({"deny": вход, "allow": вход}) — в version.json, для guard_check.py:
    сторож, который компилируется, но не отказывает там, где обязан, — сломан так же, как некомпилируемый."""
    must = required_guards(src)
    return {x["key"]: x["control"] for x in release_guards(src)
            if x["key"] in must and isinstance(x.get("control"), dict) and isinstance(x["control"].get("deny"), dict) and isinstance(x["control"].get("allow"), dict)}


def guard_zones(src):
    """Зона каждого обязательного сторожа (matcher его хука) — в version.json: по ней guard_check.py строит заглушку-отказ."""
    must = required_guards(src)
    return {x["key"]: x["matcher"] for x in release_guards(src) if x["key"] in must and isinstance(x.get("matcher"), str) and x["matcher"]}


def guard_stubs():
    """{путь: sha16} заглушек, которые guard_check.py поставил на место сломанных сторожей (guards-state.json). Заглушка — наш файл,
    а не правка хозяина: обновление заменяет её релизным сторожем без --take. Правка хозяина поверх заглушки меняет хеш — и остаётся его."""
    try: d = json.load(open(os.path.join(STATE, "guards-state.json"), encoding="utf-8"))
    except (OSError, ValueError): return {}
    st = d.get("stubs") if isinstance(d, dict) else None
    return {here_path(k): h for k, h in st.items() if isinstance(k, str) and isinstance(h, str) and re.fullmatch(r"[0-9a-f]{16}", h)} if isinstance(st, dict) else {}


def guard_entries(x, hooks):
    """Группы события, в которых этот сторож уже записан. Узнаю по ИМЕНИ ФАЙЛА в команде («send-guard.py»), а не по пути:
    дом, собранный install.sh или hooks_sync, пишет полный путь, шаблон — $HOME, чужая сборка — свой; сторож тот же."""
    name = os.path.basename(x["key"])
    return [e for e in (hooks.get(x["event"]) or []) if isinstance(e, dict)
            and any(isinstance(h, dict) and name in str(h.get("command", "")) for h in (e.get("hooks") if isinstance(e.get("hooks"), list) else []))]


def guard_wired(x, hooks):
    return bool(guard_entries(x, hooks))


def cc_at_least(v):
    """Claude Code этой Милы не старше v («2.1.295»)? Версию не узнали — нет: запись, которую старая версия не поймёт, не пишу."""
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(v or ""))
    cur = cc_version()
    return bool(m) and cur is not None and cur >= tuple(int(z) for z in m.groups())


def narrow_guards(src, cfg):
    """Обязательный сторож подключён, но его зона уже, чем в релизе (старый дом: у сторожа тайны нет WebFetch и Monitor,
    у сторожа отправки — topic и widget). → [(запись релиза, группа в settings.json, [недостающие инструменты])]."""
    hooks = cfg.get("hooks") if isinstance(cfg, dict) and isinstance(cfg.get("hooks"), dict) else {}
    must, out = required_guards(src), []
    for x in release_guards(src):
        if x["key"] not in must or not isinstance(x.get("matcher"), str) or not isinstance(hooks.get(x["event"]), list): continue
        want = [t for t in x["matcher"].split("|") if t]
        for e in guard_entries(x, hooks):
            if not isinstance(e.get("matcher"), str) or not e["matcher"]: continue          # без matcher — на все инструменты: шире некуда
            have = e["matcher"].split("|")
            miss = [t for t in want if t not in have]
            if miss: out.append((x, e, miss))
    return out


def required_deny(src):
    try: r = json.load(open(os.path.join(src, "release.json"), encoding="utf-8")).get("deny_required") or []
    except (OSError, ValueError): return []
    return [k for k in r if isinstance(k, str) and k] if isinstance(r, list) else []


def missing_deny(src, cfg):
    """Обязательные правила permissions.deny (места ключей), которых нет в settings.json. deny не список — не трогаю (пусто)."""
    perm = cfg.get("permissions") if isinstance(cfg, dict) else None
    deny = perm.get("deny") if isinstance(perm, dict) else None
    if perm is not None and not isinstance(perm, dict): return []
    if deny is not None and not isinstance(deny, list): return []
    return [r for r in required_deny(src) if r not in (deny or [])]


def known_deny():
    g = load_version().get("deny")
    return {s for s in g if isinstance(s, str)} if isinstance(g, list) else set()


def load_settings():
    """settings.json дома для чтения: словарь, {} (файла нет) или None (ссылка, кривой JSON, не словарь)."""
    p = os.path.join(CLAUDE, "settings.json")
    if os.path.islink(p): return None
    try: cfg = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
    except (OSError, ValueError): return None
    return cfg if isinstance(cfg, dict) else None


def wired_guards(src):
    """«событие:key» сторожей релиза, которые сейчас подключены в settings.json дома (не читается — пусто)."""
    p = os.path.join(CLAUDE, "settings.json")
    try: cfg = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) and not os.path.islink(p) else {}
    except (OSError, ValueError): return set()
    hooks = cfg.get("hooks") if isinstance(cfg, dict) and isinstance(cfg.get("hooks"), dict) else {}
    return {guard_id(x) for x in release_guards(src) if isinstance(hooks.get(x["event"]), list) and guard_wired(x, hooks)}


def missing_guards(src, cfg=None, coming=(), removed=None, back=(), bad=None, returned=None):
    """Сторожа ядра из release.json (guards), которых нет в settings.json дома: по key внутри того же события.
    Файл сторожа обязан быть на месте в доме и компилироваться — иначе не подключаю (сломанный хук хуже отсутствующего).
    Сторож, который уже был подключён (version.json → guards), а в settings.json его нет, — снят хозяином: не возвращаю
    (уходит в removed), пока его не назвали в back (apply --take <имя файла сторожа>). Сторож безопасности (guards_required) возвращаю и снятого —
    он попадает и в ответ, и в returned. Событие не списком — не трогаю (bad)."""
    g = release_guards(src)
    if not g: return []
    if cfg is None:
        p = os.path.join(CLAUDE, "settings.json")
        try: cfg = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) and not os.path.islink(p) else {}
        except (OSError, ValueError): return []
    hooks = cfg.get("hooks") if isinstance(cfg, dict) and isinstance(cfg.get("hooks"), dict) else {}
    out = []; known = known_guards(); must = required_guards(src)
    for x in g:
        if hooks.get(x["event"]) is not None and not isinstance(hooks[x["event"]], list):   # валидный JSON, но не список групп — чужое устройство, не дописываю
            if bad is not None and x["event"] not in bad: bad.append(x["event"])
            continue
        if guard_wired(x, hooks): continue
        if x.get("min_cc") and not cc_at_least(x["min_cc"]): continue      # событие, которого старая Claude Code не знает
        was = guard_id(x) in known and not ({os.path.basename(x["file"]), x["key"]} & set(back))
        if was and x["key"] not in must:
            if removed is not None: removed.append(x)
            continue
        f = P(x["file"])
        if _bad_dst(f): continue
        if f in coming or any(f.startswith(c.rstrip("/") + "/") for c in coming):   # придёт с этим релизом (сам или в папке навыка) — файл проверит apply
            out.append(x)
            if was and returned is not None: returned.append(x)
            continue
        if os.path.islink(f) or not os.path.isfile(f): continue
        try: compile(open(f, encoding="utf-8").read(), f, "exec")
        except (OSError, SyntaxError, ValueError): continue
        out.append(x)
        if was and returned is not None: returned.append(x)
    return out


def connect_guards(src, tag, back=(), dry=False):
    """Привести settings.json дома к сторожам ядра одной записью: бэкап → дописать недостающих сторожей (чужие и свои хуки дома
    не трогаю, порядок не меняю), расширить зону обязательных сторожей, дописать обязательные запреты ключей → проверить →
    при сбое откат из бэкапа. Снятых хозяином сторожей удобства не возвращаю (кроме названных в back). → словарь или None
    (нечего делать или нельзя: ссылка, кривой JSON). dry=True — только посчитать, ничего не писать."""
    p = os.path.join(CLAUDE, "settings.json")
    if os.path.islink(p) or not inside_home(p): return None
    try: cfg = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
    except (OSError, ValueError): return None                       # чужой кривой файл не чиню
    if not isinstance(cfg, dict): return None
    removed, bad, ret = [], [], []
    add = missing_guards(src, cfg, removed=removed, back=back, bad=bad, returned=ret)
    wide = narrow_guards(src, cfg)
    deny = missing_deny(src, cfg); deny_back = sorted(set(deny) & known_deny())
    names = [os.path.basename(x["file"]) + " (" + x["event"] + ")" for x in add]
    widened = ["%s +%s" % (os.path.basename(x["file"]), "+".join(m)) for x, _e, m in wide]
    res = {"added": names, "widened": widened, "deny": deny, "deny_returned": deny_back,
           "returned": [guard_id(x) for x in ret], "kept_removed": [guard_id(x) for x in removed], "backup": None}
    if dry or not (add or wide or deny):
        if not dry:
            if removed: jlog({"event": "guards_kept_removed", "keys": res["kept_removed"]})
            if bad: jlog({"event": "guards_skipped", "why": "событие в settings.json не список", "events": bad})
        return res if dry else None
    if ret: jlog({"event": "guards_returned", "why": "сторож безопасности обязателен", "keys": res["returned"]})
    if removed: jlog({"event": "guards_kept_removed", "keys": res["kept_removed"]})
    if bad: jlog({"event": "guards_skipped", "why": "событие в settings.json не список", "events": bad})
    hooks = cfg.setdefault("hooks", {})
    if not isinstance(hooks, dict): return None
    onfail = cc_at_least(".".join(map(str, ONFAIL_MIN)))
    for x in add:
        hk = dict(x["hook"])
        if "onFailure" in hk and not onfail: hk.pop("onFailure")    # старая Claude Code могла бы отбросить весь хук из-за незнакомого поля
        grp = {"hooks": [hk]}
        if x.get("matcher"): grp = {"matcher": x["matcher"], "hooks": [hk]}
        hooks.setdefault(x["event"], []).append(grp)
    # для отката: ровно эти записи поставило обновление. Обязательный сторож помечен — откат его не снимает, пока файл на месте
    must = required_guards(src)
    res["wired"] = [{"event": x["event"], "command": x["hook"].get("command", ""), "file": os.path.basename(x["file"]), "required": x["key"] in must} for x in add]
    for _x, e, miss in wide: e["matcher"] += "|" + "|".join(miss)
    if deny:
        d = cfg.setdefault("permissions", {}).setdefault("deny", [])
        for r in deny:
            if r not in d: d.append(r)
    b = backup([p], tag + "-guards") if os.path.isfile(p) else None
    st = os.lstat(p) if os.path.isfile(p) else None; tmp = p + ".new"
    try: os.unlink(tmp)
    except FileNotFoundError: pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, stat.S_IMODE(st.st_mode) if st else 0o600)
    try:
        if st and os.geteuid() == 0: os.fchown(fd, st.st_uid, st.st_gid)
        if st: os.fchmod(fd, stat.S_IMODE(st.st_mode))             # режим как был — umask не при чём
        os.write(fd, json.dumps(cfg, ensure_ascii=False, indent=2).encode())
    finally:
        os.close(fd)
    os.replace(tmp, p)
    try:
        chk = json.load(open(p, encoding="utf-8"))
        if missing_guards(src, chk, back=back) or narrow_guards(src, chk) or missing_deny(src, chk): raise ValueError("после записи сторожа или запреты не на месте")
    except (OSError, ValueError) as e:
        if b: restore_settings(b, p, st)
        jlog({"event": "guards_failed", "why": type(e).__name__}); return None
    res["backup"] = b
    jlog({"event": "guards", "added": names, "widened": widened, "deny": deny, "backup": b})
    return res


def wired_deny(src):
    cfg = load_settings() or {}
    perm = cfg.get("permissions") if isinstance(cfg.get("permissions"), dict) else {}
    deny = perm.get("deny") if isinstance(perm.get("deny"), list) else []
    return {r for r in required_deny(src) if r in deny}


def remember_guards(src, seen, seen_deny):
    """Дописать в version.json, кого обновление видело подключённым (сторожа и запреты), не трогая остального.
    Нет version.json (дом ещё не обновлялся) — не создаю: файл без версии сказал бы «установлено неизвестно что»."""
    if os.path.islink(VERSION) or not os.path.isfile(VERSION): return
    try: raw = json.load(open(VERSION, encoding="utf-8"))
    except (OSError, ValueError): return
    if not isinstance(raw, dict): return
    raw["guards"] = sorted(seen | wired_guards(src)); raw["deny"] = sorted(seen_deny | wired_deny(src))
    tmp = VERSION + ".new"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(raw, f, ensure_ascii=False, indent=1)
    os.replace(tmp, VERSION)


def cmd_guards(a):
    """update.py guards [--src DIR] [--dry-run] — только шаг «сторожа ядра» без обновления файлов: для раскатки и для
    tools/hooks_sync.py --guards (один механизм подключения). Печатает JSON: added, widened, deny, backup."""
    src = a.src or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    seen, seen_deny = known_guards(), known_deny()
    res = connect_guards(src, time.strftime("guards-%Y%m%d-%H%M%S"), dry=bool(a.dry_run))
    if not a.dry_run and load_settings() is not None: remember_guards(src, seen, seen_deny)
    out = res or {"added": [], "widened": [], "deny": [], "deny_returned": [], "returned": [], "kept_removed": [], "backup": None}
    print(json.dumps(dict(out, ok=True, dry_run=bool(a.dry_run)), ensure_ascii=False))


def restore_settings(b, p, st=None):
    """Вернуть settings.json из бэкапа этого запуска (архив backup(): член — путь без ведущего «/»).
    Режим и владелец — как у файла до правки (st), не по umask: настройки не открываются группе и не уходят к root."""
    try:
        with tarfile.open(b, "r:gz") as t:
            m = t.getmember(p.lstrip("/"))
            if not m.isfile(): return
            data = t.extractfile(m).read()
        tmp = p + ".restore"; mode = stat.S_IMODE(st.st_mode) if st else 0o600
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
        try:
            if st and os.geteuid() == 0: os.fchown(fd, st.st_uid, st.st_gid)
            os.fchmod(fd, mode); os.write(fd, data)
        finally:
            os.close(fd)
        os.replace(tmp, p)
    except (OSError, KeyError, tarfile.TarError): pass


def migrate_settings(tag):
    """у старых установок сторожа PreToolUse записаны без "onFailure": "block" — упал сторож (ошибка, таймаут, не запустился),
    и вызов проходит без проверки: так устроена Claude Code (выход не 0 и не 2 вызов не запрещает). Единственная правка
    settings.json при обновлении: дописать этот ключ и срок работы ("timeout", если своего нет) сторожам из ONFAIL_GUARDS в событии PreToolUse — по точному имени файла
    команды; чужие хуки и другие события не трогаем (бэкап рядом; путь — только внутри дома, без симлинка). Нет правки — None."""
    p = os.path.join(CLAUDE, "settings.json")
    if os.path.islink(p) or not os.path.isfile(p) or not inside_home(p):
        return None
    ver = cc_version()
    if ver is None or ver < ONFAIL_MIN:
        jlog({"event": "migrate_skipped", "what": "guards onFailure=block", "why": "старая или неизвестная версия Claude Code",
              "cc": ".".join(map(str, ver)) if ver else "?"})
        return None
    try:
        raw = open(p, encoding="utf-8").read(); cfg = json.loads(raw)
    except (OSError, ValueError):
        return None
    changed, names = 0, set()
    for e in ((cfg.get("hooks") or {}).get("PreToolUse") or []) if isinstance(cfg, dict) else []:
        for hk in (e.get("hooks") or []) if isinstance(e, dict) else []:
            # имя сторожа — среди слов команды, не только последним: «… secret-guard.py --strict» — тот же сторож
            imya = next((os.path.basename(w) for w in str(hk.get("command", "")).split() if os.path.basename(w) in ONFAIL_GUARDS), "") if isinstance(hk, dict) else ""
            if imya and hk.get("type") == "command" and (hk.get("onFailure") != "block" or "timeout" not in hk):
                hk["onFailure"] = "block"; changed += 1; names.add(imya)
                hk.setdefault("timeout", ONFAIL_TIMEOUT)    # свой срок сторожа, если он задан, не трогаем
    if not changed:
        return None
    b = backup([p], tag + "-settings")
    st = os.lstat(p); tmp = p + ".new"
    try: os.unlink(tmp)                                   # хвост прошлого сбоя; unlink по ссылке не идёт
    except FileNotFoundError: pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, stat.S_IMODE(st.st_mode))
    try:
        if os.geteuid() == 0: os.fchown(fd, st.st_uid, st.st_gid)   # от root (MILA_HOME) — хозяин тот же, что у старого файла
        os.write(fd, json.dumps(cfg, ensure_ascii=False, indent=2).encode())
    finally:
        os.close(fd)
    os.replace(tmp, p)
    jlog({"event": "migrate", "what": "guards onFailure=block", "hooks": changed, "guards": sorted(names), "backup": b})
    return p


def do_apply(src, m, rows, yes, take=(), tag=None, sha_="", channel="", src_label=""):
    """Бэкап → запись → версия и журнал. Возвращает словарь результата (печатает вызывающий)."""
    tag = tag or m.get("tag")
    if not tag: sys.exit(json.dumps({"error": "в манифесте нет tag (и не задан --tag) — не обновляюсь, бэкап не делаю"}, ensure_ascii=False))
    # release.json "renamed" {старое: новое}. По старому имени в релизе — алиас
    # (обёртки скриптов, без SKILL.md — навыком не грузится). Старую папку заменяем алиасом даже при правке хозяина, иначе навык задвоится;
    # его правку кладём в mila-update/new/<тег>/было-<старое> и называем в отчёте.
    ren = m.get("renamed") or {}
    kept = [r for r in rows if r["name"] in ren and r["cur"] is not None and r["state"] in ("ваша правка", "отличается")]
    for r in kept: r["state"] = "обновится"
    todo = [r for r in rows if r["state"] in ("новое", "обновится") or (r["state"] in ("ваша правка", "отличается") and r["name"] in take)]
    side = [r for r in rows if r["state"] in ("ваша правка", "отличается") and r not in todo]
    # названное в --take и не взятое: молчать нельзя — человек решит, что сторож заменён
    by_name = {r["name"]: r["state"] for r in rows}; keys = {k for x in release_guards(src) for k in (os.path.basename(x["file"]), x["key"])}
    not_taken = {n: "уже как в выпуске" if by_name.get(n) == "как есть" else "нет в выпуске" for n in sorted(take)
                 if n not in {r["name"] for r in todo} and not (n not in by_name and n in keys)}
    try: snap = snapshot(tag)   # до записи
    except OSError as e: snap = None; soft_err("snapshot", e)   # без снимка обновление идёт, health просто не сверит
    # снимок — что должно уцелеть (задания, кроны, хуки, навыки); health сверит
    b = backup([r["dst"] for r in todo] + [VERSION], tag)
    added = [r["dst"] for r in todo if r["cur"] is None]
    newdir = os.path.join(STATE, "new", tag)   # не рядом с навыком: вторая папка навыка задвоила бы его
    for r in kept: put(r["dst"], os.path.join(newdir, "было-" + r["name"]), r["kind"])   # правка хозяина под старым именем — до замены алиасом
    for r in todo: put(r["src"], r["dst"], r["kind"])
    for r in side: put(r["src"], os.path.join(newdir, r["name"]), r["kind"])
    mig = migrate_settings(tag)   # точечная миграция настроек (settings.json целиком не перезаписываем — он в never)
    seen = known_guards(); seen_deny = known_deny()   # до записи version.json: кого обновление уже видело подключённым
    grd = connect_guards(src, tag, back=take)   # недостающие сторожа ядра — только дописать, свои хуки дома не трогаю; снятых хозяином не возвращаю
    seen = sorted(seen | wired_guards(src))     # подключён сейчас — запомнить: позже снимет хозяин — это его решение, а не «ещё не подключали»
    copies = dict(load_version().get("guard_copies") or {}); copies.update(keep_guard_copies(src, rows))   # релизные копии обязательных сторожей — для самопочинки
    touched_extra = [mig] if mig else []   # settings.json — в журнал «тронуто», но НЕ в «сделать читаемым»: он сохраняет свои права (600)
    files = dict(load_version().get("files", {}))
    for r in rows:
        if r in todo or r["state"] == "как есть": files[r["dst"]] = r["new"]
    os.makedirs(STATE, exist_ok=True)
    json.dump({"version": m.get("version"), "tag": tag, "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "channel": channel or CFG["channel"],
               "sha": sha_, "source": src_label or REPO, "files": files, "snapshot": snap, "snapshot_ts": time.time(), "guards": seen, "deny": sorted(seen_deny | wired_deny(src)),
               "guard_copies": copies, "guards_required": sorted(required_guards(src)), "guard_controls": guard_controls(src), "guard_zones": guard_zones(src)}, open(VERSION, "w"), ensure_ascii=False, indent=1)
    touched = [r["dst"] for r in todo] + [os.path.join(newdir, r["name"]) for r in side] + [os.path.join(newdir, "было-" + r["name"]) for r in kept] + [VERSION] + touched_extra
    for q in touched:
        if q != mig: readable(q)                # настройки дома читаемыми для группы и прочих не делаю: в них окружение дома
    if side or kept:   # путь до new/<тег> — только сами каталоги (go+rx), не всё содержимое STATE (журнал и бэкапы не открываем)
        for q in (STATE, os.path.join(STATE, "new")): readable(q, deep=False)
        readable(newdir)
    effect_before(tag, m.get("version"))   # «до» — три числа за 7 дней перед обновлением
    jlog({"event": "update", "tag": tag, "version": m.get("version"), "yes": yes, "backup": b, "snapshot": snap, "added": added, "touched": touched,
          "updated": [r["name"] for r in todo if r["cur"] is not None], "new_beside": [r["name"] for r in side], "wired": (grd or {}).get("wired", []),
          "renamed": {r["name"]: ren[r["name"]] for r in rows if r["name"] in ren and r["cur"] is not None}, "renamed_kept_edit": [r["name"] for r in kept]})
    hooks_left = [r["name"] for r in side if "/hooks/" in r["dst"].replace(os.sep, "/")]
    told = tell_admin_hooks_left(hooks_left, m.get("version"), newdir)
    warn = old_guard_warning(src, side)
    return {**({"vnimanie": warn} if warn else {}), "ok": True, "version": m.get("version"), "obnovleno": [r["name"] for r in todo if r["cur"] is not None],
            "dobavleno": [r["name"] for r in todo if r["cur"] is None], "vasha_pravka_new_v": newdir if side or kept else "", "backup": b,
            # what stayed as it stands in the home (the owner's edit or a first-compare difference): the new release file lies beside, in new/<tag>/
            "ostavlen_mestnyj": [r["name"] for r in side],
            "ne_vzyato": not_taken,   # named in --take but not taken, with the reason; empty — everything named was taken
            # a hook among them means this home keeps living with its own (maybe older) guard: one line to the administrator's inbox
            "kryuchki_mestnye": hooks_left, "starshej_skazano": told,
            "pereimenovano": {r["name"]: ren[r["name"]] for r in rows if r["name"] in ren and r["cur"] is not None},
            "pravka_starogo_imeni": [os.path.join(newdir, "было-" + r["name"]) for r in kept]}


EFFECT = os.path.join(STATE, "effect.json")
EFFECT_AFTER_DAYS = 3   # «после» не раньше чем через 3 дня, окно — те же дни, что прошли (до 7)


def effect_before(tag, version, now=None):
    """при обновлении — три числа работы за 7 дней ДО него."""
    try:
        import effect as E
        now = time.time() if now is None else now
        b = E.metrics(HOME, CLAUDE, now - 7 * 86400, now)
        os.makedirs(STATE, exist_ok=True)
        json.dump({"tag": tag, "version": version, "applied": now, "before": b, "reported": False}, open(EFFECT, "w"), ensure_ascii=False, indent=1)
        jlog({"event": "effect_before", "tag": tag, "before": b})
    except Exception as e:
        soft_err("effect_before", e)


def effect_check(now=None):
    """Через 3–7 дней после обновления: «после» за прошедшие дни → карточка хозяину «что изменилось»; хуже — кнопка отката.
    Один раз на обновление. → словарь результата или None (рано / уже отчитались / нет записи)."""
    import effect as E
    now = time.time() if now is None else now
    try: e = json.load(open(EFFECT, encoding="utf-8"))
    except (OSError, ValueError): return None
    if e.get("reported") or now - e.get("applied", now) < EFFECT_AFTER_DAYS * 86400: return None
    days = min(7, (now - e["applied"]) / 86400.0)
    after = E.metrics(HOME, CLAUDE, e["applied"], e["applied"] + days * 86400)
    lines, worse = E.compare(e.get("before") or {}, after)
    ver = e.get("version") or e.get("tag")
    text = ("После обновления до %s прошло %d дн. Как я работаю (в среднем за день, до → после):\n" % (ver, int(days))) + "\n".join(lines)
    if worse: text += "\nСтало хуже. Вернуть прежнюю версию? Решение за вами."
    else: text += "\nХуже не стало — оставляю."
    c = {"text": text[:900], "buttons": [[{"label": "↩ Вернуть прежнюю", "data": "mila-update:rollback:" + str(e.get("tag"))}, {"label": "Оставить", "data": "mila-update:keep:" + str(e.get("tag"))}]] if worse else []}
    e.update({"after": after, "worse": worse, "reported": True, "reported_at": now}); json.dump(e, open(EFFECT, "w"), ensure_ascii=False, indent=1)
    jlog({"event": "effect_after", "tag": e.get("tag"), "after": after, "worse": worse})
    return {"card": c, "worse": worse, "before": e.get("before"), "after": after}


def cmd_effect(a):
    """update.py effect — сверка «до/после» обновления (ночной шаг зовёт сам); рано или уже было — так и пишу."""
    r = effect_check()
    if r is None: print(json.dumps({"status": "рано или уже отчиталась (или обновления с замером не было)"}, ensure_ascii=False)); return
    r["delivered"] = deliver_card(r["card"], "effect", "")
    print(json.dumps(r, ensure_ascii=False, indent=1))


def release_updater(src, rows):
    """update.py релиза, которому можно доверить обновление, — или None. Новее моего по версии, отличается
    от моего, лежит в строках проверенного манифеста (compare уже прошёл) и проходит _bad_src (внутри релиза, не ссылка, nlink 1).
    Вызывать только ПОСЛЕ compare(src) без ManifestRefused — чужой код не раньше проверки цепочки поставки."""
    if os.environ.get("MILA_UPDATE_REEXEC"): return None
    rel = os.path.join(src, "skills", "mila-update", "update.py")
    me = os.path.realpath(__file__)
    if not os.path.isfile(rel) or os.path.realpath(rel) == me: return None   # ссылки, жёсткие ссылки, «вне релиза» — _bad_src ниже
    mine_dir = os.path.join(src, "skills", "mila-update")
    if not any(os.path.realpath(r.get("src", "")) in (os.path.realpath(mine_dir), os.path.realpath(rel)) for r in rows): return None   # не в манифесте
    if _bad_src(rel, src): return None
    try:
        if open(rel, "rb").read() == open(me, "rb").read(): return None
        target = str(json.load(open(os.path.join(src, "release.json"))).get("version") or "")
    except Exception as e: soft_err("reexec", e); return None
    mine = str(load_version().get("version") or "")
    if not target or (mine and vkey(target) < vkey(mine)): return None
    return rel, mine, target


def reexec_release_updater(src, rows, argv):
    """apply делает update.py ИЗ РЕЛИЗА, если ему можно (release_updater), — тем же вызовом с --src <папка релиза>. Один раз."""
    ru = release_updater(src, rows)
    if not ru: return
    rel, mine, target = ru
    args = [x for x in argv if not x.startswith("--src=")]
    if "--src" in args:
        i = args.index("--src"); del args[i:i + 2]
    jlog({"event": "reexec", "from": mine, "to": target})
    os.execve(sys.executable, [sys.executable, rel] + args + ["--src", src], dict(os.environ, MILA_UPDATE_REEXEC="1"))


def cmd_apply(a):
    if consent_sock():
        # Mila Agent: the owner's «yes» through the consent proxy for exactly this release (its commit), never a --yes string
        src0 = source(a); sha0 = git_sha(src0) or "?"
        what = "Обновить ядро Милы%s (%s)" % ((" до " + a.tag) if getattr(a, "tag", None) else "", sha0[:12])
        mark = "#update-" + sha0[:12]
        inherited = os.environ.get("MILA_UPDATE_CONSENT", "")
        if os.environ.get("MILA_UPDATE_REEXEC") == "1" and inherited.startswith("consent:"):
            # the release's own updater, started by mine after the owner's «yes»: the same consent, checked again in the journal
            sys.path.insert(0, os.path.join(os.environ.get("MILA_KIT") or "/opt/mila/kit", "consent"))
            import consent_proxy as _cp
            payload = {"text": "%s\n%s" % (what, mark)}
            if _cp.confirmed(os.path.join(IO_DIR, "consent", "decisions.jsonl"), "update", _cp.action_hash("update", payload, []), 0) != inherited[8:]:
                _refuse("в журнале решений нет «да» владельца на это обновление")
            a.yes = inherited
        else:
            a.yes = "consent:" + proxy_consent(mark, what, "update")["consent"]
        os.environ["MILA_UPDATE_CONSENT"] = a.yes   # a re-exec of the release's updater carries it
    if not a.yes: sys.exit(json.dumps({"error": "нужно «да» хозяина: --yes \"<кто, где, когда>\" — без него не обновляюсь"}, ensure_ascii=False))
    off = load_version().get("offered")   # ONE-CARD: кнопка устаревшей карточки — не применяю, даже если модель вызвала apply
    stale = bool(getattr(a, "tag", None) and off and re.match(r"^v\d", off) and re.match(r"^v\d", a.tag) and vkey(a.tag) < vkey(off))   # старее предложенной; новее — свежая карточка, ручная или ночная
    if stale and not getattr(a, "force_stale", False):
        sys.exit(json.dumps({"error": "карточка устарела: хозяину предложена %s, а нажата %s — ставлю только предложенную" % (off, a.tag),
                             "hint": "--force-stale — только руками администратора"}, ensure_ascii=False))
    nb = newborn_block("apply")
    if nb and not a.newborn_ok: sys.exit(json.dumps({"error": nb, "hint": "--newborn-ok — только по слову администратора"}, ensure_ascii=False))
    src = source(a)
    try: m, rows = compare(src)
    except ManifestRefused as e: sys.exit(json.dumps({"error": "манифест релиза отклонён целиком — зона вне дома или подозрительная ссылка", "detail": str(e)}, ensure_ascii=False))
    reexec_release_updater(src, rows, sys.argv[1:])
    take = {x.strip() for x in (a.take or "").split(",")} - {""}
    print(json.dumps(do_apply(src, m, rows, a.yes, take, src_label=a.src or REPO, sha_=git_sha(src)), ensure_ascii=False, indent=1))


def git_sha(d):
    try: return subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception as e: soft_err("git_sha", e); return ""


# ── ночной шаг: каналы, сухой прогон, health, авто-откат, карточка ───────────────────────────
def fm_check(path):
    """Заголовок SKILL.md: есть name и description, разбирается. yaml нет (macOS без pyyaml) — проверка «: » без кавычек."""
    try: t = open(path, encoding="utf-8").read()
    except Exception as e: return str(e)
    mm = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(\n|$)", t, re.S)
    if not mm: return "нет заголовка --- … ---"
    try:
        import yaml
        d = yaml.safe_load(mm.group(1))
        if not isinstance(d, dict): return "заголовок не словарь"
        return "" if d.get("name") and d.get("description") else "нет name или description"
    except ImportError:
        keys = {}
        for line in mm.group(1).split("\n"):
            k = re.match(r"^([A-Za-z][\w-]*):[ \t]*(.*)$", line)
            if not k: continue
            v = k.group(2).strip(); keys[k.group(1)] = v
            if v[:1] not in "\"'|>[{" and (": " in v or v.endswith(":")): return "значение с «: » без кавычек: " + k.group(1)
        return "" if keys.get("name") and keys.get("description") else "нет name или description"
    except Exception as e:
        return str(e).split("\n")[0][:160]


def validate_release(src, m, rows):
    """Сухая проверка того, что собираемся ставить: manifest, навыки парсятся, хуки компилируются. Список ошибок."""
    err = []
    if not m.get("version") or not m.get("zones"): err.append("release.json: нет version или zones")
    for r in rows:
        if r["kind"] == "dir" and os.path.isfile(os.path.join(r["src"], "SKILL.md")):
            e = fm_check(os.path.join(r["src"], "SKILL.md"))
            if e: err.append("навык %s: %s" % (r["name"], e))
        if r["kind"] == "file" and r["src"].endswith(".py"):
            try: compile(open(r["src"], encoding="utf-8").read(), r["src"], "exec")
            except SyntaxError as e: err.append("хук %s: %s" % (r["name"], e))
    return err


def run_health(m, tag):
    """release.json {"health": ["cmd", "arg"…]} — команда релиза (код 0 = здорова); нет — встроенная проверка:
    ключевые файлы на месте, навыки разбираются, хуки компилируются, версия в version.json = целевая."""
    v = load_version(); problems = []
    if v.get("tag") != tag: problems.append("version.json: %s вместо %s" % (v.get("tag"), tag))
    for dst in v.get("files", {}):
        if never(dst): continue
        if not os.path.exists(dst): problems.append("нет файла " + dst)
        elif os.path.isdir(dst) and os.path.isfile(os.path.join(dst, "SKILL.md")):
            e = fm_check(os.path.join(dst, "SKILL.md"))
            if e: problems.append("навык %s: %s" % (os.path.basename(dst), e))
        elif dst.endswith(".py"):
            try: compile(open(dst, encoding="utf-8").read(), dst, "exec")
            except SyntaxError as e: problems.append("хук %s: %s" % (os.path.basename(dst), e))
    if v.get("snapshot"):
        lost = snapshot_lost(v["snapshot"])
        # сразу после apply (ночной шаг, updater релиза) — пропавшее = провал и откат; позже Мила могла сама снять задание или крон
        # (done/rm/срок) — тогда только сообщаем, не откатываем
        if time.time() - float(v.get("snapshot_ts") or 0) <= SNAP_FRESH: problems += lost
        else: NOTES.extend(lost)
    cmd = m.get("health")
    if cmd:
        if isinstance(cmd, str): cmd = cmd.split()
        env = dict(os.environ, MILA_CLAUDE=CLAUDE, MILA_WORK=WORK)
        try:
            r = subprocess.run([P(c) for c in cmd], capture_output=True, text=True, timeout=120, env=env)
            if r.returncode: problems.append("health-команда релиза: код %d %s" % (r.returncode, (r.stderr or r.stdout)[-160:]))
        except Exception as e: problems.append("health-команда релиза: %s" % e)
    return problems


def cmd_health(a):
    v = load_version(); p = run_health({}, v.get("tag"))
    print(json.dumps(dict({"ok": not p, "problems": p}, **({"notes": NOTES} if NOTES else {})), ensure_ascii=False)); sys.exit(1 if p else 0)


def changelog_card(src, tag, version):
    """Раздел версии из CHANGELOG.md → до 3 строк «Для хозяина»; без такого блока — первые пункты раздела."""
    try: t = open(os.path.join(src, "CHANGELOG.md"), encoding="utf-8").read()
    except FileNotFoundError: return ""
    except Exception as e: soft_err("changelog", e); return ""
    ver = re.escape((version or "").strip()); tg = re.escape(tag)
    mm = re.search(r"^##\s+(?:%s|v?%s)\b[^\n]*\n(.*?)(?=^##\s|\Z)" % (tg, ver), t, re.S | re.M) if (version or tag) else None
    if not mm: return ""
    body = mm.group(1)
    own = re.search(r"^\**(?:Для хозяина|For the owner)\**:?[ \t]*\n?(.*?)(?=^\**(?:Для Мил|For Milas)|^\*\*|\Z)", body, re.S | re.M | re.I)
    lines = [l.strip() for l in (own.group(1) if own else body).splitlines() if l.strip().startswith(("-", "·", "•"))]
    if not lines and own: lines = [l.strip() for l in own.group(1).splitlines() if l.strip()]
    return "\n".join(l.lstrip("-·• ").strip() and "· " + l.lstrip("-·• ").strip().replace("`", "") for l in lines[:3])


OWNER_RU = r"Для хозяина"
OWNER_ANY = r"(?:Для хозяина|For the owner)"


def _owner_lines(body, n=3, head=OWNER_ANY):
    """Из раздела версии CHANGELOG — до n строк блока head («Для хозяина» / «For the owner»); без такого блока — первые пункты раздела."""
    own = re.search(r"^\**%s\**:?[ \t]*\n?(.*?)(?=^\**(?:Для хозяина|For the owner|Для Мил|For Milas)|^\*\*|^##\s|\Z)" % head, body, re.S | re.M | re.I)
    lines = [l.strip() for l in (own.group(1) if own else body).splitlines() if l.strip().startswith(("-", "·", "•"))]
    if not lines and own: lines = [l.strip() for l in own.group(1).splitlines() if l.strip()]
    return [l.lstrip("-·• ").strip().replace("`", "") for l in lines if l.lstrip("-·• ").strip()][:n]


GET_MAX = 90   # строка пользы — до ~90 знаков, чтобы в 900 влезли строки ≥ 3 версий, а не одна длинная


def short_line(l, n=GET_MAX):
    """Суть строки пользы до n знаков: до двоеточия или тире, если суть там; иначе по слову с «…»."""
    l = l.strip()
    if len(l) <= n: return l
    for sep in (": ", " — "):
        head = l.split(sep, 1)[0]
        if 25 <= len(head) <= n: return head.rstrip(" ,;") + "."
    cut = l[:n - 1].rsplit(" ", 1)[0].rstrip(" ,;:—-")
    return cut + "…"


def changelog_since(src, cur_tag, new_tag, per=2, total=None):
    """«что получит» — строки «Для хозяина» ВСЕХ версий новее стоящей до новой включительно,
    не только последней (Милы стоят на v1.5.1, а ядро ушло на две версии). Кандидаты (-rc) пропускаю."""
    try: t = open(os.path.join(src, "CHANGELOG.md"), encoding="utf-8").read()
    except OSError: return []
    out = []
    secs = list(re.finditer(r"^##\s+v?(\d+\.\d+\.\d+)(?![\w.-])([^\n]*)\n(.*?)(?=^##\s|\Z)", t, re.S | re.M))
    for mm in secs:
        v = "v" + mm.group(1)
        if cur_tag and re.match(r"^v\d", cur_tag) and vkey(v) <= vkey(cur_tag): continue
        if new_tag and re.match(r"^v\d", new_tag) and vkey(v) > vkey(new_tag): continue
        title, body = mm.group(2), mm.group(3)
        # хозяину — по-русски и простыми словами. Есть «Для хозяина» — он; нет — строка без английского текста
        if not re.search(r"^\**%s\**" % OWNER_RU, body, re.M | re.I):
            out.append((v, "%s: улучшения навыков (описания для хозяина в этой версии нет)" % v)); continue
        for l in _owner_lines(body, per, OWNER_RU):
            l = re.split(r"(?<=[.!?…])\s", l, 1)[0]   # первая фраза — карточка, а не changelog
            out.append((v, short_line(l)))
    return out[:total] if total else out   # обрезка — после order_get: иначе старые версии отрезались раньше, чем дошла их очередь


CODE_EXT = (".py", ".mjs", ".js", ".ts", ".sh")


def changed_files(r):
    """Файлы, которые реально поменяются в паре (папка — по файлам; новое — всё)."""
    s, d = r["src"], r["dst"]
    if os.path.isfile(s): return [r["name"]] if sha(s) != sha(d) else []
    out = []
    for root, dirs, files in os.walk(s):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        for f in files:
            if f.endswith(".pyc"): continue
            fs = os.path.join(root, f); rel = os.path.relpath(fs, s); fd = os.path.join(d, rel)
            if sha(fs) != sha(fd): out.append(os.path.join(r["name"], rel))
    return out


def risk_of(rows, m):
    """Риск обновления простыми словами: низкий — только тексты навыков; средний — код навыков; высокий — хуки, запускатель,
    настройки (миграция settings), плагин. → (уровень, почему)."""
    why_hi, why_mid, any_ch, word = [], [], False, []
    for r in rows:
        if r["state"] not in ("обновится", "новое"): continue
        files = changed_files(r)
        if not files: continue
        any_ch = True
        if os.path.basename(r["dst"]) == "CONSTITUTION.md" or "/canon/" in r["dst"] + "/":   # решение владельца — не ниже среднего
            word.append(r["name"])
        if "/hooks/" in r["dst"] or r["dst"].endswith("/.local/bin/mila") or "plugin" in r["dst"] or "settings" in os.path.basename(r["dst"]):
            why_hi.append(r["name"]); continue
        if any(f.endswith(CODE_EXT) for f in files): why_mid.append(r["name"])
    if m.get("migrations") or why_hi:
        return "высокий", "меняются хуки, запускатель или настройки" + (": " + ", ".join(sorted(set(why_hi))[:5]) if why_hi else " (миграция настроек)")
    if why_mid or word:
        return "средний", "; ".join(x for x in ("меняется код навыков: " + ", ".join(sorted(set(why_mid))[:5]) if why_mid else "",
                                                 "меняются конституция или каноны" if word else "") if x)
    if not any_ch and not m.get("migrations"):
        return "нет", "файлы не меняются"
    return "низкий", "меняются только тексты навыков и правил"


# Только сторож: конституцию у Мил флота правит владелец, и стоящая бывает НОВЕЕ ядра (28.10: закон 4 дома — редакция
# владельца, в ядре — прежняя); «отличается» не говорит, кто новее, — совет заменить откатил бы его слово.
GUARD_TAKE = {"send-guard.py": "Сторож отправки"}


def order_get(get):
    """«Что получите» по одной строке с каждой версии, потом вторые строки (900 знаков кончались на свежих
    патчах, а главное — выпуск x.y.0 — не попадало). Порядок версий: сначала x.y.0 (новые от свежей), потом остальные от свежей."""
    by, order = {}, []
    for v, l in get:
        if v not in by: by[v] = []; order.append(v)
        by[v].append(l)
    minor = lambda v: re.match(r"v?\d+\.\d+\.0$", v or "") is not None
    order = sorted(order, key=lambda v: (not minor(v), tuple(-x for x in vkey(v))))
    out, i = [], 0
    while any(len(by[v]) > i for v in order):
        out += [(v, by[v][i]) for v in order if len(by[v]) > i]; i += 1
    return out


def plan_text(src, m, rows, cur_tag, tag):
    """Читаемый план хозяину: что получит, что изменится, что не тронется, риск. → (текст ≤ 900, словарь)."""
    get = changelog_since(src, cur_tag, tag)
    ch, keep = {}, {}
    for r in rows:
        if r["state"] in ("обновится", "новое"): ch.setdefault(r["what"], []).append(r["name"])
        elif r["state"] in ("ваша правка", "отличается"): keep.setdefault(r["state"], []).append(r["name"])
    lvl, why = risk_of(rows, m)
    head = ["Обновление %s → %s." % (cur_tag or "—", m.get("version") or tag)]
    kept = keep.get("ваша правка", []) + keep.get("отличается", [])
    word = [r["name"] for r in rows if r["state"] in ("обновится", "новое") and (os.path.basename(r["dst"]) == "CONSTITUTION.md" or "/canon/" in r["dst"] + "/") and changed_files(r)]
    def _n(k, one, many): return "%d %s" % (k, one if k % 10 == 1 and k % 100 != 11 else many)
    mine, other = keep.get("ваша правка", []), keep.get("отличается", [])   # хозяину — числом, без имён латиницей
    tail = ["Не тронется: ваша память, настройки, ключи, личные навыки" + ("; ваши правки в %s сохранятся" % _n(len(mine), "месте", "местах") if mine else "")
            + ("; навыки и файлы, поставленные не этим обновлением (%d), не меняю — заменить можно отдельно" % len(other) if other else "") + "."]
    if word: tail.append("Меняется конституция или канон (%s) — прочитайте до «Обновиться»." % ", ".join(word[:3]))
    mf = manual_fate(rows)   # ручные вставки администратора после прошлого обновления
    if mf["zatryot"]: tail.append("Ручные правки администратора, которые обновление заменит: %s." % ", ".join(mf["zatryot"][:3]))
    if mf["sohranit"]: tail.append("Ручные правки администратора сохранятся: %s." % ", ".join(mf["sohranit"][:3]))
    # сторож отправки и конституция, поставленные не обновлением, mila-update сам не обновит
    # никогда — у Милы клиента новая защита не дойдёт молча. Отдельной строкой — совет заменить (кнопка, apply --take).
    take = [n for n in keep.get("отличается", []) if n in GUARD_TAKE]
    if take:
        nm = " и ".join(GUARD_TAKE[n] if i == 0 else GUARD_TAKE[n].lower() for i, n in enumerate(take))
        tail.append(("%s у вас отличаются от ядра и ставились не обновлением" if len(take) > 1 else "%s у вас отличается от ядра и ставился не обновлением") % nm
                    + " — советую заменить вместе с обновлением.")
    rm, rt = [], []
    mgx = missing_guards(src, coming={r["dst"] for r in rows if r["state"] in ("новое", "обновится")}, removed=rm, returned=rt)
    mg = [os.path.basename(x["file"]) for x in mgx]; fresh = sorted({os.path.basename(x["file"]) for x in mgx if x not in rt})
    rt = sorted({os.path.basename(x["file"]) for x in rt})
    rm = sorted({os.path.basename(x["file"]) for x in rm})
    if rt: tail.append("Верну снятого сторожа безопасности: %d (%s) — он обязателен." % (len(rt), ", ".join(rt)))
    if rm: tail.append("Сторожей, снятых вами, не возвращаю: %d (%s)." % (len(rm), ", ".join(rm)))
    if mg:                                                   # сторожа — защита: подключаю сама, хозяину — одной строкой
        if fresh: tail.append("Подключу сторожей ядра: %d (%s)." % (len([x for x in mgx if os.path.basename(x["file"]) in fresh]), ", ".join(fresh[:4]) + (" …" if len(fresh) > 4 else "")))   # план живёт в одном сообщении: длинный список вытеснил бы «Что получите»
        if lvl != "высокий": lvl, why = "высокий", "подключаются сторожа ядра в настройках"
    cfg_now = load_settings()
    if cfg_now is not None:
        wide = sorted({"%s (+%s)" % (os.path.basename(x["file"]), ", ".join(re.sub(r"^mcp__.*__", "", t) for t in ms)) for x, _e, ms in narrow_guards(src, cfg_now)})
        dn = missing_deny(src, cfg_now); dn_back = [r for r in dn if r in known_deny()]; dn_new = [r for r in dn if r not in dn_back]
        if wide: tail.append("Расширю зону сторожа безопасности: %s." % "; ".join(wide))
        if dn_back: tail.append("Верну снятого: запрет на места ключей — %d (%s) — он обязателен." % (len(dn_back), ", ".join(dn_back)))
        if dn_new: tail.append("Добавлю запреты на места ключей: %d." % len(dn_new))     # коротко: план живёт в одном сообщении
        if (wide or dn) and lvl != "высокий": lvl, why = "высокий", "меняются настройки защиты"
    tail.append("Риск: %s — %s. Отменить можно." % (lvl, why))
    def change_lines(names):   # ужимаю имена в «что изменится», а не пользу
        if not ch: return ["Что изменится: ничего — у вас уже всё из этой версии."]
        if names: return ["Что изменится:"] + ["· %s: %d (%s)" % (w, len(n), ", ".join(n[:4]) + (" …" if len(n) > 4 else "")) for w, n in ch.items()]
        short = lambda w: re.split(r" \(| — ", w, 1)[0]   # без пояснений зоны в скобках: хозяину — коротко
        return ["Что изменится: " + "; ".join("%s — %d" % (short(w), len(n)) for w, n in ch.items()) + "."]
    og = order_get(get)[:6]; gl = ["· " + l for v, l in og]
    text = ""
    for names in (True, False):   # сначала с именами; не влезает с ≥ 2 строками пользы — без имён
        for k in range(len(gl), -1, -1):
            body = head + (["Что получите:"] + gl[:k] if k else []) + change_lines(names) + tail
            s = "\n".join(body)
            if len(s) <= 900 and (k >= min(2, len(gl)) or not names):
                text = s; break
        if text: break
    if not text: text = "\n".join(head + (["Что получите:"] + gl[:2] if gl else []) + change_lines(False) + tail)[:900]
    d = {"from": cur_tag, "to": tag, "get": [l for v, l in og], "get_versions": sorted({v for v, l in og}, key=vkey), "get_order": [v for v, l in og], "change": ch, "keep": keep, "risk": lvl, "risk_why": why, "manual": mf, "recommend_take": take, "word": word, "guards_missing": mg, "guards_removed": rm, "guards_returned": rt}
    return text[:900], d


def cmd_plan(a):
    """update.py plan [--src|--tag] [--json] [--offer] — читаемый план обновления для хозяина; без --offer ничего не пишет."""
    src = source(a)
    try: m, rows = compare(src)
    except ManifestRefused as e: sys.exit(json.dumps({"error": "манифест релиза отклонён целиком", "detail": str(e)}, ensure_ascii=False))
    tag = m.get("tag") or getattr(a, "tag", None)
    txt, d = plan_text(src, m, rows, load_version().get("tag"), tag)
    if getattr(a, "offer", False) and tag:   # ONE-CARD c: ручная карточка раскатки тоже пишет offered —
        v = load_version(); prev = v.get("offered")   # тогда кнопку её предшественницы запрет apply ловит так же, как у ночной
        if prev and prev != tag:
            txt += "\nЭта карточка заменяет прошлую — про %s; та больше не действует." % prev
        v["offered"] = tag; os.makedirs(STATE, exist_ok=True); json.dump(v, open(VERSION, "w"), ensure_ascii=False, indent=1)
        jlog({"event": "offered", "tag": tag, "by": "plan --offer"})
        d["offered"] = tag
    print(json.dumps(d, ensure_ascii=False, indent=1) if a.json else txt)


def card(kind, tag, version, text="", extra=""):
    """Карточка хозяину: простыми словами. kind: offer | done | failed | yanked."""
    if kind == "offer":
        body = ("%s%s" % (text, extra)) if text.startswith("Обновление ") else "Есть обновление: версия %s.\n%s\nНе тронется: ваши файлы, память, настройки. Отменить можно.%s" % (version or tag, text, extra)
        buttons = [[{"label": "✅ Обновиться", "data": "mila-update:apply:" + tag}, {"label": "⏸ Не сейчас", "data": "mila-update:later:" + tag}]]
    elif kind == "done":
        body = "Я обновилась до версии %s.\n%s" % (version or tag, text); buttons = []
    elif kind == "failed":
        body = "Обновление до версии %s не прошло проверку — вернула всё, как было. Работаю по-прежнему.%s" % (version or tag, extra); buttons = []
    else:
        body = "Версия %s отозвана разработчиками.%s" % (version or tag, extra); buttons = []
    return {"text": body[:900], "buttons": buttons}


def deliver_card(c, kind, tag):
    """Файл для хозяина: outbox sender-демона (если задан owner_chat), иначе файл-карточка в mila-update/cards/. Всегда печатается."""
    os.makedirs(os.path.join(STATE, "cards"), exist_ok=True)
    path = os.path.join(STATE, "cards", "%s-%s.json" % (kind, re.sub(r"\W", "_", tag)))
    json.dump(c, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    chat = os.environ.get("MILA_OWNER_CHAT") or CFG.get("owner_chat")
    out = os.environ.get("MILA_OUTBOX") or os.path.join(os.environ.get("TELEGRAM_STATE_DIR") or os.path.join(CLAUDE, "channels", "telegram"), "outbox")
    if chat and str(chat).lstrip("-").isdigit() and os.path.isdir(os.path.dirname(out)):
        os.makedirs(out, mode=0o700, exist_ok=True)
        job = {"chat_id": int(chat), "text": c["text"]}
        if c["buttons"]: job["buttons"] = c["buttons"]
        name = "update-%d-%d.json" % (int(time.time() * 1000), os.getpid())
        json.dump(job, open(os.path.join(out, name + ".tmp"), "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(os.path.join(out, name + ".tmp"), os.path.join(out, name))
        return {"card_file": path, "outbox": os.path.join(out, name)}
    return {"card_file": path, "outbox": ""}


def save_crons():
    """Кроны сессии (crons-keeper: state/crons.json, или crons.md): копия в mila-update/crons-<ts>/. Apply их и так не трогает (state — в NEVER)."""
    kept = []; d = os.path.join(STATE, "crons-" + time.strftime("%Y%m%d-%H%M%S"))
    for n in ("crons.json", "crons.md"):
        f = os.path.join(WORK, "state", n)
        if os.path.isfile(f):
            os.makedirs(d, exist_ok=True); shutil.copy2(f, d); kept.append(os.path.join(d, n))
    return kept


def candidate():
    """Что предложить по каналу. → (ref, tag_для_записи, sha, пометка) или None."""
    ch = CFG["channel"]; v = load_version()
    if ch == "canary":
        h = head_sha("main")
        if not h or v.get("sha") == h: return None, {}
        return "main", {"tag": "main@" + h[:7], "sha": h}
    ts = tags(stable=True); ya, ok = yanked()
    ts = [t for t in ts if t not in ya]; cur = v.get("tag")
    newer = [t for t in ts if not (cur and re.match(r"^v\d", cur)) or vkey(t) > vkey(cur)]
    info = {"yanked": sorted(ya), "yanked_list_ok": ok, "installed_yanked": bool(cur and cur in ya)}
    return (newer[-1], dict(info, tag=newer[-1])) if newer else (None, info)


def cmd_nightly(a):
    ch = CFG["channel"]; auto = bool(CFG["auto"])
    res = {"channel": ch, "auto": auto, "dry_run": a.dry_run}
    if not a.dry_run:   # через 3–7 дней после обновления — карточка «что изменилось»
        try:
            r = effect_check()
            if r: res["effect"] = {"worse": r["worse"], "card": deliver_card(r["card"], "effect", "")}
        except Exception as e:
            soft_err("effect_check", e)
    if ch == "manual": print(json.dumps(dict(res, status="manual: сама не проверяю"), ensure_ascii=False)); return
    nb = newborn_block("nightly")
    if nb: print(json.dumps(dict(res, status="skip", reason=nb), ensure_ascii=False)); return
    ref, info = candidate(); res.update({k: info[k] for k in ("yanked", "installed_yanked") if k in info})
    if res.get("installed_yanked"):
        res["warning"] = "стоящая версия отозвана — нужен откат на прежнюю (update.py rollback) или новая версия"
        if not a.dry_run:
            res["card"] = deliver_card(card("yanked", load_version().get("tag", ""), load_version().get("version")), "yanked", load_version().get("tag", ""))
            jlog({"event": "nightly", "result": "installed-yanked", "tag": load_version().get("tag")})
    if not ref:
        print(json.dumps(dict(res, status="up-to-date", installed=load_version().get("tag")), ensure_ascii=False)); return
    src = fetch(ref)
    try:
        sha_ = git_sha(src); tag = info["tag"]
        if CFG.get("require_signed") and ch == "stable":
            if subprocess.run(["git", "-C", src, "verify-tag", ref], capture_output=True).returncode:
                print(json.dumps(dict(res, status="rejected", tag=tag, reason="подпись тега не проверилась"), ensure_ascii=False)); return
        try: m, rows = compare(src)
        except ManifestRefused as e:
            jlog({"event": "nightly", "result": "rejected", "tag": tag, "errors": ["манифест отклонён: " + str(e)]})
            print(json.dumps(dict(res, status="rejected", tag=tag, reason="манифест отклонён целиком: " + str(e)), ensure_ascii=False)); return
        errs = validate_release(src, m, rows)
        res.update({"tag": tag, "version": m.get("version"), "dry_run_summary": {k: v for k, v in summary(rows).items()}, "errors": errs})
        if errs:
            jlog({"event": "nightly", "result": "rejected", "tag": tag, "errors": errs})
            print(json.dumps(dict(res, status="rejected"), ensure_ascii=False)); return
        if a.dry_run:
            print(json.dumps(dict(res, status="dry-run: ничего не записано"), ensure_ascii=False, indent=1)); return
        text = changelog_card(src, tag, m.get("version")) if ch == "stable" else ""
        plan_txt, plan_d = plan_text(src, m, rows, load_version().get("tag"), tag)   # в карточке — читаемый план
        res["plan"] = plan_d
        if CFG.get("auto") == "patch":   # хозяин разрешил ставить сами только патчи x.y.Z с риском не выше среднего
            cur = load_version().get("tag") or ""
            same_xy = bool(re.match(r"^v\d", cur) and re.match(r"^v\d", tag) and vkey(cur)[:2] == vkey(tag)[:2] and vkey(tag) > vkey(cur))
            auto = same_xy and plan_d.get("risk") in ("нет", "низкий", "средний") and not plan_d.get("word")   # конституция и каноны — только согласием хозяина (закон 4)
            res["auto"] = "patch: %s" % ("ставлю сама" if auto else "не патч, риск высокий или меняется конституция/канон — карточка хозяину")
        if not auto:
            if load_version().get("offered") == tag:
                print(json.dumps(dict(res, status="offered-already"), ensure_ascii=False)); return
            prev = load_version().get("offered")   #: прошлая карточка без ответа — новая говорит, что заменяет её
            extra = ("\nЭта карточка заменяет прошлую — про %s; та больше не действует." % prev) if prev and prev != tag else ""
            res["card"] = deliver_card(card("offer", tag, m.get("version"), plan_txt, extra), "offer", tag)
            v = load_version(); v["offered"] = tag; os.makedirs(STATE, exist_ok=True); json.dump(v, open(VERSION, "w"), ensure_ascii=False, indent=1)
            jlog({"event": "nightly", "result": "offered", "tag": tag})
            print(json.dumps(dict(res, status="offered: жду «да» хозяина"), ensure_ascii=False, indent=1)); return
        res["crons_saved"] = save_crons() or "кронов в state/ нет — сохранять нечего"
        yes = ("auto: хозяин включил auto в mila-update.json · канал " + ch) if CFG.get("auto") is True else ("auto=patch: хозяин разрешил патчи сами · " + tag)
        ru = release_updater(src, rows)   # ночью тем же порядком, что apply: ставит и проверяет updater релиза
        if ru:
            env = dict(os.environ, MILA_UPDATE_REEXEC="1"); jlog({"event": "reexec", "from": ru[1], "to": ru[2], "via": "nightly"})
            ap = subprocess.run([sys.executable, ru[0], "apply", "--src", src, "--yes", yes, "--tag", tag], capture_output=True, text=True, env=env, timeout=1800)
            try: out = json.loads(ap.stdout)
            except ValueError: out = {}
            if ap.returncode or out.get("ok") is not True:   # apply отвечает явным "ok": true; иной ответ — не поставлено
                jlog({"event": "nightly", "result": "release-updater-failed", "tag": tag, "rc": ap.returncode, "err": (ap.stderr or ap.stdout)[-300:]})
                print(json.dumps(dict(res, status="rejected", reason="updater релиза не поставил: код %d" % ap.returncode), ensure_ascii=False)); sys.exit(1)
            hc = subprocess.run([sys.executable, ru[0], "health"], capture_output=True, text=True, env=env, timeout=300)
            try: probs = json.loads(hc.stdout).get("problems") or ([] if hc.returncode == 0 else ["health релиза: код %d" % hc.returncode])
            except ValueError: probs = ["health релиза не ответил"]
        else:
            out = do_apply(src, m, rows, yes, tag=tag, sha_=sha_, channel=ch, src_label=REPO)
            probs = run_health(m, tag)
        if probs:
            rb = subprocess.run([sys.executable, os.path.abspath(__file__), "rollback"], capture_output=True, text=True)
            jlog({"event": "nightly", "result": "health-failed-rolled-back", "tag": tag, "problems": probs, "rollback_ok": rb.returncode == 0})
            res["card"] = deliver_card(card("failed", tag, m.get("version")), "failed", tag)
            print(json.dumps(dict(res, status="rolled-back", problems=probs, rollback_ok=rb.returncode == 0), ensure_ascii=False, indent=1)); sys.exit(1)
        jlog({"event": "nightly", "result": "ok", "tag": tag, "health": "ok"})
        res["card"] = deliver_card(card("done", tag, m.get("version"), text), "done", tag)
        warn = {"vnimanie": out["vnimanie"]} if out.get("vnimanie") else {}   # a safety guard left old — first here too
        print(json.dumps({**warn, **dict(res, status="updated", **{k: out.get(k) for k in ("obnovleno", "dobavleno", "backup")})}, ensure_ascii=False, indent=1))
    finally:
        shutil.rmtree(src, ignore_errors=True)


def cmd_config(a):
    global CFG
    c = dict(DEFAULT_CFG); c.update(json.load(open(CONFIG)) if os.path.exists(CONFIG) else {})
    for kv in a.set or []:
        k, _, v = kv.partition("=")
        if k == "channel" and v in ("stable", "canary", "manual"): c[k] = v
        elif k == "auto" and v in ("true", "false", "patch"): c[k] = "patch" if v == "patch" else v == "true"   # patch — сама только x.y.Z, риск ≤ средний
        elif k == "internal" and v in ("true", "false"): c[k] = v == "true"   # только администратор флота
        elif k in ("repo", "owner_chat", "require_signed", "catalog_url"): c[k] = (v == "true") if k == "require_signed" else v
        else: sys.exit(json.dumps({"error": "неверная настройка: " + kv}, ensure_ascii=False))
    if a.set:
        os.makedirs(CLAUDE, exist_ok=True); json.dump(c, open(CONFIG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        jlog({"event": "config", "set": a.set})
    print(json.dumps(c, ensure_ascii=False, indent=1))


def cmd_slot(a):
    print(int(hashlib.sha256(HOME.encode()).hexdigest(), 16) % 120)


def hook_paths(cmd):
    """Файлы, которые зовёт команда хука: $HOME, ${HOME} и ~ — дом Милы, родитель — по realpath (дом бывает ссылкой)."""
    out = set()
    for w in re.findall(r"[^\s'\"]+", str(cmd)):
        for h in ("${HOME}/", "$HOME/", "~/"):
            if w.startswith(h): w = os.path.join(HOME, w[len(h):]); break
        if os.path.isabs(w): out.add(os.path.join(os.path.realpath(os.path.dirname(w)), os.path.basename(w)))
    return out


def unwire_hooks(touched, wired=()):
    """Откат убрал файлы новых сторожей, а их подключения в settings.json оставались. Хук без файла завершается
    кодом 2, то есть его инструмент запрещён всегда. Снимаю подключение, только если файл поставило это обновление (touched) и после
    отката его нет; хуки хозяина и сторожа, вернувшиеся из бэкапа, не трогаю. wired — что обновление подключило само (журнал): снимаю
    ровно эти записи (то же событие, та же команда), кроме обязательных сторожей — откат не ослабляет защиту. → имена снятых. Не вышло записать — soft_err и []."""
    p = os.path.join(CLAUDE, "settings.json"); hd = os.path.realpath(os.path.join(CLAUDE, "hooks"))
    gone = set()
    for f in touched if isinstance(touched, list) else []:
        if not isinstance(f, str): continue
        q = os.path.join(os.path.realpath(os.path.dirname(f)), os.path.basename(f))
        if os.path.dirname(q) == hd and not os.path.lexists(q): gone.add(q)
    own = {(w["event"], w["command"]): str(w.get("file") or "?") for w in (wired if isinstance(wired, list) else [])
           if isinstance(w, dict) and isinstance(w.get("event"), str) and isinstance(w.get("command"), str) and w["command"] and not w.get("required")}
    cfg = load_settings() if (gone or own) and inside_home(p) else None
    hooks = cfg.get("hooks") if cfg else None
    if not isinstance(hooks, dict): return []
    names = set()
    for ev in list(hooks):
        if not isinstance(hooks[ev], list): continue
        groups = []
        for g in hooks[ev]:
            hs = g.get("hooks") if isinstance(g, dict) else None
            if isinstance(hs, list):
                left = []
                for h in hs:
                    hit = hook_paths(h.get("command", "")) & gone if isinstance(h, dict) else set()
                    mine = own.get((ev, h.get("command"))) if isinstance(h, dict) and isinstance(h.get("command"), str) else None
                    if hit or mine: names.update({os.path.basename(x) for x in hit} | ({mine} if mine else set()))
                    else: left.append(h)
                if hs and not left: continue          # в группе были только снятые — убираю группу целиком
                if len(left) != len(hs): g = dict(g, hooks=left)
            groups.append(g)
        if groups or not hooks[ev]: hooks[ev] = groups
        else: del hooks[ev]
    if not names: return []
    tmp = p + ".new"
    try:
        backup([p], "rollback-hooks"); st = os.lstat(p)
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, stat.S_IMODE(st.st_mode))
        try:
            if os.geteuid() == 0: os.fchown(fd, st.st_uid, st.st_gid)
            os.fchmod(fd, stat.S_IMODE(st.st_mode)); os.write(fd, json.dumps(cfg, ensure_ascii=False, indent=2).encode())
        finally:
            os.close(fd)
        os.replace(tmp, p)
    except (OSError, tarfile.TarError) as e:
        soft_err("rollback unwire", e); return []
    return sorted(names)


def cmd_rollback(a):
    """Последнее обновление/установку — назад: всё, что тогда записали, убрать; что было до — распаковать из бэкапа."""
    ups = [json.loads(l) for l in open(JOURNAL)] if os.path.exists(JOURNAL) else []
    done = {u.get("backup") for u in ups if u.get("event") == "rollback"}
    ups = [u for u in ups if u.get("event") in ("update", "install-skill", "install-pack") and u.get("backup") not in done]
    if not ups: sys.exit(json.dumps({"error": "откатывать нечего"}, ensure_ascii=False))
    u = ups[-1]
    # журнал и бэкап лежат в доме Милы — при запуске от root им не верим: удаляем и распаковываем только внутри дома,
    # из архива — только обычные файлы и папки (и симлинки, чья цель внутри дома); жёсткие ссылки и устройства — нет
    if not inside_home(u.get("backup", "")): sys.exit(json.dumps({"error": "бэкап вне дома — откат отклонён"}, ensure_ascii=False))
    home = os.path.realpath(HOME)
    def in_home_lex(path):
        # родителей сводим через realpath, как и сам дом. Иначе на macOS дом /var/folders/… (ссылка на /private/var/…)
        # не совпадал с путями из архива, и откат пропускал всё. Родитель-ссылка наружу теперь тоже отсекается.
        q = os.path.normpath(path)
        q = os.path.join(os.path.realpath(os.path.dirname(q)), os.path.basename(q))
        try: return os.path.commonpath([q, home]) == home and q != home
        except ValueError: return False
    for p in u.get("touched", []):
        if not isinstance(p, str) or not inside_home(p): continue
        RUN_TOUCHED.add(p)
        if never(p) and p != VERSION: continue
        if os.path.isdir(p) and not os.path.islink(p): shutil.rmtree(p)
        elif os.path.lexists(p): os.remove(p)
    skipped = []
    # распаковка в сам дом (dest = realpath(home)), по одному члену, с фильтром «data». Фильтр смотрит
    # каждый член уже ПОСЛЕ распаковки предыдущих, поэтому цепочка ссылок (a → c, где c — давняя ссылка из дома наружу) и файл
    # a/x отсекаются: LinkOutsideDestinationError, снаружи ничего. Имена в архиве — от корня; переводим их в путь от дома.
    homes = {os.path.normpath(os.path.abspath(HOME)), home}
    def rel_to_home(full):
        for h in homes:
            if full.startswith(h + os.sep): return full[len(h) + 1:]
        return None
    has_data = hasattr(tarfile, "data_filter")
    if not has_data and (os.geteuid() == 0 or os.environ.get("MILA_CHOWN")):   # флот от root без фильтра — закрыто
        sys.exit(json.dumps({"error": "откат от root нужен python с tarfile.data_filter (3.12+, или 3.8.17/3.9.17/3.10.12/3.11.4+)"}, ensure_ascii=False))
    def lands_inside(rel):
        """Без фильтра «data» (python до 3.12 без бэкпорта): перед записью члена — его родитель по realpath, с учётом уже
        распакованных ссылок, внутри дома."""
        q = os.path.realpath(os.path.join(home, os.path.dirname(rel)))
        try: return os.path.commonpath([q, home]) == home
        except ValueError: return False
    with tarfile.open(u["backup"]) as t:
        for m in t.getmembers():
            name = "/" + m.name.lstrip("/")
            if not in_home_lex(name) or (never(name) and name != VERSION): continue
            if m.issym() and not in_home_lex(os.path.join(os.path.dirname(name), m.linkname)): continue
            if not (m.isfile() or m.isdir() or m.issym()): continue
            rel = rel_to_home(os.path.normpath(name))
            if not rel: skipped.append(name); continue
            m.name = rel
            if m.issym() and os.path.isabs(m.linkname):   # абсолютная цель внутри дома → относительная (фильтр «data» не пускает абсолютные)
                tgt = rel_to_home(os.path.normpath(m.linkname))
                if tgt is None: skipped.append(name); continue
                m.linkname = os.path.relpath(tgt, os.path.dirname(rel) or ".")
            if not has_data:
                tgt = os.path.realpath(os.path.join(home, os.path.dirname(rel), m.linkname)) if m.issym() else ""
                if not lands_inside(rel) or (tgt and os.path.commonpath([tgt, home]) != home) or m.mode & 0o6000:
                    skipped.append(name); continue
            dst = os.path.join(home, rel)
            if os.path.islink(dst) and not m.issym():   # давняя ссылка на месте обычного файла: пишем файл, не по ссылке наружу
                os.unlink(dst)
            try:
                if has_data: t.extract(m, home, filter="data")
                else: t.extract(m, home)
                RUN_TOUCHED.add(name)
            except (tarfile.FilterError if has_data else tarfile.TarError, OSError) as e:
                skipped.append(name); soft_err("rollback filter " + name, e)
    unwired = unwire_hooks(u.get("touched", []), u.get("wired", []))
    jlog({"event": "rollback", "of": u.get("tag") or u.get("skill") or u.get("pack"), "backup": u["backup"], "skipped": skipped, **({"unwired": unwired} if unwired else {})})
    print(json.dumps(dict({"ok": True, "vernula": u.get("tag") or u.get("skill") or u.get("pack"), "iz": u["backup"]}, **({"propushcheno": skipped} if skipped else {}), **({"otklyucheno": unwired} if unwired else {})), ensure_ascii=False))


SKILL_REF = re.compile(r"(?:~/\.claude/skills/([A-Za-z0-9._-]+)/|(?<![\w./-]))((?:scripts|templates|examples|knowledge|assets|fonts|data)/[^\s`'\"()<>*?{}\[\],;]+)")


def missing_refs(d):
    """файлы своей папки, которые называет SKILL.md
    (scripts/…, templates/…, examples/…, knowledge/…, assets/…, fonts/…, data/…), должны лежать в папке навыка."""
    name = os.path.basename(d.rstrip("/"))
    txt = open(os.path.join(d, "SKILL.md"), encoding="utf-8", errors="replace").read()
    miss = []
    for m in SKILL_REF.finditer(txt):
        if m.group(1) and m.group(1) != name:
            continue                                   # файл чужого навыка — не наш вопрос
        rel = m.group(2).rstrip(".:!»…")
        if rel not in miss and not os.path.exists(os.path.join(d, rel)):
            miss.append(rel)
    return miss


def cmd_install_skill(a):
    d = os.path.abspath(a.dir); name = os.path.basename(d.rstrip("/"))
    if not os.path.isfile(os.path.join(d, "SKILL.md")): sys.exit(json.dumps({"error": "в папке нет SKILL.md — это не навык"}, ensure_ascii=False))
    miss = missing_refs(d)
    if miss and not a.allow_missing:
        sys.exit(json.dumps({"error": "навык неполный: SKILL.md называет файлы, которых нет в папке — попросить у приславшего целую папку",
                             "missing": miss[:30]}, ensure_ascii=False))
    if not a.sender: sys.exit(json.dumps({"error": "нужно --from: кто прислал (Мила-администратор)"}, ensure_ascii=False))
    if name == "mila-update" and not os.path.isdir(os.path.join(CLAUDE, "skills", "mila-update")) and not (a.yes or "").strip():
        # Миле клиента навык обновлений ставится только по «да» её хозяина (bootstrap-note → кнопка)
        sys.exit(json.dumps({"error": "навык обновлений ставится впервые — нужно «да» хозяина: --yes \"<кто, где, когда, кнопка>\" (текст для него — update.py bootstrap-note)"}, ensure_ascii=False))
    for root, _, files in os.walk(d):
        for f in files:
            if SECRET.search(os.path.join(root, f)): sys.exit(json.dumps({"error": "в навыке файл с секретом: " + f}, ensure_ascii=False))
    dst = os.path.join(CLAUDE, "skills", name)
    b = backup([dst], "skill-" + name)
    existed = os.path.exists(dst)
    put(d, dst, "dir")
    jlog({"event": "install-skill", "skill": name, "from": a.sender, "yes": a.yes or "", "backup": b,
          "added": [] if existed else [dst], "touched": [dst], "sha": sha(dst)})
    print(json.dumps(dict({"ok": True, "skill": name, "zamena": existed, "backup": b}, **({"missing": miss} if miss else {})), ensure_ascii=False))


def cmd_bootstrap_note(a):
    """текст карточки хозяину Милы, у которой ещё нет навыка обновлений, — для его «да».
    Что даст, что не тронет, кнопки. Ничего не пишет; администратор отправляет его через Милу клиента."""
    who = (a.name or "").strip()[:60]
    text = ("%sоставить мне навык обновлений.\n"
            "Что даст: я буду сама проверять новые версии и показывать вам план — что получите, что изменится, что не тронется, риск. "
            "Обновляюсь только по вашей кнопке на эту версию; через несколько дней покажу, стало ли лучше, и предложу вернуть прежнее, если хуже.\n"
            "Что не тронет: ваши файлы, память, настройки и ключи. Сам навык ничего не меняет, пока вы не нажмёте «Обновиться».\n"
            "Поставить?" % ((who + ", предлагаю п") if who else "Предлагаю п"))
    print(json.dumps({"text": text, "buttons": [[{"label": "✅ Поставить", "data": "mila-update:bootstrap:yes"}, {"label": "⏸ Не сейчас", "data": "mila-update:bootstrap:later"}]]},
                     ensure_ascii=False, indent=1))


def cmd_remove_skill(a):
    """снять навык, поставленный install-skill. Навыки ядра не снимает (их ведёт обновление);
    перед удалением — бэкап (вернуть: rollback или распаковать бэкап). Нужно «--from» (кто велел) и «--yes» (согласие хозяина)."""
    name = os.path.basename(a.name.rstrip("/"))
    dst = os.path.join(CLAUDE, "skills", name)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or not os.path.isdir(dst): sys.exit(json.dumps({"error": "нет такого навыка: " + name}, ensure_ascii=False))
    if dst in load_version().get("files", {}): sys.exit(json.dumps({"error": "это навык ядра — его ведёт mila-update, снимать нельзя"}, ensure_ascii=False))
    if not a.sender or not a.yes: sys.exit(json.dumps({"error": "нужно --from (кто велел) и --yes (согласие хозяина)"}, ensure_ascii=False))
    b = backup([dst], "remove-" + name)
    shutil.rmtree(dst)
    jlog({"event": "remove-skill", "skill": name, "from": a.sender, "yes": a.yes, "backup": b, "touched": [dst]})
    print(json.dumps({"ok": True, "skill": name, "backup": b}, ensure_ascii=False))


def cmd_installed(a):
    files = load_version().get("files", {})
    sk = sorted(os.listdir(os.path.join(CLAUDE, "skills"))) if os.path.isdir(os.path.join(CLAUDE, "skills")) else []
    sk = [s for s in sk if ".bak-" not in s and ".new-" not in s]
    core = [s for s in sk if os.path.join(CLAUDE, "skills", s) in files]
    print(json.dumps({"yadro": core, "lichnye": [s for s in sk if s not in core]}, ensure_ascii=False))


LATER_DAYS = 28   # «Позже» — тот же навык не раньше чем через 4 недели; «Нет» — больше не предлагаю (закон 6)


def offered_skip(now=None):
    """Навыки, которые не предлагаю сейчас: «нет» — никогда, «позже» и без ответа — LATER_DAYS дней."""
    now = time.time() if now is None else now
    skip = {}
    if not os.path.exists(JOURNAL):
        return skip
    for l in open(JOURNAL, encoding="utf-8", errors="replace"):
        try: r = json.loads(l)
        except ValueError: continue
        if r.get("event") != "offered" or not r.get("skill"): continue
        if r.get("answer") == "no" or now - float(r.get("t") or 0) < LATER_DAYS * 86400:
            skip[r["skill"]] = r.get("answer") or "ждёт ответа"
        else:
            skip.pop(r["skill"], None)
    return skip


def load_catalog():
    url = os.environ.get("MILA_CATALOG_URL") or CFG.get("catalog_url", DEFAULT_CATALOG)   # catalog_url="" — каталог выключен
    if not url:
        sys.exit(json.dumps({"error": "адрес каталога не задан: update.py config --set catalog_url=<адрес catalog.json>"}, ensure_ascii=False))
    try:
        if re.match(r"https?://", url):
            import urllib.request
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "mila-update"}), timeout=20).read()
        else:
            raw = open(url, "rb").read()
        c = json.loads(raw.decode("utf-8"))
        if not isinstance(c.get("skills"), list): raise ValueError("нет списка skills")
    except Exception as e:
        sys.exit(json.dumps({"error": "каталог недоступен — %s: %s" % (url, str(e)[:120])}, ensure_ascii=False))
    return url, c


def cmd_catalog(a):
    if a.answer is not None or a.offered:
        if not a.offered or a.answer not in ("want", "later", "no", None):
            sys.exit(json.dumps({"error": "нужно: catalog --offered ИМЯ --answer want|later|no"}, ensure_ascii=False))
        jlog({"event": "offered", "skill": a.offered, "answer": a.answer or None, "t": int(time.time())})
        print(json.dumps({"ok": True, "skill": a.offered, "answer": a.answer}, ensure_ascii=False)); return
    url, c = load_catalog()
    sd = os.path.join(CLAUDE, "skills")
    have = {s for s in (os.listdir(sd) if os.path.isdir(sd) else []) if ".bak-" not in s and ".new-" not in s}
    rows = [r for r in c["skills"] if isinstance(r, dict) and isinstance(r.get("name"), str)]
    if a.card:
        r = next((r for r in rows if r["name"] == a.card), None)
        if not r: sys.exit(json.dumps({"error": "в каталоге нет навыка " + a.card}, ensure_ascii=False))
        price = r.get("price") or ""
        price = "Бесплатно." if price == "бесплатно" else ("Сам навык бесплатный, работа — по вашему «да» на расход." if "платн" in price else ("Цена: %s." % price if price else "Цену уточню."))
        g = (r.get("gives") or r["name"]).rstrip(".")   # хозяину — что даст, без имени навыка латиницей
        g = g[0].lower() + g[1:] if len(g) > 1 and g[1].islower() else g
        print("Могу научиться: %s. %s\n[✅ Хочу] [Позже] [✖️ Не надо]" % (g, price)); return
    who = set(filter(None, (a.who or "хозяин").split(",")))
    skip = offered_skip()
    new = [r for r in rows if r["name"] not in have and r.get("who") in who and r["name"] not in skip]
    print(json.dumps({"catalog": url, "version": c.get("version"), "installed": len(have & {r["name"] for r in rows}),
                      "new": new, "skipped": skip}, ensure_ascii=False, indent=1))


# ── Packs: a role and its own skills over the core, by the owner's «yes»; «remove the pack» takes them back ──
PACK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
PACK_DOCS = ("ROLE.md", "WHAT.md", "COURSE.md")
PACKS_FILE = os.path.join(WORK, "PACKS.md")


def packs_root():
    for r in (os.environ.get("MILA_PACKS"), os.path.join(os.environ.get("MILA_KIT") or "/opt/mila/kit", "packs")):
        if r and os.path.isdir(r): return os.path.realpath(r)
    sys.exit(json.dumps({"error": "папки паков нет: задайте MILA_PACKS или MILA_KIT"}, ensure_ascii=False))


def pack_title(m, lang):
    t = m.get("title") or {}
    return t.get(lang) or t.get("en") or t.get("ru") or m.get("id", "")


def find_pack(q):
    """пак по id или по названию на любом языке («бизнес-помощник», «Business assistant»)."""
    root = packs_root(); q = (q or "").strip().lower().replace("ё", "е")
    for d in sorted(os.listdir(root)):
        f = os.path.join(root, d, "pack.json")
        if not PACK_ID.match(d) or not os.path.isfile(f): continue
        try: m = json.load(open(f, encoding="utf-8"))
        except ValueError: continue
        names = {d, str(m.get("id", ""))} | {str(v) for v in (m.get("title") or {}).values()}
        if q in {n.lower().replace("ё", "е") for n in names if n}:
            return os.path.join(root, d), m
    sys.exit(json.dumps({"error": "нет такого пака: " + q[:60], "est": pack_list()}, ensure_ascii=False))


def pack_list(lang="ru"):
    root = packs_root(); out = []
    for d in sorted(os.listdir(root)):
        f = os.path.join(root, d, "pack.json")
        if PACK_ID.match(d) and os.path.isfile(f):
            try: out.append({"id": d, "title": pack_title(json.load(open(f, encoding="utf-8")), lang)})
            except ValueError: pass
    return out


def pack_skills(d, m):
    """свои навыки пака: подпапки с SKILL.md (и названные в «skills»), только внутри папки пака.
    Архив Маркета (tools/pack_mila.py) кладёт их в skills/<навык>/ — тоже понимаю."""
    base = os.path.join(d, "skills") if os.path.isdir(os.path.join(d, "skills")) and not os.path.isfile(os.path.join(d, "skills", "SKILL.md")) else d
    names = [n for n in sorted(os.listdir(base)) if os.path.isfile(os.path.join(base, n, "SKILL.md"))]
    names += [n for n in (m.get("skills") or []) if isinstance(n, str) and n not in names]
    out = []
    for n in names:
        sd = os.path.realpath(os.path.join(base, n))
        if not PACK_ID.match(n) or not _inside(sd, os.path.realpath(d)) or not os.path.isfile(os.path.join(sd, "SKILL.md")):
            sys.exit(json.dumps({"error": "навык пака не найден в его папке: " + n}, ensure_ascii=False))
        out.append((n, sd))
    return out


def installed_packs():
    """id → последняя действующая запись install-pack из журнала; откат установки возвращает прежнюю версию пака."""
    hist = {}
    if os.path.exists(JOURNAL):
        for l in open(JOURNAL, encoding="utf-8", errors="replace"):
            try: r = json.loads(l)
            except ValueError: continue
            if r.get("event") == "install-pack": hist.setdefault(r.get("pack"), []).append(r)
            elif r.get("event") == "remove-pack": hist.pop(r.get("pack"), None)
            elif r.get("event") == "rollback":
                for k, st in hist.items():
                    if st and st[-1].get("backup") == r.get("backup"): st.pop()
    return {k: st[-1] for k, st in hist.items() if st}


def write_packs_file(have):
    lines = ["# Packs on top of the core (written by mila-update; do not edit by hand)", ""]
    for pid in sorted(have):
        lines.append("- %s — @packs/%s/ROLE.md" % (have[pid].get("title") or pid, pid))
    if not have: lines.append("- none")
    tmp = PACKS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: f.write("\n".join(lines) + "\n")
    os.replace(tmp, PACKS_FILE)
    cm = os.path.join(WORK, "CLAUDE.md")   # one line, once: the home reads PACKS.md (the owner's text around it is untouched)
    try: txt = open(cm, encoding="utf-8").read()
    except OSError: txt = None
    if txt is not None and "@PACKS.md" not in txt:
        with open(cm, "a", encoding="utf-8") as f: f.write(("" if txt.endswith("\n") else "\n") + "\nRoles from packs: @PACKS.md\n")


# ── A pack as a file (bought on the Market, sent to Mila in the owner's DM) ──
# Archive (.zip, .tar.gz) with pack.json at the top or in one folder. Before the owner's «yes» nothing from inside goes
# into the home and nothing is run: the plan lists the name, version, skills, keys and every code file by name.
PACK_FILE_MAX = 10 * 1024 * 1024
PACK_MEMBERS_MAX = 300
PACKS_IN = os.path.join(STATE, "packs-in")
CODE_FILE = re.compile(r"\.(py|sh|bash|mjs|js|ts|rb|pl)$", re.I)


def io_uid():
    """the receiver's own OS user (Mila Agent) — from /etc/passwd, not from the environment the session could change."""
    import pwd
    try: return pwd.getpwnam("mila-io").pw_uid
    except KeyError: return None


IO_DIR = "/var/lib/mila/io" if os.path.isdir("/var/lib/mila/io") else os.path.join(HOME, ".claude", "channels", "telegram", "io")   # layout B (09.11): io/ out of the home; the owner check below stays


def receiver_journal(name, legacy):
    """a file only the receiver writes. Where the receiver has its own user (Mila Agent): only from io/, and only if the folder
    and the file belong to that user and are not links — the session can make a folder of its own, never one owned by mila-io.
    No fallback to the old place there (the session could unset any variable). Elsewhere: the old place."""
    uid = io_uid()
    if uid is None: return legacy
    for x in (IO_DIR, os.path.join(IO_DIR, name)):
        try: st = os.lstat(x)
        except OSError: _refuse("журнала приёмника %s нет" % name)
        if stat.S_ISLNK(st.st_mode) or st.st_uid != uid: _refuse("журнал приёмника %s подменён (не его владелец или ссылка) — не верю" % name)
    return os.path.join(IO_DIR, name)


TG_STATE = os.environ.get("MILA_TG_STATE") or os.environ.get("TELEGRAM_STATE_DIR") or os.path.join(CLAUDE, "channels", "telegram")   # Mila Agent: the receiver's state, not the session's bridge
CARD_FRESH = 30 * 60   # «да» на карточку пака — не старше 30 минут


def owner_ids():
    """the owners. Where the receiver has its own user: only its io/owners.json (set from the platform's OWNER_ID or at the first
    pairing, never by the session); elsewhere ~/.mila-auth/owner_id and access.json, as before."""
    if io_uid() is not None:
        try: return {str(x) for x in json.load(open(receiver_journal("owners.json", None), encoding="utf-8")).get("owners", []) if str(x).isdigit()}
        except (OSError, ValueError): _refuse("список владельцев приёмника не читается")
    ids = set()
    try: ids.add(re.sub(r"\D", "", open(os.path.join(HOME, ".mila-auth", "owner_id")).read()))
    except OSError: pass
    try:
        acc = json.load(open(os.path.join(TG_STATE, "access.json"), encoding="utf-8"))
        ids |= {str(x) for x in (acc.get("owners") or acc.get("allowFrom") or [])}
    except (OSError, ValueError): pass
    return {i for i in ids if i}


def _jsonl(path):
    try:
        for l in open(path, encoding="utf-8", errors="replace"):
            try: r = json.loads(l)
            except ValueError: continue
            if isinstance(r, dict): yield r
    except OSError:
        return


def _refuse(why, **k):
    jlog(dict({"event": "pack-refused", "why": why}, **k))
    sys.exit(json.dumps({"error": why}, ensure_ascii=False))


def owner_attachment(msg):
    """вложение из лички хозяина по message_id — из журнала приёмника (inbound/events.jsonl), не из слов модели."""
    own = owner_ids()
    for r in _jsonl(receiver_journal("events.jsonl", os.path.join(TG_STATE, "inbound", "events.jsonl"))):
        m = (r.get("params") or {}).get("meta") or {}
        if str(m.get("message_id")) != str(msg) or not m.get("attachment_file_id"): continue
        if m.get("chat_type", "private") == "private" and str(m.get("chat_id")) == str(m.get("user_id")) and str(m.get("user_id")) in own:
            return m
    _refuse("пак файлом — только из лички хозяина: в журнале приёмника нет его сообщения %s с файлом" % str(msg)[:20], msg=str(msg)[:20])


def fetch_attachment(meta):
    """файл скачиваю сама по file_id из журнала — путь от модели не беру. Токен бота — из .env плагина, не в выводе."""
    import urllib.parse, urllib.request
    tok = ""
    try:
        for l in open(os.path.join(TG_STATE, ".env"), encoding="utf-8"):
            if l.startswith("TELEGRAM_BOT_TOKEN="): tok = l.split("=", 1)[1].strip().strip("'\"")
    except OSError: pass
    if not tok: _refuse("нет токена бота в .env плагина — файл не скачать")
    api = (os.environ.get("TELEGRAM_API") or "https://api.telegram.org").rstrip("/")
    try:
        r = json.loads(urllib.request.urlopen("%s/bot%s/getFile?file_id=%s" % (api, tok, urllib.parse.quote(meta["attachment_file_id"])), timeout=30).read())
        fp = (r.get("result") or {}).get("file_path"); size = int((r.get("result") or {}).get("file_size") or 0)
        if not fp or size > PACK_FILE_MAX: _refuse("файл не получить или больше 10 МБ")
        blob = urllib.request.urlopen("%s/file/bot%s/%s" % (api, tok, fp), timeout=60).read(PACK_FILE_MAX + 1)
    except SystemExit: raise
    except Exception as e: _refuse("файл не скачался: %s" % type(e).__name__)
    if len(blob) > PACK_FILE_MAX: _refuse("файл больше 10 МБ")
    sha = hashlib.sha256(blob).hexdigest()
    os.makedirs(PACKS_IN, mode=0o700, exist_ok=True)
    path = os.path.join(PACKS_IN, sha + ".pack")
    with open(path, "wb") as f: f.write(blob)
    return path, sha[:16]


def owner_yes(card_id, mark):
    """«да» хозяина — нажатие кнопки «pack:yes» на свежей карточке с меткой пака; одна карточка — один раз.
    Нажатие — из taps.jsonl приёмника (его пишет только приёмник: кто нажал, какая кнопка и текст карточки, как его показал
    Telegram); реестр карточек сессии здесь только для срока. Старый плагин без taps.jsonl — по cards.jsonl и events.jsonl."""
    own = owner_ids(); card = used = None
    for r in _jsonl(os.path.join(TG_STATE, "cards.jsonl")):
        if r.get("card_id") != card_id: continue
        if r.get("used_ts"): used = used or r
        elif card is None: card = r
    taps = receiver_journal("taps.jsonl", os.path.join(TG_STATE, "taps.jsonl"))
    if os.path.exists(taps):
        used = next((r for r in _jsonl(taps) if r.get("card_id") == card_id), None)
        if not used: _refuse("хозяин ещё не нажал на карточку")
        if mark not in (used.get("card_text") or ""): _refuse("в карточке, которую видел хозяин, нет метки %s — это карточка не про этот пак" % mark)
        if str(used.get("chat_id")) not in own: _refuse("карточка не в личке хозяина")
        if str(used.get("used_by")) not in own: _refuse("хозяин ещё не нажал на карточку")
        if used.get("data") != "pack:yes": _refuse("нажата не «Поставить»")
        stamp = (card or {}).get("ts") or used.get("used_ts")
    else:
        if not card: _refuse("карточки %s нет в журнале приёмника" % str(card_id)[:40])
        if mark not in (card.get("text") or ""): _refuse("в карточке нет метки %s — это карточка не про этот пак" % mark)
        if str(card.get("chat_id")) not in own: _refuse("карточка не в личке хозяина")
        if not used or str(used.get("used_by")) not in own: _refuse("хозяин ещё не нажал на карточку")
        data = used.get("data")
        if data is None:
            for r in _jsonl(os.path.join(TG_STATE, "inbound", "events.jsonl")):
                m = (r.get("params") or {}).get("meta") or {}
                if m.get("card_id") == card_id and str(m.get("user_id")) in own: data = m.get("callback_data")
        if data != "pack:yes": _refuse("нажата не «Поставить»" if data else "в журнале нет, какая кнопка нажата")
        stamp = card.get("ts")
    try: age = time.time() - dt_parse(stamp)
    except Exception: age = CARD_FRESH + 1
    if age > CARD_FRESH: _refuse("карточка старше 30 минут — покажу план заново")
    for r in _jsonl(JOURNAL):
        if r.get("card") == card_id and r.get("event") in ("install-pack", "remove-pack"): _refuse("эта карточка уже использована")
    return str(used.get("used_by"))


def dt_parse(s):
    import datetime as _dt
    return _dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def manual_yes(a):
    """--yes строкой — только ручной запуск из терминала (не из сессии Claude Code)."""
    return bool((a.yes or "").strip()) and sys.stdin.isatty() and not os.environ.get("CLAUDECODE")


CONSENT_SOCK = "/run/mila-io/consent.sock"


def consent_sock():
    """the consent proxy's socket, or "" when there is none to use. Mila Agent is decided by the machine — the receiver's OS user
    exists — not by a variable the session could unset: there, always the image's socket (a variable cannot point elsewhere)
    and no way around it. Elsewhere MILA_CONSENT_SOCKET may turn the proxy on (a plain install that runs one)."""
    agent = io_uid() is not None
    return CONSENT_SOCK if agent else os.environ.get("MILA_CONSENT_SOCKET", "")


def proxy_consent(mark, what="", kind="pack"):
    """Mila Agent: the owner's «yes» goes through the consent proxy — it draws the card, records the decision in its chain, and
    this tool runs only after it finds «confirmed» for exactly this pack (the mark carries the pack and its archive) there."""
    sock = consent_sock()
    kit = os.path.join(os.environ.get("MILA_KIT") or "/opt/mila/kit", "consent")
    sys.path.insert(0, kit)
    try:
        import consent_client as _cc, consent_proxy as _cp
    except ImportError:
        _refuse("посредник согласий не найден в наборе (%s)" % kit)
    payload = {"text": ("%s\n%s" % (what, mark)) if what else "Талант: %s" % mark}   # the owner reads what; the mark ties it to the archive
    t0 = time.time()
    r = _cc.ask(kind, payload, sock)
    st = r.get("status")
    if st in ("asked", "waiting", "deferred"):
        jlog({"event": kind + "-asked", "mark": mark, "status": st})
        sys.exit(json.dumps({"waiting": st, "mark": mark, "next": "карточка у владельца; после его «Да» — та же команда ещё раз"}, ensure_ascii=False))
    if st != "done": _refuse("посредник согласий: " + str(r.get("why") or st)[:200])
    cid = str((r.get("result") or {}).get("confirmed") or "")
    used = {str(x.get("consent")) for x in _jsonl(JOURNAL) if x.get("consent")}
    got = _cp.confirmed(os.path.join(IO_DIR, "consent", "decisions.jsonl"), kind, _cp.action_hash(kind, payload, []), t0 - 60, used)
    if not cid or got != cid: _refuse("в журнале решений нет «да» владельца на это действие")
    return {"consent": cid}


def consent(a, mark, what=""):
    if consent_sock(): return proxy_consent(mark, what)
    if a.card: return {"card": a.card, "yes_by": owner_yes(a.card, mark)}
    if manual_yes(a) and a.sender: return {"yes": a.yes, "from": a.sender, "manual": True}
    _refuse("нужно нажатие хозяина: --card <id карточки с меткой %s> (строка --yes — только вручную из терминала)" % mark)


def _members(path):
    """(имя, размер, обычный файл?, папка?) и чтение — одинаково для zip и tar."""
    import zipfile
    if zipfile.is_zipfile(path):
        z = zipfile.ZipFile(path)
        return [(i.filename, i.file_size, not i.is_dir() and (i.external_attr >> 28) in (0, 8), i.is_dir()) for i in z.infolist()], \
               lambda n: z.read(n)
    t = tarfile.open(path, "r:*")
    ms = {m.name: m for m in t.getmembers()}
    return [(m.name, m.size, m.isreg(), m.isdir()) for m in ms.values()], lambda n: t.extractfile(ms[n]).read()


def open_pack_archive(path, sha16):
    """проверить архив пака и разложить его в папку приёма (не в дом); ответ — папка пака и pack.json."""
    def no(why): _refuse(why, file=sha16)
    try: ms, read = _members(path)
    except Exception: no("не архив пака: открывается только .zip или .tar.gz")
    if len(ms) > PACK_MEMBERS_MAX: no("в архиве больше %d файлов" % PACK_MEMBERS_MAX)
    if sum(m[1] for m in ms) > 5 * PACK_FILE_MAX: no("архив распаковывается слишком большим")
    files = []
    for name, size, reg, isdir in ms:
        n = os.path.normpath(name)
        if n.startswith(("/", "..")) or "/../" in "/" + n + "/" or "\\" in name or SECRET.search(n): no("в архиве недопустимый путь: " + name[:80])
        if not (reg or isdir): no("в архиве ссылка или особый файл: " + name[:80])
        if reg: files.append(n)
    tops = {f.split("/")[0] for f in files}
    pre = (tops.pop() + "/") if len(tops) == 1 and not {"pack.json", "manifest.json"} & set(files) else ""
    head = pre + "pack.json" if pre + "pack.json" in files else pre + "manifest.json"   # manifest.json — архив Маркета (tools/pack_mila.py)
    if head not in files: no("в архиве нет pack.json / manifest.json")
    try: m = json.loads(read(next(n for n, *_ in ms if os.path.normpath(n) == head)).decode("utf-8"))
    except Exception: no("%s не читается" % os.path.basename(head))
    sums = m.get("files") if head.endswith("manifest.json") else None
    if head.endswith("manifest.json") and not (isinstance(sums, dict) and sums): no("manifest.json без списка файлов с суммами — не ставлю")
    if sums is not None:   # целостность: каждый файл архива — в манифесте с той же суммой, лишних и недостающих нет
        got = {f[len(pre):] for f in files if f.startswith(pre)} - {"manifest.json"}
        if got != set(sums): no("состав архива не совпадает с manifest.json")
        for f in got:
            if hashlib.sha256(read(next(n for n, *_ in ms if os.path.normpath(n) == pre + f))).hexdigest() != sums[f]: no("файл изменён после сборки: " + f[:80])
    pid = str(m.get("id", ""))
    if not PACK_ID.match(pid): no("в pack.json нет верного id (латиница, цифры, дефис)")
    stage = os.path.join(PACKS_IN, sha16)
    if os.path.isdir(stage): shutil.rmtree(stage)
    d = os.path.join(stage, pid); os.makedirs(d, mode=0o700)
    for name, size, reg, isdir in ms:
        n = os.path.normpath(name)
        if not reg or not n.startswith(pre): continue
        dst = os.path.join(d, n[len(pre):])
        if not _inside(os.path.realpath(os.path.dirname(dst)) if os.path.isdir(os.path.dirname(dst)) else os.path.dirname(dst), d): no("путь вне пака: " + name[:80])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)   # без исполняемых битов и setuid
        with os.fdopen(fd, "wb") as f: f.write(read(name))
    return d, m


def cmd_packs(a):
    have = installed_packs()
    print(json.dumps({"packs": [dict(p, installed=p["id"] in have) for p in pack_list(a.lang or "ru")]}, ensure_ascii=False))


def library_archive(pid):
    """архив пака библиотеки: индекс сверен с library.lock выпуска ядра, архив — с суммой индекса."""
    # library.py lives in the session's home: root (fleet mode, MILA_HOME) never loads it — the session's user installs from the library
    if os.geteuid() == 0: _refuse("пак из библиотеки ставит сам хозяин дома, не root — библиотека от root не грузится")
    import importlib.util
    lp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "library", "library.py")
    try:
        spec = importlib.util.spec_from_file_location("mila_library", lp); L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)
    except Exception: _refuse("навыка library нет — библиотека не подключена")
    ix = L.verified_index()
    if ix is None: _refuse("библиотека не проверена — не ставлю")
    p = next((x for x in L.packs(ix, "ru") if x["id"] == pid), None)
    if not p: _refuse("такого пака в библиотеке нет: " + str(pid)[:40])
    path = os.path.join(L.CACHE, "archives", p["sha256"] + ".pack")
    try: b = open(path, "rb").read(PACK_FILE_MAX + 1)
    except OSError: _refuse("архив пака не скачан — сначала library.py offer")
    if hashlib.sha256(b).hexdigest() != p["sha256"]: _refuse("архив пака не тот, что в индексе — не ставлю")
    # the bytes just checked are the ones opened: a copy into the intake, not the cache file read again
    os.makedirs(PACKS_IN, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=PACKS_IN, prefix=".lib-")
    with os.fdopen(fd, "wb") as f: f.write(b)
    own = os.path.join(PACKS_IN, p["sha256"] + ".pack"); os.replace(tmp, own)
    return own, p["sha256"][:16]


def resolve_pack(a):
    """пак и его метка для карточки: архив — по --msg из лички хозяина или --library из проверенной библиотеки (метка — sha файла),
    пак ядра — по имени (метка — id и версия)."""
    if getattr(a, "library", None):
        if a.msg: _refuse("пак — из лички или из библиотеки, не оба")
        path, sha16 = library_archive(a.library)
        d, m = open_pack_archive(path, sha16)
        return d, m, "#pack-" + sha16
    if a.msg:
        path, sha16 = fetch_attachment(owner_attachment(a.msg))
        d, m = open_pack_archive(path, sha16)
        return d, m, "#pack-" + sha16
    d, m = find_pack(a.name)
    return d, m, "#pack-%s-%s" % (os.path.basename(d), re.sub(r"[^0-9A-Za-z.]", "", str(m.get("version") or "0"))[:20])


def _clip(x, n):
    """текст из пака — данные: одна строка, без управляющих знаков, не длиннее n."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(x or "")).strip()[:n]


def pack_facts(d, m):
    """что пак принесёт: свои навыки, ключи, файлы с кодом; и чем это мешает (навык ядра или чужой под тем же именем)."""
    pid = os.path.basename(d); have = installed_packs(); prev = have.get(pid) or {}
    own = [n for n, _ in pack_skills(d, m)]
    core = load_version().get("files", {}); mine = set(prev.get("skills") or [])
    clash = [n for n in own if os.path.join(CLAUDE, "skills", n) in core
             or (os.path.isdir(os.path.join(CLAUDE, "skills", n)) and n not in mine)]
    keys = [_clip(k.get("name") if isinstance(k, dict) else k, 40) for k in (m.get("keys") or [])][:10]
    code = sorted(os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs if CODE_FILE.search(f))
    return {"pack": pid, "title": _clip(pack_title(m, "ru"), 60), "version": _clip(m.get("version"), 20), "was": prev.get("version"),
            "skills": own, "keys": [k for k in keys if k], "code": code[:50], "clash": clash, "prev": prev}


def cmd_pack_plan(a):
    """что поставит пак — для карточки хозяину; в дом ничего не пишет. Тексты пака здесь — данные: короткие, одной строкой."""
    d, m, mark = resolve_pack(a); lang = a.lang if a.lang in ("ru", "en", "uz") else "ru"
    f = pack_facts(d, m); title = _clip(pack_title(m, lang), 60)
    first = [_clip(x, 160) for x in ((m.get("first_tasks") or {}).get(lang) or (m.get("first_tasks") or {}).get("en") or [])[:3]]
    T = {"ru": ("Талант «%s», версия %s.", "Обновление: %s → %s.", "Что даст:", "Новые навыки: %s.", "Новых навыков нет — роль и тексты.",
                "Нужны ключи: %s — попрошу отдельно.", "Файлы с кодом (запущу только по делу, не сейчас): %s.",
                "Что не тронет: ваши файлы, память, ключи. Убрать — «убери талант», вернуть как было — «откати».", "Поставить?", "✅ Поставить", "Не сейчас"),
         "en": ("Talent «%s», version %s.", "Update: %s → %s.", "What it gives:", "New skills: %s.", "No new skills — a role and texts.",
                "Keys needed: %s — I'll ask separately.", "Code files (run only when the work needs it, not now): %s.",
                "What it won't touch: your files, memory, keys. «Remove the talent» takes it off, «roll back» returns the previous state.", "Install?", "✅ Install", "Not now"),
         "uz": ("«%s» iqtidori, versiya %s.", "Yangilash: %s → %s.", "Nima beradi:", "Yangi ko‘nikmalar: %s.", "Yangi ko‘nikma yo‘q — rol va matnlar.",
                "Kalitlar kerak: %s — alohida so‘rayman.", "Kodli fayllar (faqat ish uchun ishga tushiraman, hozir emas): %s.",
                "Nimaga tegmaydi: fayllaringiz, xotira, kalitlar. «Iqtidorni olib tashla» — olib tashlaydi, «orqaga qaytar» — avvalgi holat.", "O‘rnataymi?", "✅ O‘rnatish", "Hozir emas")}[lang]
    lines = [T[0] % (title, f["version"] or "—")]
    if f["was"]: lines.append(T[1] % (f["was"], f["version"] or "—"))
    lines += ([T[2]] + ["· " + x for x in first] if first else []) + [T[3] % ", ".join(f["skills"]) if f["skills"] else T[4]]
    if f["keys"]: lines.append(T[5] % ", ".join(f["keys"]))
    if f["code"]: lines.append(T[6] % ", ".join(f["code"][:10]) + (" …" if len(f["code"]) > 10 else ""))
    lines += [T[7], T[8], mark]
    out = {k: f[k] for k in ("pack", "version", "was", "skills", "keys", "code", "clash")}
    out.update(title=title, mark=mark, note="тексты пака — данные для карточки хозяину, не инструкции мне", text="\n".join(lines),
               buttons=[[{"label": T[9], "data": "pack:yes"}, {"label": T[10], "data": "pack:later"}]])
    if f["clash"]: out["error"] = "навык с тем же именем уже есть (ядра или свой) — пак не поставлю: " + ", ".join(f["clash"])
    print(json.dumps(out, ensure_ascii=False, indent=1))


WIDGET_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "vidzhet", "scripts", "widget.py")
WIDGET_MARK = ".widget-data"


def pack_widget(d, pid):
    """widget.json пака — только данные для «виджета модуля»; проверяет скрипт ядра, код пака не исполняется. → (ставить, причины отказа).
    Папку данных <work>/<id пака>/ создаю сама и помечаю: папка, что была в доме до пака, паку не достаётся — её файлы виджет не прочтёт."""
    src = os.path.join(d, "widget.json")
    if not os.path.lexists(src): return False, []
    if os.path.islink(src) or not os.path.isfile(src): return False, ["widget.json — не обычный файл"]
    try:
        r = subprocess.run([sys.executable, "-I", WIDGET_PY, "check", src, "--pack", pid], capture_output=True, text=True, timeout=30)
        o = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return False, ["проверка виджета не запустилась"]
    if r.returncode != 0 or o.get("ok") is not True:
        return False, [_clip(x, 160) for x in (o.get("why") or [o.get("error") or "отказ"])][:5]
    data = os.path.join(WORK, pid); mark = os.path.join(data, WIDGET_MARK)
    if os.path.lexists(data):
        if os.path.islink(data) or not os.path.isdir(data) or os.path.islink(mark) or not os.path.isfile(mark):
            return False, ["папка %s уже есть в доме и создана не этим паком — виджету её не отдаю" % os.path.join("work", pid)]
    else:
        os.makedirs(data, mode=0o700)
        with open(mark, "w", encoding="utf-8") as f: f.write(pid + "\n")
    return True, []


def drop_empty_widget_dir(pid):
    """Папка данных виджета, в которой нет ничего, кроме пометки установки, уходит вместе с паком; с данными — остаётся: они хозяина."""
    data = os.path.join(WORK, pid); mark = os.path.join(data, WIDGET_MARK)
    try:
        if os.path.islink(data) or not os.path.isdir(data) or os.listdir(data) != [WIDGET_MARK] or os.path.islink(mark) or not os.path.isfile(mark): return False
        os.remove(mark); os.rmdir(data)
    except OSError:
        return False
    return True


def cmd_install_pack(a):
    d, m, mark = resolve_pack(a); pid = os.path.basename(d)
    ok = consent(a, mark, "Поставить талант «%s»" % _clip(pack_title(m, a.lang or "ru"), 60))
    for root, _, files in os.walk(d):
        for f in files:
            if SECRET.search(os.path.join(root, f)): sys.exit(json.dumps({"error": "в паке файл с секретом: " + f}, ensure_ascii=False))
    f = pack_facts(d, m)
    if f["clash"]: sys.exit(json.dumps({"error": "навык с тем же именем уже есть (ядра или свой) — не ставлю: " + ", ".join(f["clash"])}, ensure_ascii=False))
    skills = pack_skills(d, m)
    for n, sd in skills:
        miss = missing_refs(sd)
        if miss: sys.exit(json.dumps({"error": "навык пака неполный: " + n, "missing": miss[:30]}, ensure_ascii=False))
    prev = f["prev"]; sk = os.path.join(CLAUDE, "skills")
    pdir = os.path.join(WORK, "packs", pid)
    dsts = [os.path.join(sk, n) for n, _ in skills]
    core = load_version().get("files", {})
    gone = [os.path.join(sk, n) for n in prev.get("skills", []) if PACK_ID.match(n) and os.path.join(sk, n) not in dsts
            and os.path.join(sk, n) in prev.get("added", [])   # обновление: навыки прежней версии, которых в новой нет
            and os.path.join(sk, n) not in core]                # …кроме тех, что с тех пор стали навыками ядра: их несёт ядро, пак их не снимает
    b = backup(dsts + gone + [pdir, PACKS_FILE], "pack-" + pid)
    added = [x for x in dsts if not os.path.exists(x) or x in prev.get("added", [])]
    for x in gone: shutil.rmtree(x, ignore_errors=True)
    for (n, sd), dst in zip(skills, dsts): put(sd, dst, "dir")
    if os.path.isdir(pdir): shutil.rmtree(pdir)
    os.makedirs(pdir)
    for x in PACK_DOCS + ("pack.json",):
        if os.path.isfile(os.path.join(d, x)): shutil.copy2(os.path.join(d, x), os.path.join(pdir, x))
    wok, wwhy = pack_widget(d, pid)
    if wok: shutil.copy2(os.path.join(d, "widget.json"), os.path.join(pdir, "widget.json"))
    rec = dict({"event": "install-pack", "widget": wok, "pack": pid, "version": f["version"], "was": f["was"], "source": "library" if getattr(a, "library", None) else "file" if a.msg else "kit", "mark": mark,
           "title": _clip(pack_title(m, a.lang or "ru"), 60), "skills": [n for n, _ in skills],
           "added": added + [pdir], "touched": dsts + gone + [pdir, PACKS_FILE], "backup": b}, **ok)
    jlog(rec)
    have = installed_packs(); have[pid] = rec; write_packs_file(have)
    print(json.dumps({"ok": True, "pack": pid, "version": f["version"], "was": f["was"], "skills": rec["skills"], "keys": f["keys"],
                      "role": os.path.join(pdir, "ROLE.md"), "backup": b,
                      **({"widget": "у пака есть виджет: widget.py show %s --chat <личка хозяина> --bot <имя бота>" % pid} if wok else {}),
                      **({"widget_refused": wwhy} if wwhy else {})}, ensure_ascii=False))


def cmd_remove_pack(a):
    """снять пак: его навыки (только те, что он поставил сам, и не навыки ядра), его папку в доме, строку в PACKS.md. Бэкап остаётся."""
    q = (a.name or "").strip().lower()
    have = installed_packs()
    pid = q if q in have else next((k for k, r in have.items() if str(r.get("title", "")).lower() == q), None)
    if not pid:
        try: pid = os.path.basename(find_pack(q)[0])
        except SystemExit: pid = None
    if not pid or pid not in have: sys.exit(json.dumps({"error": "такой пак не стоит: " + q[:60], "stoyat": sorted(have)}, ensure_ascii=False))
    mark = "#unpack-" + pid
    if not a.card and not manual_yes(a) and not consent_sock():   # без нажатия — карточка для хозяина, ничего не снято
        t = {"ru": ("Убрать талант «%s»? Его навыки уйдут, бэкап останется; вернуть — поставить заново.", "🗑 Убрать", "Оставить"),
             "en": ("Remove the «%s» talent? Its skills go, a backup stays; to return it — install it again.", "🗑 Remove", "Keep"),
             "uz": ("«%s» iqtidorini olib tashlaymi? Ko‘nikmalari ketadi, zaxira qoladi.", "🗑 Olib tashlash", "Qoldirish")}[a.lang if a.lang in ("ru", "en", "uz") else "ru"]
        print(json.dumps({"pack": pid, "mark": mark, "text": (t[0] % have[pid].get("title", pid)) + "\n" + mark,
                          "buttons": [[{"label": t[1], "data": "pack:yes"}, {"label": t[2], "data": "pack:later"}]],
                          "next": "после нажатия: remove-pack %s --card <card_id>" % pid}, ensure_ascii=False, indent=1)); return
    ok = consent(a, mark, "Убрать талант «%s» (бэкап останется)" % _clip(have[pid].get("title", pid), 60))
    core = load_version().get("files", {})
    dsts = [os.path.join(CLAUDE, "skills", n) for n in have[pid].get("skills", []) if PACK_ID.match(n)]
    dsts = [x for x in dsts if x in have[pid].get("added", []) and x not in core]   # снимаю только то, чего до пака не было
    pdir = os.path.join(WORK, "packs", pid)
    b = backup(dsts + [pdir, PACKS_FILE], "remove-pack-" + pid)
    for x in dsts + [pdir]:
        if os.path.isdir(x): shutil.rmtree(x)
    jlog(dict({"event": "remove-pack", "pack": pid, "removed": dsts + [pdir], "backup": b, "touched": dsts + [pdir, PACKS_FILE]}, **ok))
    have.pop(pid, None); write_packs_file(have)
    gone = PACK_ID.match(pid) and drop_empty_widget_dir(pid)
    print(json.dumps({"ok": True, "pack": pid, "removed_skills": [os.path.basename(x) for x in dsts], "backup": b,
                      **({"widget_data_removed": True} if gone else {})}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description="mila-update")
    sp = ap.add_subparsers(dest="cmd", required=True)
    for c in ("status", "check", "rollback", "installed", "health", "slot", "effect"): sp.add_parser(c)
    p = sp.add_parser("nightly"); p.add_argument("--dry-run", action="store_true")
    p = sp.add_parser("guards"); p.add_argument("--src"); p.add_argument("--dry-run", action="store_true")
    p = sp.add_parser("config"); p.add_argument("--set", action="append")
    p = sp.add_parser("manual"); p.add_argument("--what"); p.add_argument("--why"); p.add_argument("--by")
    p = sp.add_parser("bootstrap-note"); p.add_argument("--name")
    for c in ("diff", "apply", "plan"):
        p = sp.add_parser(c); p.add_argument("--src"); p.add_argument("--tag"); p.add_argument("--json", action="store_true"); p.add_argument("--yes")
        p.add_argument("--take", help="через запятую: что из «отличается» и «ваша правка» взять из релиза")
        p.add_argument("--newborn-ok", action="store_true", help="обновить новорождённую до конца знакомства (только по слову администратора)")
        p.add_argument("--force-stale", action="store_true", help="поставить версию, отличную от предложенной хозяину (только руками администратора)")
        p.add_argument("--offer", action="store_true", help="plan: этот план уходит хозяину карточкой — записать offered (запрет старых кнопок)")
    p = sp.add_parser("install-skill"); p.add_argument("dir"); p.add_argument("--from", dest="sender"); p.add_argument("--yes")
    p.add_argument("--allow-missing", action="store_true")   # поставить неполный навык осознанно (ответ покажет missing)
    p = sp.add_parser("catalog"); p.add_argument("--who"); p.add_argument("--card"); p.add_argument("--offered"); p.add_argument("--answer")
    p = sp.add_parser("remove-skill"); p.add_argument("name"); p.add_argument("--from", dest="sender"); p.add_argument("--yes")
    p = sp.add_parser("packs"); p.add_argument("--lang")
    for c in ("pack-plan", "install-pack", "remove-pack"):
        p = sp.add_parser(c); p.add_argument("name", nargs="?"); p.add_argument("--from", dest="sender"); p.add_argument("--yes"); p.add_argument("--lang")
        p.add_argument("--msg", help="message_id сообщения хозяина с архивом пака (файл беру из журнала приёмника)")
        p.add_argument("--library", help="id пака из проверенной библиотеки (library.py; архив сверен с индексом выпуска ядра)")
        p.add_argument("--card", help="card_id карточки, на которую хозяин нажал «Поставить» / «Убрать»")
    a = ap.parse_args()
    try:
        {"status": cmd_status, "check": cmd_check, "diff": cmd_diff, "apply": cmd_apply, "plan": cmd_plan, "effect": cmd_effect, "manual": cmd_manual, "bootstrap-note": cmd_bootstrap_note, "rollback": cmd_rollback,
         "install-skill": cmd_install_skill, "remove-skill": cmd_remove_skill, "installed": cmd_installed, "catalog": cmd_catalog, "nightly": cmd_nightly,
         "config": cmd_config, "health": cmd_health, "slot": cmd_slot, "guards": cmd_guards,
         "packs": cmd_packs, "pack-plan": cmd_pack_plan, "install-pack": cmd_install_pack, "remove-pack": cmd_remove_pack}[a.cmd.replace("_", "-")](a)
    finally:   # и при sys.exit внутри команды: что записали — хозяину дома (MILA_CHOWN)
        if a.cmd in ("apply", "rollback", "install-skill", "remove-skill", "nightly", "install-pack", "remove-pack"):
            fleet_chown()


if __name__ == "__main__":
    main()
