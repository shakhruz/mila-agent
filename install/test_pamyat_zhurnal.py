#!/usr/bin/env python3
"""Проба «Единой памяти» на двух устройствах (PLAN.md §5) — пока два дома в одной временной папке и узел-папка, без сети.
Шесть сценариев плана: карточка доходит; правки без связи — обе версии целы; «только здесь» не уходит; «забыть» исполняется
везде; отозванное устройство ничего не получает; сотрудник команды видит «команду» и не видит «личное».
Данные выдуманные. Usage: python3 test_pamyat_zhurnal.py"""
import atexit, json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pamyat_zhurnal as P
T = tempfile.mkdtemp(prefix="epam-"); atexit.register(shutil.rmtree, T, True)
ok = n = 0
def check(name, cond, x=""):
    global ok, n
    n += 1; ok += bool(cond); print(("✅ " if cond else "❌ ") + name + ("" if cond else "  ← " + str(x)[:500]))
clock = [1000.0]
def now():
    clock[0] += 1; return clock[0]
def dev(name, vis="personal"):
    d = os.path.join(T, name); os.makedirs(os.path.join(d, "memory")); return P.Device(os.path.join(d, "j"), os.path.join(d, "memory"), name, vis, now)
HEAD = "---\nsource: owner\n---\n"      # схема v2: у каждой карточки источник в шапке
def put(d, key, text, head=HEAD):
    p = os.path.join(d.mem, key); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w", encoding="utf-8").write(head + text)
def raw(d, key):
    p = os.path.join(d.mem, key); return open(p, encoding="utf-8").read() if os.path.isfile(p) else None
def get(d, key):
    """Текст карточки без шапки с источником и без блока противоречия — как его писал put()."""
    r = raw(d, key)
    if r is None:
        return None
    r = P.bez_bloka(r)
    return r[len(HEAD):] if r.startswith(HEAD) else r
def hubrows(h):
    return [json.loads(l) for l in open(h.jpath, encoding="utf-8")] if os.path.isfile(h.jpath) else []
H = P.Hub(os.path.join(T, "uzel")); A = dev("server"); B = dev("macmini")

# 1. карточка, записанная на А, после круга обмена есть на Б — файлом
put(A, "ivan.md", "# Иван любит короткие отчёты\n"); put(A, "vetv/klienty.md", "- [Иван](../ivan.md)\n")
ra = A.sync(H); rb = B.sync(H)
check("1. карточка с сервера дошла до Мака файлом (и вложенная папка)", get(B, "ivan.md") == "# Иван любит короткие отчёты\n" and get(B, "vetv/klienty.md") is not None and ra["sent"] == 2 and rb["received"] == 2, (ra, rb))
r2 = B.sync(H); r3 = A.sync(H)
check("   второй круг ничего не шлёт и не пишет (эхо нет)", r2["sent"] == 0 and r2["received"] == 0 and not r2["written"] and r3["sent"] == 0 and not r3["written"], (r2, r3))
put(B, "ivan.md", "# Иван любит короткие отчёты\nЗвонить после 15:00\n"); B.sync(H); A.sync(H)
check("   правка на Маке дошла до сервера, конфликта нет (правка поверх той же версии)", "после 15:00" in get(A, "ivan.md") and not os.path.isdir(os.path.join(A.mem, "_konflikty")), get(A, "ivan.md"))

