#!/usr/bin/env python3
"""send-guard.py — a PreToolUse hook on reply / edit_message / topic: the last check before a message or a topic name leaves.
It sits on the send path because a rule in the prompt does not fix a text that is already written.
Blocks: a recipient who is not the owner or a connected chat · keys and tokens · ids of other chats · internals (server paths,
container names, raw provider errors) · markdown without format=markdownv2. Prints no secrets.
Fail closed (the hook itself, not only the settings field): input it cannot read, or any unexpected error inside the guard → exit 2
and a deny — the message is not sent. Not our tool → exit 0. This guard catches the model's mistakes; it is not a security boundary
against a hostile sender (see docs/THREAT-MODEL.md)."""
import json, os, re, sys, time


def _block(reason):
    """Exit 2 = Claude Code blocks the tool call; the JSON deny says why (no secrets in the reason)."""
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": "Не отправляю: " + reason}}, ensure_ascii=False))
    sys.stderr.write("send-guard: blocked — %s\n" % reason)
    sys.exit(2)


sys.excepthook = lambda t, e, tb: _block("сторож отправки не смог проверить сообщение (%s) — не отправляю непроверенное" % t.__name__)

raw = sys.stdin.read()
try:
    p = json.loads(raw)
    if not isinstance(p, dict):
        raise ValueError("not an object")
except Exception:
    _block("вход сторожа не читается — не отправляю непроверенное")
tool = p.get("tool_name") or ""
TOPIC = tool.endswith("__topic")   # a forum topic's name (create / rename) is seen by everyone in the group
WIDGET = tool.endswith("__widget") or tool.endswith("__widget_data")   # a widget is a message too: its code, data and caption leave the machine
if not (tool.endswith("__reply") or tool.endswith("__edit_message") or TOPIC or WIDGET):
    sys.exit(0)
args = p.get("tool_input") or {}
if TOPIC and not str(args.get("name") or "").strip():
    sys.exit(0)   # list / close / reopen: no text leaves
_body = str(args.get("name") if TOPIC else args.get("text") or "")
if WIDGET:   # everything the widget carries is checked as one text: keys, server paths, other chats' ids, card numbers
    _body = "\n".join(str(args.get(k) or "") for k in ("html", "chat_data", "public_data"))
_cap = str(args.get("caption") or "")   # a caption (of a photo, an album, a widget) goes to Telegram too — checked with the text
text = (_body + "\n" + _cap).strip() if _cap else _body
chat_id = str(args.get("chat_id") or "").strip()
owner = (os.environ.get("OWNER_ID") or "").strip()
fmt = (args.get("format") or "text").lower()
why = []

# besides the owner, allowed are the groups in access.json (the owner connects Mila there with a card)
# and private chats of allowed people (allowFrom).
SECRETS = [
    (r"\b(?:sk|pk)[-_][A-Za-z0-9\-_]{16,}", "ключ провайдера (sk-/sk_/pk_)"),
    (r"\b\d{6,12}:[A-Za-z0-9_-]{30,50}\b", "токен Telegram-бота"),
    (r"\bAK" r"IA[0-9A-Z]{16}\b", "ключ AWS"),
    (r"\bgh[pous]_[A-Za-z0-9]{20,}\b", "токен GitHub"),
    (r"\bxox[baprs]-[A-Za-z0-9-]{10,}", "токен Slack"),
    (r"\bcmp_[A-Za-z0-9]{16,}\b", "токен API"),
    # a password typed into a command has no provider prefix — scanners miss it; these are the shapes seen leaking
    (r"\bPGPASS" r"WORD=['\"]?[^\s'\"$]{4,}", "пароль базы в команде"),
    (r"\bsshpass\s+-p\s*['\"]?[^\s'\"$]{4,}", "пароль ssh в команде"),
    (r"\bmysql(?:dump)?\b[^\n]*?\s-p['\"]?[^\s'\"$]{4,}", "пароль базы в команде"),
    (r"(?i)\bauthorization:\s*bearer\s+[A-Za-z0-9._~+/=-]{16,}", "токен в заголовке"),
]
SECRETS_EARLY = SECRETS

_allowed = set()
_allow_from = set()
_card_allow = set()
_acc_ok = False
try:
    _acc = json.load(open(os.path.expanduser("~/.claude/channels/telegram/access.json"), encoding="utf-8"))
    _allowed = {str(k) for k in (_acc.get("groups") or {}).keys()} | {str(x) for x in (_acc.get("allowFrom") or [])}
    _allow_from = {str(x) for x in (_acc.get("allowFrom") or [])}
    _card_allow = {re.sub(r"\D", "", str(x)) for x in (_acc.get("cardAllow") or [])}   # the owner's own payment details (not masked)
    _acc_ok = True
except Exception:
    pass
# no OWNER_ID — access.json (allowFrom + groups) is enough. Neither (no owner id, access.json missing or unreadable) — I do not
# know who may get messages, so nothing goes out: before pairing there is nobody to write to, after it a broken file is a fault.
if chat_id and not owner and not _acc_ok:
    why.append("не знаю, кому можно писать: нет OWNER_ID и не читается access.json — проверь подключение (mila doctor)")
elif chat_id and chat_id != owner and chat_id not in _allowed:
    why.append("адресат %s — не хозяин и не подключённый чат: говорю только там, куда меня подключили" % chat_id)

# files attached to a reply leave the machine too: only regular files inside the home or the temp folder, never keys or
# the agent's own wiring, and a text file with a key inside is not sent.
_HOME = os.path.realpath(os.path.expanduser("~"))
_TMP = [os.path.realpath(x) for x in {"/tmp", os.environ.get("TMPDIR") or "/tmp"}]
_SECRET_PATH = re.compile(r"(^|/)(\.env[^/]*|secrets?|\.ssh|\.gnupg|\.aws|\.config|\.mila-auth)(/|$)|\.credentials\.json$|(^|/)pd\.key$|\.(pem|key|p12|pfx)$|(^|/)(access|settings|permissions)\.json$|\.session(-journal)?$", re.I)
# The Navigator's sign-in code (work/shturman/login) opens the owner's own Telegram account: it goes only to the owner's chat.
_NAV_LOGIN = os.path.join(_HOME, "work", "shturman", "login")
_files = args.get("files") or []
if not isinstance(_files, list):
    _files = [_files]
