#!/usr/bin/env python3
"""The card block in send-guard.py, hod-stream.py, bot_send.py, day_board.py and collect.py: the same text in all five; a foreign card in random
surroundings is always masked, the owner's own number and ordinary sums, years, hours, dates and phones are left alone; a long run of
digits does not hold the process. Numbers are made up during the test. Usage: python3 -I tests/test_card_spans.py [seed]"""
import os, random, re, sys, time
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ["templates/home/.claude/hooks/send-guard.py", "templates/home/.claude/hooks/hod-stream.py", "packs/manager/bot-send/bot_send.py", "skills/pult-dnya/scripts/day_board.py",
         "packs/business-assistant/plan-fakt/scripts/collect.py"]
ok = n = 0
def chk(name, c, x=""):
    global ok, n
    n += 1; ok += bool(c)
    if not c: print("❌ %s  ← %s" % (name, str(x)[:300]))
def block(p):
    s = open(os.path.join(R, p), encoding="utf-8").read(); a, b = "# Card numbers in a text.", "# end of the card block\n"
    return s[s.index(a):s.index(b) + len(b)] if s.count(a) == 1 and s.count(b) == 1 else p
B = [block(p) for p in FILES]
chk("the block is the same in all five files", len(set(B)) == 1 and len(B[0]) > 3000, [len(b) for b in B])
for p in FILES:
    s = open(os.path.join(R, p), encoding="utf-8").read(); chk("no older search left in " + p, "range(len(parts) - 1" not in s and "range(len(digs) - 1" not in s)
exec(B[0])
mask = lambda t, allow=(): _mask_spans(t, _card_spans(t, allow))
rnd = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 2212); dig = lambda k: "".join(rnd.choice("0123456789") for _ in range(k))
def card(start, size=16):
    x = start + dig(size - 1 - len(start)); return next(x + c for c in "0123456789" if _luhn(x + c))
money = lambda: "{:,}".format(50000 * rnd.randint(1, 400)).replace(",", " ")
grp = lambda d, s: s.join(d[i:i + 4] for i in range(0, len(d), 4))
OWN = card("986012")
SEP = ["", " ", "-", "\u00a0", "\u2009", "–", "—"]
BEFORE = [lambda: "", lambda: "998" + dig(9) + " ", lambda: "+998 90 " + dig(3) + " " + dig(2) + " " + dig(2) + " ", lambda: money() + " ", lambda: str(50000 * rnd.randint(1, 400)) + " ",
          lambda: "ИНН " + dig(9) + " ", lambda: "25-12-2026 ", lambda: "2026 ", lambda: "№" + dig(rnd.randint(1, 6)) + " ", lambda: "12:30 ", lambda: dig(4) + " ", lambda: dig(6) + "-", lambda: grp(OWN, " ") + " "]
AFTER = [lambda: "", lambda: " 998" + dig(9), lambda: " " + money() + " сум", lambda: " 12/28", lambda: " 12 28 " + dig(3), lambda: "-" + str(50000 * rnd.randint(1, 400)), lambda: " 25-12-2026", lambda: ", Ivan",
         lambda: " " + dig(rnd.randint(1, 5)), lambda: " " + grp(OWN, " "), lambda: " " + grp(card("8600"), " ")]
leak = lost = 0; ex = ""
for _ in range(4000):
    c = card(rnd.choice(["8600", "9860", "5614", "6262", "4", "51", "55", "2200"])); t = rnd.choice(BEFORE)() + grp(c, rnd.choice(SEP)) + rnd.choice(AFTER)()
    r = re.sub(r"\D", "", mask(t, [OWN]))
    if c in r or c[:12] in r or c[4:] in r: leak += 1; ex = t
chk("a foreign card in random surroundings: 0 of 4000 get through", leak == 0, (leak, ex))
for _ in range(2000):
    t = rnd.choice(BEFORE)() + grp(OWN, rnd.choice(SEP)) + rnd.choice(AFTER[:10])()
    if OWN not in re.sub(r"\D", "", mask(t, [grp(OWN, " ")])): lost += 1; ex = t
chk("the owner's own number stays: 0 of 2000 lost", lost == 0, (lost, ex))
for name, f in {"price range": lambda: money() + "-" + money() + " сум", "price range, spaces": lambda: money() + " - " + money(), "phone and a sum": lambda: "998" + dig(9) + " " + money(),
                "date and phone": lambda: "25-12-2026 998" + dig(9), "years": lambda: " ".join(str(y) for z in [rnd.randint(2015, 2026)] for y in range(z, z + 4)), "hours": lambda: "09-00 18-00 10-00 19-0" + dig(1),
                "round sums": lambda: "%d-%d" % (1000 * rnd.randint(10, 9000), 1000 * rnd.randint(10, 9000)), "two phones": lambda: "998" + dig(9) + " 998" + dig(9)}.items():
    bad = [t for t in (f() for _ in range(300)) if mask(t) != t]; chk("left alone: " + name, not bad, (len(bad), bad[:1]))
for size, form in ((16, None), (15, (4, 6, 5)), (19, (4, 4, 4, 4, 3)), (19, None), (15, None)):
    c = card("4" if size != 15 else "3", size); t = c
    if form: i, g = 0, []; [g.append(c[sum(form[:k]):sum(form[:k + 1])]) for k in range(len(form))]; t = " ".join(g)
    chk("masked whole: %d digits %s" % (size, form or "in one piece"), mask("no " + t + ".") == "no ****" + c[-4:] + ".", mask(t))
