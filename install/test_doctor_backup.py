#!/usr/bin/env python3
"""doctor: the Backup row — no copies: yellow with «mila backup run»; a fresh copy and no rehearsal mark: yellow «never rehearsed»;
a fresh copy and a fresh green mark: green; a red mark: bad; a stale copy or a stale rehearsal: yellow; the Scheduler hint appears
only when no enabled job mentions «backup run/verify». A temp home, archives are empty files (the row looks at names, ages and the mark,
not inside). Run: python3 test_doctor_backup.py"""
import json, os, shutil, subprocess, sys, tempfile, time
H = os.path.dirname(os.path.abspath(__file__)); T = tempfile.mkdtemp(prefix="doctor-backup-"); ok = n = 0
def check(name, c, x=""):
    global ok, n; n += 1; ok += bool(c); print(("✅ " if c else "❌ ") + name + ("" if c else "  ← " + str(x)[:300]))
HOME = os.path.join(T, "ivan"); WORK = os.path.join(HOME, "work"); OUT = os.path.join(HOME, "mila-backups")
os.makedirs(os.path.join(WORK, "schedule")); os.makedirs(os.path.join(T, "state"))
ENV = {k: v for k, v in os.environ.items() if k not in ("MILA_LANG", "LANG", "LC_ALL", "OWNER_JSON", "MILA_BACKUP_OUT", "MILA_PLATFORM")}
ENV.update(HOME=HOME, MILA_WORK=WORK, TELEGRAM_STATE_DIR=os.path.join(T, "state"), OWNER_JSON=os.path.join(T, "owner.json"), MILA_LANG="en", PYTHONDONTWRITEBYTECODE="1")
def row(**env):
    r = subprocess.run([sys.executable, os.path.join(H, "doctor.py"), "--json"], capture_output=True, text=True, env=dict(ENV, **env), timeout=60)
    rows = [x for x in json.loads(r.stdout)["rows"] if x["name"] in ("Backup", "Копия")]
    return rows[0] if len(rows) == 1 else {"level": "?", "detail": str(rows)[:200], "fix": ""}
def archive(age_h=1, name="mila-ivan-20261206-031500.tar.gz"):
    os.makedirs(OUT, exist_ok=True); p = os.path.join(OUT, name); open(p, "wb").close(); t = time.time() - age_h * 3600; os.utime(p, (t, t)); return p
def mark(verdict="green", age_h=1, line="🟢 копия x: восстановится — файлов 9, по описи 9 из 9", archive="mila-ivan-20261206-031500.tar.gz"):
    t = time.localtime(time.time() - age_h * 3600)
    json.dump({"t": time.strftime("%Y-%m-%dT%H:%M:%S", t) + "+05:00", "verdict": verdict, "archive": archive, "line": line}, open(os.path.join(OUT, ".last-verify.json"), "w"))