for _f in _files[:20]:
    _rp = os.path.realpath(os.path.expanduser(str(_f)))
    _inside = os.path.commonpath([_rp, _HOME]) == _HOME or any(os.path.commonpath([_rp, t]) == t for t in _TMP)
    _claude = os.path.commonpath([_rp, os.path.join(_HOME, ".claude")]) == os.path.join(_HOME, ".claude") and "/inbox/" not in _rp
    if not _inside:
        why.append("файл %s — вне дома: отправляю только свои файлы" % os.path.basename(_rp)); continue
    if _SECRET_PATH.search(_rp) or _claude:
        why.append("файл %s — ключи и обвязка агента наружу не уходят" % os.path.basename(_rp)); continue
    if (_rp == _NAV_LOGIN or _rp.startswith(_NAV_LOGIN + os.sep)) and not (owner and chat_id == owner):
        why.append("файл %s — код входа Штурмана: только в личку хозяина" % os.path.basename(_rp)); continue
    try:
        if os.path.isfile(_rp) and os.path.getsize(_rp) <= 2 * 1024 * 1024:
            _head = open(_rp, "rb").read(2 * 1024 * 1024)
            if b"\x00" not in _head[:4096]:
                _ft = _head.decode("utf-8", "ignore")
                for _rx, _nm in SECRETS_EARLY:
                    if re.search(_rx, _ft):
                        why.append("в файле %s %s — такой файл не отправляю" % (os.path.basename(_rp), _nm)); break
    except OSError:
        why.append("файл %s не читается — непроверенное не отправляю" % os.path.basename(_rp))

for rx, name in SECRETS:
    if re.search(rx, text):
        why.append("в тексте %s — секреты в чат не пишем, хозяину: «перевыпустить»" % name)
# 13–19 digits in a row (spaces or dashes allowed) that pass the Luhn check → a card number. To a group — blocked, rewrite
# without it; to the owner or a private chat — sent, with the number masked as ****1234 (updatedInput). A phone with «+» is not a card.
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
def mask_cards(t):
    return _mask_spans(str(t or ""), _card_spans(t, _card_allow))
# buttons leave the machine with the message: the label, the link and the choice are checked too (a card number — in the label only:
# a payment link may hold a long order number). A button cannot be masked, so a card number there is always a stop.
def _strings(x):
    if isinstance(x, str):
        return [x]
    return [s for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()) for s in _strings(v)]


def _labels(x):
    if isinstance(x, dict):
        return [str(x.get("label") or "")]
    return [s for v in x for s in _labels(v)] if isinstance(x, list) else [x] if isinstance(x, str) else []


_btn = args.get("buttons") or []
for rx, name in SECRETS:
    if any(re.search(rx, s) for s in _strings(_btn)):
        why.append("в кнопке %s — секреты в чат не пишем, хозяину: «перевыпустить»" % name)
if any(re.search(r"(?<!\d)-100\d{10}(?!\d)", s) for s in _strings(_btn)):
    why.append("в кнопке id чата (-100…) — внутренние номера наружу не показываем")
if any(_card_spans(s, _card_allow) for s in _labels(_btn)):
    why.append("в подписи кнопки номер банковской карты — номер на кнопку не ставлю")
_card_hits = _card_spans(text, _card_allow)
if _card_hits and WIDGET:
    why.append("в виджете номер банковской карты — виджет не отправляю; номер показываю только обычным сообщением хозяину, с маской")
elif _card_hits and (chat_id.startswith("-") or TOPIC):
    why.append("в тексте номер банковской карты — в группу не отправляю; перепиши без номера (если нужно — только ****%s)" % _card_hits[0][2][-4:])
if re.search(r"(?<!\d)-100\d{10}(?!\d)", text):
    why.append("в тексте id чата (-100…) — внутренние номера наружу не показываем, называй чат по имени")

KITCHEN = [
    (r"/srv/|/home/companion|/opt/", "серверный путь"),
    (r"\bpodman\b|\bsystemctl\b|api\.sock|stream-json|\.credentials\.json", "устройство контейнера"),
    (r"Traceback \(most recent|Error calling LLM|rate_limit_error|overloaded_error|authentication_error|HTTP/?\s?\d{3}\b.*error", "сырая ошибка провайдера"),
    (r"hookSpecificOutput|tool_use|PreToolUse|PostToolUse", "внутренности хуков"),
]
for rx, name in KITCHEN:
    if re.search(rx, text, re.I):
        why.append("кухня наружу (%s) — скажи результат словами человека" % name)

# An internal instruction does not go out instead of a text for people: a link to a canon file, an internal path, the canon's
# own markers, a heading that names a file or the canon, an internal id tag (a one-letter task prefix, or a tag of two words and more, then a dash and four digits). The owner's chat and the home's
# internal chats (~/.claude/hooks/internal-chats.json) are working talk — there it is not a leak. A home may add chats in
# ~/.claude/hooks/leak-guard-exceptions.json (a list of chat ids); a missing or broken file adds nothing.
LEAK = [
    (r"canon/[\w\-]+\.md\b", "ссылка на файл канона (canon/…)"),
    (r"~/work/|\bwork/canon/", "внутренний путь"),
    (r"\bКАНОН\b", "маркер «КАНОН»"),
    (r"[Сс]лово\s+владельца", "маркер «слово владельца»"),
    (r"утв\.?\s*владельцем", "маркер «утв. владельцем»"),
    (r"(?m)^#\s+.*(?:\.md\b|[Кк]анон)", "заголовок «# …», упоминающий файл или канон"),
    # метка задачи — одна буква-префикс или два слова и больше через дефис, затем четыре цифры; коды клиентов из 2–3 букв (сертификат, рейс, счёт) — не метки
    (r"\b(?:[MDPQRS]|[A-Z]{2,}(?:-[A-Z]{2,})+)-\d{4}\b", "внутренняя метка задачи"),
]
def _ids_from(name):
    try:
        v = json.load(open(os.path.expanduser("~/.claude/hooks/" + name), encoding="utf-8"))
        return {str(x) for x in v} if isinstance(v, list) else set()
    except (OSError, ValueError):
        return set()
if chat_id and chat_id != owner and chat_id not in (_ids_from("internal-chats.json") | _ids_from("leak-guard-exceptions.json")):
    for rx, name in LEAK:
        if re.search(rx, text):
            why.append("это внутренняя инструкция (%s) — людям отправь текст, а не правило" % name)
            break

