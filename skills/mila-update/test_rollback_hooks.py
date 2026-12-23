#!/usr/bin/env python3
"""Откат снимает подключения сторожей, чьи файлы он убрал; остальное в settings.json не трогает.
Хук без файла завершается кодом 2 — его инструмент был бы запрещён всегда."""
import importlib.util, json, os, shutil, stat, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.realpath(__file__)); REPO = os.path.dirname(os.path.dirname(HERE))
UPD = os.environ.get("UPD_PY") or os.path.join(HERE, "update.py")
T = os.path.realpath(tempfile.mkdtemp()); H = os.path.join(T, "home"); C = os.path.join(H, ".claude"); S = os.path.join(C, "settings.json")
n = ok = 0


def chk(name, cond):
    global n, ok
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name)


def cmd(f, pre="python3 $HOME/.claude/hooks/"): return {"type": "command", "command": pre + f}


def main():
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "TMPDIR")}
    env.update(HOME=H, CLAUDE_CONFIG_DIR=C, MILA_WORK=os.path.join(H, "work"), MILA_CC_VERSION="2.1.310", PYTHONDONTWRITEBYTECODE="1")
    os.makedirs(os.path.join(C, "hooks")); os.makedirs(env["MILA_WORK"])
    open(os.path.join(env["MILA_WORK"], "USER.md"), "w").write("знакомство: пройдено\n")
    rel = os.path.join(T, "rel"); shutil.copytree(REPO, rel, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    open(os.path.join(C, "hooks", "my-own.py"), "w").write("print()\n")
    # у хозяина: свой хук с файлом, свой хук без файла (его дело, не наше) и старый сторож отправки
    shutil.copy(os.path.join(REPO, "templates/home/.claude/hooks/send-guard.py"), os.path.join(C, "hooks/send-guard.py"))
    open(os.path.join(C, "hooks/send-guard.py"), "a").write("# версия дома\n")
    json.dump({"env": {"X": "1"}, "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [cmd("my-own.py"), cmd("davno-net.py")]}, {"matcher": "x__reply", "hooks": [cmd("send-guard.py")]}]}}, open(S, "w"))
    os.chmod(S, 0o640)
    run = lambda *a: subprocess.run([sys.executable, "-B", UPD, *a], env=env, capture_output=True, text=True, cwd=H)
    shutil.copy(os.path.join(REPO, "templates/home/.claude/hooks/hod-stream.py"), os.path.join(C, "hooks/hod-stream.py"))   # файл у хозяина есть, подключения нет
    shutil.copy(os.path.join(REPO, "templates/home/.claude/hooks/secret-guard.py"), os.path.join(C, "hooks/secret-guard.py"))
    do = open(S).read(); r = run("apply", "--src", rel, "--yes", "тест: откат")
    chk("обновление прошло", r.returncode == 0)
    w = open(S).read()
    chk("контроль: обновление поставило и подключило cron-guard.py", "cron-guard.py" in w and os.path.exists(os.path.join(C, "hooks/cron-guard.py")))
    mode = stat.S_IMODE(os.stat(S).st_mode); r = run("rollback"); d = json.load(open(S)); w = json.dumps(d, ensure_ascii=False)
    chk("откат прошёл и назвал снятых", r.returncode == 0 and "cron-guard.py" in json.loads(r.stdout).get("otklyucheno", []))
    chk("файла cron-guard.py нет и подключения нет", not os.path.exists(os.path.join(C, "hooks/cron-guard.py")) and "cron-guard.py" not in w)
    spec = importlib.util.spec_from_file_location("upd", UPD); os.environ.update(env); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    bez = sorted({os.path.basename(p) for l in d["hooks"].values() for g in l for h in g["hooks"] for p in m.hook_paths(h["command"]) if p.startswith(C + "/hooks/") and not os.path.exists(p)})
    chk("без файла остался только давний хук хозяина", bez == ["davno-net.py"])
    must = {os.path.basename(g["file"]) for g in json.load(open(os.path.join(REPO, "release.json")))["guards"] if g["key"] in m.required_guards(REPO)}
    names = lambda c: {(ev, h["command"].split("hooks/")[-1].split(";")[0].split()[0].strip('"')) for ev, l in c["hooks"].items() for g in l for h in g["hooks"]}
    lish = {f for _e, f in names(d) - names(json.loads(do))}
    chk("файл был, подключения не было (hod-stream.py) — подключение снято, файл хозяина цел", "hod-stream.py" not in w and os.path.exists(os.path.join(C, "hooks/hod-stream.py")))
    chk("подключено как до обновления; сверх того — только обязательные сторожа с файлом на месте", lish == {"secret-guard.py"} and lish <= must)
    chk("свои хуки хозяина на месте и первыми", [h["command"].rsplit("/", 1)[-1] for h in d["hooks"]["PreToolUse"][0]["hooks"]] == ["my-own.py", "davno-net.py"])
    chk("сторож из бэкапа вернулся и подключён", "send-guard.py" in w and open(os.path.join(C, "hooks/send-guard.py")).read().endswith("# версия дома\n"))
    chk("пустых групп и событий не осталось", all(l and all(g["hooks"] for g in l) for l in d["hooks"].values()))
    chk("режим settings.json прежний, прочие ключи целы", stat.S_IMODE(os.stat(S).st_mode) == mode and d["env"] == {"X": "1"})
    # точечно: общая группа, разные записи пути, чужой одноимённый файл, негодный settings.json
    hk = os.path.join(C, "hooks", "novyj.py")
    forms = [cmd("novyj.py"), cmd("novyj.py", "python3 ${HOME}/.claude/hooks/"), cmd("novyj.py", "python3 ~/.claude/hooks/"), cmd("novyj.py", 'python3 "' + C + '/hooks/') | {"command": 'python3 "%s" --strict' % hk}]
    alien = cmd("novyj.py", "python3 /opt/chuzhoe/hooks/"); own = cmd("my-own.py")
    json.dump({"hooks": {"Stop": [{"hooks": forms + [own, alien]}], "PreCompact": [{"hooks": forms[:1]}]}}, open(S, "w")); os.chmod(S, 0o640)
    got = m.unwire_hooks([hk]); d = json.load(open(S))
    chk("четыре записи одного пути сняты, соседи по группе целы", got == ["novyj.py"] and d["hooks"] == {"Stop": [{"hooks": [own, alien]}]})
    chk("режим 640 после записи прежний", stat.S_IMODE(os.stat(S).st_mode) == 0o640)
    json.dump({"hooks": {"Stop": [{"hooks": [forms[0]]}]}}, open(S, "w")); a = open(S).read()
    chk("файл не из этого обновления — не трогаю", m.unwire_hooks([os.path.join(C, "hooks", "drugoj.py")]) == [] and open(S).read() == a)
    k = forms[0]["command"]; zap = lambda **q: [dict({"event": "Stop", "command": k, "file": "novyj.py"}, **q)]
    chk("другое событие или другая команда — это уже хозяин, не трогаю", m.unwire_hooks([], zap(event="PreToolUse")) == [] and m.unwire_hooks([], zap(command=k + " --moj")) == [] and open(S).read() == a)
    chk("обязательный сторож и негодный журнал — не трогаю и не падаю", all(m.unwire_hooks([], x) == [] for x in (zap(required=True), None, "x", ["x", 1, {}], [{"event": 1, "command": []}], zap(command=""))) and open(S).read() == a)
    open(hk, "w").write("\n")
    chk("файл на месте — подключение остаётся", m.unwire_hooks([hk]) == [] and open(S).read() == a)
    chk("подключённое обновлением снимаю и при живом файле", m.unwire_hooks([], zap()) == ["novyj.py"] and json.load(open(S))["hooks"] == {})
    os.remove(hk); open(S, "w").write("{криво")
    chk("кривой settings.json не чиню и не падаю", m.unwire_hooks([hk]) == [] and open(S).read() == "{криво")
    os.remove(S); real = os.path.join(T, "real.json"); open(real, "w").write(a); os.symlink(real, S)
    chk("settings.json-ссылку не трогаю", m.unwire_hooks([hk]) == [] and os.path.islink(S) and open(real).read() == a)


try:
    main()
except Exception as e:
    chk("тест дошёл до конца (%s: %s)" % (type(e).__name__, e), False)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
