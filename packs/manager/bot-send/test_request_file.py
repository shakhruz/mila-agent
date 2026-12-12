#!/usr/bin/env python3
"""request_send.py personal --file: the file goes into the request as {path from the home, name, size, sha256}; what the host service
could not or must not read is refused BEFORE the request — outside the home, a link, a link in the path, empty, over 20 MB, a dot-file;
with a file the text is a caption (≤1024) and buttons are refused; broadcast has no --file; Mila Agent (consent proxy) refuses a file."""
import hashlib, json, os, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "..", "..", "tests", "fixtures")); sys.path.insert(0, H)
try:
    from fake_people import USER_ID
except ImportError:
    USER_ID = int("555" + "000222")
import request_send as rs
os.umask(0o022)
HOME = os.path.realpath(tempfile.mkdtemp()); W = os.path.join(HOME, "work"); OUT = os.path.join(W, "outbox", "bot-send")
os.makedirs(os.path.join(W, "docs")); OUTSIDE = os.path.realpath(tempfile.mkdtemp())
ok = n = 0
def chk(m, c, x=""):
    global ok, n
    n += 1; ok += bool(c); print(("✅ " if c else "❌ ") + m + ("" if c else "  ← " + str(x)[:300]))
def put(path, data=b"%PDF-1.4 audit\n"):
    open(path, "wb").write(data); return path
def run(*extra, cmd="personal", text="Ваш аудит готов", env=None):
    args = [sys.executable, os.path.join(H, "request_send.py"), cmd, "--operator", "demo-cafe", "--to", str(USER_ID), "--text", text, "--card", "c1", "--choice", "send_ok"] + list(extra)
    r = subprocess.run(args, capture_output=True, text=True, env=dict(os.environ, MILA_WORK=W, HOME=HOME, **(env or {})))
    return r.returncode, (r.stdout + r.stderr)
def reqs(): return sorted(f for f in os.listdir(OUT) if f.endswith(".json")) if os.path.isdir(OUT) else []
def new(before):
    """the one request written since `before` (names carry a random tail: the last by name is not the newest)"""
    fresh = [f for f in reqs() if f not in before]
    return json.load(open(os.path.join(OUT, fresh[0]))) if len(fresh) == 1 else {}

good = put(os.path.join(W, "docs", "Аудит клиента X.pdf"))
c, out = run("--file", good)
r = json.load(open(os.path.join(OUT, reqs()[0]))) if reqs() else {}
chk("файл в доме → заявка с путём от дома, именем, размером и sha256", c == 0 and r.get("file") == {"path": "work/docs/Аудит клиента X.pdf", "name": "Аудит клиента X.pdf", "size": 15, "sha256": hashlib.sha256(b"%PDF-1.4 audit\n").hexdigest()}, out + str(r))
chk("текст остаётся в заявке — он станет подписью", r.get("text") == "Ваш аудит готов" and r.get("kind") == "personal")
b0 = reqs()
c, out = run("--file", os.path.join(os.path.relpath(W, os.getcwd()), "docs", "Аудит клиента X.pdf"))
chk("относительный путь → тот же путь от дома", c == 0 and new(b0).get("file", {}).get("path") == "work/docs/Аудит клиента X.pdf", out)
n0 = len(reqs())
link = os.path.join(W, "docs", "link.pdf"); os.symlink(good, link)
dlink = os.path.join(W, "dl"); os.symlink(os.path.join(W, "docs"), dlink)
outl = os.path.join(W, "docs", "out.pdf"); os.symlink(put(os.path.join(OUTSIDE, "secret.pdf")), outl)
big = os.path.join(W, "docs", "big.pdf"); f = open(big, "wb"); f.truncate(rs.FILE_MAX + 1); f.close()
edge = os.path.join(W, "docs", "edge.pdf"); f = open(edge, "wb"); f.truncate(rs.FILE_MAX); f.close()
for name, path, frag in [("вне дома", os.path.join(OUTSIDE, "secret.pdf"), "вне дома"), ("ссылка на файл в доме", link, "ссылка"),
                         ("ссылка наружу", outl, "ссылка"), ("ссылка-папка в пути", os.path.join(dlink, "Аудит клиента X.pdf"), "ссылку в пути"),
                         ("нет такого файла", os.path.join(W, "docs", "net.pdf"), "не найден"), ("папка", os.path.join(W, "docs"), "не найден"),
                         ("пустой", put(os.path.join(W, "docs", "empty.pdf"), b""), "пустой"), ("больше 20 МБ", big, "больше 20"),
                         ("имя с точки", put(os.path.join(W, "docs", ".env.pdf")), "не с точки"),
                         ("файл паролей системы", "/etc/passwd", "вне дома")]:
    c, out = run("--file", path)
    chk("%s → отказ со словами, заявки нет" % name, c != 0 and frag in out and "заявку не пишу" in out and len(reqs()) == n0, out)