# apologies and excuses do not go out — neither to a client nor to the owner (constitution, law 7: fact · conclusion · step,
# not «sorry»). Exception: the development chat, and a report on a problem from the problem journal (skill problemy): the text
# names a number P-0001 that IS in work/problemy.jsonl and is open, or was closed today — and only in the owner's chat. A number alone opens nothing — any text
# could carry one; a journal that cannot be read opens nothing either.
def _problem_report(text):
    nums = set(re.findall(r"(?<![\w-])P-\d{4,6}(?![\w-])", text))
    if not nums: return False
    path = os.path.join(os.path.expanduser(os.environ.get("MILA_WORK") or "~/work"), "problemy.jsonl")
    try:
        if os.path.getsize(path) > 8 * 1024 * 1024: return False
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return False
    st = {}
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if not isinstance(r, dict) or r.get("n") not in nums: continue
        step = r.get("шаг")
        if step == "найдено":   # a whole line as problemy.py writes it: the fact and a pointer to evidence — a bare line typed by hand does not count
            if isinstance(r.get("что"), str) and r["что"].strip() and re.fullmatch(r"(msg|file|link|journal|kassa|commit):\S{1,300}", str(r.get("улика") or "")):
                st.setdefault(r["n"], "open")
        elif r["n"] in st and step == "закрыто": st[r["n"]] = str(r.get("ts") or "")[:10]
        elif r["n"] in st and step == "повтор": st[r["n"]] = "open"
    return any(v == "open" or v == time.strftime("%Y-%m-%d") for v in st.values())

_APOLOGY = re.compile(r"(?:\bизвин\w*|\bпрост(?:и|ите)\b|прошу прощения|\bмо[яй] (?:ошибк|вин|дыр)\w*|\bвиноват\w*|с опозданием|\bоправд\w*|к сожалению,? (?:я )?не (?:успел|смогл)\w*|\bsorry\b|\bapolog\w*)", re.I)
# A report on a problem goes to the owner: the number opens the filter only in the owner's own chat (OWNER_ID — the id the owners'
# list is made from), never in a group or a client's chat.
if not TOPIC and chat_id != os.environ.get("MILA_DEV_CHAT", "") and not (owner and chat_id == owner and _problem_report(text)):
    _m = _APOLOGY.search(text)
    if _m:
        why.append("извинение/оправдание («%s») — в чат не уходит: человеку только дело и следующий шаг (закон 7)" % _m.group(0))

if fmt != "markdownv2" and not TOPIC:
    marks = []
    if re.search(r"\*\*[^*\n]+\*\*", text): marks.append("**жирный**")
    if re.search(r"(?m)^\s*[-*] ", text): marks.append("списки через - или *")
    if re.search(r"`[^`\n]+`", text): marks.append("`код`")
    if re.search(r"\[[^\]\n]+\]\([^)\n]+\)", text): marks.append("[ссылки](адрес)")
    if marks:
        why.append("разметка (%s) без format=markdownv2 — получатель увидит сырые звёздочки; "
                   "собери через tg.py умения milagpt-chat или убери разметку" % ", ".join(marks))

# --- (D-NNNN, 20.09.2026) ---------------------------------------
# One session serves all chats, there is no wall between them. The lock on the way out: chat X does not get the @tag of a person
# or the title of a chat that never appeared in X but did in another chat. The owner and internal chats
# (~/.claude/hooks/internal-chats.json — a list of ids) may get anything. The register is built from the inbound journal;
# people seen in three or more chats count as the team.
try:
    _fc_internal = set()
    try:
        _fc_internal = {str(x) for x in json.load(open(os.path.expanduser("~/.claude/hooks/internal-chats.json"), encoding="utf-8"))}
    except Exception:
        pass
    # Chats of one matter — ~/.claude/hooks/same-case-chats.json, a list of id groups
    # ([["-100 Acme client group", "<id> Agency Work"], …]); inside a group people and chat titles are not «someone else's matter».
    # Per Mila (her own config), not global.
    _fc_groups = []
    try:
        _fc_groups = [{str(x) for x in g} for g in json.load(open(os.path.expanduser("~/.claude/hooks/same-case-chats.json"), encoding="utf-8")) if isinstance(g, list)]
    except Exception:
        pass
    _fc_same = lambda a, b: a == b or any(a in g and b in g for g in _fc_groups)
    if chat_id and chat_id != owner and chat_id not in _fc_internal:
        _fc_ev = os.path.join(os.environ.get("TELEGRAM_JOURNAL_DIR") or os.path.expanduser("~/.claude/channels/telegram"),
                              "inbound", "events.jsonl")
        _fc_users, _fc_titles = {}, {}
        with open(_fc_ev, "rb") as _fc_f:
            _fc_f.seek(0, 2); _fc_sz = _fc_f.tell(); _fc_f.seek(max(0, _fc_sz - 8_000_000))
            for _fc_line in _fc_f.read().decode("utf-8", "ignore").splitlines():
                try:
                    _fc_m = (json.loads(_fc_line).get("params") or {}).get("meta") or {}
                except Exception:
                    continue
                _fc_c = str(_fc_m.get("chat_id") or "")
                if not _fc_c:
                    continue
                _fc_u = str(_fc_m.get("user") or "").lower()
                if _fc_u:
                    _fc_users.setdefault(_fc_u, set()).add(_fc_c)
                _fc_t = str(_fc_m.get("chat_title") or "")
                if _fc_t:
                    _fc_titles[_fc_c] = _fc_t
        _fc_stop = {"milagpt", "рабочий", "рабочая", "группа", "group", "команда", "клуб", "business", "development",
                    # cities are not a secret: a chat titled «Samarkand …» must not make the word «Samarkand» someone else's matter
                    "samarkand", "самарканд", "samarqand", "tashkent", "ташкент", "toshkent", "bukhara", "бухара", "buxoro",
                    "khiva", "хива", "xiva", "dubai", "дубай", "cyprus", "кипр", "mauritius", "маврикий"}
        # the client's own name, common to all of their chats, is not a secret either: ~/.claude/hooks/own-brand.json — a list of words
        try:
            _fc_ob = json.load(open(os.path.expanduser("~/.claude/hooks/own-brand.json"), encoding="utf-8"))
            if isinstance(_fc_ob, list):
                _fc_stop |= {str(w).strip().lower() for w in _fc_ob if str(w).strip()}
        except (OSError, ValueError):
            pass
        _fc_low = text.lower()
        for _fc_tag in set(re.findall(r"@([A-Za-z][A-Za-z0-9_]{3,31})", text)):
            _fc_k = _fc_tag.lower()
            _fc_seen = _fc_users.get(_fc_k)
            if _fc_seen and not any(_fc_same(chat_id, x) for x in _fc_seen) and len(_fc_seen) < 3 and not _fc_k.endswith("bot"):
                why.append("в этом чате нет человека @%s — он из другого чата; чужое дело и чужого человека здесь не называю (закон о тайне)" % _fc_tag)
        for _fc_c, _fc_t in _fc_titles.items():
            if _fc_same(chat_id, _fc_c) or _fc_c in _fc_internal:
                continue
            for _fc_part in re.split(r"\s+[x×·|—–-]\s+|[«»\"()]", _fc_t):
                _fc_part = _fc_part.strip().lower()
                if len(_fc_part) < 5 or _fc_part in _fc_stop:
                    continue
                _fc_mine = str(_fc_titles.get(chat_id) or "").lower()
                if _fc_part in _fc_mine:
                    continue
                if re.search(r"(?<![\w])" + re.escape(_fc_part) + r"(?![\w])", _fc_low):
                    why.append("«%s» — название другого чата; в этом чате чужое дело не называю (закон о тайне)" % _fc_part)
                    break
