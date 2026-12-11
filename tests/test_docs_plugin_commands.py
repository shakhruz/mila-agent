#!/usr/bin/env python3
"""The Telegram plugin's commands, as people are told to type them, carry the plugin's real name: «/mila-telegram:access»,
«/mila-telegram:configure» — never the upstream's «/telegram:…». The name comes from the tool prefix the launcher allows
(install/mila-run-settings.json), so a renamed plugin fails here until every page follows. History (CHANGELOG.md) and legacy/ may
keep the old spelling. Run: python3 tests/test_docs_plugin_commands.py"""
import json, os, re, subprocess, sys
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = n = 0
def chk(name, c, x=""):
    global ok, n; n += 1; ok += bool(c); print(("✅ " if c else "❌ ") + name + ("" if c else "  ← " + str(x)[:400]))
allow = json.dumps(json.load(open(os.path.join(R, "install", "mila-run-settings.json"), encoding="utf-8")))
m = re.search(r"mcp__plugin_([a-z0-9-]+)_telegram\b", allow)
NAME = m.group(1) if m else ""
chk("the plugin's name is read from the launcher's allowed tools", NAME == "mila-telegram", NAME)
try:
    files = subprocess.run(["git", "-C", R, "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
except Exception:
    files = [os.path.relpath(os.path.join(d, f), R) for d, _, fs in os.walk(R) if ".git" not in d for f in fs]
files = [f for f in files if f and f.rsplit(".", 1)[-1] in ("md", "sh", "py", "json", "txt", "html") and f != "CHANGELOG.md"
         and not f.startswith("legacy/") and f != "tests/test_docs_plugin_commands.py"]
RX = re.compile(r"/([A-Za-z0-9-]*telegram):(access|configure)\b")
seen, wrong = 0, []
for f in files:
    try: t = open(os.path.join(R, f), encoding="utf-8", errors="replace").read()
    except OSError: continue
    for mm in RX.finditer(t):
        seen += 1
        if mm.group(1) != NAME: wrong.append("%s: %s" % (f, mm.group(0)))
chk("the scan really reads the pages: the command is named in at least 20 places", seen >= 20, seen)
chk("every «/<plugin>:access|configure» in docs, install scripts and locales carries the plugin's name", not wrong, wrong[:8])
loc = [f for f in files if f.startswith("install/locales/") and f.endswith(".json")]
told = {f: len(RX.findall(open(os.path.join(R, f), encoding="utf-8").read())) for f in loc}
chk("the locales that tell a person what to type name the command (en and ru)", told.get("install/locales/en.json", 0) >= 1 and told.get("install/locales/ru.json", 0) >= 1, told)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
