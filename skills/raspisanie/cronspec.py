#!/usr/bin/env python3
"""Расчёт сроков cron для «Планировщика» (шаг 2) — только stdlib, без croniter.

Выражение — 5 полей: минута час день-месяца месяц день-недели (0 и 7 — воскресенье).
В поле: *, N, A-B, списки через запятую, шаг /N (*/15, 10-50/10). Имена (mon, jan) не принимаю — однозначнее числами.
День месяца и день недели — как в классическом cron: заданы оба (не *) — срок, если совпало ЛЮБОЕ из двух.
Время — в поясе хозяина (zoneinfo); переход на летнее время, где он есть, считается по местным часам.

  parse(expr) → Spec (ValueError с понятной причиной)
  Spec.next_after(dt) → ближайший срок строго после dt
  Spec.last_at_or_before(dt) → последний срок ≤ dt (или None, если за 366 дней не было)
  Spec.min_step_minutes() → самый короткий шаг между сроками в сутках (для лимита «не чаще раза в 5 мин»)
  owner_tz(текст USER.md) → пояс хозяина: одно правило для службы, mila-cron и сторожа отправки
  last_beat(дом) → время последнего прохода службы для этого дома (или None): по нему сторож и доктор судят, жив ли Планировщик
  last_delivery(дом) → время последней задачи, которую служба доставила в дом (или None) — вторая улика, когда отметки не видно
  alive(дом, сейчас) → (жив ли, когда, по чему: "beat" | "delivery" | None) — одно правило для доктора, сторожа отправки и виджета
"""
import datetime
import json
import os
import re
import zoneinfo

BEAT_FRESH = 300   # the service passes every minute; no pass for five minutes — it is not running for this home


def beat_dirs(home, env=None):
    """Where the service may leave <slug>.beat: named by the server, the container's state, the laptop's state, the fleet's folder."""
    env = os.environ if env is None else env
    return [d for d in (env.get("MILA_SCHEDULER_BEAT"), env.get("BARABAN_STATE"), os.path.join(home, "state", "baraban"),
                        os.path.join(env.get("XDG_STATE_HOME") or os.path.join(home, ".local", "state"), "mila", "baraban"), "/run/mila/scheduler") if d]


def last_beat(home, env=None):
    """The time of the newest pass of the Scheduler for this home, or None. In a folder the file named after the home is taken;
    if there is none and the folder holds exactly one beat (a container: one home), that one; several strangers — none."""
    home = os.path.realpath(home); slug = os.path.basename(home.rstrip("/")); newest = None
    for d in beat_dirs(home, env):
        if not os.path.isdir(d): continue
        mine = os.path.join(d, slug + ".beat")
        try: beats = [mine] if os.path.isfile(mine) else [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".beat")]
        except OSError: continue
        if len(beats) != 1: continue
        try:
            with open(beats[0], encoding="utf-8") as f: at = datetime.datetime.fromisoformat(f.read(64).strip())
        except (OSError, ValueError):
            continue
        if at.tzinfo is None: continue
        if newest is None or at > newest: newest = at
    return newest

DEFAULT_TZ = "Asia/Tashkent"
TZ_LINE = re.compile(r"Часовой пояс\s*[—-]\s*([A-Za-z_]+/[A-Za-z_]+)")


DELIVERY_FRESH = 26 * 3600   # a delivered job proves a pass; a day and two hours cover a daily job held back by quiet hours
EVENTS = os.path.join(".claude", "channels", "telegram", "inbound", "events.jsonl")   # where the service delivers a fired job
_CHUNK, _CHUNKS = 1 << 20, 8


def last_delivery(home, since=None):
    """The time of the newest job the Scheduler delivered into this home (an event with ritual «cron» in events.jsonl), or None.
    The service leaves its pass mark OUTSIDE the home; in a container that folder may simply not be mounted — the mark is not
    visible while jobs arrive on time. A delivered job is a pass too. Read from the end, at most eight megabytes; `since` stops
    the search at events older than it."""
    p = os.path.join(os.path.realpath(home), EVENTS)
    try:
        size = os.path.getsize(p); f = open(p, "rb")
    except OSError:
        return None
    with f:
        end, tail = size, b""
        for _ in range(_CHUNKS):
            if end <= 0: break
            start = max(0, end - _CHUNK); f.seek(start); buf = f.read(end - start) + tail; end = start
            lines = buf.split(b"\n")
            tail = lines[0] if start > 0 else b""                      # the first line of a chunk may be cut — keep it for the next
            for raw in reversed(lines[1:] if start > 0 else lines):
                if b'"cron"' not in raw: continue
                try:
                    meta = json.loads(raw.decode("utf-8"))["params"]["meta"]
                    if meta.get("ritual") != "cron": continue
                    at = datetime.datetime.fromisoformat(str(meta["ts"]))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if at.tzinfo is None: continue
                return None if since is not None and at < since else at
    return None