c = card("4276"); bad = c[:-1] + str((int(c[-1]) + 1) % 10); chk("16 digits that fail Luhn are not a card", mask(grp(bad, " ")) == grp(bad, " "))
two = "a " + grp(card("8600"), " ") + " b " + grp(card("5614"), "-") + " c"; chk("two cards, the text around is kept", re.fullmatch(r"a \*{4}\d{4} b \*{4}\d{4} c", mask(two)), mask(two))
chk("empty and not a string", _card_spans("") == [] and _card_spans(None) == [])
chk("chat ids and message ids are kept", mask("-100" + "5550001112 81337 1766416127517") == "-1005550001112 81337 1766416127517")
chk("own number: written one way in the list and another in the text", mask(OWN, [grp(OWN, " ")]) == OWN and mask(grp(OWN, "-"), [OWN]) == grp(OWN, "-"))
c = card("8600"); chk("junk in the own list opens nothing; emoji and line ends are kept", mask("😀 " + c + "\r\n😀", ["", "abc", "1", c + c]) == "😀 ****" + c[-4:] + "\r\n😀", mask("😀 " + c + "\r\n😀", ["", "abc", "1", c + c]))
leak = 0
for _ in range(3000):                                    # 15 and 19 digits in their own groups, next to other numbers
    form, c = ((4, 6, 5), card("37", 15)) if rnd.random() < .5 else ((4, 4, 4, 4, 3), card("62", 19))
    w = " ".join(c[sum(form[:i]):sum(form[:i + 1])] for i in range(len(form))); t = rnd.choice(BEFORE[:12])() + w + rnd.choice(["", " " + dig(4), " " + dig(2) + " " + dig(2)])
    r = re.sub(r"\D", "", mask(t))
    if c[:10] in r or c[5:] in r: leak += 1; ex = t
chk("15 and 19 digits next to other numbers: 0 of 3000 get through", leak == 0, (leak, ex))
bad = [t for t in ("%02d-%02d-20%02d %d%s" % (rnd.randint(21, 31), rnd.randint(1, 12), rnd.randint(20, 27), rnd.randint(90, 99), dig(7)) for _ in range(300)) if mask(t) != t]; chk("left alone: date and a phone without the country code", not bad, (len(bad), bad[:1]))
x, y = card("8600"), card("5614"); chk("two cards in one run of digits: both", mask(grp(x, " ") + " " + grp(y, " ")) == "****%s ****%s" % (x[-4:], y[-4:]), mask(grp(x, " ") + " " + grp(y, " ")))
chk("a short number in the own list does not cut a foreign card", mask(grp(x, " "), [x[:4], x[4:8]]) == "****" + x[-4:], mask(grp(x, " "), [x[:4], x[4:8]]))
z = next(q for q in ("%03d" % i for i in range(1000)) if _luhn(x + q)); chk("16 digits are preferred to a longer sum by chance", mask(x[:8] + " " + x[8:] + " " + z) == "****%s %s" % (x[-4:], z), mask(x[:8] + " " + x[8:] + " " + z))
def both(start, luhn):                                    # 16 digits in fours; with «100» after them they pass Luhn as a card of 19 — or do not
    while True:
        c = card(start)
        if _luhn(c + "100") is luhn: return c
SUMS = ["100 USD", "100 usd", "100$", "100 $", "100.50 USD", "100 сум", "100 so'm", "100 тыс", "100\u00a0€", "100 k"]
for luhn in (True, False):
    w = "passes Luhn" if luhn else "fails Luhn"; bad = [(q, mask(q)) for st in ("8600", "9860", "5614", "6262", "4", "51", "62", "57") for c in [both(st, luhn)] for a in SUMS for q in ["Card %s %s to Ivan" % (grp(c, " "), a)] if mask(q) != "Card ****%s %s to Ivan" % (c[-4:], a)]
    chk("a sum right after the card, 16 + 100 %s: the card is hidden, the sum stays" % w, not bad, (len(bad), bad[:2]))
    bad = [mask(q) for st in ("8600", "9860", "5614", "6262", "4", "51") for c in [both(st, luhn)] for q in [grp(c, " ") + " 100 штук"] if mask(q) != "****%s 100 штук" % c[-4:]]; chk("a word after the number, 16 + 100 %s, a card that only has 16 digits" % w, not bad, bad[:2])
long = next(x for x in iter(lambda: card("62", 19), None) if _luhn(x[:16])); w = grp(long, " ")
chk("a real card of 19 digits whose first 16 pass Luhn: hidden whole", [mask(w + e) for e in ("", ".", " Ivan", ", valid 12/28", " 12/28")] == ["****" + long[-4:] + e for e in ("", ".", " Ivan", ", valid 12/28", " 12/28")], [mask(w + e) for e in ("", ".", " Ivan")])
t0 = time.time(); [_card_spans(s * (12000 // len(s))) for s in ("4 ", "4-", "41 ", "4111 ", "411111 ", "1 000 000-", "2026-12-25 ")]; d = time.time() - t0
chk("seven runs of digits, 12 000 characters each, in under 12 s (it was minutes for one)", d < 12, round(d, 1))
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
