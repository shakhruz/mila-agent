#!/usr/bin/env python3
"""Единая память Милы — прототип этапа 1–2 (PLAN.md): журнал неизменяемых событий, файлы памяти как его проекция,
узел памяти со сквозным номером, обмен по курсору. Только стандартная библиотека, сети нет: «узел» — папка, обмен — вызовы.

Событие v2: {v: 2, id, ts, device, vis, kind, key, text, source, supersedes?, seq?}   (v1 — без v и source, с ref — читается, но не отдаётся)
  source — откуда запись (обязателен): owner · mila · document: <что> · device: <id> · perenos: <ГГГГ-ММ-ДД>.
           В файле карточки живёт полем `source:` в шапке (между строками ---). Карточка без источника событием не становится.
  supersedes — id события, которое это событие заменяет; заменённое считается устаревшим (ustarelo), но не удаляется.
  vis  — local-only (не покидает устройство — по коду) · personal (устройства владельца) · team (команда клиента)
  kind — card (карточка памяти: key = путь файла в memory/, text = содержимое) · forget (забыть key на всех устройствах)
  ref  — то же, что supersedes, в событиях v1; seq — номер, который даёт узел (единый порядок для всех устройств)

Устройство: Device(dir, memory_dir, device_id, default_vis)
  scan()     файлы → события: новая или изменённая карточка становится событием (правка — со ссылкой на прежнее)
  to_send()  что отдать узлу: свои, ещё не отданные, кроме local-only
  merge()    принять события узла: без дублей, local-only извне не принимаем, порядок — по seq
  project()  события → файлы: чужая правка ложится в файл; если файл здесь тоже правили — обе версии целы (_konflikty/)
Узел: Hub(dir) — accept(device, events) даёт seq; pull(device, after, role) отдаёт после курсора (personal — только владельцу);
  revoke(device) — отозванное устройство ничего не получает и не сдаёт.
"""
import hashlib, json, os, re, socket, sys, time, uuid

VIS = ("local-only", "personal", "team")

# Сторож секретов перед отдачей (условие приёмки этапа 1): те же образцы, что у копии дома (backup.py лежит рядом — в хуках).
# Карточку с токеном, паролем, ключом отдавать нельзя: журнал на чужом устройстве append-only, «забыть» уберёт проекцию, а событие
# с секретом там останется. Нет backup.py рядом — короткий встроенный список, чтобы сторож не исчезал молча.
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from backup import SECRET_PATTERNS as _SECRETS, has_secret as _has_secret
except Exception:   # pragma: no cover — запасной список
    _SECRETS = [(re.compile(r"\bsk[-_][A-Za-z0-9][A-Za-z0-9_-]{18,}", re.I), "api-key"), (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}", re.I), "github-token"),
                (re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"), "telegram-token"), (re.compile(r"-----BEGIN [A-Z ]*PRIV" r"ATE KEY-----"), "private-key"),
                (re.compile(r"(?i)\b(pass(?:word)?|secret|api[_-]?key|access[_-]?token|bearer)\b\s*[:=]\s*[\"']?([^\s\"',}]{8,})"), "assignment")]
    def _has_secret(rx, text):
        return rx.search(text) is not None


def secret_kind(text):
    """Вид секрета в тексте или None."""
    for rx, kind in _SECRETS:
        if _has_secret(rx, text or ""):
            return kind
    return None
KINDS = ("card", "forget")
MAX_TEXT = 200_000
ID_RX = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
KEY_RX = re.compile(r"^[^/\x00][^\x00]{0,300}$")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── Схема v2: источник (вид проверяется кодом, уточнение свободное) ─────────────────────────────────────────────
SRC_BARE = ("owner", "mila")                      # «сказал владелец», «вывод Милы» — уточнение не обязательно
SRC_DETAIL = ("document", "device", "perenos")    # «из документа …», «с другого устройства: <id>», «перенос из файлов памяти <дата>»
_SRC_RX = re.compile(r"^(owner|mila|document|device|perenos)(?::[ \t]*(.{1,200}))?$")
_DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEAD_RX = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)


def norm_source(v):
    """Источник в едином виде («вид» или «вид: уточнение») или None, если он не годится."""
    if not isinstance(v, str):
        return None
    m = _SRC_RX.match(v.strip())
    if not m:
        return None
    kind, det = m.group(1), (m.group(2) or "").strip()
    if kind in SRC_BARE:
        return kind + (": " + det if det else "")
    if not det or (kind == "device" and not ID_RX.match(det)) or (kind == "perenos" and not _DATE_RX.match(det)):
        return None
    return "%s: %s" % (kind, det)


def pusto_telo(text):
    """Карточка без содержания: пусто, одни пробелы или одна шапка. Такая — не правка: текст убирает только «забыть»."""
    return not _HEAD_RX.sub("", text or "", count=1).strip()


