#!/usr/bin/env python3
"""pamyat_uzel.py — «Единая память», этап 2, шаг 2: узел памяти одной личности на SQLite, устройства и отзыв.

Узел этапа 1 (Hub в pamyat_zhurnal.py) — папка с файлом: годится для пробы без сети, но верит тому, кто назвал себя и свою роль.
Здесь то же хранилище событий в одном файле SQLite и РЕЕСТР УСТРОЙСТВ: у каждого устройства свой ключ (на узле — только его
sha256), роль (owner — устройство владельца; team — цифровой сотрудник команды) и отметка отзыва. Роль берётся из реестра,
а не из слов устройства. Сетевой вход /v1 — следующим шагом, поверх этого класса.

    u = Uzel(path)                           # файл 0600; входит в ночную копию дома, где живёт серверная Мила личности
    key = u.add_device("mac-artur", "owner") # ключ показывается один раз; на узле остаётся только его хеш
    role = u.auth("mac-artur", key)          # "owner" | "team" | None (нет такого, ключ не тот, отозвано)
    u.accept(device, events) → принятые события с seq ·  u.pull(device, after) → (события после курсора, новый курсор)
    u.devices() → список для владельца (без хешей) ·  u.revoke(device) — отозванное не получает и не сдаёт

Правила (решения 1–6 плана и схема v2):
  • событие без источника (не v2), local-only, от чужого имени — не принимается; карточка с пустым текстом — тоже:
    иначе пустой «правкой» общей карточки её стёр бы тот, кому «забыть» не дано;
  • team-устройство не получает personal и не может прислать personal;
  • карточку, у которой есть версия другого устройства (владельца или другого сотрудника), team-устройство не переписывает:
    правка не принимается, в ответе — отказ «pravka»; сотрудник дополняет общую карточку своей отдельной записью (своей
    карточкой), а переписывает и удаляет её только владелец. Свои карточки сотрудник пишет и правит свободно;
  • «забыть» от team-устройства принимается только для карточки, которую писало оно одно: тогда стираются её тексты и событие
    уходит остальным. Карточку, у которой есть версия владельца или другого сотрудника, сотрудник забыть не может — событие
    не принимается и никому не отдаётся (решение владельца продукта: «забыть» необратимо, общее владельца забывает владелец);
  • «забыть» владельца по карточке, у которой были командные версии, отдаётся и команде — даже если само событие personal
    (карточку сделали личной, потом забыли): у команды не должен остаться старый текст;
  • «забыть» от устройства владельца стирает тексты прежних событий карточки и на узле;
  • повтор события (тот же id) возвращается отправителю с его seq и не создаёт второго; чужой id не раскрывает чужое событие.
Команды владельца (на машине узла; файл узла — первым словом):
    pamyat_uzel.py <узел.db> devices                                  список устройств: имя, роль, добавлено, видели, отозвано
    pamyat_uzel.py <узел.db> add <имя> <owner|team> --key-file <файл> новое устройство; ключ пишется в НОВЫЙ файл 0600 и на экран
                                                                      не выводится (экран попадает в журналы и переписку)
    pamyat_uzel.py <узел.db> revoke <имя>                             отозвать: с этой минуты не получает и не сдаёт
Интерфейс accept/pull/revoke тот же, что у Hub: Device.sync(узел) работает с обоими (аргумент role у pull здесь не читается).
"""
import hashlib
import hmac
import os
import secrets
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pamyat_zhurnal import ID_RX, pusto_telo, valid_v2  # noqa: E402

ROLES = ("owner", "team")
POLYA = ("v", "id", "ts", "device", "vis", "kind", "key", "text", "source", "supersedes", "ref")
MAX_PUSH = 2000          # событий за один приём
MAX_PULL = 5000          # событий за одну выдачу: остальное — следующим кругом, курсор двигается по отданному
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, ts REAL NOT NULL, device TEXT NOT NULL,
  vis TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL, supersedes TEXT, ref TEXT, v INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS events_key ON events(key, seq);
CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, key_sha TEXT NOT NULL, role TEXT NOT NULL, added_at REAL NOT NULL, revoked_at REAL, seen_at REAL);
"""


def _sha(key):
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class Uzel:
    def __init__(self, path, now=time.time):
        self.path = path; self.now = now
        if not os.path.exists(path):                       # файл создаём сами и сразу закрытым: в нём память человека
            os.makedirs(os.path.dirname(os.path.abspath(path)), mode=0o700, exist_ok=True)
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        elif os.path.islink(path):
            raise OSError("узел памяти: путь — ссылка, не открываю")
        with self._db() as db:
            db.executescript(SCHEMA)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete = ON")            # стёртый «забыть» текст затирается и в страницах файла, а не ждёт VACUUM
        return db

    # ── устройства ──
    def add_device(self, device, role):
        """Новое устройство → его ключ (показывается один раз). Имя занято (даже отозванным) — ошибка: отозванное не оживает."""
        if not isinstance(device, str) or not ID_RX.match(device):
            raise ValueError("имя устройства: латиница, цифры, дефис, подчёркивание, до 64 знаков")
        if role not in ROLES:
            raise ValueError("роль: owner или team")
        key = secrets.token_urlsafe(32)
        with self._db() as db:
            try:
                db.execute("INSERT INTO devices (id, key_sha, role, added_at) VALUES (?, ?, ?, ?)", (device, _sha(key), role, self.now()))
            except sqlite3.IntegrityError:
                raise ValueError("устройство с таким именем уже есть (или отозвано): возьмите новое имя")
        return key

    def _role(self, db, device):
        r = db.execute("SELECT role FROM devices WHERE id = ? AND revoked_at IS NULL", (device,)).fetchone() if isinstance(device, str) else None
        return r["role"] if r else None

    def auth(self, device, key):
        """Ключ устройства верен и оно не отозвано → роль; иначе None. Сравнение хешей — за постоянное время."""
        if not isinstance(device, str) or not isinstance(key, str) or not key:
            return None
        with self._db() as db:
            r = db.execute("SELECT key_sha, role, revoked_at FROM devices WHERE id = ?", (device,)).fetchone()
            ok = hmac.compare_digest((r["key_sha"] if r else "0" * 64), _sha(key)) and r is not None and r["revoked_at"] is None
            if ok:
                db.execute("UPDATE devices SET seen_at = ? WHERE id = ?", (self.now(), device))
            return r["role"] if ok else None

    def revoke(self, device):
        """Отозвать устройство: с этой минуты не получает и не сдаёт. → True, если было живым."""
        with self._db() as db:
            return db.execute("UPDATE devices SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (self.now(), device)).rowcount == 1

    def devices(self):
        """Список для владельца: имя, роль, когда добавлено, когда видели, отозвано ли. Хешей ключей в списке нет."""
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT id, role, added_at, seen_at, revoked_at FROM devices ORDER BY added_at, id")]

    # ── события ──
    @staticmethod
    def _row(r):
        e = {k: r[k] for k in POLYA if r[k] is not None}
        e["seq"] = r["seq"]
        return e

    def accept(self, device, events):
        """Принять события устройства. → принятые (и уже бывшие его же) события с seq, в порядке присылки."""
        return self.accept2(device, events)[0]

    def accept2(self, device, events):
        """То же, плюс явные отказы: → (принятые, отклонённые). Отклонённое — [{"id": …, "otkaz": "chuzhaya"}]: «забыть» от
        сотрудника команды по карточке, которую писал не только он; {"id": …, "otkaz": "pravka"} — его правка такой карточки.
        Устройство по такому ответу возвращает карточку себе и больше это событие не шлёт. Негодные события (без источника, от чужого имени…) по-прежнему просто не принимаются."""
        out = []; otkazy = []
        if not isinstance(events, (list, tuple)):
            return out, otkazy
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")                  # один приём — одна запись: номера seq подряд и без гонок
            role = self._role(db, device)
            if role is None:
                db.execute("ROLLBACK"); return out, otkazy
            for e in list(events)[:MAX_PUSH]:
                if not valid_v2(e) or e["vis"] == "local-only" or e["device"] != device:
                    continue                               # без источника, local-only, от чужого имени — не принимаем
                if e["kind"] == "card" and pusto_telo(e["text"]):
                    continue                               # пустая карточка — не правка: текст стирает только «забыть», и не всякому
                if role == "team" and e["vis"] != "team":
                    continue                               # сотрудник команды личное владельца не пишет
                if role == "team" and e["kind"] == "card" and db.execute(
                        "SELECT 1 FROM events WHERE key = ? AND kind = 'card' AND device <> ? LIMIT 1", (e["key"], device)).fetchone():
                    otkazy.append({"id": e["id"], "otkaz": "pravka"})
                    continue                               # общую карточку переписывает владелец; сотрудник дополняет своей записью
                if role == "team" and e["kind"] == "forget" and db.execute(
                        "SELECT 1 FROM events WHERE key = ? AND kind = 'card' AND device <> ? LIMIT 1", (e["key"], device)).fetchone():
                    otkazy.append({"id": e["id"], "otkaz": "chuzhaya"})
                    continue                               # «забыть» необратимо: карточку, которую писал не только он, сотрудник забыть не может
                was = db.execute("SELECT * FROM events WHERE id = ?", (e["id"],)).fetchone()
                if was is not None:
                    if was["device"] == device:
                        out.append(self._row(was))         # повтор своего — тот же seq
                    continue                               # чужой id: ни второго события, ни чужого текста в ответ
                cur = db.execute("INSERT INTO events (id, ts, device, vis, kind, key, text, source, supersedes, ref, v) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                 (e["id"], float(e["ts"]), device, e["vis"], e["kind"], e["key"], e["text"], e["source"], e.get("supersedes"), e.get("ref"), 2))
                seq = cur.lastrowid
                if e["kind"] == "forget":                  # забытое — и на узле без текста; сотрудник стирает только своё командное
                    if role == "team":
                        db.execute("UPDATE events SET text = '' WHERE key = ? AND kind = 'card' AND seq < ? AND vis = 'team' AND device = ?", (e["key"], seq, device))
                    else:
                        db.execute("UPDATE events SET text = '' WHERE key = ? AND kind = 'card' AND seq < ?", (e["key"], seq))
                out.append(self._row(db.execute("SELECT * FROM events WHERE seq = ?", (seq,)).fetchone()))
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        finally:
            db.close()
        return out, otkazy

    def pull(self, device, after=0, role=None):
        """События после курсора, видимые устройству по ЕГО роли из реестра (аргумент role не читается), и новый курсор."""
        try:
            after = max(0, int(after))
        except (TypeError, ValueError):
            after = 0
        with self._db() as db:
            mine = self._role(db, device)
            if mine is None:
                return [], after
            # Команде — командное; и «забыть» любой видимости по карточке, у которой были командные версии: слово человека
            # «забыть» доходит до всех, кто карточку видел (событие без текста ничего не раскрывает; ключ команда уже знает).
            vis = "" if mine == "owner" else (" AND (vis = 'team' OR (kind = 'forget' AND key IN "
                                              "(SELECT key FROM events WHERE kind = 'card' AND vis = 'team')))")
            rows = db.execute("SELECT * FROM events WHERE seq > ?" + vis + " ORDER BY seq LIMIT ?", (after, MAX_PULL + 1)).fetchall()
            if len(rows) > MAX_PULL:                       # отдали не всё — курсор по последнему отданному, остальное следующим кругом
                rows = rows[:MAX_PULL]
                return [self._row(r) for r in rows], rows[-1]["seq"]
            top = db.execute("SELECT MAX(seq) AS m FROM events").fetchone()["m"]
            return [self._row(r) for r in rows], max(after, top or 0)


# ── команды владельца ──────────────────────────────────────────────────────────────
def _kogda(t):
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(t)) if t else "—"


def main(argv=None, out=None):
    a = sys.argv[1:] if argv is None else list(argv)
    say = out or (lambda line: print(line))
    if len(a) < 2 or a[1] not in ("devices", "add", "revoke"):
        say(__doc__); return 2
    path = os.path.expanduser(a[0])
    if a[1] != "add" and not os.path.isfile(path):          # список и отзыв несуществующий узел не создают
        say("узла нет: %s" % path); return 2
    try:
        u = Uzel(path)
    except OSError as e:
        say("узел не открыт: %s" % e); return 2
    if a[1] == "devices":
        d = u.devices()
        if not d:
            say("устройств нет"); return 0
        for x in d:
            say("%s · %s · добавлено %s · видели %s%s" % (x["id"], "владелец" if x["role"] == "owner" else "команда", _kogda(x["added_at"]), _kogda(x["seen_at"]),
                                                          " · ОТОЗВАНО %s" % _kogda(x["revoked_at"]) if x["revoked_at"] else ""))
        return 0
    if a[1] == "revoke":
        if len(a) != 3:
            say("нужно имя устройства: revoke <имя>"); return 2
        if u.revoke(a[2]):
            say("отозвано: %s — с этой минуты не получает и не сдаёт" % a[2]); return 0
        say("не отозвано: устройства «%s» нет или оно уже отозвано" % a[2][:64]); return 1
    # add <имя> <роль> --key-file <файл>
    if len(a) != 6 or a[4] != "--key-file":
        say("нужно: add <имя> <owner|team> --key-file <новый файл для ключа>"); return 2
    kf = os.path.expanduser(a[5])
    try:                                                    # сначала место для ключа: файл должен быть НОВЫМ — чужой не перезаписываем
        fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except OSError as e:
        say("файл ключа не создан (он должен быть новым): %s" % type(e).__name__); return 1
    try:
        key = u.add_device(a[2], a[3])
    except ValueError as e:
        os.close(fd); os.unlink(kf)
        say("не добавлено: %s" % e); return 1
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(key + "\n")
    say("добавлено: %s (%s). Ключ — в файле %s (0600): передайте его на устройство и удалите файл; на узле ключа нет." % (a[2], "владелец" if a[3] == "owner" else "команда", kf))
    return 0


if __name__ == "__main__":
    sys.exit(main())
