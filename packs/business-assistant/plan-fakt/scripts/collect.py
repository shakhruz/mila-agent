#!/usr/bin/env python3
"""plan-fakt · draft of the week's facts from the Mila's own files — a starting point she rewrites in her words.

  collect.py [--work ~/work] [--monday YYYY-MM-DD] > data.draft.json

Sources (only what exists; missing → "нет данных", never a guess):
- ~/work/WEEK.md — the week plan (lines "- [x] …", "- [ ] …", "🟢/🟡/🔴/⚪ …" become the plan slide);
- ~/work/state/day-<date>.json Mon–Fri — the day boards (pult-dnya): done with evidence, waiting, carried;
- ~/work/MONEY.md — money only if the Mila keeps it; lines "Ключ: значение" become cover tiles. No file → no money slide.
Output: data.json for make_slides.py with "draft": true and "facts" (counts, sources) for the post text.
"""
import argparse, datetime, glob, json, os, re, sys

MARK = {"done": "🟢", "now": "🟡", "queue": "⚪", "wait": "🟡", "dropped": "⚪"}

# Личные данные на слайд не попадают: WEEK.md и MONEY.md — свободный текст. Как пульт дня (pult-dnya):
# карта → ****1234 (окно 13–19 цифр с Луной), телефон в форме телефона → ⟦тел⟧, почта → ⟦почта⟧.
PHONE_RE = re.compile(r"(?<![\w(])(?:\+|\()?\d[\d ()\-]{7,}\d(?!\w)")
MAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


# Card numbers in a text. The same block, letter for letter, lives in send-guard.py, bot_send.py, day_board.py and collect.py
# (each of them runs alone, without the others): change all four together, tests/test_card_spans.py checks they are equal.
_PAN = re.compile(r"(?<![\d+])(?:\d[ -]?){12,}\d(?!\d)")
_CARD_KINDS = ((4, 4, 4, 4, 3), (19,), (4, 4, 4, 4), (16,), (4, 6, 5), (15,))   # how a card is written, digits per group
_MONEY = re.compile(r"(?:[.,]\d{1,2})?\s*(?:[$€£₽₸₴]|(?:usdt?|eur|euros?|rub|uzs|kzt|gbp|aed|dollars?|bucks|so['’‘ʻʼ`]?m|sum|сум|сўм|сом|руб|долл?|доллар|евро|тенге|тыс|млн|минг|ming|mln|k|к|р|у\.? ?е)(?![a-zа-яё]{4}))", re.I)
_WORD, _LONG_CARD = re.compile(r"\s+[^\W\d_]"), re.compile(r"(?!5614|6262)(?:50|5[6-9]|6)")     # 19 digits: UnionPay, Maestro; Uzcard has 16
_NOT_CARD = (r"\d{1,3}(?: \d{3})+",                                              # 1 000 000: sums in groups of three
             r"(?<!\d[ -])(?:\d{4,9}000[ -]\d{4,9}000|\d{2,9}000-\d{2,9}000)(?![ -]?\d)",   # 1000000-7500000, no digits next to it
             r"(?:19|20)\d\d-\d\d-\d\d", r"\d\d-\d\d-(?:19|20)\d\d")             # dates


def _luhn(d):
    t = 0
    for i, ch in enumerate(reversed(d)):
        x = int(ch)
        if i % 2:
            x = x * 2 - 9 if x > 4 else x * 2
        t += x
    return t % 10 == 0