def card_source(text):
    """Источник из шапки карточки (поле source: между строками ---) или None."""
    m = _HEAD_RX.match(text or "")
    if not m:
        return None
    for line in m.group(1).split("\n"):
        if line.startswith("source:"):
            return norm_source(line[len("source:"):])
    return None


def with_source(text, source):
    """Текст карточки с полем source в шапке (шапка создаётся, если её нет; прежнее поле заменяется)."""
    m = _HEAD_RX.match(text or "")
    if not m:
        return "---\nsource: %s\n---\n%s" % (source, text or "")
    lines = [l for l in m.group(1).split("\n") if not l.startswith("source:")] + ["source: %s" % source]
    return "---\n%s\n---\n%s" % ("\n".join(lines), text[m.end():])


def sup(e):
    """id события, которое e заменяет (supersedes в v2, ref в v1)."""
    return e.get("supersedes") or e.get("ref")


def ustarelo(evs):
    """id событий, заменённых более новыми (правка факта = новое событие; старое остаётся, статус считается по ссылке)."""
    ids = {e["id"] for e in evs}
    return {sup(e) for e in evs if sup(e) in ids}


def valid(e):
    return (isinstance(e, dict) and isinstance(e.get("id"), str) and bool(ID_RX.match(e["id"])) and isinstance(e.get("ts"), (int, float))
            and isinstance(e.get("device"), str) and bool(ID_RX.match(e["device"])) and e.get("vis") in VIS and e.get("kind") in KINDS
            and isinstance(e.get("key"), str) and bool(KEY_RX.match(e["key"])) and ".." not in e["key"].split("/")
            and isinstance(e.get("text"), str) and len(e["text"]) <= MAX_TEXT and (e.get("ref") is None or isinstance(e["ref"], str))
            and (e.get("supersedes") is None or isinstance(e["supersedes"], str)) and e.get("v", 1) in (1, 2)
            and (e.get("v", 1) == 1 or (e.get("source") is not None and norm_source(e.get("source")) == e.get("source"))))


def valid_v2(e):
    """Годится к обмену: событие v2 с источником. События v1 (без источника) узел и устройства друг от друга не принимают."""
    return valid(e) and e.get("v") == 2


