#!/usr/bin/env python3
"""The one-line hello in a group exists in every language Mila speaks out of the box — ru, en, uz — for both modes
(everyone / by mention): a missing language makes the model invent its own wording. Run: python3 test_hello_lines.py [kit_root]"""
import os, sys
KIT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__))); ok = n = 0
def check(name, c):
    global ok, n; n += 1; ok += bool(c); print(("✅ " if c else "❌ ") + name)
t = open(os.path.join(KIT, "skills/mila-in-chat/SKILL.md"), encoding="utf-8").read()
ev = [l for l in t.splitlines() if l.startswith("- 💬")]; mn = [l for l in t.splitlines() if l.startswith("- 🏷")]
check("one line for each mode", len(ev) == 1 and len(mn) == 1)
ev, mn = (ev or [""])[0], (mn or [""])[0]
for lang, a, b in (("ru", "«Привет, я {моё имя}", "«Зовите меня по @{мой ник}.»"), ("en", "en: «Hi, I'm {my name}", "en: «Call me by @{my handle}.»"), ("uz", "uz: «Salom, men {ismim}", "uz: «Meni @{nikim} orqali chaqiring.»")):
    check("hello for everyone — " + lang, a in ev); check("by mention — " + lang, b in mn)
check("every hello says it is an AI", all(w in ev for w in ("искусственный интеллект", "artificial intelligence", "sun\u02bciy intellekt")))
# Uzbek Latin: the apostrophe in «sunʼiy» is the tutuq belgisi U+02BC — not ASCII ' and not U+02BB (that one is for oʻ/gʻ); a native speaker's rule, locked here
uz = [l for l in ev.splitlines() if "intellektman" in l]
check("the Uzbek line is present once and uses U+02BC in sunʼiy: " + repr(uz)[:80], len(uz) == 1 and "sun\u02bciy" in uz[0] and "sun'iy" not in uz[0] and "sun\u02bbiy" not in uz[0])
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