def _card_spans(t, allow=()):
    """[(start, end, digits)] of card numbers: 13–19 digits, spaces or dashes between groups allowed, Luhn; never starts with 0, 1, 7
    or 20 (years, hours, orders). allow — the owner's own numbers: they, sums and dates are cut out before the search, or next to other
    digits they add up to a card by chance. A known kind of card is taken first and whole; a run of digits is never longer than 19."""
    t = str(t or "")
    k = re.sub(r"(?<=\d)[\u00a0\u2007\u2009\u202f](?=\d)", " ", t)                # same length: positions match the text
    k = re.sub(r"(?<=\d)[\u2010-\u2014](?=\d)", "-", k)
    own = sorted({d for d in (re.sub(r"\D", "", str(x)) for x in allow) if 13 <= len(d) <= 19}, key=len, reverse=True)
    skip = re.compile(r"(?<!\d)(?:%s)(?!\d)" % "|".join(["[ -]?".join(d) for d in own] + list(_NOT_CARD)))
    card = lambda d: 13 <= len(d) <= 19 and d[0] not in "017" and d[:2] != "20" and len(set(d)) > 1 and _luhn(d)
    out = []

    def is_sum(first, end):
        """The three digits after 16 that pass Luhn themselves: a sum if a currency follows, or any word unless this kind of card can have 19 digits."""
        return bool(_MONEY.match(k, end) or (_WORD.match(k, end) and not _LONG_CARD.match(first)))

    def piece(a, b):
        for m in _PAN.finditer(k[a:b]):
            g = [(a + m.start() + x.start(), a + m.start() + x.end()) for x in re.finditer(r"\d+", m.group())]
            c = [k[x:y] for x, y in g]
            size = [len(x) for x in c]

            def known(n):
                for kind in _CARD_KINDS:
                    if tuple(size[n:n + len(kind)]) == kind and card("".join(c[n:n + len(kind)])):
                        if len(kind) == 5 and card("".join(c[n:n + 4])) and is_sum(c[n], g[n + 4][1]):
                            continue                                             # a card of 16 digits and a sum: «… 100 USD»
                        return n + len(kind) - 1, "".join(c[n:n + len(kind)])
            sure = [known(n) for n in range(len(g))]
            i = 0
            while i < len(g):
                hit = sure[i]
                if not hit:
                    cand, d, j = [], "", i
                    while j < len(g) and not sure[j]:
                        d += c[j]
                        if len(d) > 19:
                            break
                        if card(d):
                            cand.insert(0, (j, d))
                        j += 1
                    hit = next((x for x in cand if len(x[1]) == 16), cand[0] if cand else None)   # 16 digits is the usual length
                if not hit:
                    i += 1; continue
                out.append((g[i][0], g[hit[0]][1], hit[1])); i = hit[0] + 1
    at = 0
    for m in skip.finditer(k):
        piece(at, m.start()); at = m.end()
    piece(at, len(t))
    return out


def _mask_spans(t, spans):
    for a, b, d in reversed(spans):
        t = t[:a] + "****" + d[-4:] + t[b:]
    return t
# end of the card block


def _is_phone(m, s):
    t = m.group(0); d = re.sub(r"\D", "", t)
    if t.startswith("****") or s[:m.start()].rstrip().endswith("№") or len(d) >= 16:
        return False
    if s[max(0, m.start() - 1):m.start()] == "-" and d.startswith("100"):
        return False
    if t.startswith("+"):
        return 11 <= len(d) <= 13
    if re.search(r"[ ()\-]", t):
        return 9 <= len(d) <= 12
    return (len(d) == 12 and d.startswith("998")) or (len(d) == 11 and d[0] in "78")


def mask(s):
    s = str(s or "")
    s = _mask_spans(s, _card_spans(s))
    s = MAIL_RE.sub("⟦почта⟧", s)
    return PHONE_RE.sub(lambda m: "⟦тел⟧" if _is_phone(m, s) else m.group(0), s)


def week_days(monday):
    return [(monday + datetime.timedelta(days=i)).isoformat() for i in range(5)]


def read_boards(work, days):
    items = {}
    for d in days:
        p = os.path.join(work, "state", "day-%s.json" % d)
        try:
            b = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for it in b.get("items") or []:
            items[it.get("no")] = it          # later day wins: carried items keep their number
    return list(items.values())