except Exception:
    pass  # this optional lock must not break sending (its inputs are optional files)

# ── Ходы («Мой ход / Ваш ход» lines are required in no chat — moves go as separate messages with details). What stays: a promise with a time stands only on a Scheduler job; «стоит в Планировщике», once written, must be true; buttons are steps ──────────────────────────────────────
# The form of an answer is not security: if this check itself breaks, a plain message GOES OUT, a promise that something will come
# at a time does not (nobody checked it), and the failure is written down
# (a line in work/state/next-move-fail.jsonl and, if the skill is there, a problem in the problem journal).
NM_MARK = (("Мой ход:", "Ваш ход:"), ("My move:", "Your move:"), ("Mening yurishim:", "Sizning yurishingiz:"))
NM_FORMS = ((1, r"делаю сейчас|doing now|hozir qilyapman"), (2, r"стоит в Планировщике|in the Scheduler|Rejalashtiruvchida"),
            (3, r"ничего не запущено|nothing is running|hech narsa ishga tushmagan"))
# a promise with a time, in the first person and in the future: «пришлю завтра», «напомню в 18:00», «вернусь через час»
# (the dot inside «29.12» does not end the sentence: «пришлю 29.12 в 12:30» is a promise)
NM_VERB = r"(?<![а-яёa-z])(?:пришлю|напомню|вернусь|сделаю|отправлю|подготовлю|напишу|покажу|отвечу|позвоню|перезвоню|пришл[её]м|напомним|верн[её]мся|отправим|подготовим|ответим|позвоним|перезвоним|(?:i|we)(?:'ll| will) (?:send|remind|be back|do|call|reply))(?![а-яё])"
NM_PROMISE = re.compile(r"(?i)" + NM_VERB +
                        r"(?:[^.\n!?]|(?<=\d)\.(?=\d)){0,60}?(?:завтра|послезавтра|сегодня в|вечером|утром|к вечеру|к утру|к обеду|[вк] \d{1,2}[:.]\d{2}|через (?:\d+ ?|пол|пару |несколько )?(?:минут|час|дн|день|недел)|tomorrow|at \d{1,2}[:.]\d{2}|in \d+ ?(?:min|hour|day))")
# the hour before the verb: «в среду в 12:30 пришлю отчёт» (a comma between them is another matter: «встреча в 15:00, пришлю ссылку»)
NM_AHEAD = re.compile(r"(?i)(?<![а-яёa-z])(?:в|к|at|by) \d{1,2}[:.]\d{2} (?:(?:я|вам|вас|тебе) )*(?P<verb>" + NM_VERB + ")")
# a fork is not a promise of a time: to «when?» I answer «примерно час-два» (canon BEZ-SROKOV) — «примерно/около» and a range
NM_FORK = re.compile(r"(?i)(?:примерно|около|ориентировочно|approximately|about|roughly)\s[^.\n!?]{0,25}?"
                     r"(?:час-два|день-два|минуту-две|пар[уы] (?:минут|часов|дней)|\d+\s?[–—-]\s?\d+\s?(?:минут|час|дн|min|hour|day)|an hour or two|a day or two)")


