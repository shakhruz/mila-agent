#!/usr/bin/env python3
"""pamyat_poisk.py — «Единая память», этап 2, шаг 3: поиск «найди в памяти» по словам (FTS5, без сети и без моделей).

Индекс строится из событий журнала — тех, что уже есть у устройства (значит, оно вправе их видеть), или из событий узла
с отбором по роли. Правила те же, что у памяти:
  • ищем по тексту карточек; «забытая» карточка не находится вовсе — ни текстом, ни именем;
  • правка не стирает прежнюю версию: она находится с пометкой «устарело» и идёт после живых;
  • противоречие (две версии без ссылки друг на друга) — находятся обе, каждая со своим устройством и датой;
  • у каждой находки — источник (кто сказал), устройство, дата, видимость; текста больше первых строк не отдаём;
  • роль team видит только командное: личное в индекс для неё не попадает.
Слова: без учёта регистра и «ё/е»; все слова должны быть в карточке. Слово ищется началом слова в тексте, а у русского слова
длиннее четырёх букв перед этим отбрасывается окончание (одна-две гласные, й, ь): «пятница» найдёт «до пятницы», «счета» — «счёт».
Это не морфология: «шёл» по слову «идти» не найдётся — на такое позже будут эмбеддинги, если слов не хватит.

    naiti(events, "счёт пятница", limit=10, role="owner") → [{"key", "snippet", "source", "device", "ts", "vis", "ustarelo", "id"}]
"""
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pamyat_zhurnal import bez_bloka, sup, ustarelo  # noqa: E402

MAX_SLOV = 12            # слов в запросе
MAX_SNIPPET = 240        # знаков в находке
_HEAD_RX = re.compile(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|\Z)", re.S)
_SLOVO_RX = re.compile(r"[0-9a-zа-я]+", re.I)


def norm(s):
    """Как текст и запрос приводятся к одному виду: строчные, ё → е."""
    return str(s).lower().replace("ё", "е")


_OKONCH = "аеиоуыэюяйь"


def osnova(w):
    """Слово запроса → начало для поиска: у русского слова длиннее четырёх букв — без одной-двух букв окончания."""
    if len(w) > 4 and re.fullmatch(r"[а-я]+", w):
        k = 0
        while k < 2 and len(w) - k > 4 and w[len(w) - k - 1] in _OKONCH:
            k += 1
        return w[:len(w) - k]
    return w


def slova(zapros):
    """Запрос человека → слова для поиска (буквы и цифры; знаки поиска FTS из запроса не проходят)."""
    out = []
    for w in _SLOVO_RX.findall(norm(zapros)):
        if w not in out:
            out.append(w)
    return out[:MAX_SLOV]


def telo(text):
    """Текст карточки без шапки (там источник и служебные поля) и без блока противоречия."""
    return _HEAD_RX.sub("", bez_bloka(text), count=1).strip()


def _snippet(text, words):
    t = telo(text); low = norm(t)
    pos = min([p for p in (low.find(osnova(w)) for w in words) if p >= 0] or [0])
    start = max(0, pos - 60)
    if start:
        sp = t.find(" ", start); start = sp + 1 if 0 <= sp < pos else start
    s = " ".join(t[start:start + MAX_SNIPPET].split())
    return ("…" if start else "") + s + ("…" if start + MAX_SNIPPET < len(t) else "")


def vidimye(events, role="owner"):
    """Что из событий можно искать: карточки с текстом, не забытые, видимые роли. → (список событий, id устаревших)."""
    evs = [e for e in events if isinstance(e, dict) and e.get("kind") in ("card", "forget")]
    # порядок — как у самой памяти (Device._last): по номеру узла, свои неотданные — после; не по месту в файле журнала
    evs.sort(key=lambda e: (e.get("seq") is None, e.get("seq") or 0, e.get("ts") or 0, str(e.get("id"))))
    last_forget = {}
    for i, e in enumerate(evs):
        if e["kind"] == "forget":
            last_forget[e["key"]] = i
    star = ustarelo(evs)
    out = []
    for i, e in enumerate(evs):
        if e["kind"] != "card" or not e.get("text"):
            continue
        if i < last_forget.get(e["key"], -1):                                      # версии до «забыть» не ищутся, даже если текст где-то уцелел
            continue
        if role != "owner" and e.get("vis") != "team":                             # не владелец (сотрудник команды, любая иная роль) — только командное
            continue
        out.append(e)
    return out, star


def naiti(events, zapros, limit=10, role="owner"):
    """Найти карточки по словам. → находки: живые версии первыми (по близости), устаревшие — после."""
    words = slova(zapros)
    if not words:
        return []
    evs, star = vidimye(events, role)
    if not evs:
        return []
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE cards_fts USING fts5(key, body, tokenize='unicode61')")
        db.executemany("INSERT INTO cards_fts (rowid, key, body) VALUES (?, ?, ?)",
                       [(i, norm(e["key"]), norm(telo(e["text"]))) for i, e in enumerate(evs)])
        q = " ".join('"%s"*' % osnova(w) for w in words)                                   # слова взяты в кавычки: операторы FTS из запроса невозможны
        rows = db.execute("SELECT rowid, bm25(cards_fts) FROM cards_fts WHERE cards_fts MATCH ? ORDER BY bm25(cards_fts) LIMIT 500", (q,)).fetchall()
    finally:
        db.close()
    out = []
    for rid, rank in rows:
        e = evs[rid]
        out.append({"key": e["key"], "snippet": _snippet(e["text"], words), "source": e.get("source"), "device": e.get("device"), "ts": e.get("ts"),
                    "vis": e.get("vis"), "ustarelo": e["id"] in star, "id": e["id"], "_rank": rank})
    out.sort(key=lambda r: (r["ustarelo"], r["_rank"], -(r["ts"] or 0)))
    for r in out:
        del r["_rank"]
    return out[:max(1, int(limit))]