def _read(path):
    out = []
    try:
        for line in open(path, encoding="utf-8"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def _write(path, rows):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _state(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(path, obj):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


# ── Противоречие в файле карточки: вторая версия показана блоком в конце файла; блок — не текст карточки ─────────
# Текст карточки должен вернуться из файла байт в байт. Если он кончается переводом строки — блок идёт сразу за ним
# (метка BLOK_A); если нет — перед блоком добавлен один перевод строки, и об этом говорит другая метка (BLOK_A0).
BLOK_A, BLOK_A0, BLOK_Z = "<!-- mila:protivorechie -->", "<!-- mila:protivorechie:0 -->", "<!-- /mila:protivorechie -->"
_BLOK_RX = re.compile(r"(?:" + re.escape(BLOK_A) + r"|\n" + re.escape(BLOK_A0) + r").*?" + re.escape(BLOK_Z) + r"\n?", re.S)


def bez_bloka(text):
    """Текст карточки без блока противоречия (блок дописывает проекция; событием он не становится)."""
    return _BLOK_RX.sub("", text or "")


def blok(rivals, text=""):
    """Блок «есть другая версия»: устройство, дата, источник и текст каждой — обе версии целы и видны в самом файле.
    text — текст карточки, за которым пойдёт блок (нужен, чтобы выбрать метку начала)."""
    nl = text.endswith("\n") or not text
    out = [BLOK_A if nl else "\n" + BLOK_A0, "## Противоречие: есть другая версия этой карточки", "Обе версии сохранены. Чтобы снять противоречие — поправьте текст карточки выше.", ""]
    for x in sorted(rivals, key=lambda x: (x["ts"], x["id"])):
        out += ["### %s · %s · источник: %s" % (x["device"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(x["ts"])), x.get("source") or "не указан"),
                bez_bloka(x["text"]).rstrip("\n"), ""]
    return "\n".join(out + [BLOK_Z]) + "\n"


class Device:
    def __init__(self, dir, memory_dir, device_id, default_vis="local-only", now=time.time):
        assert ID_RX.match(device_id) and default_vis in VIS
        self.dir, self.mem, self.id, self.default_vis, self.now = dir, memory_dir, device_id, default_vis, now
        self.jpath = os.path.join(dir, "journal.jsonl")
        self.spath = os.path.join(dir, "state.json")   # sent: [id], cursor: seq, files: {key: sha того, что проекция знает}, vis: {key: vis}

    def events(self):
        """Журнал устройства. Разбор кэшируется по отпечатку файла (время, размер): круг обмена читает журнал один раз."""
        try:
            st = os.stat(self.jpath); fp = (st.st_mtime_ns, st.st_size)
        except OSError:
            return []
        if getattr(self, "_ev_fp", None) != fp:
            self._ev = [e for e in _read(self.jpath) if valid(e)]; self._ev_fp = fp
        return [dict(e) for e in self._ev]

    def state(self):
        s = _state(self.spath, {})
        s.setdefault("sent", []); s.setdefault("cursor", 0); s.setdefault("files", {}); s.setdefault("vis", {}); s.setdefault("stat", {}); s.setdefault("held", {}); s.setdefault("nosrc", [])
        return s

    def _files(self):
        out = {}
        for root, dirs, files in os.walk(self.mem):
            dirs[:] = [d for d in sorted(dirs) if not d.startswith("_") and d not in ("days", "weeks", "months")]
            for f in sorted(files):
                if f.endswith(".md"):
                    p = os.path.join(root, f)
                    if not os.path.islink(p):
                        try:
                            out[os.path.relpath(p, self.mem)] = open(p, encoding="utf-8").read()
                        except (OSError, UnicodeDecodeError):
                            pass
        return out

    def _shas(self, s):
        """key → sha файла памяти сейчас. Файл перечитывается, только если изменились время или размер (s["stat"])."""
        out = {}
        for root, dirs, files in os.walk(self.mem):
            dirs[:] = [d for d in sorted(dirs) if not d.startswith("_") and d not in ("days", "weeks", "months")]
            for f in sorted(files):
                if not f.endswith(".md"):
                    continue
                p = os.path.join(root, f)
                if os.path.islink(p):
                    continue
                key = os.path.relpath(p, self.mem)
                try:
                    st = os.stat(p); was = s["stat"].get(key)
                    if was and was[0] == st.st_mtime_ns and was[1] == st.st_size:
                        out[key] = was[2]; continue
                    h = sha(bez_bloka(open(p, encoding="utf-8").read())); s["stat"][key] = [st.st_mtime_ns, st.st_size, h]; out[key] = h
                except (OSError, UnicodeDecodeError):
                    pass
        for gone in set(s["stat"]) - set(out):
            s["stat"].pop(gone, None)
        return out

    def _put(self, s, key, text, dop=""):
        """Файл карточки: текст события и, если есть, блок противоречия (dop). sha в состоянии — по тексту без блока."""
        path = os.path.join(self.mem, key); os.makedirs(os.path.dirname(path) or self.mem, exist_ok=True)
        open(path, "w", encoding="utf-8").write(text + dop)
        st = os.stat(path); s["stat"][key] = [st.st_mtime_ns, st.st_size, sha(text)]

    def _last(self, evs=None):
        """key → последнее событие по этому ключу (по seq узла, свои неотданные — после)."""
        last = {}
        for e in sorted(evs if evs is not None else self.events(), key=lambda e: (e.get("seq") is None, e.get("seq") or 0, e["ts"], e["id"])):
            last[e["key"]] = e
        return last

    def set_vis(self, key, vis):
        """Поднять или опустить видимость карточки — явное действие человека. Действует на следующие события; ОПУСКАНИЕ
        действует и на свои ещё не отданные события этой карточки (карточка, помеченная «только здесь» до первого обмена, не уйдёт).
        Поднятие прежних версий не трогает: текст, написанный как «только здесь», не должен уехать задним числом — уходит
        только новая версия. Что уже ушло — не отозвать (это и есть причина «закрыто по умолчанию»)."""
        assert vis in VIS
        s = self.state(); s["vis"][key] = vis
        sent = set(s["sent"]); evs = self.events(); changed = 0
        for e in evs:
            if e["device"] == self.id and e["key"] == key and e["id"] not in sent and VIS.index(vis) < VIS.index(e["vis"]):
                e["vis"] = vis; changed += 1
        if changed:
            _write(self.jpath, evs)
        _save(self.spath, s)
        return changed

    def scan(self):
        """Файлы → события. Возвращает новые события."""
        evs = self.events(); s = self.state(); last = self._last(evs); new = []
        shas = self._shas(s); nosrc = {k for k in s["nosrc"] if k in shas and s["files"].get(k) != shas[k]}
        pusto = {k for k in s.get("pusto") or [] if k in shas and s["files"].get(k) != shas[k]}
        for key, h in shas.items():
            if s["files"].get(key) == h:
                continue
            try:
                text = bez_bloka(open(os.path.join(self.mem, key), encoding="utf-8").read())
            except (OSError, UnicodeDecodeError):
                continue
            prev = last.get(key)
            if pusto_telo(text):                # файл очищен (пусто или одна шапка): это не правка и не «забыть» — события нет,
                nosrc.discard(key)              # перенос источника в такой файл не пишется; была карточка — status скажет
                if prev and prev["kind"] == "card":
                    pusto.add(key)
                continue
            pusto.discard(key)
            src = card_source(text)
            if src is None:                     # без источника запись не принимается: карточка остаётся файлом и названа в status
                nosrc.add(key); continue
            e = {"v": 2, "id": "e" + uuid.uuid4().hex, "ts": self.now(), "device": self.id, "vis": s["vis"].get(key, prev["vis"] if prev and prev["kind"] == "card" else self.default_vis),
                 "kind": "card", "key": key, "text": text[:MAX_TEXT], "source": src}
            if prev:
                e["supersedes"] = prev["id"]
            new.append(e); s["files"][key] = sha(text); nosrc.discard(key)
        s["nosrc"] = sorted(nosrc); s["pusto"] = sorted(pusto)
        if new:
            _write(self.jpath, evs + new)
        _save(self.spath, s)
        return new

    def forget(self, key, source="owner"):
        """«Забыть»: событие, которое исполняется на всех устройствах; здесь — сразу (файл и тексты прежних событий).
        Источник — слово человека (owner), если не сказано иное."""
        src = norm_source(source)
        assert src, "forget: источник не годится"
        prev = self._last().get(key)
        e = {"v": 2, "id": "e" + uuid.uuid4().hex, "ts": self.now(), "device": self.id, "vis": prev["vis"] if prev else self.default_vis,
             "kind": "forget", "key": key, "text": "", "source": src}
        if prev:
            e["supersedes"] = prev["id"]
        _write(self.jpath, self.events() + [e]); self.project()
        return e

    def to_send(self):
        """Что отдать узлу: свои, ещё не отданные, кроме local-only. Событие с секретом не уходит: карточка становится local-only
        (и её неотданные события тоже), а в состоянии остаётся «held» — status называет число и виды."""
        s = self.state(); sent = set(s["sent"]); out = []; held = dict(s.get("held") or {}); changed = False
        for e in self.events():
            if e["device"] != self.id or e["vis"] == "local-only" or e["id"] in sent or e.get("v") != 2:
                continue                    # события v1 (без источника) не уходят — до команды переноса
            if e["kind"] == "card" and pusto_telo(e["text"]):
                continue                    # версия, стёртая своим же «забыть» до обмена: пустую карточку узлу не шлём —
                                            # иначе у остальных последней версией общей карточки стал бы пустой текст
            kind = secret_kind(e.get("text", "")) if e["kind"] == "card" else None
            if kind:
                self.set_vis(e["key"], "local-only"); held[e["key"]] = kind; changed = True
                continue
            out.append(e)
        if changed:
            s = self.state(); s["held"] = held; _save(self.spath, s)
        return out

    def mark_sent(self, accepted):
        """accepted — события, как их вернул узел (с seq): запоминаем номер у своих."""
        if not accepted:
            return
        s = self.state(); by = {e["id"]: e for e in accepted}; evs = self.events()
        for e in evs:
            if e["id"] in by:
                e["seq"] = by[e["id"]]["seq"]
        s["sent"] = sorted(set(s["sent"]) | set(by)); _write(self.jpath, evs); _save(self.spath, s)

    def otkloneno(self, rejected):
        """Узел явно отклонил наше «забыть» (карточку писал не только этот сотрудник). Событие не было принято — убираем его
        из журнала и больше не шлём. Свои прежние версии карточки здесь уже стёрты (забыли сразу), поэтому убираем из журнала
        все события этой карточки и отводим курсор назад: следующий же приём вернёт их с узла с текстом, проекция — файл.
        → имена возвращаемых карточек."""
        ids = {r.get("id") for r in rejected or () if isinstance(r, dict) and r.get("otkaz") == "chuzhaya"}
        evs = self.events()
        keys = {e["key"] for e in evs if e["id"] in ids and e["kind"] == "forget" and e["device"] == self.id and not isinstance(e.get("seq"), int)}
        if not keys:
            return []
        seqs = [e["seq"] for e in evs if e["key"] in keys and isinstance(e.get("seq"), int)]
        _write(self.jpath, [e for e in evs if e["key"] not in keys])
        s = self.state()
        if seqs:
            s["cursor"] = min(s["cursor"], min(seqs) - 1)
        for k in keys:
            s["files"].pop(k, None); s["stat"].pop(k, None); s.get("blok", {}).pop(k, None)
        _save(self.spath, s)
        return sorted(keys)

    def otklonena_pravka(self, rejected):
        """Узел отклонил нашу правку общей карточки (её переписывает владелец; сотрудник дополняет своей записью).
        Отклонённые события убираем из журнала и больше не шлём. Текст правки не теряем: он становится отдельной карточкой
        сотрудника «<имя>.dop-<устройство>.md» рядом — это и есть его дополнение, оно уйдёт следующим обменом как его запись.
        Сам файл общей карточки возвращается к версии владельца (проекция в этом же обмене). → [(карточка, дополнение)]."""
        ids = {r.get("id") for r in rejected or () if isinstance(r, dict) and r.get("otkaz") == "pravka"}
        evs = self.events()
        moi = [e for e in evs if e["id"] in ids and e["kind"] == "card" and e["device"] == self.id and not isinstance(e.get("seq"), int)]
        if not moi:
            return []
        posl = {}
        for e in moi:                                        # последняя отклонённая версия по каждой карточке
            posl[e["key"]] = e
        ubrat = {e["id"] for e in moi}
        _write(self.jpath, [e for e in evs if e["id"] not in ubrat])
        s = self.state(); out = []
        for key, e in sorted(posl.items()):
            stem, ext = os.path.splitext(key)
            dop = "%s.dop-%s%s" % (stem, self.id, ext or ".md")
            path, dpath = os.path.join(self.mem, key), os.path.join(self.mem, dop)
            if e["text"].strip():
                os.makedirs(os.path.dirname(dpath), exist_ok=True)
                if os.path.isfile(dpath):                    # дополнение уже есть — дописываем, прежнее не затираем
                    with open(dpath, "a", encoding="utf-8") as f:
                        f.write("\n\n" + bez_bloka(e["text"]).split("---", 2)[-1].strip() + "\n")
                else:
                    with open(dpath, "w", encoding="utf-8") as f:
                        f.write(bez_bloka(e["text"]))
            try:
                os.remove(path)                              # файл общей карточки вернёт проекция — из версии владельца
            except OSError:
                pass
            s["files"].pop(key, None); s["stat"].pop(key, None); s.get("blok", {}).pop(key, None)
            out.append((key, dop))
        _save(self.spath, s)
        return out

    def merge(self, remote, cursor=None):
        evs = self.events(); have = {e["id"] for e in evs}; n = 0
        for r in remote:
            if not valid_v2(r) or r["vis"] == "local-only" or r["id"] in have or not isinstance(r.get("seq"), int):
                continue
            evs.append(dict(r)); have.add(r["id"]); n += 1
        s = self.state(); was = s["cursor"]
        if cursor is not None:
            s["cursor"] = max(int(cursor), s["cursor"])
        if n:
            _write(self.jpath, evs)
        if n or s["cursor"] != was:
            _save(self.spath, s)
        return n

    def project(self):
        """События → файлы. Возвращает {"written": [...], "removed": [...], "conflicts": [...]}."""
        evs = self.events(); s = self.state(); last = self._last(evs); files = self._shas(s)
        out = {"written": [], "removed": [], "conflicts": []}
        forgotten = {k for k, e in last.items() if e["kind"] == "forget"}
        if forgotten:                                            # забыть — и в прежних событиях журнала текста не остаётся
            for e in evs:
                if e["key"] in forgotten and e["kind"] == "card":
                    e["text"] = ""
            _write(self.jpath, evs)
        by_key = {}
        for x in evs:
            by_key.setdefault(x["key"], []).append(x)
        for key, e in last.items():
            path = os.path.join(self.mem, key)
            if e["kind"] == "forget":
                if os.path.isfile(path):
                    os.remove(path); out["removed"].append(key)
                for c in self._conflict_files(key):
                    os.remove(c)
                s["files"].pop(key, None); s["stat"].pop(key, None); continue
            here = files.get(key); want = sha(e["text"])
            if here is not None and here != want and s["files"].get(key) != here:
                continue      # файл здесь создали или правили, а событием это ещё не стало — не затираем: сначала scan(), потом проекция
            # противоречие: две версии одной карточки без ссылки друг на друга (обе заменяют одно и то же) с разных устройств.
            # Обе хранятся с датами; в файле — поздняя по номеру узла, другая показана блоком в этом же файле и лежит рядом.
            rivals = [x for x in by_key.get(key, ()) if x["kind"] == "card" and x["id"] != e["id"] and sup(x) == sup(e)
                      and x["device"] != e["device"] and x["text"] and sha(x["text"]) != want]
            dop = blok(rivals, e["text"]) if rivals else ""
            if dop and here == want:                # блок могли стереть руками, не тронув текст — тогда он возвращается
                try:
                    na_meste = open(path, encoding="utf-8").read().endswith(dop)
                except (OSError, UnicodeDecodeError):
                    na_meste = False
            else:
                na_meste = True
            if here is None or here != want or s.get("blok", {}).get(key, "") != sha(dop) or not na_meste:
                self._put(s, key, e["text"], dop); out["written"].append(key)
            s.setdefault("blok", {})[key] = sha(dop)
            s["files"][key] = want
            # следующая правка поверх победившей снимает противоречие (соперник перестаёт заменять то же самое).
            for c in self._conflict_files(key):
                os.remove(c)
            if rivals:
                cdir = os.path.join(self.mem, "_konflikty"); os.makedirs(cdir, mode=0o700, exist_ok=True)
                for x in rivals:
                    open(os.path.join(cdir, "%s.%s.md" % (key.replace("/", "__")[:-3], x["device"])), "w", encoding="utf-8").write(x["text"])
                out["conflicts"].append(key)
        _save(self.spath, s)
        return out

    def _conflict_files(self, key):
        cdir = os.path.join(self.mem, "_konflikty"); pref = key.replace("/", "__")[:-3] + "."
        try:
            return [os.path.join(cdir, f) for f in os.listdir(cdir) if f.startswith(pref)]
        except OSError:
            return []

    def news(self, after=0, limit=12):
        """«Что было на других устройствах» после номера after — строки для начала сессии, без текста карточек:
        устройство, что сделано, какая карточка. Забытое названо только словом «забыто» — без имени карточки."""
        evs = [e for e in self.events() if e["device"] != self.id and isinstance(e.get("seq"), int) and e["seq"] > int(after)]
        seen = {e["id"] for e in self.events()}; lines = []
        gone = {k for k, e in self._last().items() if e["kind"] == "forget"}       # имя забытой карточки в сводке не звучит
        for e in sorted(evs, key=lambda e: e["seq"]):
            if e["kind"] == "card" and e["key"] in gone:
                continue
            if e["kind"] == "forget":
                lines.append("%s · забыто по слову человека" % e["device"])
            else:
                lines.append("%s · %s · %s" % (e["device"], "правка" if sup(e) in seen else "новая карточка", e["key"]))
        for key, devs in sorted(self.protivorechiya().items()):                    # правило 3: сводка называет противоречие
            if key not in gone:
                lines.append("⚠ противоречие · %s · версии: %s" % (key, ", ".join(devs)))
        head = "На других устройствах с прошлого раза: %d" % len(lines) if lines else "На других устройствах с прошлого раза — без изменений"
        more = ["…и ещё %d" % (len(lines) - limit)] if len(lines) > limit else []
        return [head] + lines[-limit:] + more

    def protivorechiya(self):
        """key → устройства, чьи версии карточки спорят (две версии без ссылки друг на друга), по текущему журналу."""
        evs = self.events(); last = self._last(evs); out = {}
        po_klyuchu = {}                                # карточки по ключу — один проход: поиск по всему журналу на каждый ключ был
        for x in evs:                                  # квадратичным (5000 карточек — 2 с на каждый круг обмена, замер 14.12)
            if x["kind"] == "card":
                po_klyuchu.setdefault(x["key"], []).append(x)
        for key, e in last.items():
            if e["kind"] != "card":
                continue
            r = [x for x in po_klyuchu.get(key, ()) if x["id"] != e["id"] and sup(x) == sup(e)
                 and x["device"] != e["device"] and x["text"] and sha(x["text"]) != sha(e["text"])]
            if r:
                out[key] = sorted({e["device"]} | {x["device"] for x in r})
        return out

    def perenos(self, data):
        """Команда переноса: карточкам без источника в шапку ставится `source: perenos: <дата>`,
        своим ещё не отданным событиям v1 — то же в журнале. Правит файлы памяти: запускать после копии дома.
        Возвращает {"files": [...], "events": N}."""
        src = norm_source("perenos: %s" % data)
        assert src, "perenos: дата ГГГГ-ММ-ДД"
        self.scan(); s = self.state(); done = []
        for key in list(s["nosrc"]):
            path = os.path.join(self.mem, key)
            try:
                text = open(path, encoding="utf-8").read()
            except (OSError, UnicodeDecodeError):
                continue
            if card_source(bez_bloka(text)) is None and not os.path.islink(path):
                open(path, "w", encoding="utf-8").write(with_source(text, src)); done.append(key)
        evs = self.events(); sent = set(s["sent"]); n = 0
        for e in evs:
            if e["device"] == self.id and e.get("v", 1) == 1 and e["id"] not in sent:
                e["v"] = 2; e["source"] = src; n += 1
                if e.get("ref") and not e.get("supersedes"):
                    e["supersedes"] = e.pop("ref")
        if n:
            _write(self.jpath, evs)
        self.scan()
        return {"files": sorted(done), "events": n}

    def sync(self, hub, role="owner"):
        """Один круг обмена: файлы → события → узлу; с узла → события → файлы. Возвращает счёт."""
        self.scan()
        if hasattr(hub, "accept2"):                           # узел с явными отказами (SQLite, сеть); узел-папка их не даёт
            acc, rej = hub.accept2(self.id, self.to_send())
        else:
            acc, rej = hub.accept(self.id, self.to_send()), []
        self.mark_sent(acc)
        vozvrat = self.otkloneno(rej)
        dopolneniya = self.otklonena_pravka(rej)
        got, cur = hub.pull(self.id, self.state()["cursor"], role)
        before = self.state()["cursor"]
        n = self.merge(got, cur)
        news = self.news(before) + ["↩ %s · общую карточку забывает её владелец — карточка возвращена" % k for k in vozvrat]
        news += ["↩ %s · общую карточку переписывает её владелец — дополните: ваша правка сохранена отдельной записью %s" % kv for kv in dopolneniya]
        return {"sent": len(acc), "received": n, "rejected": vozvrat, "additions": dopolneniya, "news": news, **self.project()}


class Hub:
    """Узел памяти одной личности: принимает события, даёт сквозной номер, отдаёт после курсора."""
    def __init__(self, dir):
        self.jpath = os.path.join(dir, "hub.jsonl"); self.spath = os.path.join(dir, "hub-state.json")

    def _st(self):
        s = _state(self.spath, {}); s.setdefault("revoked", []); return s

    def revoke(self, device):
        s = self._st(); s["revoked"] = sorted(set(s["revoked"]) | {device}); _save(self.spath, s)

    def accept(self, device, events):
        if device in self._st()["revoked"]:
            return []
        evs = _read(self.jpath); have = {e["id"]: e for e in evs}; out = []; seq = max([e["seq"] for e in evs] or [0])
        for e in events:
            if not valid_v2(e) or e["vis"] == "local-only" or e["device"] != device:   # без источника и local-only узел не принимает, даже если прислали
                continue
            if e["id"] in have:
                out.append(have[e["id"]]); continue
            seq += 1; r = {k: e[k] for k in ("v", "id", "ts", "device", "vis", "kind", "key", "text", "source", "supersedes", "ref") if k in e}; r["seq"] = seq
            evs.append(r); have[r["id"]] = r; out.append(r)
        forgotten = {e["key"] for e in evs if e["kind"] == "forget"}
        for e in evs:                                            # забытое — и на узле без текста
            if e["key"] in forgotten and e["kind"] == "card" and e["seq"] < max(x["seq"] for x in evs if x["key"] == e["key"] and x["kind"] == "forget"):
                e["text"] = ""
        _write(self.jpath, evs)
        return out

    def pull(self, device, after=0, role="owner"):
        """role: owner — устройство владельца (personal и team); team — цифровой сотрудник команды (только team)."""
        if device in self._st()["revoked"]:
            return [], after
        evs = [e for e in _read(self.jpath) if e["seq"] > int(after) and (role == "owner" or e["vis"] == "team")]
        allseq = [e["seq"] for e in _read(self.jpath)]
        return evs, max(allseq or [int(after)])


# ── Команда дома (этап 1: журнал в ядре + проекция, без сети; узел — папка) ──────────────────────────────────────────
# mila memory status|scan|project|forget <карточка>|vis <карточка> <local-only|personal|team>|sync [папка узла]|find <слова>
# Журнал устройства: $MILA_PAMYAT_DIR или ~/.local/state/mila/pamyat/<устройство>/ (journal.jsonl + state.json, 600).
# Память: $MILA_MEMORY_DIR или ~/.claude/projects/<-путь-к-work->/memory. Устройство: $MILA_DEVICE_ID или имя машины.
# Видимость новой карточки по умолчанию — personal (устройства владельца); local-only и team — карточкой через `vis`;
# $MILA_PAMYAT_VIS меняет умолчание. На Маке Mila App и ядро в терминале пишут в один журнал — одно устройство.
def _default_memory_dir():
    work = os.path.realpath(os.path.expanduser(os.environ.get("MILA_WORK") or "~/work"))
    claude = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return os.path.join(claude, "projects", work.replace("/", "-"), "memory")


def _device_from_env():
    dev = os.environ.get("MILA_DEVICE_ID") or re.sub(r"[^A-Za-z0-9_-]", "-", socket.gethostname().split(".")[0])[:64] or "device"
    vis = os.environ.get("MILA_PAMYAT_VIS") or "personal"
    if vis not in VIS:
        vis = "personal"
    ddir = os.environ.get("MILA_PAMYAT_DIR") or os.path.expanduser(os.path.join("~/.local/state/mila/pamyat", dev))
    mem = os.environ.get("MILA_MEMORY_DIR") or _default_memory_dir()
    os.makedirs(ddir, mode=0o700, exist_ok=True)
    return Device(ddir, mem, dev, vis)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    cmd = a[0] if a else "status"
    d = _device_from_env()
    if cmd == "status":
        evs = d.events(); st = d.state()
        unsent = d.to_send(); st = d.state()
        out = {"device": d.id, "journal": d.jpath, "memory": d.mem, "events": len(evs), "cards": len({e["key"] for e in evs if e["kind"] == "card"}),
               "unsent": len(unsent), "cursor": st.get("cursor", 0), "default_vis": d.default_vis, "held": len(st.get("held") or {}),
               "no_source": len(st.get("nosrc") or []), "v1_unsent": len([e for e in evs if e["device"] == d.id and e.get("v", 1) == 1 and e["id"] not in set(st.get("sent") or [])]),
               "conflicts": len(d.protivorechiya())}
        if out["no_source"]:
            out["no_source_note"] = "без источника (в журнал не входят, остаются файлами): %s%s — поле source: в шапке карточки или команда migrate" % (
                ", ".join(st["nosrc"][:5]), " и ещё %d" % (out["no_source"] - 5) if out["no_source"] > 5 else "")
        if st.get("pusto"):
            out["empty"] = len(st["pusto"])
            out["empty_note"] = "пустая карточка не отправлена: %s — у остальных остался прежний текст; хотели убрать — скажите «забыть» (mila memory forget <карточка>)" % ", ".join(st["pusto"][:5])
        if out["held"]:
            out["held_note"] = "не отдано: %d (секрет) — карточки переведены в local-only: %s" % (out["held"], ", ".join("%s (%s)" % kv for kv in sorted(st["held"].items())[:5]))
        print(json.dumps(out, ensure_ascii=False)); return 0
    if cmd == "scan":
        new = d.scan(); print(json.dumps({"device": d.id, "new_events": len(new), "keys": [e["key"] for e in new][:20]}, ensure_ascii=False)); return 0
    if cmd == "project":
        r = d.project(); print(json.dumps({"device": d.id, "projected": r}, ensure_ascii=False)); return 0
    if cmd == "forget":
        if len(a) < 2: print("forget: нужна карточка (путь в memory/)", file=sys.stderr); return 2
        e = d.forget(a[1]); print(json.dumps({"device": d.id, "forget": a[1], "event": e["id"] if e else None}, ensure_ascii=False)); return 0 if e else 1
    if cmd == "vis":
        if len(a) < 3 or a[2] not in VIS: print("vis: нужны карточка и видимость (%s)" % "|".join(VIS), file=sys.stderr); return 2
        d.set_vis(a[1], a[2]); print(json.dumps({"device": d.id, "key": a[1], "vis": a[2]}, ensure_ascii=False)); return 0
    if cmd == "migrate":
        if len(a) < 3 or a[2] != "--yes" or not _DATE_RX.match(a[1]):
            print("migrate: нужны дата ГГГГ-ММ-ДД и --yes. Команда правит файлы памяти (ставит source: perenos: <дата>) — "
                  "сначала сделайте копию: `mila backup run` и `mila backup verify --write`", file=sys.stderr); return 2
        r = d.perenos(a[1]); print(json.dumps({"device": d.id, "migrate": {"files": len(r["files"]), "events": r["events"]}}, ensure_ascii=False)); return 0
    if cmd == "sync":
        hub_dir = a[1] if len(a) > 1 else os.environ.get("MILA_PAMYAT_HUB")
        if not hub_dir: print("sync: нужна папка узла (аргумент или MILA_PAMYAT_HUB); сеть — этап 2", file=sys.stderr); return 2
        r = d.sync(Hub(os.path.expanduser(hub_dir)), os.environ.get("MILA_PAMYAT_ROLE") or "owner")
        print(json.dumps({"device": d.id, "sync": r}, ensure_ascii=False)); return 0
    if cmd == "find":
        if len(a) < 2 or not " ".join(a[1:]).strip(): print("find: нужны слова — что искать в памяти", file=sys.stderr); return 2
        import pamyat_poisk                                  # рядом с этим файлом; только для этой команды
        d.scan()                                             # сначала свежие правки файлов — в журнал: ищем по тому, что есть сейчас
        r = pamyat_poisk.naiti(d.events(), " ".join(a[1:]), 10, "owner")
        print(json.dumps({"device": d.id, "query": pamyat_poisk.slova(" ".join(a[1:])), "found": r}, ensure_ascii=False)); return 0
    print("pamyat_zhurnal.py status|scan|project|forget <карточка>|vis <карточка> <видимость>|migrate <ГГГГ-ММ-ДД> --yes|sync [папка узла]|find <слова>", file=sys.stderr); return 2


if __name__ == "__main__":
    sys.exit(main())
