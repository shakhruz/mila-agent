#!/usr/bin/env python3
"""pamyat_uzel_http.py — «Единая память», этап 2, шаг 2, часть 2: сетевой вход /v1 узла памяти и клиент для устройства.

Сервер (рядом с серверной Милой личности; слушает 127.0.0.1 — наружу его выводит обратный прокси с TLS):
    python3 pamyat_uzel_http.py serve <файл узла.db> [--host 127.0.0.1] [--port 8794] [--trust-proxy]
  --trust-proxy — сервер стоит за своим обратным прокси на этой же машине: адрес для заслона берётся из X-Real-IP
  (иначе все запросы «с 127.0.0.1», и чужой перебор закрыл бы вход всем).
  POST /v1/pamyat/push   тело {"events": [...]}            → {"accepted": [...], "rejected": [{"id", "otkaz"}]}   события устройства узлу
  GET  /v1/pamyat/pull?after=<seq>                          → {"events": [...], "cursor": N}
  Кто пришёл — заголовки X-Mila-Device: <имя> и Authorization: Bearer <ключ устройства>. Роль и отзыв — из реестра узла (Uzel).
  Неверный ключ, неизвестное или отозванное устройство — один и тот же ответ 401, без подробностей. Много неверных ключей с одного
  адреса — 429 на время. Чужие пути — 404, другие методы — 405, тело больше предела — 413, не JSON — 400.
  В журнал сервера идут метод, путь без параметров, код и имя устройства; ни ключей, ни тел, ни текстов событий.

Клиент (на устройстве): UzelHTTP(url, device, key) — те же accept/pull, что у Hub и Uzel, поэтому Device.sync(клиент) работает как
с папкой. Ключ уходит только по https (http — только на 127.0.0.1/localhost, для пробы) и только на свой адрес: переходы
(redirect) не выполняются. Ответ больше предела и не-JSON — как «ничего не пришло», обмен повторится следующим кругом.
"""
import ipaddress
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pamyat_uzel import Uzel  # noqa: E402
from pamyat_zhurnal import ID_RX  # noqa: E402

PORT = 8794                      # свой порт по умолчанию: соседние заняты другими службами этого же сервера
READ_TIMEOUT = 30                # секунд на чтение запроса: медленный клиент не держит поток сервера вечно
MAX_ADDRS = 10000                # адресов в памяти заслона
MAX_BODY = 8 * 1024 * 1024       # тело push и ответ pull — не больше
BAD_MAX, BAD_WINDOW = 10, 60.0   # неверных ключей с одного адреса за окно (с), дальше — 429 до конца окна
PUSH, PULL = "/v1/pamyat/push", "/v1/pamyat/pull"


