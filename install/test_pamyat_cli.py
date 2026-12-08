#!/usr/bin/env python3
"""mila memory — команда дома над журналом памяти (этап 1, без сети): status до журнала, scan делает карточки событиями, project
кладёт чужие правки в файлы, forget стирает везде, vis меняет видимость, sync через узел-папку между двумя устройствами
(две временные папки, данные выдуманные); пути — из окружения, журнал и состояние 600. Usage: python3 test_pamyat_cli.py"""
import atexit, json, os, shutil, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); T = tempfile.mkdtemp(prefix="pcli-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:300]))
def dev(name):
    home = os.path.join(T, name); mem = os.path.join(home, "memory"); os.makedirs(mem)
    env = {k: v for k, v in os.environ.items() if not k.startswith("MILA_")}
    env.update(HOME=home, MILA_DEVICE_ID=name, MILA_PAMYAT_DIR=os.path.join(home, "pamyat"), MILA_MEMORY_DIR=mem, MILA_PAMYAT_HUB=os.path.join(T, "uzel"))
    return home, mem, env
def run(env, *a):
    r = subprocess.run([sys.executable, os.path.join(H, "pamyat_zhurnal.py")] + list(a), capture_output=True, text=True, env=env, preexec_fn=lambda: os.umask(0o022))
    try: return r.returncode, json.loads(r.stdout), r.stderr
    except ValueError: return r.returncode, r.stdout, r.stderr
HEAD = "---\nsource: owner\n---\n"      # схема v2: у каждой карточки источник в шапке
def put(mem, rel, text, head=HEAD):
    p = os.path.join(mem, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(head + text)
hA, mA, eA = dev("server"); hB, mB, eB = dev("macmini")
rc, s, err = run(eA, "status")
check("status до журнала: устройство, память, событий 0, видимость по умолчанию personal", rc == 0 and s["device"] == "server" and s["events"] == 0 and s["default_vis"] == "personal" and s["memory"] == mA, (rc, s, err))
put(mA, "klient-x.md", "клиент X — встреча в четверг\n"); put(mA, "zametka.md", "только для этого устройства\n")
rc, s, _ = run(eA, "scan"); check("scan: две карточки стали событиями", rc == 0 and s["new_events"] == 2 and sorted(s["keys"]) == ["klient-x.md", "zametka.md"], s)
rc, s, _ = run(eA, "vis", "zametka.md", "local-only"); check("vis: карточка помечена local-only", rc == 0 and s["vis"] == "local-only", s)
rc, s, _ = run(eA, "status"); check("status после scan: событий ≥2, карточек 2, не отправлено ≥1", s["events"] >= 2 and s["cards"] == 2 and s["unsent"] >= 1, s)
rc, s, _ = run(eA, "sync"); check("sync сервера с узлом-папкой: отправлено ≥1", rc == 0 and s["sync"]["sent"] >= 1, s)
rc, s, _ = run(eB, "sync"); check("sync Мака: получена карточка клиента, local-only не пришла", rc == 0 and s["sync"]["received"] >= 1 and os.path.exists(os.path.join(mB, "klient-x.md")) and not os.path.exists(os.path.join(mB, "zametka.md")), (s, os.listdir(mB)))
check("файл на Маке — тот же текст", open(os.path.join(mB, "klient-x.md"), encoding="utf-8").read() == HEAD + "клиент X — встреча в четверг\n")
put(mB, "klient-x.md", "клиент X — встреча перенесена на пятницу\n"); run(eB, "sync"); rc, s, _ = run(eA, "sync")
check("правка на Маке → после sync сервера файл обновлён", open(os.path.join(mA, "klient-x.md"), encoding="utf-8").read().endswith("пятницу\n"), s)
rc, s, _ = run(eA, "forget", "klient-x.md"); check("forget: событие создано, файл на сервере стёрт", rc == 0 and s["event"] and not os.path.exists(os.path.join(mA, "klient-x.md")), s)
run(eA, "sync"); run(eB, "sync"); check("после обмена карточка стёрта и на Маке", not os.path.exists(os.path.join(mB, "klient-x.md")), os.listdir(mB))
# секрет в карточке с видимостью team — не уходит: карточка становится local-only, status называет; на втором устройстве её нет
fake = "sk-" + "ant-" + "a" * 40                                    # собирается во время теста: в файле теста похожей на ключ строки нет
put(mA, "komanda/dostup.md", "ключ сервиса для команды: " + fake + "\n"); run(eA, "scan"); run(eA, "vis", "komanda/dostup.md", "team")
rc, s, _ = run(eA, "sync"); rc2, s2, _ = run(eA, "status")
check("секрет: событие не отдано, карточка переведена в local-only, status: held 1 и строка «не отдано: 1 (секрет)»", s["sync"]["sent"] == 0 and s2["held"] == 1 and "не отдано: 1 (секрет)" in s2.get("held_note", "") and "komanda/dostup.md (api-key)" in s2["held_note"], (s, s2))
run(eB, "sync"); check("на втором устройстве карточки с секретом нет", not os.path.exists(os.path.join(mB, "komanda", "dostup.md")), os.listdir(mB))
stA = json.load(open(os.path.join(hA, "pamyat", "state.json"))); jA = [json.loads(l) for l in open(os.path.join(hA, "pamyat", "journal.jsonl"))]
check("карточка с секретом переведена в local-only — и в состоянии, и у её события (следующая версия тоже не уйдёт)", stA["vis"].get("komanda/dostup.md") == "local-only" and all(e["vis"] == "local-only" for e in jA if e["key"] == "komanda/dostup.md"), (stA.get("vis"), [e["vis"] for e in jA if e["key"] == "komanda/dostup.md"]))
put(mA, "komanda/reglament.md", "регламент команды: отчёт по пятницам\n"); run(eA, "scan"); run(eA, "vis", "komanda/reglament.md", "team"); rc, s, _ = run(eA, "sync")
check("обычная team-карточка рядом — уходит (сторож не глушит всё подряд)", s["sync"]["sent"] >= 1, s)
rc, s, _ = run(eA, "project"); check("project без изменений — код 0, счёт есть", rc == 0 and "projected" in s, s)
rc, out, err = run(eA, "forget"); check("forget без карточки — код 2 и подсказка", rc == 2 and "forget" in err, (rc, err))
rc, out, err = run(eA, "vis", "x.md", "secret"); check("vis с неизвестной видимостью — код 2", rc == 2, (rc, err))
e2 = dict(eA); e2.pop("MILA_PAMYAT_HUB"); rc, out, err = run(e2, "sync"); check("sync без узла — код 2, «сеть — этап 2»", rc == 2 and "этап 2" in err, (rc, err))
j = os.path.join(hA, "pamyat", "journal.jsonl"); check("журнал и состояние — 600", oct(os.stat(j).st_mode & 0o777) == "0o600" and oct(os.stat(os.path.join(hA, "pamyat", "state.json")).st_mode & 0o777) == "0o600")
e3 = dict(eA); e3.pop("MILA_MEMORY_DIR"); e3.pop("MILA_PAMYAT_DIR"); e3["CLAUDE_CONFIG_DIR"] = os.path.join(hA, ".claude"); e3["MILA_WORK"] = os.path.join(hA, "work"); os.makedirs(os.path.join(hA, "work"))
rc, s, _ = run(e3, "status"); check("без переменных: память — ~/.claude/projects/<-work->/memory, журнал — ~/.local/state/mila/pamyat/<устройство>", rc == 0 and s["memory"].endswith(os.path.join("projects", os.path.realpath(os.path.join(hA, "work")).replace("/", "-"), "memory")) and s["journal"].startswith(os.path.join(hA, ".local", "state", "mila", "pamyat", "server")), s)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