# An Uzbek promise, in Latin or Cyrillic letters: «Hisobotni ertaga soat 12:30 da yuboraman». The verb stands last and the day has no
# preposition, so the clause is put into the form the rules below read: «пришлю завтра в 12:30». One set of rules for every language.
UZ_KIR = dict(zip("абвгдезийклмнопрстуфхэўқғҳжъь", "a b v g d e z i y k l m n o p r s t u f x e o q g h j".split() + ["", ""]), ш="sh", ч="ch", щ="sh", ю="yu", я="ya", ё="yo", ц="ts", ы="i")
UZ_VERB = re.compile(r"\b(?:(?:yubor|jonat|eslat|qayt|qil|yoz|korsat|ber|et|ayt|yetkaz|topshir|boglan)a|(?:tayyorla|tashla)y)(?:man|miz)\b")
UZ_DAYS = dict(dushanba="в понедельник", seshanba="во вторник", chorshanba="в среду", payshanba="в четверг", juma="в пятницу", shanba="в субботу", yakshanba="в воскресенье")
UZ_MON = dict(zip("yanvar fevral mart aprel may iyun iyul avgust sentyabr oktyabr noyabr dekabr".split(), "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()))
UZ_NUM = dict(bir="", ikki="2 ", uch="3 ", tort="4 ", besh="5 ", olti="6 ", yetti="7 ", on="10 ", yarim="пол")
UZ_IN = dict(daqiqa="минут", minut="минут", soat="часа", kun="дня", hafta="недели")
UZ_WHEN = re.compile(r"(?P<n>\d+|bir|ikki|uch|tort|besh|olti|yetti|on|yarim) ?(?P<u>daqiqa|minut|soat|kun|hafta)(?:dan (?:keyin|song)|da| ichida)\b"
                     r"|\b(?P<next>keyingi )?(?P<wd>yakshanba|dushanba|seshanba|chorshanba|payshanba|juma|shanba)(?:da|ga|gacha)?(?: kuni(?:ga|gacha)?)?(?![a-z]| kungi)"
                     r"|\b(?P<d>\d{1,2})[- ]?(?P<mo>yanvar|fevral|mart|aprel|may|iyun|iyul|avgust|sentyabr|oktyabr|noyabr|dekabr)(?:da|ga|gacha)?(?: kuni)?(?![a-z])"
                     r"|(?<![\d.:])(?P<dm>\d{1,2}\.\d{2}(?:\.\d{4})?)(?![\d:])(?!-?\s?dagi)"
                     r"|(?P<s>\bsoat )?(?<![\d.:])(?P<h>\d{1,2})(?::(?P<m>\d{2}))?(?!\d)(?:[- ]?(?P<suf>dagi|dan|da|ga|gacha|larda|larga)\b)?(?P<n2> ?(?:(?:soat|daqiqa|minut|kun|ta|foiz)\b|%))?"
                     r"|\b(?P<w>ertaga|indinga|bugun|kechqurun|kechga|kechgacha|ertalab|tongda|tushgacha|tushlikkacha)\b")
UZ_WORD = dict(ertaga="завтра", indinga="послезавтра", bugun="сегодня", kechqurun="вечером", kechga="к вечеру", kechgacha="к вечеру", ertalab="утром", tongda="утром", tushgacha="к обеду", tushlikkacha="к обеду")


def _nm_uz_when(part):
    """the days and hours of an Uzbek clause in the words the rules read; «seshanba kungi», «soat 15:00 dagi» are about the matter"""
    out = []
    for m in UZ_WHEN.finditer(part):
        g = m.groupdict()
        if g["u"]: out.append("через " + (UZ_NUM[g["n"]] if g["n"] in UZ_NUM else g["n"] + " ") + ("час" if g["u"] == "soat" and g["n"] == "bir" else "день" if g["u"] == "kun" and g["n"] in ("bir", "1") else "неделю" if g["u"] == "hafta" and g["n"] in ("bir", "1") else UZ_IN[g["u"]]))
        elif g["wd"]: x = UZ_DAYS[g["wd"]]; out.append(re.sub(r"^(во?) ", lambda p: p[0] + ("следующую " if x.endswith("у") else "следующее " if x.endswith("е") else "следующий "), x) if g["next"] else x)
        elif g["mo"]: out.append("%s %s" % (g["d"], UZ_MON[g["mo"]]))
        elif g["dm"]: out.append(g["dm"])
        elif g["w"]: out.append(UZ_WORD[g["w"]])
        elif g["h"] and not g["n2"] and g["suf"] not in ("dagi", "dan") and (g["m"] or g["s"]) and int(g["h"]) < 24 and int(g["m"] or 0) < 60: out.append("%s %s:%s" % ("к" if g["suf"] == "gacha" else "в", g["h"], g["m"] or "00"))
    return out


def _nm_uz(text):
    """every Uzbek sentence with a verb of a promise → «пришлю …» with its day and hour; the rest of the text as it stands"""
    def one(m):
        low = "".join(UZ_KIR.get(c, c) for c in re.sub(r"['’‘ʻʼ`´]", "", m.group(0).lower()))
        if not UZ_VERB.search(low) or re.search(r"\bta[xh]minan\b", low): return m.group(0)
        out, before = [], []
        for part in re.split(r"[,;()—–]|:(?!\d)", low):      # after a comma it is another matter: «uchrashuv 15:00 da, havolani yuboraman»
            when = _nm_uz_when(part)
            if UZ_VERB.search(part): out.append("пришлю " + " ".join(before + when)); before = []
            else: before = when if when and not re.sub(r"\b(?:kuni|soat|da|ga)\b|\W", "", UZ_WHEN.sub("", part)) else []      # «ertaga, soat 12:30 da yuboraman»
        return ". ".join(out)
    return re.sub(r"(?:[^\n!?.]|\.(?=\d))+", one, text)


def _nm_plain(text):
    """the text as the person sees it: no escaping («25\\.12») and no marks of bold and code, no forks; Uzbek promises in the common form"""
    text = _nm_uz(re.sub(r"\\([^\w\s])", r"\1", text))
    return NM_FORK.sub(" ", re.sub(r"[*`~|]|(?<!\w)_+|_+(?!\w)", "", re.sub(r"\\([^\w\s])", r"\1", text)))


def nm_promise(text):
    """a promise with a time that is not a fork → True. The forks are cut out first: what is left of the text must hold no
    promise with a time — a fork does not cover an exact time next to it («…примерно через час-два, а договор — завтра в 10:00»)."""
    text = re.sub(r"[ \t\u00a0]+", " ", _nm_plain(text)); return (NM_PROMISE.search(text) or NM_AHEAD.search(text)) is not None


NM_EMPTY_BTN = re.compile(r"(?i)^\W*(?:принято|понятно|понял[аи]?|ок|ok|хорошо|спасибо|подробнее|ясно|got it|thanks|more|details)\W*$")
NM_DAYS = ("понедельник", "вторник", "сред", "четверг", "пятниц", "суббот", "воскресен")


# the day a promise names. «за вторник», «план на завтра», «с 20.12» are about the matter, not the day of the promise
NM_ABOUT = r"(?<![а-яёa-z])(?:за|на|от|про|до|с|со|после|for) "
NM_REL = re.compile(r"(?<![а-яёa-z])(послезавтра|завтра|сегодня|tomorrow|today)(?![а-яёa-z])")
NM_IN = re.compile(r"(?<![а-яё])через (\d+|два|две|три|четыре|пять|шесть|семь|десять)? ?(дн|ден|недел)[а-яё]*")
NM_NUM = {"два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7, "десять": 10}
NM_WD = r"(понедельник|вторник|сред|четверг|пятниц|суббот|воскресен|monday|tuesday|wednesday|thursday|friday|saturday|sunday)ь?[а-яё]{0,2}(?![а-яёa-z])"
NM_WDAY = re.compile(r"(?<![а-яёa-z])(?:во?|ко?|по|кажд[а-яё]+|утром|вечером|on|by|next|this|every) (?:(эт|ближайш|следующ)[а-яё]* )?" + NM_WD)
NM_WD_ABOUT = re.compile("(" + NM_ABOUT + ")" + NM_WD)
NM_ABBR = re.compile(r"(?<![а-яёa-z])(?:во?|к|по) (пн|вт|ср|чт|пт|сб|вс)(?![а-яёa-z])")
NM_BARE = re.compile(r"(?:^|(?<=, )|(?<=\())" + NM_WD + r"(?=[,;.)!?]| [\uf000-\uf7ff]|$)")
NM_EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
NM_MON = ("янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек")
NM_DM = re.compile(r"(?<![\d.:_])(\d{1,2})\.(\d{2})(?:\.(\d{4}|\d{2}))?(?![\d:]|\.[\da-z])")
NM_DMON = re.compile(r"(?<![\d.:])(\d{1,2})(?:-?го)? (янв|фев|мар(?=т)|апр|мая|июн|июл|авг|сен|окт|ноя|дек)[а-яё]*")
# in the marked text one sign stands for one day: E000… — tomorrow or today, E800… — another day in words, F000… — a date,
# F8FE — a day that is about the matter
NM_DAY1 = r"(?:(?:в|к) )?[\ue000-\uf7ff]"
NM_CHAIN = NM_DAY1 + r"(?:, " + NM_DAY1 + r"| [\uf000-\uf7ff])*(?:,? (?:утром|днём|днем|вечером|ночью|morning|evening))?"      # «во вторник, 29.12, утром»
NM_AT = r"(?:в|к|at|by) (?:\d{1,2}[:.]\d{2}(?!\d)|обеду|вечеру|утру)"
NM_UNIT = (r"(?<![а-яёa-z])(?:" + NM_CHAIN + r",? " + NM_AT + "|" + NM_AT + r"(?: " + NM_CHAIN + r"(?!,? " + NM_AT + r")|, " + NM_CHAIN + r"(?=[,;.)!?]|$))?)")
NM_HOURS = re.compile(NM_UNIT + r"(?:,? (?:и|and)(?: \w+){0,2} " + NM_UNIT + r")*")      # «завтра в 10:00 и в понедельник в 12:30» is one promise
NM_AFTER_VERB = re.compile(NM_VERB + r"(?: (?:вам|вас|тебе|его|её|их|it|you))? (" + NM_CHAIN + ")")
NM_PIECE = re.compile(r"(?:^[^\w\ue000-\uf8ff]*|[,;:(—–] ?| - )(?:(?:а|и|но|то|тогда) )*(" + NM_CHAIN + r"),?(?: (?:я|вам|вас|тебе))* ?$")
NM_HOUR_BEFORE = re.compile(r"(?:" + NM_CHAIN + r",? )?" + NM_AT + r"(?: (?:я|вам|вас|тебе))* ?$")
NM_HM = re.compile(r"\b(\d{1,2})[:.](\d{2})\b")


def _nm_clock(work):
    """(the owner's zone, now in it) — the zone the service fires by, one rule (cronspec.owner_tz)"""
    import datetime as _d
    for base in (os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "skills", "raspisanie"),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "skills", "raspisanie")):
        if os.path.isfile(os.path.join(base, "cronspec.py")) and base not in sys.path: sys.path.insert(0, base)
    import cronspec
    try: user_md = open(os.path.join(work, "USER.md"), encoding="utf-8").read()
    except OSError: user_md = ""
    tz = cronspec.owner_tz(user_md); v = os.environ.get("MILA_CRON_NOW")
    return tz, _d.datetime.fromisoformat(v).astimezone(tz) if v else _d.datetime.now(tz)


def _nm_job(name, work, when=None):
    """the job with this name in the schedule → (its next time, now), or a reason why the promise does not stand.
    when — the moment a promise names: then the first run not before it (a job that comes daily comes on that day too)."""
    import datetime as _d
    try: jobs = json.load(open(os.path.join(work, "schedule", "jobs.json"), encoding="utf-8")).get("jobs") or []
    except (OSError, ValueError, AttributeError): return None, "расписание не читается"
    job = next((j for j in jobs if isinstance(j, dict) and str(j.get("id")) == name), None)
    if not job: return None, "задачи «%s» в расписании нет" % name[:40]
    if job.get("enabled") is False: return None, "задача «%s» выключена" % name[:40]
    tz, now = _nm_clock(work)
    import cronspec
    if job.get("expires") and str(job["expires"])[:10] < (when or now).date().isoformat(): return None, "задача «%s» истекла" % name[:40]
    try:
        if job.get("at"):                # a one-off job: its time is in «at» and its cron is empty, as the service reads it
            nxt = _d.datetime.fromisoformat(str(job["at"])).astimezone(tz)
            if nxt <= now: return None, "разовая задача «%s» уже прошла" % name[:40]
        else: nxt = cronspec.parse(str(job.get("cron") or "")).next_after(max(now, when - _d.timedelta(minutes=1)) if when else now)
    except (ValueError, TypeError, OverflowError):      # one unreadable job is that job's trouble: the others are still checked
        return None, "срок задачи «%s» не читается" % name[:40]
    if nxt is None: return None, "у задачи «%s» нет следующего срока" % name[:40]
    return (nxt, now), None


def _nm_split(body):
    """(mark, «Мой ход» text, «Ваш ход» text, the answer above them, lines) — mark is None when the answer does not end with the two lines."""
    lines = [re.sub(r"\\(.)", r"\1", l).strip(" \t*_•·") for l in body.split("\n")]
    lines = [l for l in lines if l]
    mark = next((mk for mk in NM_MARK if len(lines) >= 2 and lines[-2].startswith(mk[0]) and lines[-1].startswith(mk[1])), None)
    if not mark: return None, "", "", "\n".join(lines), lines
    return mark, lines[-2][len(mark[0]):].strip(), lines[-1][len(mark[1]):].strip(), "\n".join(lines[:-2]), lines


def _nm_form(mine):
    return next((k for k, rx in NM_FORMS if re.match(r"(?i)\W*(?:%s)" % rx, mine)), None)


def nm_planner(mine, work):
    """«стоит в Планировщике — «имя», придёт …»: the job is in the schedule, alive, and the time, the day and «сегодня / завтра»
    match its next run. Said in ANY chat, it is a promise that something will come by itself — so it is checked in any chat."""
    out = []
    m = re.search(r"[«\"“]([^»\"”]{1,60})[»\"”]", mine)
    if not m: out.append("«стоит в Планировщике» — с именем задачи в кавычках: по нему сверяю расписание")
    else:
        got, err = _nm_job(m.group(1).strip(), work)
        if err: out.append("обещанное «само придёт» не стоит в расписании (%s) — сначала поставьте задачу (mila_cron.py add)" % err)
        else:
            nxt, now = got; low = mine.lower()
            dead = _nm_alive(work, now)
            if dead: out.append("«стоит в Планировщике» обещать нельзя: Планировщик здесь не работает (%s) — задача не сработает. Скажите прямо, что само не придёт, "
                                "или запустите службу: python3 ~/.claude/hooks/doctor.py подскажет как" % dead)
            hm = re.findall(r"\b(\d{1,2})[:.](\d{2})\b", mine)
            if not hm: out.append("«стоит в Планировщике» — со временем из расписания: ближайший срок %s" % nxt.strftime("%d.%m %H:%M"))
            elif not any((int(h), int(mi)) == (nxt.hour, nxt.minute) for h, mi in hm):
                out.append("время в «Моём ходе» не совпадает с расписанием: ближайший срок задачи — %s" % nxt.strftime("%d.%m %H:%M"))
            day = next((i for i, w in enumerate(NM_DAYS) if w in low), None)
            if day is not None and day != nxt.weekday(): out.append("день недели в «Моём ходе» не совпадает с расписанием: ближайший срок — %s" % nxt.strftime("%d.%m %H:%M"))
            bare = low.replace(m.group(0).lower(), " ")      # the name of the job may hold a date of its own
            dates = [d for ds in (v for k, v in _nm_mark(bare, now)[1].items() if k >= "\uf000") for d in ds]
            if dates and nxt.date() not in dates: out.append("дата в «Моём ходе» не совпадает с расписанием: ближайший срок — %s" % nxt.strftime("%d.%m %H:%M"))
            if "завтра" in low and (nxt.date() - now.date()).days != 1: out.append("«завтра» не совпадает с расписанием: ближайший срок — %s" % nxt.strftime("%d.%m %H:%M"))
            if "сегодня" in low and nxt.date() != now.date(): out.append("«сегодня» не совпадает с расписанием: ближайший срок — %s" % nxt.strftime("%d.%m %H:%M"))
    return out


def _nm_mark(text, now):
    """(the text with every day in it replaced by one sign, {the sign: the dates it may mean}). A date gone by and a date that
    does not exist become F8FE: they are neither a day of the promise nor an hour."""
    import datetime as _d
    today, days = now.date(), {}; plus = lambda i: today + _d.timedelta(days=i)
    about = lambda m: re.search(NM_ABOUT + "$", m.string[max(0, m.start() - 8):m.start()]) is not None
    def put(dates, base=0xE800):
        k = chr(base + len(days)); days[k] = dates; return k
    def rel(m): return "\uf8fe" if about(m) else put([plus({"послезавтра": 2, "завтра": 1, "tomorrow": 1}.get(m.group(1), 0))], 0xE000)
    def later(m):
        k = m.group(1) or ("1" if m.group(2) == "недел" else "")
        return put([plus(min(NM_NUM.get(k) or int(k), 999) * (7 if m.group(2) == "недел" else 1))]) if k else m.group(0)
    def week(w, which=""):
        i = NM_EN.index(w) if w in NM_EN else NM_DAYS.index(w)
        return put([d for d in map(plus, range(14 if which == "следующ" else 8)) if d.weekday() == i])
    def date(m, d, mo, y=""):
        if about(m): return "\uf8fe"
        try: day = _d.date(int(y) % 100 + 2000 if y else today.year, mo, d)
        except ValueError: return "\uf8fe"
        if not y and (today - day).days > 180:       # «05.01» said in December is the next January
            try: day = day.replace(year=day.year + 1)
            except ValueError: return "\uf8fe"
        return put([day], 0xF000) if day >= today else "\uf8fe"
    def dm(m):      # «в 12.10» is a time, and so is «12.10» when no other time stands beside it
        d, mo, y = m.groups()
        if not (1 <= int(mo) <= 12 and 1 <= int(d) <= 31): return m.group(0)
        beside = any(not m.start() <= h < m.end() for h in hours)
        if y or int(d) > 23 or (beside and not re.search(r"(?<![а-яёa-z])(?:в|at) $", m.string[max(0, m.start() - 4):m.start()])): return date(m, int(d), int(mo), y or "")
        return m.group(0)
    text = NM_IN.sub(later, NM_REL.sub(rel, text))
    text = NM_WD_ABOUT.sub("\\1\uf8fe", text)
    text = NM_WDAY.sub(lambda m: week(m.group(2), m.group(1)), text)
    text = NM_ABBR.sub(lambda m: week(NM_DAYS["пн вт ср чт пт сб вс".split().index(m.group(1))]), text)
    text = NM_DMON.sub(lambda m: date(m, int(m.group(1)), NM_MON.index(m.group(2)) + 1), text)
    hours = [m.start() for m in NM_HM.finditer(text) if int(m.group(1)) < 24 and int(m.group(2)) < 60][:3]
    text = NM_DM.sub(dm, text)
    text = NM_BARE.sub(lambda m: week(m.group(1)), text)
    return re.sub(r"\uf8fe(?:,? [\uf000-\uf7ff]| и [\ue000-\uf7ff])+", "\uf8fe", text), days      # «на субботу, 26.12, …», «на 29.12, 30.12 и 31.12»


def _nm_promises(body, now):
    """every promise with a time → its readings, each of them [(times {(hour, minute)}, days [[dates]…])…]: the promise stands
    when all the pairs of one reading do («завтра в 10:00 и в понедельник в 12:30» — two pairs).
    A day is the day of the promise only where a person hears it so: beside the hour («в среду в 12:30», «в 12:30 в среду»), right
    after the verb («пришлю в среду отчёт») or as a piece of its own before it («В среду пришлю»). Any other day in the sentence is
    about the matter («приглашение на встречу в среду»), save «завтра / сегодня» between the verb and the time. Two hours in one
    sentence are two readings («напомню о встрече в среду в 15:00 сегодня в 12:30»). No hour in the sentence — those of the answer."""
    text = re.sub(r"[ \t\u00a0]+", " ", _nm_plain(body)).lower(); out = []
    hm = lambda t: {(int(h), int(k)) for h, k in NM_HM.findall(t)}
    ends = [0] + [m.end() for m in re.finditer(r"[\n!?]|\.(?![\da-zа-яё])", text)] + [len(text)]
    said = {m.start("verb"): "" for m in NM_AHEAD.finditer(text)}; said.update({m.start(): m.group(0) for m in NM_PROMISE.finditer(text)})
    marked, everywhere = {}, None
    for at, words in sorted(said.items()):
        a, b = max(e for e in ends if e <= at), min(e for e in ends if e >= at + len(words) and e > at)
        if (a, b) not in marked:      # once for a sentence: a sign F8FF stands before every verb of a promise in it
            verbs = [v for v in sorted(said) if a <= v < b]; cut = [a] + verbs + [b]
            t, days = _nm_mark("\uf8ff".join(text[x:y] for x, y in zip(cut, cut[1:])), now); marked[a, b] = (verbs, t.split("\uf8ff"), days, hm(t))
        verbs, parts, days, here = marked[a, b]; i = verbs.index(at)
        head, tail = parts[i], parts[i + 1].strip()      # up to the neighbouring promise: each has its own words
        of = lambda x: [days[c] for c in x if c in days]
        near = NM_AFTER_VERB.match(tail) or NM_PIECE.search(head); base = of(near.group(1)) if near else []
        rel = [v for k, v in _nm_mark(words, now)[1].items() if k < "\ue800"]
        if not here and everywhere is None: everywhere = hm(_nm_mark(text, now)[0])
        rest = lambda x="": hm(x) or here or everywhere
        ahead = NM_HOUR_BEFORE.search(head); reads, last = [], base
        for x in ([ahead.group(0)] if ahead else []) + [m.group(0) for m in NM_HOURS.finditer(tail)]:
            pairs = []
            for u in re.finditer(NM_UNIT, x):
                own = of(u.group(0)); last = (base + own if own and not reads and not pairs else own) or last; pairs.append((rest(u.group(0)), last or rel))
            reads.append(pairs)
        out.append(reads or [[(rest(), base or rel)]])
    return out


def _nm_job_at(times, work, days=(), now=None):
    """a job of the schedule that keeps this promise → (its time, now), else None. No day named — the next run of an enabled
    job is at one of these times. Days named — on each of them some job comes at one of these times."""
    import datetime as _d
    try: jobs = json.load(open(os.path.join(work, "schedule", "jobs.json"), encoding="utf-8")).get("jobs") or []
    except (OSError, ValueError, AttributeError): return None
    names = [str(j["id"]) for j in jobs if isinstance(j, dict) and j.get("enabled") is not False and j.get("id")]
    if not days:
        return next((got for got, err in (_nm_job(i, work) for i in names) if not err and (got[0].hour, got[0].minute) in times), None)
    found = None
    for dates in days:
        found = None
        for when in [_d.datetime(d.year, d.month, d.day, h, k, tzinfo=now.tzinfo) for d in dates for h, k in sorted(times) if h < 24 and k < 60]:
            found = next((got for got, err in (_nm_job(i, work, when) for i in names) if not err and got[0] == when), None)
            if found: break
        if not found: return None
    return found


def next_move_people(body, a, work):
    """A client or a guest: no «Мой ход / Ваш ход», but what protects them stays — a promise with a time stands only on a
    Scheduler job at that time, and the buttons follow the same rules as everywhere."""
    lines = [l.strip() for l in body.split("\n") if l.strip()]
    if not lines: return []
    out = []
    mark, mine, _yours, _head, _ = _nm_split(body)
    planner = bool(mark) and _nm_form(mine) == 2
    if planner: out += nm_planner(mine, work)      # the two lines are not required here — but once written, «стоит в Планировщике» must be true
    if nm_promise(body) and not planner:
        now = _nm_clock(work)[1]; dead = _nm_alive(work, now); known = {}
        def stands(hm, days):      # the same hour and day is looked up in the schedule once
            k = (frozenset(hm), repr(days))
            if k not in known: known[k] = _nm_job_at(hm, work, days, now)
            return known[k]
        for reads in _nm_promises(body, now) or [[]]:
            if not dead and any(all(stands(hm, days) for hm, days in pairs) for pairs in reads): continue
            other = None if dead else next((j for j in (stands(hm, ()) for pairs in reads for hm, days in pairs if days) if j), None)
            if other: out.append("в ответе обещание со временем, а задача Планировщика на этот час стоит на другой день: ближайший срок — %s. "
                                 "Назовите её день или поставьте задачу на обещанный (mila_cron.py add)" % other[0].strftime("%d.%m %H:%M"))
            else: out.append("в ответе обещание со временем, а задачи Планировщика на это время нет — скажите без времени («вернусь с результатом, "
                             "как будет готово») или сначала поставьте задачу (mila_cron.py add)")
            break
    choices = [b for row in (a.get("buttons") or []) if isinstance(row, list) for b in row if isinstance(b, dict) and b.get("choice")]
    if choices and a.get("multi") is not True:
        if not 2 <= len(choices) <= 3: out.append("кнопок-шагов — 2–3 (сейчас %d); первая — рекомендуемая" % len(choices))
        elif choices[0].get("style") != "success": out.append("первая кнопка — рекомендуемый шаг, зелёная (style: success)")
    if any(NM_EMPTY_BTN.match(str(b.get("label") or "")) for b in choices):
        out.append("кнопка — шаг, который я сделаю сразу; пустые «Принято», «Подробнее», «Ок» — не кнопки")
    return out


def _nm_note(work, kind, chat, what):
    """a line about the rule in work/state/next-move-fail.jsonl (no text of the answer) and, if the skill is there, a problem."""
    try:
        d = os.path.join(work, "state"); os.makedirs(d, exist_ok=True); f = os.path.join(d, "next-move-fail.jsonl")
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": kind, "chat_id": chat}, ensure_ascii=False) + "\n")
        n = sum(1 for _ in open(f, encoding="utf-8"))
        pr = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "skills", "problemy", "scripts", "problemy.py")
        if os.path.isfile(pr):
            import subprocess as _sp
            _sp.run([sys.executable, pr, "add", "--chto", what, "--gde", "инструмент", "--kto-nashel", "проверка", "--ulika", "journal:state/next-move-fail.jsonl:%d" % n],
                    capture_output=True, timeout=10, env=dict(os.environ, MILA_WORK=work))
    except Exception:
        pass