class Zaslon:
    """Счёт неверных ключей по адресу: перебор ключа устройства упирается в 429, а не идёт со скоростью сети."""
    def __init__(self, limit=BAD_MAX, window=BAD_WINDOW, now=time.monotonic):
        self.limit, self.window, self.now = limit, window, now
        self.bad = {}; self.lock = threading.Lock()

    def closed(self, addr):
        with self.lock:
            t = self.now(); b = [x for x in self.bad.get(addr, []) if t - x < self.window]
            if b: self.bad[addr] = b
            else: self.bad.pop(addr, None)
            return len(b) >= self.limit

    def miss(self, addr):
        with self.lock:
            t = self.now()
            if len(self.bad) >= MAX_ADDRS and addr not in self.bad:   # память заслона не растёт без предела — но и не сбрасывается разом:
                for a in [a for a, b in self.bad.items() if t - b[-1] >= self.window]:
                    del self.bad[a]                      # сначала уходят адреса, чьё окно истекло;
                if len(self.bad) >= MAX_ADDRS:           # мало — уходят те, у кого меньше всего промахов (закрытые 429 остаются закрытыми)
                    for a in sorted(self.bad, key=lambda a: (len(self.bad[a]), self.bad[a][-1]))[:max(1, MAX_ADDRS // 10)]:
                        del self.bad[a]
            self.bad.setdefault(addr, []).append(t)


def _adres(client_ip, headers, trust_proxy):
    """Чей это запрос для заслона. За своим обратным прокси (он на этой же машине) настоящий адрес — в X-Real-IP;
    верим заголовку только при trust_proxy и только когда соединение пришло с этой машины. Иначе — адрес соединения."""
    if trust_proxy:
        try:
            if ipaddress.ip_address(client_ip).is_loopback:
                return str(ipaddress.ip_address((headers.get("X-Real-IP") or "").strip()))
        except ValueError:
            pass
    return client_ip


def handler(uzel, zaslon=None, log=None, trust_proxy=False):
    zaslon = zaslon or Zaslon()
    log = log or (lambda line: sys.stderr.write(line + "\n"))

    class H(BaseHTTPRequestHandler):
        server_version = "mila-pamyat"; sys_version = ""; protocol_version = "HTTP/1.1"
        timeout = READ_TIMEOUT                           # сокет соединения: чтение дольше — соединение закрывается

        def log_message(self, *a):                       # свой журнал: без параметров, ключей и тел
            pass

        def _out(self, code, obj, device="-"):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.end_headers()
            self.wfile.write(body)
            log("%s %s %d %s" % (self.command, urllib.parse.urlsplit(self.path).path[:60], code, device))

        def _kto(self):
            """→ (устройство, None) или (None, код отказа)."""
            addr = _adres(self.client_address[0], self.headers, trust_proxy)
            if zaslon.closed(addr):
                return None, 429
            dev = self.headers.get("X-Mila-Device") or ""; a = self.headers.get("Authorization") or ""
            key = a[7:].strip() if a[:7].lower() == "bearer " else ""
            if not ID_RX.match(dev) or not key or len(key) > 200 or uzel.auth(dev, key) is None:
                zaslon.miss(addr)
                return None, 401
            return dev, None

        def _go(self, method):
            path = urllib.parse.urlsplit(self.path)
            if path.path not in (PUSH, PULL):
                self.close_connection = True
                return self._out(404, {"error": "not found"})
            if (path.path == PUSH) != (method == "POST"):
                self.close_connection = True
                return self._out(405, {"error": "method"})
            dev, no = self._kto()
            if no:
                self.close_connection = True
                return self._out(no, {"error": "unauthorized" if no == 401 else "too many attempts"})
            if method == "GET":
                q = urllib.parse.parse_qs(path.query)
                evs, cur = uzel.pull(dev, (q.get("after") or ["0"])[0])
                return self._out(200, {"events": evs, "cursor": cur}, dev)
            try:
                n = int(self.headers.get("Content-Length") or "")
            except ValueError:
                self.close_connection = True
                return self._out(400, {"error": "length"}, dev)
            if n < 0 or n > MAX_BODY:
                self.close_connection = True
                return self._out(413, {"error": "too large"}, dev)
            try:
                d = json.loads(self.rfile.read(n).decode("utf-8"))
                evs = d["events"]
                if not isinstance(evs, list):
                    raise ValueError
            except (ValueError, KeyError, TypeError, UnicodeDecodeError):
                return self._out(400, {"error": "json"}, dev)
            acc, rej = uzel.accept2(dev, evs)
            return self._out(200, {"accepted": acc, "rejected": rej}, dev)

        def do_GET(self): self._go("GET")
        def do_POST(self): self._go("POST")
        def do_PUT(self): self.close_connection = True; self._out(405, {"error": "method"})
        do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = do_PUT

    return H


def serve(path, host="127.0.0.1", port=PORT, trust_proxy=False):
    srv = ThreadingHTTPServer((host, port), handler(Uzel(path), trust_proxy=trust_proxy))
    srv.daemon_threads = True
    return srv


class _BezPerehodov(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                                      # ключ устройства на другой адрес не уходит


class UzelHTTP:
    """Узел по сети — с тем же лицом, что у Hub и Uzel: accept(device, events), pull(device, after, role=None)."""
    def __init__(self, url, device, key, timeout=30):
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("https", "http") or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError("адрес узла: https://имя[:порт][/путь]")
        if u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("адрес узла: по http ключ устройства не отправляю — нужен https")
        if not isinstance(device, str) or not ID_RX.match(device) or not isinstance(key, str) or not key.strip():
            raise ValueError("нужны имя устройства и его ключ")
        self.base = url.rstrip("/"); self.device = device; self.key = key.strip(); self.timeout = timeout
        self.opener = urllib.request.build_opener(_BezPerehodov)

    def _zapros(self, path, data=None):
        req = urllib.request.Request(self.base + path, data=data, method="POST" if data is not None else "GET",
                                     headers={"X-Mila-Device": self.device, "Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                raw = r.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                return None
            d = json.loads(raw.decode("utf-8"))
            return d if isinstance(d, dict) else None
        except (urllib.error.URLError, OSError, ValueError):
            return None                                  # нет связи, отказ, мусор — «ничего не пришло»: повторим следующим кругом

    def accept(self, device, events):
        return self.accept2(device, events)[0]

    def accept2(self, device, events):
        """→ (принятые, отклонённые узлом явно). Нет связи или мусор — ([], [])."""
        if device != self.device or not events:
            return [], []
        d = self._zapros(PUSH, json.dumps({"events": list(events)}, ensure_ascii=False).encode("utf-8"))
        a = d.get("accepted") if d else None; r = d.get("rejected") if d else None
        return (a if isinstance(a, list) else []), ([x for x in r if isinstance(x, dict)] if isinstance(r, list) else [])

    def pull(self, device, after=0, role=None):
        if device != self.device:
            return [], after
        d = self._zapros(PULL + "?after=%d" % max(0, int(after)))
        if not d or not isinstance(d.get("events"), list) or not isinstance(d.get("cursor"), int):
            return [], after
        return d["events"], d["cursor"]


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) < 2 or a[0] != "serve":
        print(__doc__); return 2
    opt = lambda k, d: a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else d
    srv = serve(os.path.expanduser(a[1]), opt("--host", "127.0.0.1"), int(opt("--port", str(PORT))), "--trust-proxy" in a)
    sys.stderr.write("узел памяти: слушаю %s:%d\n" % srv.server_address[:2])
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