# 2. Б без сети, правки на обоих → обе версии целы, расхождение названо
put(B, "ivan.md", "# Иван\nверсия Мака: договор на год\n"); B.scan()                       # Мак без связи: событие есть, узлу не отдано
put(A, "ivan.md", "# Иван\nверсия сервера: договор на полгода\n"); A.sync(H)
rb = B.sync(H); ra = A.sync(H); rb2 = B.sync(H)
win_a, win_b = get(A, "ivan.md"), get(B, "ivan.md")
ka = os.listdir(os.path.join(A.mem, "_konflikty")) if os.path.isdir(os.path.join(A.mem, "_konflikty")) else []
kb = os.listdir(os.path.join(B.mem, "_konflikty")) if os.path.isdir(os.path.join(B.mem, "_konflikty")) else []
alltxt = lambda d, k: (get(d, "ivan.md") or "") + "".join(open(os.path.join(d.mem, "_konflikty", f), encoding="utf-8").read() for f in k)
check("2. правки без связи: на обоих устройствах в файле одна и та же версия (поздняя по узлу)", win_a == win_b and "версия Мака" in win_a, (win_a, win_b))
check("   обе версии целы на обоих устройствах, расхождение названо", all("версия Мака" in alltxt(d, k) and "версия сервера" in alltxt(d, k) for d, k in ((A, ka), (B, kb))) and "ivan.md" in ra["conflicts"] and "ivan.md" in (rb["conflicts"] + rb2["conflicts"]), (ka, kb, ra, rb, rb2))
put(A, "ivan.md", "# Иван\nсведено: договор на год, пересмотр через полгода\n"); A.sync(H); B.sync(H); r = A.sync(H)
check("   сведение одной правкой снимает расхождение на обоих", "сведено" in get(B, "ivan.md") and not os.listdir(os.path.join(A.mem, "_konflikty")) and not os.listdir(os.path.join(B.mem, "_konflikty")) and not r["conflicts"], (get(B, "ivan.md"), r))
put(B, "chernovik.md", "недописанное на Маке\n"); put(A, "chernovik.md", "с сервера\n"); A.sync(H)
got, cur = H.pull("macmini", B.state()["cursor"]); B.merge(got, cur); B.project()
check("   несохранённая правка файла проекцией не затирается (сначала scan)", get(B, "chernovik.md") == "недописанное на Маке\n", get(B, "chernovik.md"))
B.sync(H); A.sync(H)

# 3. «только здесь» не уходит
L = dev("noutbuk", "local-only"); L.sync(H)
put(L, "lichnoe.md", "пароль от домашнего вайфая: выдуманный\n"); r = L.sync(H); A.sync(H)
sent_all = json.dumps(hubrows(H), ensure_ascii=False)
check("3. «только здесь»: по умолчанию карточка ноутбука на узел не уходит и на другие устройства не приходит", r["sent"] == 0 and "вайфая" not in sent_all and get(A, "lichnoe.md") is None, r)
check("   само устройство «только здесь» к отправке не готовит (не полагаемся на отказ узла)", not [e for e in L.to_send() if e["vis"] == "local-only"] and any(e["vis"] == "local-only" for e in L.events()), L.to_send())
forged = [dict(e) for e in L.events() if e["key"] == "lichnoe.md"]
acc = H.accept("noutbuk", forged); check("   узел не принимает «только здесь», даже если прислали", acc == [] and "вайфая" not in json.dumps(hubrows(H), ensure_ascii=False), acc)
bad = dict(forged[0], id="eX1", seq=999, device="server"); check("   устройство не принимает «только здесь» извне", A.merge([bad]) == 0)
L.set_vis("lichnoe.md", "personal"); put(L, "lichnoe.md", "теперь можно: адрес дачи выдуманный\n"); L.sync(H); A.sync(H)
check("   поднять видимость — явным действием: новая версия уходит, прежняя «только здесь» — нет", "адрес дачи" in (get(A, "lichnoe.md") or "") and "вайфая" not in json.dumps(hubrows(H), ensure_ascii=False), get(A, "lichnoe.md"))
check("   чужое устройство не может сдать событие от имени другого", H.accept("noutbuk", [dict(forged[0], id="eX2", vis="personal", device="server")]) == [])

