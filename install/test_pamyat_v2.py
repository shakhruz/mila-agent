#!/usr/bin/env python3
"""«Единая память», этап 2, шаг 1 — схема событий v2. Три правила:
1) источник обязателен — поле source: в шапке карточки, вид проверяется кодом; без источника карточка остаётся файлом;
2) правка факта = новое событие со ссылкой supersedes; старое устаревает, но не удаляется;
3) противоречие — обе версии хранятся с датами и видны в самом файле, сводка его называет.
Данные выдуманные. Usage: python3 test_pamyat_v2.py"""
import atexit, json, os, shutil, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import pamyat_zhurnal as P
T = tempfile.mkdtemp(prefix="epam2-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:500]))
clock = [1_000_000.0]
def now():
    clock[0] += 60; return clock[0]
def dev(name, sub="", vis="personal"):
    d = os.path.join(T, sub, name); os.makedirs(os.path.join(d, "memory")); return P.Device(os.path.join(d, "j"), os.path.join(d, "memory"), name, vis, now)
def card(text, source="owner", extra=""):
    return "---\n%ssource: %s\n---\n%s" % (extra, source, text)
def put(d, key, text):
    p = os.path.join(d.mem, key); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(text)
def raw(d, key):
    p = os.path.join(d.mem, key); return open(p, encoding="utf-8").read() if os.path.isfile(p) else None
def hubrows(h):
    return [json.loads(l) for l in open(h.jpath, encoding="utf-8")] if os.path.isfile(h.jpath) else []

# ── 1. источник ──────────────────────────────────────────────────────────────────────────────────────────────
ns = P.norm_source
check("1. виды источника: owner и mila — без уточнения и с ним", ns("owner") == "owner" and ns("mila") == "mila" and ns("mila: по переписке") == "mila: по переписке")
check("   document, device, perenos — только с уточнением", ns("document: договор") == "document: договор" and ns("document") is None and ns("device") is None and ns("perenos") is None)
check("   device — только с годным id; perenos — только с датой", ns("device: macmini") == "device: macmini" and ns("device: a b") is None
      and ns("perenos: 2026-12-08") == "perenos: 2026-12-08" and ns("perenos: вчера") is None)
check("   чужой вид, пусто, не строка — не источник", ns("slyshala: x") is None and ns("") is None and ns(None) is None and ns("ownerx") is None and ns("owner : x") is None)
check("   пробелы вокруг убираются, вид — как в списке", ns("  document:   счёт 5  ") == "document: счёт 5" and ns("Owner") is None)
cs = P.card_source
check("   источник читается только из шапки", cs(card("текст")) == "owner" and cs("текст\nsource: owner\n") is None and cs("---\nname: x\n---\nsource: owner\n") is None)
check("   шапка с другими полями; негодный источник — нет", cs(card("т", "document: прайс", "name: x\n")) == "document: прайс" and cs(card("т", "просто так")) is None)

H1 = P.Hub(os.path.join(T, "uzel1")); A = dev("server", "s1"); B = dev("macmini", "s1")
put(A, "bez.md", "карточка без источника\n"); put(A, "plohoj.md", card("негодный вид\n", "kazhetsya"))
put(A, "ivan.md", card("Иван любит короткие отчёты\n", "owner"))
new = A.scan()
check("   без источника карточка событием не становится", [e["key"] for e in new] == ["ivan.md"], new)
check("   событие — v2 с источником", new and new[0].get("v") == 2 and new[0].get("source") == "owner")
check("   карточки без источника названы в состоянии и остались файлами", A.state()["nosrc"] == ["bez.md", "plohoj.md"] and raw(A, "bez.md") == "карточка без источника\n")
check("   повторный scan их не трогает и событий не плодит", A.scan() == [] and A.state()["nosrc"] == ["bez.md", "plohoj.md"])
A.sync(H1); B.sync(H1)
check("   до другого устройства дошла только карточка с источником", raw(B, "ivan.md") == card("Иван любит короткие отчёты\n") and raw(B, "bez.md") is None and raw(B, "plohoj.md") is None)
check("   на узле у события есть v и source", [(r.get("v"), r.get("source")) for r in hubrows(H1)] == [(2, "owner")], hubrows(H1))
put(A, "bez.md", card("карточка без источника\n", "mila"))
check("   дописали источник в шапку — карточка стала событием и ушла из списка", [e["key"] for e in A.scan()] == ["bez.md"] and A.state()["nosrc"] == ["plohoj.md"])
put(A, "ivan.md", "Иван любит короткие отчёты, шапку стёрли\n")
check("   у карточки стёрли шапку — правка событием не стала, названа без источника", A.scan() == [] and "ivan.md" in A.state()["nosrc"])
put(A, "ivan.md", card("Иван любит короткие отчёты\n", "owner")); A.scan()
check("   вернули прежний текст с шапкой — из списка ушла, лишнего события нет", "ivan.md" not in A.state()["nosrc"] and len([e for e in A.events() if e["key"] == "ivan.md"]) == 1)

base = {"id": "eA1", "ts": 1.0, "device": "server", "vis": "personal", "kind": "card", "key": "x.md", "text": "т"}
check("   узел не принимает событие без источника (v1)", H1.accept("server", [dict(base)]) == [] )
check("   узел не принимает v2 без source и с негодным source", H1.accept("server", [dict(base, v=2)]) == [] and H1.accept("server", [dict(base, v=2, source="kazhetsya")]) == []
      and H1.accept("server", [dict(base, v=2, source=" owner")]) == [])
check("   узел не принимает неизвестную версию схемы", H1.accept("server", [dict(base, v=3, source="owner")]) == [])
check("   неизвестная версия схемы не годится и для своего журнала", P.valid(dict(base, v=3, source="owner")) is False and P.valid(dict(base, v="2", source="owner")) is False
      and P.valid(dict(base, v=2, source="owner")) is True and P.valid(dict(base)) is True)
acc = H1.accept("server", [dict(base, v=2, source="document: прайс")])
check("   контроль: то же событие с источником узел принимает", len(acc) == 1 and acc[0]["source"] == "document: прайс" and isinstance(acc[0]["seq"], int))
check("   устройство не принимает извне событие без источника", B.merge([dict(base, id="eB9", seq=900)]) == 0 and B.merge([dict(base, id="eB8", seq=901, v=2, source="owner")]) == 1)

# ── 2. правка = новое событие; старое устарело, но цело ───────────────────────────────────────────────────────
H2 = P.Hub(os.path.join(T, "uzel2")); A = dev("server", "s2"); B = dev("macmini", "s2")
put(A, "cena.md", card("Цена пакета — 100\n")); A.sync(H2); B.sync(H2)
e1 = [e for e in A.events() if e["key"] == "cena.md"][0]
put(A, "cena.md", card("Цена пакета — 120\n", "document: прайс 08.12")); A.sync(H2); B.sync(H2)
ev = [e for e in A.events() if e["key"] == "cena.md"]; e2 = [e for e in ev if e["id"] != e1["id"]][0]
check("2. правка — новое событие со ссылкой supersedes на прежнее", len(ev) == 2 and e2.get("supersedes") == e1["id"] and "ref" not in e2 and e2["source"] == "document: прайс 08.12")
check("   прежнее событие устарело по ссылке, новое — нет", P.ustarelo(ev) == {e1["id"]})
check("   устаревшее не удалено: текст старой версии цел в журнале и на узле", e1["text"] == card("Цена пакета — 100\n")
      and any(r["id"] == e1["id"] and "100" in r["text"] for r in hubrows(H2)) and any(e["id"] == e1["id"] and "100" in e["text"] for e in B.events()))
check("   в файле на обоих устройствах — новая версия", raw(B, "cena.md") == card("Цена пакета — 120\n", "document: прайс 08.12") == raw(A, "cena.md"))
check("   сводка называет это правкой", any("правка · cena.md" in l for l in B.news(0)), B.news(0))
f = A.forget("cena.md"); A.sync(H2); B.sync(H2)
check("   «забыть» — v2 с источником owner; стирает текст всех версий везде", f["v"] == 2 and f["source"] == "owner" and f["supersedes"] == e2["id"]
      and all(not e["text"] for e in A.events() + B.events() + hubrows(H2) if e["key"] == "cena.md") and raw(B, "cena.md") is None)
try: A.forget("x.md", source="kazhetsya"); bad = False
except AssertionError: bad = True
check("   «забыть» с негодным источником — отказ", bad)

# ── 3. противоречие: обе версии с датами, видны в самом файле, сводка называет ───────────────────────────────
H3 = P.Hub(os.path.join(T, "uzel3")); A = dev("server", "s3"); B = dev("macmini", "s3")
put(A, "vstrecha.md", card("Встреча с Иваном — в четверг\n")); A.sync(H3); B.sync(H3)
put(A, "vstrecha.md", card("Встреча с Иваном — в пятницу\n", "owner")); put(B, "vstrecha.md", card("Встреча с Иваном — в среду\n", "mila: по переписке"))
A.scan(); B.scan()                              # обе правки сделаны без связи
A.sync(H3); B.sync(H3); A.sync(H3)
fa, fb = raw(A, "vstrecha.md"), raw(B, "vstrecha.md")
win = card("Встреча с Иваном — в среду\n", "mila: по переписке")      # поздняя по номеру узла
check("3. в файле на обоих устройствах — одна и та же победившая версия", P.bez_bloka(fa) == win == P.bez_bloka(fb), (fa, fb))
check("   вторая версия видна в самом файле: устройство, дата, источник, текст", P.BLOK_A in fa and "### server · " in fa and "источник: owner" in fa and "в пятницу" in fa
      and "1970-01-12" in fa and fa == fb, fa)
check("   и лежит рядом в _konflikty", os.path.isfile(os.path.join(B.mem, "_konflikty", "vstrecha.server.md")))
check("   обе версии целы в журналах с датами", all(len([e for e in d.events() if e["key"] == "vstrecha.md" and e["text"] and e["ts"]]) == 3 for d in (A, B)))
check("   сводка называет противоречие и оба устройства", any("противоречие · vstrecha.md" in l and "macmini" in l and "server" in l for l in A.news(0)), A.news(0))
check("   список противоречий", A.protivorechiya() == {"vstrecha.md": ["macmini", "server"]} == B.protivorechiya())
na, nb = len(A.events()), len(B.events())
ra, rb = A.sync(H3), B.sync(H3)
check("   блок в файле событием не становится; повторный круг ничего не пишет", len(A.events()) == na and len(B.events()) == nb and ra["written"] == [] and rb["written"] == [] and ra["sent"] == 0, (ra, rb))
put(B, "vstrecha.md", P.bez_bloka(raw(B, "vstrecha.md")))       # человек стёр блок, текст не тронул
B.sync(H3)
check("   стёрли только блок — противоречие не снято, блок вернулся", P.BLOK_A in raw(B, "vstrecha.md") and len(B.events()) == nb)
put(A, "vstrecha.md", card("Встреча с Иваном — в пятницу, подтверждено\n", "owner") + "\n" + fa[fa.index(P.BLOK_A):])   # поправили текст, блок оставили
A.sync(H3); B.sync(H3); A.sync(H3)
check("   поправили текст — противоречие снято: блока нет, файлы равны, рядом пусто", raw(A, "vstrecha.md") == raw(B, "vstrecha.md") == card("Встреча с Иваном — в пятницу, подтверждено\n", "owner") + "\n"
      and A.protivorechiya() == {} == B.protivorechiya() and not os.path.exists(os.path.join(B.mem, "_konflikty", "vstrecha.server.md")), (raw(A, "vstrecha.md"), raw(B, "vstrecha.md")))
check("   снятое противоречие сводка больше не называет", not any("противоречие" in l for l in B.news(0)))
# текст без перевода строки в конце возвращается из файла байт в байт
H4 = P.Hub(os.path.join(T, "uzel4")); A = dev("server", "s4"); B = dev("macmini", "s4")
put(A, "bez-nl.md", card("строка без перевода")); A.sync(H4); B.sync(H4)
put(A, "bez-nl.md", card("версия сервера")); put(B, "bez-nl.md", card("версия мака")); A.scan(); B.scan(); A.sync(H4); B.sync(H4); A.sync(H4)
check("   текст без перевода строки: блок есть, текст карточки возвращается байт в байт", P.BLOK_A0 in raw(A, "bez-nl.md") and P.bez_bloka(raw(A, "bez-nl.md")) == card("версия мака") == P.bez_bloka(raw(B, "bez-nl.md")))
k = len(A.events()); A.sync(H4)
check("   и событием блок не становится", len(A.events()) == k)
check("   bez_bloka не трогает обычный текст", P.bez_bloka("обычный текст\n<!-- другое -->\n") == "обычный текст\n<!-- другое -->\n")

# ── 4. перенос: карточки без источника и события v1 ──────────────────────────────────────────────────────────
H5 = P.Hub(os.path.join(T, "uzel5")); A = dev("server", "s5"); B = dev("macmini", "s5")
put(A, "staraya.md", "старая карточка без шапки\n"); put(A, "s-shapkoj.md", "---\nname: x\n---\nстарая с шапкой без источника\n"); put(A, "novaya.md", card("новая\n"))
os.symlink(os.path.join(A.mem, "staraya.md"), os.path.join(A.mem, "ssylka.md"))
v1 = {"id": "eOLD1", "ts": 5.0, "device": "server", "vis": "personal", "kind": "card", "key": "etap1.md", "text": "событие этапа 1\n"}
v1b = dict(v1, id="eOLD2", ts=6.0, text="событие этапа 1, правка\n", ref="eOLD1")
P._write(A.jpath, [v1, v1b])
check("4. журнал этапа 1 (v1) читается", [e["id"] for e in A.events()] == ["eOLD1", "eOLD2"])
A.scan(); r = A.sync(H5)
check("   события v1 и карточки без источника к узлу не уходят", [x["key"] for x in hubrows(H5)] == ["novaya.md"], hubrows(H5))
check("   события v1 даже не предлагаются узлу", all(e.get("v") == 2 for e in A.to_send()) and not any(e["id"].startswith("eOLD") for e in A.to_send()))
P._write(A.jpath, A.events() + [dict(v1, id="eOLD3", ts=7.0, key="etap1b.md")])
check("   неотданное событие v1 видно в журнале, но не в to_send", [e["id"] for e in A.to_send()] == [] and any(e["id"] == "eOLD3" for e in A.events()))
res = A.perenos("2026-12-08")
check("   перенос: двум карточкам дописан источник в шапку, трём событиям v1 — источник", res == {"files": ["s-shapkoj.md", "staraya.md"], "events": 3}, res)
check("   шапка создана / дополнена, текст цел", raw(A, "staraya.md") == "---\nsource: perenos: 2026-12-08\n---\nстарая карточка без шапки\n"
      and raw(A, "s-shapkoj.md") == "---\nname: x\nsource: perenos: 2026-12-08\n---\nстарая с шапкой без источника\n")
check("   карточка с источником и ссылка не тронуты", raw(A, "novaya.md") == card("новая\n") and os.path.islink(os.path.join(A.mem, "ssylka.md")))
ev = {e["id"]: e for e in A.events()}
check("   события v1 стали v2: источник perenos, ref → supersedes", ev["eOLD1"]["v"] == 2 and ev["eOLD1"]["source"] == "perenos: 2026-12-08"
      and ev["eOLD2"].get("supersedes") == "eOLD1" and "ref" not in ev["eOLD2"])
A.sync(H5); B.sync(H5)
check("   после переноса всё дошло до другого устройства", raw(B, "staraya.md") == raw(A, "staraya.md") and raw(B, "etap1.md") == "событие этапа 1, правка\n" and A.state()["nosrc"] == [])
check("   повторный перенос ничего не меняет", A.perenos("2026-12-09") == {"files": [], "events": 0})
try: A.perenos("вчера"); bad = False
except AssertionError: bad = True
check("   перенос с негодной датой — отказ", bad)

# ── 5. команда: status и migrate ─────────────────────────────────────────────────────────────────────────────
home = os.path.join(T, "cli"); mem = os.path.join(home, "memory"); os.makedirs(mem)
env = {k: v for k, v in os.environ.items() if not k.startswith("MILA_")}
env.update(HOME=home, MILA_DEVICE_ID="server", MILA_PAMYAT_DIR=os.path.join(home, "pamyat"), MILA_MEMORY_DIR=mem)
def run(*a):
    r = subprocess.run([sys.executable, os.path.join(H, "pamyat_zhurnal.py")] + list(a), capture_output=True, text=True, env=env)
    try: return r.returncode, json.loads(r.stdout), r.stderr
    except ValueError: return r.returncode, r.stdout, r.stderr
open(os.path.join(mem, "a.md"), "w", encoding="utf-8").write("без источника\n"); open(os.path.join(mem, "b.md"), "w", encoding="utf-8").write(card("с источником\n"))
run("scan"); rc, s, _ = run("status")
check("5. status называет карточки без источника", rc == 0 and s["no_source"] == 1 and "a.md" in s["no_source_note"] and s["cards"] == 1 and s["conflicts"] == 0 and s["v1_unsent"] == 0, s)
rc, s, err = run("migrate", "2026-12-08")
check("   migrate без --yes — отказ с предупреждением о копии, файл цел", rc == 2 and "backup verify --write" in err and open(os.path.join(mem, "a.md"), encoding="utf-8").read() == "без источника\n", err)
rc, s, err = run("migrate", "вчера", "--yes"); check("   migrate с негодной датой — отказ", rc == 2)
rc, s, err = run("migrate", "2026-12-08", "--yes")
check("   migrate --yes: файл получил источник, карточка вошла в журнал", rc == 0 and s["migrate"] == {"files": 1, "events": 0}
      and open(os.path.join(mem, "a.md"), encoding="utf-8").read().startswith("---\nsource: perenos: 2026-12-08\n---\n"), s)
rc, s, _ = run("status"); check("   status после переноса: без источника 0, карточек 2", s["no_source"] == 0 and s["cards"] == 2 and "no_source_note" not in s, s)

# пустая карточка у владельца: файл очищен, а не «забыть» — события нет, перенос источника в неё не пишет, status говорит
dp = dev("pusto-vlad"); put(dp, "plan.md", card("план\n")); put(dp, "drugaya.md", card("другая\n")); dp.scan(); n0 = len(dp.events())
put(dp, "plan.md", ""); new = dp.scan()
check("9. владелец очистил файл карточки: события нет, в «без источника» она не попала, названа в состоянии", new == [] and len(dp.events()) == n0 and dp.state()["nosrc"] == [] and dp.state()["pusto"] == ["plan.md"], dp.state())
check("   повторный просмотр ничего не меняет; к отправке пустого нет", dp.scan() == [] and dp.state()["pusto"] == ["plan.md"] and all(e["text"].strip() for e in dp.to_send() if e["kind"] == "card"))
r = dp.perenos("2026-12-09")
check("   перенос источника в очищенный файл шапку НЕ пишет (иначе пустая карточка ушла бы правкой)", r["files"] == [] and raw(dp, "plan.md") == "" and dp.state()["pusto"] == ["plan.md"], (r, raw(dp, "plan.md")))
put(dp, "plan.md", "  \n\n"); a1 = dp.scan(); put(dp, "plan.md", "---\nsource: owner\n---\n"); a2 = dp.scan(); put(dp, "plan.md", "---\nsource: owner\n---\n \n"); a3 = dp.scan()
check("   одни пробелы и одна шапка без содержания — та же пустая карточка", a1 == a2 == a3 == [] and dp.state()["pusto"] == ["plan.md"] and len(dp.events()) == n0, dp.state())
env9 = dict(env, MILA_DEVICE_ID="pusto-vlad", MILA_PAMYAT_DIR=os.path.dirname(dp.jpath), MILA_MEMORY_DIR=dp.mem)
r9 = subprocess.run([sys.executable, os.path.join(H, "pamyat_zhurnal.py"), "status"], capture_output=True, text=True, env=env9); s9 = json.loads(r9.stdout)
check("   status: число пустых и строка «пустая карточка не отправлена … скажите „забыть“» с именем карточки", s9.get("empty") == 1 and "plan.md" in s9["empty_note"] and "не отправлена" in s9["empty_note"] and "забыть" in s9["empty_note"] and s9["no_source"] == 0, s9)
put(dp, "plan.md", card("план вернули\n")); b = dp.scan()
check("   в файл вернули текст — обычная правка, из пустых карточка ушла", len(b) == 1 and b[0]["supersedes"] and dp.state()["pusto"] == [], dp.state())
put(dp, "plan.md", ""); dp.scan(); dp.forget("plan.md"); dp.scan()
check("   «забыть» после очистки — событие есть, из пустых карточка ушла", dp.events()[-1]["kind"] == "forget" and dp.state()["pusto"] == [], dp.state())
staroe = {"v": 2, "id": "e" + "ab" * 16, "ts": now(), "device": dp.id, "vis": "team", "kind": "card", "key": "staraya.md", "text": "---\nsource: owner\n---\n \n", "source": "owner"}
P._write(dp.jpath, dp.events() + [staroe])
check("   событие «одна шапка», оставшееся в журнале от прежней версии, к отправке не идёт", staroe["id"] not in [e["id"] for e in dp.to_send()] and any(e["id"] == staroe["id"] for e in dp.events()))
put(dp, "novaya.md", ""); c = dp.scan()
check("   новый пустой файл (карточки не было) — ни события, ни «без источника», ни строки о пустой", c == [] and dp.state()["nosrc"] == [] and dp.state()["pusto"] == [], dp.state())
os.remove(os.path.join(dp.mem, "drugaya.md")); put(dp, "tretya.md", card("т\n")); dp.scan(); put(dp, "tretya.md", ""); dp.scan(); os.remove(os.path.join(dp.mem, "tretya.md")); dp.scan()
check("   очищенный файл удалили — из пустых ушёл", dp.state()["pusto"] == [], dp.state())
r9 = subprocess.run([sys.executable, os.path.join(H, "pamyat_zhurnal.py"), "status"], capture_output=True, text=True, env=env9); s9 = json.loads(r9.stdout)
check("   status без пустых — ни числа, ни строки", "empty" not in s9 and "empty_note" not in s9, s9)

# ── поиск противоречий на большом журнале: тот же ответ, работа — по числу событий, а не карточки × события ──
HP = P.Hub(os.path.join(T, "prot", "hub")); PA, PB = dev("mac-p", "prot"), dev("srv-p", "prot")
for i in range(300):
    put(PA, "k/kart-%03d.md" % i, card("Карточка %d — исходный текст\n" % i))
PA.sync(HP); PB.sync(HP)
for i in (7, 150, 299):                                   # обе стороны правят одну карточку до обмена — противоречие
    put(PA, "k/kart-%03d.md" % i, card("Карточка %d — правка с Мака\n" % i)); put(PB, "k/kart-%03d.md" % i, card("Карточка %d — правка с сервера\n" % i))
put(PA, "k/kart-010.md", card("Карточка 10 — правка только с Мака\n"))                                     # обычная правка — не противоречие
put(PA, "k/kart-020.md", card("Карточка 20 — одинаково\n")); put(PB, "k/kart-020.md", card("Карточка 20 — одинаково\n"))   # одинаковый текст — не противоречие
PA.sync(HP); PB.sync(HP); PA.sync(HP)
def obrazec(d):
    """Прежний поиск — по всему журналу на каждый ключ: образец ответа."""
    evs = d.events(); out = {}
    for key, e in d._last(evs).items():
        if e["kind"] != "card":
            continue
        r = [x for x in evs if x["key"] == key and x["kind"] == "card" and x["id"] != e["id"] and P.sup(x) == P.sup(e) and x["device"] != e["device"] and x["text"] and P.sha(x["text"]) != P.sha(e["text"])]
        if r:
            out[key] = sorted({e["device"]} | {x["device"] for x in r})
    return out
zhdu = {"k/kart-%03d.md" % i: ["mac-p", "srv-p"] for i in (7, 150, 299)}
check("П. 300 карточек, три противоречия, одна обычная правка, одна одинаковая: список противоречий — ровно три, как у прежнего поиска", PA.protivorechiya() == zhdu == obrazec(PA) and PB.protivorechiya() == zhdu, (PA.protivorechiya(), obrazec(PA)))
class Schet(list):
    """Журнал, который считает, сколько раз его прошли целиком."""
    prohodov = 0
    def __iter__(self):
        Schet.prohodov += 1; return list.__iter__(self)
zh = Schet(PA.events()); PA.events = lambda: zh
try:
    Schet.prohodov = 0; otvet = PA.protivorechiya(); prohodov = Schet.prohodov
finally:
    del PA.events
check("   журнал при поиске проходится считаные разы, а не заново на каждую карточку (проходов %d при %d карточках)" % (prohodov, 300), otvet == zhdu and 0 < prohodov <= 5, prohodov)

print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