def _nm_now():
    import datetime as _d
    v = os.environ.get("MILA_CRON_NOW")
    return (_d.datetime.fromisoformat(v) if v else _d.datetime.now().astimezone()).timestamp()


def _nm_alive(work, now):
    """Is the Scheduler passing for this home? A job in jobs.json is a promise only while the service runs: on a machine where
    nobody set the timer up the job never fires. → None when the service is seen passing (cronspec.alive: a fresh pass mark, or a delivered job), otherwise the reason."""
    import cronspec      # already on the path: _nm_job found it
    dom = os.path.dirname(os.path.realpath(work))
    if hasattr(cronspec, "alive"):
        ok, at, _by = cronspec.alive(dom, now)   # a fresh pass mark, or a job delivered within a day
    else:                                        # an older skill beside a newer guard: the pass mark alone, as before
        at = cronspec.last_beat(dom); ok = at is not None and (now - at).total_seconds() <= cronspec.BEAT_FRESH
    if ok: return None
    if at is None: return "ни одного прохода службы на этой машине не видно"
    return "последний проход службы — %s, %d мин назад" % (at.astimezone(now.tzinfo).strftime("%d.%m %H:%M"), (now - at).total_seconds() // 60)




if tool.endswith("__reply"):
    _nm_work = os.path.expanduser(os.environ.get("MILA_WORK") or "~/work")
    try:
        why += next_move_people(_body, args, _nm_work)      # one rule for every chat, the owner included
    except Exception as _nm_e:      # the answer goes, the failure is written down; only an unchecked promise stays
        try: _nm_held = nm_promise(_body) or _nm_form(_nm_split(_body)[1]) == 2
        except Exception: _nm_held = False
        if _nm_held:
            why.append("в ответе обещание со временем, а проверить расписание не удалось — скажите без времени («вернусь с результатом, как будет готово»)")
        _nm_note(_nm_work, type(_nm_e).__name__, chat_id, "проверка обещаний и кнопок в стороже отправки сломалась: %s" % type(_nm_e).__name__)

if not why:
    if _card_hits:   # private chat / owner: sent, with the card masked
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                                 "permissionDecisionReason": "номер карты заменён маской",
                                                 "updatedInput": dict(args, text=mask_cards(_body), **({"caption": mask_cards(_cap)} if _cap else {}))}}, ensure_ascii=False))
    sys.exit(0)
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                         "permissionDecisionReason": "Не отправляю: " + "; ".join(why)}},
                 ensure_ascii=False))