def plan_rows(work):
    try:
        t = open(os.path.join(work, "WEEK.md"), encoding="utf-8").read()
    except OSError:
        return None
    rows = []
    for line in t.splitlines():
        m = re.match(r"\s*[-*]\s*\[( |x|X)\]\s*(.+)", line)
        if m:
            rows.append(["🟢" if m.group(1).lower() == "x" else "🟡", mask(m.group(2).strip())[:60]]); continue
        m = re.match(r"\s*[-*]?\s*(🟢|🟡|🔴|⚪)\s*(.+)", line)
        if m:
            rows.append([m.group(1), mask(m.group(2).strip())[:60]])
    return rows[:6]


def money_tiles(work):
    try:
        t = open(os.path.join(work, "MONEY.md"), encoding="utf-8").read()
    except OSError:
        return None
    tiles = []
    for line in t.splitlines():
        m = re.match(r"\s*[-*]?\s*([^:#]{2,40}):\s*(.+)$", line)
        if m and re.search(r"\d", m.group(2)):
            tiles.append([mask(m.group(2).strip())[:14], mask(m.group(1).strip())[:40], ""])
    return tiles[:3] or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=os.environ.get("MILA_WORK") or os.path.expanduser("~/work"))
    ap.add_argument("--monday")
    a = ap.parse_args()
    today = datetime.date.today()
    monday = datetime.date.fromisoformat(a.monday) if a.monday else today - datetime.timedelta(days=today.weekday())
    days = week_days(monday)
    items = read_boards(a.work, days)
    done = [i for i in items if i.get("state") == "done"]
    wait = [i for i in items if i.get("state") == "wait"]
    open_ = [i for i in items if i.get("state") in ("now", "queue")]
    plan = plan_rows(a.work)
    money = money_tiles(a.work)
    week = monday.isocalendar()[1]
    dates = "%s–%s" % (monday.strftime("%d.%m"), (monday + datetime.timedelta(days=4)).strftime("%d.%m"))
    boards = sum(os.path.isfile(os.path.join(a.work, "state", "day-%s.json" % d)) for d in days)
    # нет пультов — не «0 сделано» (ноль читается как факт), а «нет данных»
    tiles = money or ([[str(len(done)), "сделано за неделю<br>с уликой", ""], [str(len(wait)), "ждут ответа", "sand"],
                       [str(len(open_)), "переходят<br>на следующую", ""]] if boards else [["—", "нет данных:<br>пультов дня за неделю нет", "sand"]])
    slides = []
    slides.append({"title": "План <em>недели</em>", "kicker": "" if plan else "нет WEEK.md — плана недели нет",
                   "rows": plan or [["⚪", "нет данных: план недели не записан"]]})
    slides.append({"title": "Сделано", "kicker": ("%d с уликой" % len(done)) if boards else "нет данных",
                   "rows": [["🟢", mask(i.get("text") or "")[:60]] for i in done[:5]] or [["⚪", "нет данных: пультов дня за неделю нет" if not boards else "нет данных: сделанного с уликой нет"]]})
    if wait:
        slides.append({"title": "Ждёт <em>вашего слова</em>", "kicker": "%d" % len(wait),
                       "rows": [["⭐", mask("№%s %s" % (i.get("no"), i.get("text") or ""))[:60]] for i in wait[:5]]})
    if money:
        slides.insert(1, {"title": "Деньги", "kicker": "из MONEY.md", "rows": [["💰", "%s — %s" % (t[1], t[0])] for t in money]})
    out = {"draft": True, "week": str(week), "dates": dates, "day": "пятница " + (monday + datetime.timedelta(days=4)).strftime("%d.%m"),
           "brand": "ПЛАН-ФАКТ", "author": "",
           "cover": {"title": "Итог <em>недели</em>", "lead": "Перепишите одной фразой: главный вывод недели." if (boards or plan is not None)
                     else "Нет данных: файлов недели нет (ни WEEK.md, ни пультов дня).", "tiles": tiles},
           "slides": slides,
           "facts": {"days_with_board": boards,
                     "done": len(done), "wait": len(wait), "open": len(open_), "money": bool(money), "week_plan": plan is not None}}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