put(L, "ivan.md", get(L, "ivan.md") + "дописано на ноутбуке\n"); L.sync(H); A.sync(H)
check("   правка общей карточки на устройстве «только здесь» сохраняет её видимость и доходит до остальных", "дописано на ноутбуке" in get(A, "ivan.md"), get(A, "ivan.md"))
# 4. «забыть» исполняется на всех устройствах и на узле
put(A, "sekret-klienta.md", "клиент X просил забыть: выдуманная подробность\n"); A.sync(H); B.sync(H)
A.forget("sekret-klienta.md"); A.sync(H); B.sync(H); L.sync(H)
left = [d.id for d in (A, B, L) if get(d, "sekret-klienta.md") is not None or "выдуманная подробность" in json.dumps(d.events(), ensure_ascii=False)]
check("4. «забыть»: файла и текста нет ни на одном устройстве, ни в журналах, ни на узле", not left and "выдуманная подробность" not in json.dumps(hubrows(H), ensure_ascii=False), left)
check("   остальная память на месте", "сведено" in get(B, "ivan.md") and get(A, "vetv/klienty.md") is not None)

# 5. отозванное устройство ничего не получает и не сдаёт
H.revoke("macmini"); put(A, "posle-otzyva.md", "после отзыва\n"); A.sync(H); put(B, "ot-otozvannogo.md", "пишет отозванный\n"); rb = B.sync(H); A.sync(H)
check("5. отзыв: Мак после отзыва нового не получил и своего не сдал; остальные работают", get(B, "posle-otzyva.md") is None and get(A, "ot-otozvannogo.md") is None and rb["sent"] == 0 and rb["received"] == 0, rb)

# 6. сотрудник команды видит «команду», не видит «личное»
put(A, "komanda/reglament.md", "регламент команды: отчёт по пятницам\n"); A.scan(); A.set_vis("komanda/reglament.md", "team")
put(A, "komanda/reglament.md", "регламент команды: отчёт по пятницам, до 18:00\n"); A.sync(H)
D = dev("direktor", "team"); r = D.sync(H, role="team")
check("6. команда: сотрудник получил «команду» и не получил «личное» владельца", "до 18:00" in (get(D, "komanda/reglament.md") or "") and get(D, "ivan.md") is None and get(D, "lichnoe.md") is None, (r, os.listdir(D.mem)))
put(D, "komanda/itog.md", "итог недели от директора\n"); D.sync(H, role="team"); A.sync(H)
check("   запись сотрудника видна владельцу", get(A, "komanda/itog.md") == "итог недели от директора\n")

# сводка «что было на других устройствах» — при старте сессии
N = dev("planshet"); r = N.sync(H); head = r["news"][0]
check("сводка: новое устройство видит счёт и последние строки без текста карточек, забытое — без имени", head.startswith("На других устройствах с прошлого раза: ") and any("забыто по слову человека" in l for l in N.news(0, 999)) and not any("sekret-klienta" in l or "договор" in l for l in N.news(0, 999)) and len(r["news"]) <= 14, r["news"])
put(A, "ivan.md", get(A, "ivan.md") + "ещё строка\n"); put(A, "novaya.md", "новая\n"); A.sync(H); r = N.sync(H)
check("сводка: после круга — ровно то, что случилось: правка и новая карточка, с именем устройства", r["news"] == ["На других устройствах с прошлого раза: 2", "server · правка · ivan.md", "server · новая карточка · novaya.md"], r["news"])
check("сводка: ничего не было — так и сказано; своё в сводку не входит", N.sync(H)["news"] == ["На других устройствах с прошлого раза — без изменений"] and A.sync(H)["news"][0].endswith("без изменений"))

# договор события и стойкость
check("событие с «..» в ключе или чужим видом не проходит проверку", not P.valid({"id": "e1", "ts": 1, "device": "x", "vis": "team", "kind": "card", "key": "../a.md", "text": ""}) and not P.valid({"id": "e1", "ts": 1, "device": "x", "vis": "all", "kind": "card", "key": "a.md", "text": ""}))
open(A.jpath, "a", encoding="utf-8").write("{битая строка\n"); r = A.sync(H)
check("битая строка в журнале не роняет обмен", isinstance(r, dict))
check("права: журнал и состояние 600", all(oct(os.stat(p).st_mode & 0o777) == "0o600" for p in (A.jpath, A.spath, H.jpath)))
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
