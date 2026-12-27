#!/usr/bin/env python3
"""request_send.py — заявка «написать через оператора» (навык bot-send). Пишет work/outbox/bot-send/<id>.json; отправляет хост-служба
bot-send-gate (токен бота оператора живёт на хосте, не у меня). Без нажатия ✅ хозяина заявку не пишет.
  request_send.py personal --operator <slug> --to <id|@username> --text "…" --card <card_id> --choice <choice>
  request_send.py broadcast --operator <slug> --segment "<сегмент>" | --to id1,id2 --text "…" --card <card_id> --choice <choice>
  file-line <путь>                            — строка файла для карточки ✅ («📎 имя · размер · начало sha256»): ставится на карточку как есть.
  personal --file <путь>                      — вместе с текстом уйдёт один файл (PDF, таблица): текст станет подписью (до 1024 знаков).
                                                Файл — обычный, внутри дома, не ссылка, до 20 МБ. В заявку пишутся путь от дома, размер и sha256:
                                                служба отправит только тот файл, что был на момент заявки (подменили после ✅ — отказ).
  request_send.py status <id>                 — что ответила служба (<id>.result.json)
card/choice — карточка, на которой хозяин нажал ✅ (из входящего «[кнопка] …» и cards.jsonl плагина); служба сверит её сама.
Mila Agent (на машине есть пользователь mila-io; вне его — MILA_CONSENT_SOCKET): оператора и службы нет — отправляет посредник согласий от бота владельца после его «да» на ровно
этот текст и этих получателей (--to — числовые id); --operator/--card/--choice не нужны, кнопки и сегменты — не поддерживаются."""
import argparse, json, os, re, sys, time, uuid

OUT = os.path.join(os.environ.get("MILA_WORK") or os.path.expanduser("~/work"), "outbox", "bot-send")


def button_errors(buttons):
    """служба рассылки (bot_send._markup) берёт только {label, url https://}, ряд ≤3, рядов ≤6, подпись ≤40 —
    остальное выбрасывала молча: хозяин одобрил текст с кнопкой, а кнопка не ушла. Проверяю до заявки → список ошибок."""
    if not isinstance(buttons, list): return ["кнопки — массив рядов: [[{\"label\": \"Сайт\", \"url\": \"https://…\"}]]"]
    err = []
    if len(buttons) > 6: err.append("рядов %d — можно до 6" % len(buttons))
    for row in buttons:
        if not isinstance(row, list): err.append("ряд — массив кнопок"); continue
        if len(row) > 3: err.append("в ряду %d кнопки — можно до 3" % len(row))
        for b in row:
            if not isinstance(b, dict): err.append("кнопка — объект {label, url}"); continue
            extra = sorted(set(b) - {"label", "url"})
            if extra: err.append("кнопка «%s»: поля %s не поддерживаются — в рассылке только ссылки {label, url}" % (str(b.get("label", ""))[:30], ", ".join(extra)))
            lab = str(b.get("label") or "").strip()
            if not lab: err.append("кнопка без подписи")
            elif len(lab) > 40: err.append("подпись «%s…» длиннее 40 знаков" % lab[:30])
            if not str(b.get("url") or "").startswith("https://"): err.append("кнопка «%s»: ссылка только https://" % lab[:30])
    return err


FILE_MAX = 20 * 1024 * 1024
CAPTION_MAX = 1024