c, out = run("--file", edge)
chk("ровно 20 МБ — проходит", c == 0 and len(reqs()) == n0 + 1, out)
n0 = len(reqs())
c, out = run("--file", good, text="я" * 1025)
chk("с файлом текст длиннее 1024 → отказ", c != 0 and "1024" in out and len(reqs()) == n0, out)
c, out = run("--file", good, text="я" * 1024)
chk("подпись ровно 1024 — проходит", c == 0 and len(reqs()) == n0 + 1, out)
b0 = reqs()
c, out = run(text="я" * 1025)
r = new(b0)
chk("без файла длинный текст (до 4096) — как раньше, и поля file в заявке нет", c == 0 and r.get("text") == "я" * 1025 and "file" not in r, out)
n0 = len(reqs())
c, out = run("--file", good, "--buttons", json.dumps([[{"label": "Сайт", "url": "https://example.com"}]]))
chk("файл вместе с кнопками → отказ", c != 0 and "кнопк" in out and len(reqs()) == n0, out)
c, out = run("--file", good, cmd="broadcast")
chk("в рассылке --file нет", c != 0 and len(reqs()) == n0, out)
c, out = run("--file", good, env={"MILA_CONSENT_SOCKET": os.path.join(HOME, "no.sock")})
chk("Mila Agent (посредник согласий): файл — отказ словами, ничего не отправлено", c != 0 and "уберите --file" in out and len(reqs()) == n0, out)
# the hash is of the content at the moment of the request
e1 = rs.file_entry(good, HOME); put(good, b"%PDF-1.4 other\n"); e2 = rs.file_entry(good, HOME)
chk("другое содержимое — другой sha256 (служба сверит)", e1["sha256"] != e2["sha256"] and e1["path"] == e2["path"])
# the card line: name, size, first 8 of the hash — the same formula the service uses
chk("строка карточки: «📎 имя · размер · начало sha256»; другой файл с тем же именем и размером — другая строка",
    rs.file_line(e1) == "📎 %s · 1 КБ · %s" % (e1["name"], e1["sha256"][:8]) and rs.file_line(e1) != rs.file_line(e2) and e1["size"] == e2["size"], (rs.file_line(e1), rs.file_line(e2)))
chk("большой файл — размер в МБ", rs.file_line({"name": "a.pdf", "size": 3 * 1048576, "sha256": "ab" * 32}) == "📎 a.pdf · 3.0 МБ · abababab")
def fl(path):
    r = subprocess.run([sys.executable, os.path.join(H, "request_send.py"), "file-line", path], capture_output=True, text=True, env=dict(os.environ, MILA_WORK=W, HOME=HOME))
    return r.returncode, (r.stdout + r.stderr)
before = reqs(); kod, out = fl(good)
chk("команда file-line печатает строку для карточки и ничего не пишет в заявки", kod == 0 and json.loads(out)["line"] == rs.file_line(e2) and reqs() == before, out)
kod, out = fl(os.path.join(W, "docs", "нет-такого.pdf"))
chk("file-line для негодного файла — отказ словами, без трассы", kod != 0 and "файл не годится" in out and "Traceback" not in out, out)
print("итог %d/%d" % (ok, n)); sys.exit(0 if ok == n else 1)