def alive(home, now=None, env=None):
    """Is the Scheduler passing for this home? → (yes/no, when, by what: "beat", "delivery" or None).
    A fresh pass mark — yes. No fresh mark (not visible from this home, or old): a job delivered within DELIVERY_FRESH and after
    the mark — yes, by delivery. Otherwise no; `when` is the newest of the two that was seen, None if nothing was."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    beat = last_beat(home, env)
    if beat is not None and (now - beat).total_seconds() <= BEAT_FRESH:      # a mark from the future: the service clock runs ahead — alive
        return True, beat, "beat"
    sent = last_delivery(home, since=now - datetime.timedelta(seconds=DELIVERY_FRESH))
    if sent is not None and sent <= now + datetime.timedelta(seconds=BEAT_FRESH) and (beat is None or sent > beat):
        return True, sent, "delivery"
    return False, beat, ("beat" if beat is not None else None)


def owner_tz(user_md_text):
    """The owner's time zone: the line «Часовой пояс — Area/City» of USER.md, else DEFAULT_TZ. The service that fires a job, the
    tool that shows its next slot and the guard that checks a promised time all ask here — «09:00» means one moment for the three."""
    m = TZ_LINE.search(user_md_text or "")
    try:
        return zoneinfo.ZoneInfo(m.group(1)) if m else zoneinfo.ZoneInfo(DEFAULT_TZ)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return zoneinfo.ZoneInfo(DEFAULT_TZ)

FIELDS = (("минута", 0, 59), ("час", 0, 23), ("день месяца", 1, 31), ("месяц", 1, 12), ("день недели", 0, 7))
MIN_STEP = 5


def _field(text, name, lo, hi):
    out = set()
    for part in text.split(","):
        if not part:
            raise ValueError("%s: пустой элемент в «%s»" % (name, text))
        rng, _, step = part.partition("/")
        if step:
            if not step.isdigit() or int(step) < 1:
                raise ValueError("%s: шаг «/%s» — целое ≥ 1" % (name, step))
            step = int(step)
        else:
            step = 1
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            x, _, y = rng.partition("-")
            if not (x.isdigit() and y.isdigit()):
                raise ValueError("%s: «%s» — нужен диапазон чисел A-B" % (name, rng))
            a, b = int(x), int(y)
            if a > b:
                raise ValueError("%s: диапазон %d-%d наоборот" % (name, a, b))
        elif rng.isdigit():
            a = b = int(rng)
            if step != 1:   # «5/10» = с 5 до конца шагом 10, как в cron
                b = hi
        else:
            raise ValueError("%s: «%s» — только числа, *, A-B, /N" % (name, rng))
        if a < lo or b > hi:
            raise ValueError("%s: %s вне %d–%d" % (name, rng, lo, hi))
        out.update(range(a, b + 1, step))
    return out


class Spec:
    def __init__(self, expr, mins, hours, doms, months, dows, dom_star, dow_star):
        self.expr, self.mins, self.hours, self.doms, self.months, self.dows = expr, mins, hours, doms, months, dows
        self.dom_star, self.dow_star = dom_star, dow_star

    def _day_ok(self, d):
        if d.month not in self.months:
            return False
        dom = d.day in self.doms
        dow = (d.isoweekday() % 7) in self.dows   # Пн=1 … Вс=0
        if self.dom_star and self.dow_star:
            return True
        if self.dom_star:
            return dow
        if self.dow_star:
            return dom
        return dom or dow   # оба заданы — любое (классический cron)

    def _times(self):
        return sorted((h, m) for h in self.hours for m in self.mins)

    def next_after(self, dt):
        """Ближайший срок строго после dt (aware datetime). Ищет до 4 лет вперёд (29.02 по понедельникам)."""
        tz = dt.tzinfo
        day = dt.date()
        times = self._times()
        for i in range(366 * 4 + 1):
            d = day + datetime.timedelta(days=i)
            if not self._day_ok(d):
                continue
            for h, m in times:
                t = datetime.datetime(d.year, d.month, d.day, h, m, tzinfo=tz)
                if t > dt:
                    return t
        return None

    def last_at_or_before(self, dt):
        """Последний срок ≤ dt — Планировщику: «созрел ли срок с прошлой доставки»."""
        tz = dt.tzinfo
        day = dt.date()
        times = self._times()[::-1]
        for i in range(367):
            d = day - datetime.timedelta(days=i)
            if not self._day_ok(d):
                continue
            for h, m in times:
                t = datetime.datetime(d.year, d.month, d.day, h, m, tzinfo=tz)
                if t <= dt:
                    return t
        return None

    def min_step_minutes(self):
        ts = [h * 60 + m for h, m in self._times()]
        if len(ts) == 1:
            return 24 * 60
        gaps = [b - a for a, b in zip(ts, ts[1:])] + [ts[0] + 24 * 60 - ts[-1]]
        return min(gaps)


def parse(expr, min_step=MIN_STEP):
    if not isinstance(expr, str):
        raise ValueError("cron — строка из 5 полей")
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError("cron — 5 полей «мин час день месяц день_недели», дано %d" % len(parts))
    sets = [_field(p, n, lo, hi) for p, (n, lo, hi) in zip(parts, FIELDS)]
    dows = {d % 7 for d in sets[4]}
    s = Spec(" ".join(parts), sets[0], sets[1], sets[2], sets[3], dows, parts[2] == "*", parts[4] == "*")
    if min_step and s.min_step_minutes() < min_step:
        raise ValueError("чаще раза в %d мин нельзя (шаг %d мин)" % (min_step, s.min_step_minutes()))
    if s.next_after(datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)) is None:
        raise ValueError("такого дня не бывает (например, 31 число в феврале)")
    return s
