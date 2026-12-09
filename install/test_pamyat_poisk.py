#!/usr/bin/env python3
"""«Единая память», этап 2, шаг 3 — поиск «найди в памяти» (pamyat_poisk и команда find). Настоящие устройства (Device) и узел
(Uzel) без сети. Данные выдуманные. Usage: python3 test_pamyat_poisk.py"""
import atexit, json, os, shutil, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import pamyat_zhurnal as P
import pamyat_uzel as U
import pamyat_poisk as S
T = tempfile.mkdtemp(prefix="epam-poisk-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:500]))
clock = [1_000_000.0]
def now():
    clock[0] += 60; return clock[0]
def dev(name, vis="personal"):
    d = os.path.join(tempfile.mkdtemp(dir=T), name); os.makedirs(os.path.join(d, "memory")); return P.Device(os.path.join(d, "j"), os.path.join(d, "memory"), name, vis, now)
def card(text, source="owner"): return "---\nsource: %s\n---\n%s" % (source, text)
def put(d, key, text):
    p = os.path.join(d.mem, key); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(text)
def klyuchi(r): return [x["key"] for x in r]
def f(d, q, **kw): return S.naiti(d.events(), q, **kw)

# ── 1. слова запроса ──
check("1. слова: строчные, ё → е, без знаков, без повторов", S.slova("Счёт, СЧЁТ! до-пятницы") == ["счет", "до", "пятницы"])
check("   знаки поиска из запроса не проходят; пустой запрос — нет слов", S.slova('OR NOT "x*" (a) :b ^c') == ["or", "not", "x", "a", "b", "c"] and S.slova("  ,.!  ") == [] and S.slova("") == [])
check("   слов не больше предела", len(S.slova(" ".join("слово%d" % i for i in range(40)))) == S.MAX_SLOV)
check("   окончание русского слова длиннее четырёх букв отбрасывается; короткие и латиница — как есть", [S.osnova(w) for w in ("пятница", "пятницы", "счета", "счет", "дом", "mila", "invoice")] == ["пятниц", "пятниц", "счет", "счет", "дом", "mila", "invoice"])

# ── 2. находит своё ──
mac = dev("mac")
put(mac, "klient-x.md", card("Клиент X просил счёт до пятницы. Телефон не давал.", "owner"))
put(mac, "pravila/otchet.md", card("Правило: отчёт по пятницам до обеда", "document: регламент"))
put(mac, "ideya.md", card("Идея: открытка к Новому году для клиентов", "mila"))
mac.scan()
r = f(mac, "счёт пятница")
check("2. по двум словам находится карточка, где есть оба (с окончаниями и ё/е)", klyuchi(r) == ["klient-x.md"], r)
check("   в находке: первые строки, источник, устройство, дата, видимость, «устарело» — нет", r[0]["snippet"].startswith("Клиент X просил счёт") and r[0]["source"] == "owner" and r[0]["device"] == "mac" and r[0]["vis"] == "personal" and r[0]["ustarelo"] is False and isinstance(r[0]["ts"], float))
check("   шапка карточки (source: …) в находку и в поиск не попадает", "source" not in r[0]["snippet"] and "---" not in r[0]["snippet"] and f(mac, "source owner") == [] and f(mac, "регламент") == [])
check("   одно слово — все карточки с ним; порядок — по близости", set(klyuchi(f(mac, "пятниц"))) == {"klient-x.md", "pravila/otchet.md"})
check("   слова в любом регистре и с ё/е", klyuchi(f(mac, "СЧЕТ")) == ["klient-x.md"] and klyuchi(f(mac, "отчет")) == ["pravila/otchet.md"] and klyuchi(f(mac, "отчёт")) == ["pravila/otchet.md"])
check("   по имени карточки тоже находится", klyuchi(f(mac, "ideya")) == ["ideya.md"] and klyuchi(f(mac, "pravila")) == ["pravila/otchet.md"])
check("   нет такого слова, пустой запрос, запрос из знаков — пусто, без падения", f(mac, "самолёт") == [] and f(mac, "") == [] and f(mac, '"*" OR (') == [] and f(mac, "счёт самолёт") == [])
check("   limit ограничивает число находок", len(f(mac, "пятниц", limit=1)) == 1)
put(mac, "dlinnaya.md", card("начало " + "вода " * 200 + "важное слово кипарис в самом конце текста")); mac.scan()
r = f(mac, "кипарис")
check("   длинная карточка: в находке — место со словом, не больше предела", "кипарис" in r[0]["snippet"] and len(r[0]["snippet"]) <= S.MAX_SNIPPET + 2 and r[0]["snippet"].startswith("…"), r[0]["snippet"][:80])

put(mac, "dlinnaya2.md", card("эвкалипт в самом начале, а дальше " + "вода " * 200)); mac.scan()
r = f(mac, "эвкалипт")
check("   слово в начале длинной карточки: находка обрезана по пределу и кончается «…»", len(r[0]["snippet"]) <= S.MAX_SNIPPET + 1 and r[0]["snippet"].startswith("эвкалипт") and r[0]["snippet"].endswith("…"), len(r[0]["snippet"]))

# ── 3. правка: старая версия — «устарело», после живой ──
put(mac, "klient-x.md", card("Клиент X просил счёт до четверга, не до пятницы", "owner")); mac.scan()
r = f(mac, "клиент счёт")
check("3. после правки находятся обе версии: живая первой, прежняя — с пометкой «устарело»", [(x["key"], x["ustarelo"]) for x in r] == [("klient-x.md", False), ("klient-x.md", True)] and "четверга" in r[0]["snippet"] and "Телефон" in r[1]["snippet"], r)
check("   слово только из старой версии — находится она, с пометкой", [(x["ustarelo"]) for x in f(mac, "телефон")] == [True])

# ── 4. «забыть»: не находится ни текстом, ни именем ──
mac.forget("ideya.md")
check("4. забытая карточка не находится ни по тексту, ни по имени", f(mac, "открытка") == [] and f(mac, "ideya") == [] and f(mac, "новому году") == [])
put(mac, "ideya.md", card("Идея заново: календарь для клиентов")); mac.scan()
check("   написанная заново после «забыть» — находится новая, старый текст не возвращается", klyuchi(f(mac, "календарь")) == ["ideya.md"] and f(mac, "открытка") == [])
evs = mac.events(); podlozheno = [dict(e, text="открытка уцелела в журнале") if e["key"] == "ideya.md" and e["kind"] == "card" and not e["text"] else e for e in evs]
check("   даже если текст версии до «забыть» уцелел в журнале — поиск её не отдаёт", S.naiti(podlozheno, "уцелела") == [])

def e_(i, kind, text, seq, ts): return {"v": 2, "id": "e%d" % i, "ts": ts, "device": "mac", "vis": "personal", "kind": kind, "key": "k.md", "text": text, "source": "owner", "seq": seq}
vperemeshku = [e_(1, "card", "", 1, 10.0), e_(3, "card", "после забвения: жасмин", 3, 30.0), e_(2, "forget", "", 2, 20.0)]      # «забыть» в файле журнала стоит ПОСЛЕ новой карточки
check("   порядок — по номеру узла, не по месту в журнале: карточка, написанная после «забыть», находится", klyuchi(S.naiti(vperemeshku, "жасмин")) == ["k.md"])
naoborot = [e_(3, "forget", "", 3, 30.0), e_(1, "card", "до забвения: пион", 1, 10.0)]
check("   и наоборот: «забыть» с большим номером прячет карточку, стоящую в журнале после него", S.naiti(naoborot, "пион") == [])
svoi = [e_(1, "card", "отдано: ирис", 5, 10.0), dict(e_(2, "forget", "", None, 20.0), seq=None)]
check("   своё неотданное «забыть» (без номера) считается последним", S.naiti([{k: v for k, v in x.items() if not (k == "seq" and v is None)} for x in svoi], "ирис") == [])

# ── 5. чужое не находится ──
srv, sotr = dev("server"), dev("sotr", "team")
u = U.Uzel(os.path.join(T, "u.db"), now); u.add_device("mac", "owner"); u.add_device("server", "owner"); u.add_device("sotr", "team")
mac.set_vis("komanda.md", "team"); put(mac, "komanda.md", card("Командное: дежурство по пятницам ведёт Иван")); put(mac, "tolko-zdes.md", card("Только здесь: пароль от калитки не записывать")); mac.scan(); mac.set_vis("tolko-zdes.md", "local-only")
mac.sync(u); srv.sync(u); sotr.sync(u)
check("5. второе устройство владельца находит личное и командное, пришедшее с первого", set(klyuchi(f(srv, "пятниц"))) >= {"klient-x.md", "komanda.md"} and f(srv, "дежурство")[0]["device"] == "mac")
check("   local-only находится только на своём устройстве", klyuchi(f(mac, "калитки")) == ["tolko-zdes.md"] and f(srv, "калитки") == [] and f(sotr, "калитки") == [])
check("   сотрудник команды находит командное и не находит личное владельца", klyuchi(f(sotr, "дежурство")) == ["komanda.md"] and f(sotr, "клиент") == [] and f(sotr, "счёт") == [] and f(sotr, "четверга") == [])
vse, _ = u.pull("server", 0)
check("   поиск по событиям узла с ролью team отдаёт только командное, с ролью owner — всё", klyuchi(S.naiti(vse, "пятниц", role="team")) == ["komanda.md"] and len(S.naiti(vse, "пятниц", role="owner")) >= 2)
check("   неизвестная роль — как сотрудник: только командное", klyuchi(S.naiti(mac.events(), "дежурство", role="gost")) == ["komanda.md"] and S.naiti(mac.events(), "калитки", role="gost") == [] and S.naiti(mac.events(), "четверга", role="") == [])
check("   роль team не видит local-only и personal, даже если они оказались в списке событий", S.naiti(mac.events(), "калитки", role="team") == [] and S.naiti(mac.events(), "четверга", role="team") == [])

# ── 6. противоречие: находятся обе версии ──
a, b = dev("mac"), dev("server"); u2 = U.Uzel(os.path.join(T, "u2.db"), now); u2.add_device("mac", "owner"); u2.add_device("server", "owner")
put(a, "vstrecha.md", card("Встреча с клиентом X в среду")); a.sync(u2); b.sync(u2)
put(a, "vstrecha.md", card("Встреча с клиентом X перенесена на четверг")); put(b, "vstrecha.md", card("Встреча с клиентом X перенесена на пятницу"))
a.scan(); b.scan(); a.sync(u2); b.sync(u2); a.sync(u2)
r = f(a, "встреча перенесена")
check("6. противоречие: поиск отдаёт обе версии, у каждой своё устройство, обе не «устарело»", sorted((x["device"], x["ustarelo"]) for x in r) == [("mac", False), ("server", False)] and {("четверг" in x["snippet"]) for x in r} == {True, False}, r)

# ── 7. команда find ──
env = dict(os.environ, MILA_PAMYAT_DIR=mac.dir, MILA_MEMORY_DIR=mac.mem, MILA_DEVICE_ID="mac", MILA_PAMYAT_VIS="personal", PYTHONDONTWRITEBYTECODE="1")
def cmd(*a_): return subprocess.run([sys.executable, os.path.join(H, "pamyat_zhurnal.py"), *a_], capture_output=True, text=True, env=env)
r = cmd("find", "счёт", "четверг"); j = json.loads(r.stdout) if r.stdout.strip().startswith("{") else {}
check("7. командой: JSON со словами запроса и находками", r.returncode == 0 and j.get("query") == ["счет", "четверг"] and j["found"][0]["key"] == "klient-x.md" and j["found"][0]["ustarelo"] is False, r.stdout[:300] + r.stderr[-300:])
put(mac, "svezhee.md", card("Свежая запись: магнолия цветёт")); r = cmd("find", "магнолия")
check("   командой: правка файла, сделанная только что, уже находится (сначала scan)", r.returncode == 0 and [x["key"] for x in json.loads(r.stdout)["found"]] == ["svezhee.md"], r.stdout[:200])
check("   командой: без слов — код 2 и подсказка; ничего не найдено — код 0 и пустой список", cmd("find").returncode == 2 and cmd("find", "  ").returncode == 2 and json.loads(cmd("find", "самолёт").stdout)["found"] == [])
r = cmd("find", '") OR key:x*')
check("   командой: запрос со знаками поиска не роняет и не ищет «всё»", r.returncode == 0 and json.loads(r.stdout)["found"] == [], r.stdout[:200] + r.stderr[-200:])

print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