def jobs(*js): json.dump({"jobs": list(js)}, open(os.path.join(WORK, "schedule", "jobs.json"), "w"))
try:
    r = row(); check("копий нет — жёлтая, «mila backup run», подсказка про ночную копию", r["level"] == "warn" and "no copies" in r["detail"] and "mila backup run" in r["fix"] and "No nightly backup" in r["fix"], r)
    archive(); r = row(); check("свежая копия без отметки — жёлтая «never rehearsed», «mila backup verify»", r["level"] == "warn" and "never rehearsed" in r["detail"] and "mila backup verify" in r["fix"], r)
    mark(); r = row(); check("свежая копия и свежая зелёная репетиция — зелёная «would restore», подсказка про ночную копию (ни таймера, ни задачи)", r["level"] == "ok" and "would restore" in r["detail"] and "No nightly backup" in r["fix"], r)
    check("в строке — сколько копий и сколько занимают", "1 copies, taking" in r["detail"], r["detail"])
    jobs({"id": "noch", "cron": "0 3 * * *", "text": "Ночью: mila backup run, затем mila backup verify", "enabled": True}); r = row()
    check("задача про копию в Планировщике — подсказки нет, строка чистая", r["level"] == "ok" and r["fix"] == "", r)
    jobs({"id": "noch", "cron": "0 3 * * *", "text": "mila backup run", "enabled": False}); r = row(); check("задача на паузе не считается — подсказка снова есть", "No nightly backup" in r["fix"], r)
    jobs({"id": "utro", "cron": "0 9 * * *", "text": "план дня", "enabled": True}); r = row(); check("чужая задача без слова backup — подсказка есть", "No nightly backup" in r["fix"], r)
    # The doctor asks the machine's own service manager: systemd --user on Linux, launchd on macOS — the stand-ins cover both,
    # so the check means the same on a Linux runner and on a Mac (CI runs this on both).
    FB = os.path.join(T, "fakebin"); os.makedirs(FB, exist_ok=True)
    def stubs(on):
        open(os.path.join(FB, "systemctl"), "w").write('#!/bin/sh\ncase "$*" in *"is-enabled mila-backup.timer"*) echo enabled; exit 0;; esac\nexit 1\n' if on else '#!/bin/sh\nexit 1\n')
        open(os.path.join(FB, "launchctl"), "w").write('#!/bin/sh\ncase "$*" in *"list com.milagpt.backup"*) echo "{ }"; exit 0;; esac\nexit 1\n' if on else '#!/bin/sh\nexit 1\n')
        os.chmod(os.path.join(FB, "systemctl"), 0o755); os.chmod(os.path.join(FB, "launchctl"), 0o755)
    stubs(True); r = row(PATH=FB + os.pathsep + os.environ.get("PATH", "")); check("ночной таймер включён (подставные systemctl и launchctl) — подсказки нет без задачи в Планировщике", r["level"] == "ok" and r["fix"] == "", r)
    stubs(False); r = row(PATH=FB + os.pathsep + os.environ.get("PATH", "")); check("таймер не включён — подсказка снова", "No nightly backup" in r["fix"], r)
    # as on macOS, whatever the runner: MILA_PLATFORM=darwin makes the doctor take the launchd branch
    stubs(True); r = row(PATH=FB + os.pathsep + os.environ.get("PATH", ""), MILA_PLATFORM="darwin"); check("как на macOS (launchd): подставной launchctl видит com.milagpt.backup — подсказки нет", r["level"] == "ok" and r["fix"] == "", r)
    stubs(False); r = row(PATH=FB + os.pathsep + os.environ.get("PATH", ""), MILA_PLATFORM="darwin"); check("как на macOS: службы нет — подсказка есть", "No nightly backup" in r["fix"], r)
    open(os.path.join(FB, "systemctl"), "w").write('#!/bin/sh\ncase "$*" in *"is-enabled mila-backup.timer"*) exit 0;; esac\nexit 1\n'); os.chmod(os.path.join(FB, "systemctl"), 0o755)
    r = row(PATH=FB + os.pathsep + os.environ.get("PATH", ""), MILA_PLATFORM="darwin"); check("как на macOS systemctl не спрашивается: включённый «systemd» без launchd — подсказка есть", "No nightly backup" in r["fix"], r)
    mark("yellow", line="🟡 копия x: зашифрована — содержимое здесь не проверить"); r = row(); check("жёлтая репетиция — зелёная строка с оговоркой", r["level"] == "ok" and "caveat" in r["detail"], r)
    mark("red", line="🔴 копия x: не восстановится целиком — отказов 2"); r = row(); check("красная репетиция — bad, строка вердикта и что делать", r["level"] == "bad" and "red:" in r["detail"] and "отказов 2" in r["detail"] and "would not restore" in r["fix"], r)
    mark("green", age_h=60); r = row(); check("репетиция старше 48 ч — жёлтая «older than two days»", r["level"] == "warn" and "older than two days" in r["detail"], r)
    mark("green", age_h=1); archive(age_h=0.1, name="mila-ivan-20261207-031500.tar.gz"); r = row()
    check("новая копия после репетиции по старой — жёлтая «not rehearsed yet», названы обе", r["level"] == "warn" and "was not rehearsed yet" in r["detail"] and "mila-ivan-20261207-031500.tar.gz" in r["detail"] and "of mila-ivan-20261206-031500.tar.gz" in r["detail"], r)
    os.remove(os.path.join(OUT, "mila-ivan-20261207-031500.tar.gz"))
    archive(age_h=60); mark("green", age_h=1); r = row(); check("копия старше 48 ч — жёлтая с возрастом, важнее свежей репетиции", r["level"] == "warn" and "60 h old" in r["detail"] and "nightly" in r["fix"], r)
    archive(age_h=1); mark("green", age_h=1); r = row(MILA_LANG="ru"); check("по-русски — «Копия», «восстановилась бы»", r["name"] == "Копия" and "восстановилась бы" in r["detail"], r)
    # the weekly full rehearsal (a real write): its own mark; older than 8 days — bad, whatever the nightly probe says
    FM = os.path.join(OUT, ".last-full-verify.json")
    def full(age_days, raw=None):
        t = time.localtime(time.time() - age_days * 86400)
        open(FM, "w").write(raw if raw is not None else json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S", t) + "+05:00", "verdict": "green", "archive": "mila-ivan-20261206-031500.tar.gz"}))
    r = row(); check("полной репетиции ещё не было — строка зелёная, с пометкой «no full rehearsal … yet»", r["level"] == "ok" and "would restore" in r["detail"] and "no full rehearsal (with a real write) yet" in r["detail"], r)
    # no full rehearsal yet: the nightly job decides — set up with --write-on → wait for Sunday (green); an old job without it → yellow
    UNIT = os.path.join(HOME, ".config", "systemd", "user", "mila-backup.service"); PLIST = os.path.join(HOME, "Library", "LaunchAgents", "com.milagpt.backup.plist")
    def unit(cmd, path=UNIT, wrap="[Service]\nType=oneshot\nExecStart=/bin/sh -c '%s'\n"):
        os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(wrap % cmd)
    OLD = "/usr/bin/python3 /home/ivan/.claude/hooks/backup.py run && /usr/bin/python3 /home/ivan/.claude/hooks/backup.py verify"
    unit(OLD + " --write-on 7"); r = row(MILA_PLATFORM="linux")
    check("полной ещё не было, ночная задача с --write-on 7 — зелёная с пометкой «yet»", r["level"] == "ok" and "yet" in r["detail"], r)
    unit(OLD); r = row(MILA_PLATFORM="linux")
    check("полной ещё не было, ночная задача старая (без --write-on) — жёлтая «not set up», что сделать: install.sh", r["level"] == "warn" and "full rehearsal (with a real write) is not set up" in r["detail"] and "install/install.sh" in r["fix"] and "would restore" not in r["detail"], r)
    r = row(MILA_PLATFORM="linux", MILA_LANG="ru"); check("по-русски — «полная репетиция (с записью) не настроена»", r["level"] == "warn" and "полная репетиция (с записью) не настроена" in r["detail"], r)
    unit(OLD.replace("backup.py run", "backup.py run --to /mnt/x --write-on 7")); r = row(MILA_PLATFORM="linux")
    check("--write-on не у verify, а у чужой части команды — не считается: жёлтая", r["level"] == "warn", r)
    unit(OLD + " --write"); r = row(MILA_PLATFORM="linux"); check("задача с verify --write (каждую ночь) — тоже настроена: зелёная", r["level"] == "ok", r)
    unit(OLD + " --write-on 9"); r = row(MILA_PLATFORM="linux"); check("--write-on с днём вне 1–7 — не настроена: жёлтая", r["level"] == "warn", r)
    unit(OLD); r = row(MILA_PLATFORM="darwin"); check("как на macOS служба systemd не читается: plist нет — сказать нечего, зелёная с пометкой", r["level"] == "ok" and "yet" in r["detail"], r)
    PL = "<plist><dict><key>ProgramArguments</key><array><string>/bin/sh</string><string>-c</string><string>%s</string></array></dict></plist>"
    unit(OLD.replace("&&", "&amp;&amp;"), PLIST, PL); r = row(MILA_PLATFORM="darwin"); check("как на macOS: старый plist — жёлтая", r["level"] == "warn" and "not set up" in r["detail"], r)
    unit(OLD.replace("&&", "&amp;&amp;") + " --write-on 7", PLIST, PL); r = row(MILA_PLATFORM="darwin"); check("как на macOS: plist с --write-on 7 — зелёная с пометкой", r["level"] == "ok" and "yet" in r["detail"], r)
    # a plist whose command is split into separate arguments must read the same as the one-line form install.sh writes
    PLS = "<plist><dict><key>ProgramArguments</key><array>%s</array></dict></plist>"
    args = lambda *xs: "".join("<string>%s</string>\n" % x for x in xs)
    unit(args("/usr/bin/python3", "/Users/ivan/.claude/hooks/backup.py", "verify", "--write-on", "7"), PLIST, PLS); r = row(MILA_PLATFORM="darwin")
    check("как на macOS: plist разбит на аргументы, verify --write-on 7 — зелёная с пометкой (не жёлтая зря)", r["level"] == "ok" and "yet" in r["detail"], r)
    unit(args("/usr/bin/python3", "/Users/ivan/.claude/hooks/backup.py", "verify"), PLIST, PLS); r = row(MILA_PLATFORM="darwin")
    check("как на macOS: plist разбит на аргументы, verify без полной — жёлтая", r["level"] == "warn" and "not set up" in r["detail"], r)
    unit(args("/bin/sh", "-c", "/usr/bin/python3 /Users/ivan/.claude/hooks/backup.py run &amp;&amp; /usr/bin/python3 /Users/ivan/.claude/hooks/backup.py verify --write-on 7") + "<key>StandardOutPath</key><string>/Users/ivan/.claude/backup.log</string>", PLIST, PLS); r = row(MILA_PLATFORM="darwin")
    check("как на macOS: plist вида install.sh (одна строка, &amp;amp;, журнал следом) — зелёная с пометкой", r["level"] == "ok" and "yet" in r["detail"], r)
    unit(args("/bin/sh", "-c", "/usr/bin/python3 /Users/ivan/.claude/hooks/backup.py run --write-on 7 &amp;&amp; /usr/bin/python3 /Users/ivan/.claude/hooks/backup.py verify"), PLIST, PLS); r = row(MILA_PLATFORM="darwin")
    check("как на macOS: --write-on у run, а не у verify — жёлтая", r["level"] == "warn", r)
    unit("/usr/bin/python3 /home/ivan/.claude/hooks/backup.py verify && /usr/bin/python3 /home/ivan/.claude/hooks/backup.py run --write-on 7"); r = row(MILA_PLATFORM="linux")
    check("--write-on у следующей команды после verify (через &&) — не считается: жёлтая", r["level"] == "warn", r)
    unit(OLD); full(1); r = row(MILA_PLATFORM="linux"); check("полная была недавно — зелёная и при старой задаче (отметка важнее файла задачи)", r["level"] == "ok" and "not set up" not in r["detail"], r)
    full(30); r = row(MILA_PLATFORM="linux"); check("полной не было 30 суток — красная и при старой задаче", r["level"] == "bad" and "for 30 days" in r["detail"], r)
    os.remove(FM); os.remove(UNIT); os.remove(PLIST); r = row(MILA_PLATFORM="linux"); check("файла ночной задачи нет — как раньше: зелёная с пометкой", r["level"] == "ok" and "yet" in r["detail"], r)
    full(7.9); r = row(); check("полная репетиция 7,9 суток назад — зелёная, пометки нет", r["level"] == "ok" and "full rehearsal" not in r["detail"], r)
    full(8.1); r = row(); check("полная репетиция 8,1 суток назад — bad «no full rehearsal … for 8 days», что делать: verify --write", r["level"] == "bad" and "no full rehearsal (with a real write) for 8 days" in r["detail"] and "mila backup verify --write" in r["fix"], r)
    full(30); r = row(); check("30 суток — bad с числом суток и датой последней", r["level"] == "bad" and "for 30 days" in r["detail"] and time.strftime("%d.%m", time.localtime(time.time() - 30 * 86400)) in r["detail"], r)
    full(-2); r = row(); check("дата полной репетиции из будущего — bad, не зелёная", r["level"] == "bad" and "no full rehearsal" in r["detail"], r)
    full(30); r = row(MILA_LANG="ru"); check("по-русски — «полной репетиции (с записью) не было 30 сут.»", r["level"] == "bad" and "полной репетиции (с записью) не было 30 сут." in r["detail"], r)
    mark("red", line="🔴 копия x: не восстановится целиком — отказов 2"); r = row(); check("красная ночная репетиция важнее давней полной", r["level"] == "bad" and "red:" in r["detail"] and "full rehearsal" not in r["detail"], r)
    mark("green", age_h=1); full(0, raw="{broken"); r = row(); check("битая отметка полной — как «ещё не было», зелёная, без падения", r["level"] == "ok" and "yet" in r["detail"], r)
    full(0, raw='{"t": 5}'); r = row(); check("отметка полной с не-датой — как «ещё не было», без падения", r["level"] == "ok" and "yet" in r["detail"], r)
    os.remove(FM)
    open(os.path.join(OUT, ".last-verify.json"), "w").write("{broken"); r = row(); check("битая отметка — как «не репетировалось», без падения", r["level"] == "warn" and "never rehearsed" in r["detail"], r)
    shutil.rmtree(OUT); far = os.path.join(T, "far"); os.makedirs(far); open(os.path.join(far, "mila-x.tar.gz.cms"), "wb").close()
    check("контроль: папки по умолчанию нет — «no copies»", "no copies" in row()["detail"])
    r = row(MILA_BACKUP_OUT=far); check("MILA_BACKUP_OUT указывает на другую папку — доктор смотрит туда (копия есть, репетиции нет)", r["level"] == "warn" and "never rehearsed" in r["detail"], r)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