def file_entry(path, home=None):
    """The file that goes with a personal message → {"path": from the home, "name", "size", "sha256"}; ValueError with words for Mila.
    A plain file inside the home, not a link (the service on the host reads only from the home and follows no links), 1 byte…20 MB.
    The hash is taken here, at the moment of the request: the service sends this very content or refuses."""
    import hashlib
    home_abs = os.path.abspath(home or os.path.expanduser("~")); home = os.path.realpath(home_abs)
    p = os.path.abspath(os.path.expanduser(str(path)))
    name = os.path.basename(p)
    if os.path.islink(p) or not os.path.isfile(p): raise ValueError("файл «%s» не найден или это ссылка — нужен обычный файл" % name[:60])
    base = next((b for b in (home_abs, home) if p.startswith(b + os.sep)), None)
    if base is None: raise ValueError("файл «%s» лежит вне дома — служба читает только из дома" % name[:60])
    rp = os.path.join(home, p[len(base) + 1:])
    if os.path.realpath(p) != rp: raise ValueError("файл «%s» — через ссылку в пути; назовите его настоящий путь внутри дома" % name[:60])
    size = os.path.getsize(rp)
    if not 0 < size <= FILE_MAX: raise ValueError("файл «%s» пустой или больше 20 МБ" % name[:60])
    if not re.fullmatch(r"[^/\\\x00-\x1f]{1,120}", name) or name.startswith("."): raise ValueError("имя файла — до 120 знаков, без служебных символов и не с точки")
    h = hashlib.sha256()
    with open(rp, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return {"path": os.path.relpath(rp, home), "name": name, "size": size, "sha256": h.hexdigest()}


CONSENT_SOCK = "/run/mila-io/consent.sock"


def consent_sock():
    """the consent proxy's socket, or "" when there is none to use. Mila Agent is decided by the machine — the receiver's OS user
    exists — not by a variable the session could unset: there, always the image's socket (a variable cannot point elsewhere)
    and no way around it. Elsewhere MILA_CONSENT_SOCKET may turn the proxy on (a plain install that runs one)."""
    import pwd
    try: pwd.getpwnam("mila-io"); agent = True
    except KeyError: agent = False
    return CONSENT_SOCK if agent else os.environ.get("MILA_CONSENT_SOCKET", "")


def via_proxy(a, text):
    """Mila Agent: the consent proxy shows the owner this text and these chats, sends from the owner's bot after «yes»."""
    to = [x.strip() for x in a.to.split(",") if x.strip()]
    if a.cmd == "personal" and len(to) != 1: sys.exit(json.dumps({"error": "personal — ровно один получатель"}, ensure_ascii=False))
    if not to or any(not re.fullmatch(r"-?[0-9]{1,20}", x) for x in to):
        sys.exit(json.dumps({"error": "в Mila Agent получатели — числовые id чатов (--to id1,id2); сегментов нет"}, ensure_ascii=False))
    if a.buttons: sys.exit(json.dumps({"error": "кнопки в сообщении от бота владельца пока не отправляются — уберите --buttons"}, ensure_ascii=False))
    sys.path.insert(0, os.path.join(os.environ.get("MILA_KIT") or "/opt/mila/kit", "consent"))
    import consent_client as _cc
    r = _cc.ask("send_as_owner", {"text": text, "targets": to}, consent_sock())
    st = r.get("status")
    if st in ("asked", "waiting", "deferred"):
        print(json.dumps({"waiting": st, "next": "карточка у владельца; после его «Да» — та же команда ещё раз"}, ensure_ascii=False)); sys.exit(2)
    if st != "done": sys.exit(json.dumps({"error": "посредник: " + str(r.get("why") or st)[:200]}, ensure_ascii=False))
    res = r.get("result") or {}
    print(json.dumps({"ok": bool(res.get("ok")), "sent": res.get("sent", []), "failed": res.get("failed", [])}, ensure_ascii=False))
    sys.exit(0 if res.get("ok") else 1)


def file_line(entry):
    """The line the owner's ✅ card must carry for this file: «📎 name · size · first 8 of sha256». The service computes the same
    line from the request and refuses when the card does not carry it — the owner approves the text AND this very file."""
    size = entry["size"]
    razmer = "%.1f МБ" % (size / 1048576) if size >= 1048576 else "%d КБ" % max(1, round(size / 1024))
    return "📎 %s · %s · %s" % (entry["name"], razmer, entry["sha256"][:8])


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    for k in ("personal", "broadcast"):
        proxy = bool(consent_sock())
        p = sp.add_parser(k); p.add_argument("--operator", required=not proxy, default=""); p.add_argument("--text", required=True)
        p.add_argument("--to", default=""); p.add_argument("--card", required=not proxy, default=""); p.add_argument("--choice", required=not proxy, default="")
        p.add_argument("--buttons", default="", help='JSON: [[{"label":"Сайт","url":"https://…"}]] — только https')
        if k == "broadcast": p.add_argument("--segment", default="")
        else: p.add_argument("--file", default="", help="один файл внутри дома, до 20 МБ; текст станет подписью (до 1024)")
    s = sp.add_parser("status"); s.add_argument("id")
    fl = sp.add_parser("file-line", help="строка файла для карточки ✅ — ставится на карточку как есть"); fl.add_argument("path")
    a = ap.parse_args()
    if a.cmd == "file-line":
        try: e = file_entry(a.path)
        except ValueError as ex: sys.exit(json.dumps({"error": "файл не годится: %s" % ex}, ensure_ascii=False))
        print(json.dumps({"line": file_line(e), "file": e["name"]}, ensure_ascii=False)); return
    if a.cmd == "status":
        r = os.path.join(OUT, a.id + ".result.json")
        print(open(r).read() if os.path.exists(r) else json.dumps({"status": "ждёт службу", "id": a.id}, ensure_ascii=False)); return
    text = a.text.strip()
    if not text or len(text) > 4096: sys.exit(json.dumps({"error": "текст пустой или длиннее 4096"}, ensure_ascii=False))
    try: shown = json.loads(a.buttons) if a.buttons else []
    except ValueError: shown = []                                                # not JSON — said below
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from bot_send import refuse_secret                                           # the same check as in the service, before the request is written
    bad = refuse_secret(text, shown if isinstance(shown, list) else [])
    if bad: sys.exit(json.dumps({"error": bad}, ensure_ascii=False))
    fpath = getattr(a, "file", "")
    if fpath and consent_sock(): sys.exit(json.dumps({"error": "файл в сообщении от бота владельца пока не отправляется — уберите --file"}, ensure_ascii=False))
    if consent_sock(): return via_proxy(a, text)
    if not re.fullmatch(r"[a-z0-9-]{2,40}", a.operator): sys.exit(json.dumps({"error": "operator — slug оператора"}, ensure_ascii=False))
    to = [x.strip().lstrip("@") for x in a.to.split(",") if x.strip()]
    if a.cmd == "personal" and len(to) != 1: sys.exit(json.dumps({"error": "personal — ровно один получатель"}, ensure_ascii=False))
    if a.cmd == "broadcast" and not (to or a.segment): sys.exit(json.dumps({"error": "broadcast — --segment или --to"}, ensure_ascii=False))
    if not re.search(r"ok|✅|yes|send|da", a.choice, re.I): sys.exit(json.dumps({"error": "нет ✅ хозяина — заявку не пишу"}, ensure_ascii=False))
    try:
        buttons = json.loads(a.buttons) if a.buttons else []
    except ValueError:
        sys.exit(json.dumps({"error": "--buttons — не JSON"}, ensure_ascii=False))
    be = button_errors(buttons)
    if be: sys.exit(json.dumps({"error": "кнопки не уйдут как задумано — заявку не пишу", "buttons": be}, ensure_ascii=False))
    fent = None
    if fpath:
        if len(text) > CAPTION_MAX: sys.exit(json.dumps({"error": "с файлом текст — подпись, до 1024 знаков (сейчас %d)" % len(text)}, ensure_ascii=False))
        if buttons: sys.exit(json.dumps({"error": "файл с кнопками не отправляется — уберите --buttons или пошлите кнопки отдельным сообщением"}, ensure_ascii=False))
        try: fent = file_entry(fpath)
        except ValueError as e: sys.exit(json.dumps({"error": "файл не уйдёт — заявку не пишу: %s" % e}, ensure_ascii=False))
    rid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    req = {"id": rid, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": a.cmd, "operator": a.operator, "to": to,
           "segment": getattr(a, "segment", ""), "text": text, "buttons": buttons, "owner_yes": {"card_id": a.card, "choice": a.choice}}
    if fent: req["file"] = fent
    os.makedirs(OUT, exist_ok=True)
    tmp = os.path.join(OUT, rid + ".json.tmp"); json.dump(req, open(tmp, "w"), ensure_ascii=False); os.replace(tmp, os.path.join(OUT, rid + ".json"))
    print(json.dumps({"ok": True, "id": rid, "note": "служба отправит в течение пары минут; итог — request_send.py status " + rid}, ensure_ascii=False))


if __name__ == "__main__":
    main()
