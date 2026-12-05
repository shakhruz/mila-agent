#!/usr/bin/env python3
"""day_digest.py — the day in one page, every night, without a model: what was done, what is open, what changed in memory.

  python3 day_digest.py [--work ~/work] [--date YYYY-MM-DD] [--memory DIR]…     (default: yesterday by the local clock)

Reads only this Mila's own journals: work/dela.jsonl (deeds with proof), the NOW.md lines of that day («- DD.MM …»),
the files in memory/ (and in every --memory folder) changed that day. Writes work/memory/days/<date>.md (≤ 2 KB); on a big
day every section keeps its lines — deeds do not push «Ход дня» and «Узнала» out. Nothing from chats is copied — a deed's
name, type and proof pointer, not what people wrote. Running it twice gives the same file; nothing is deleted.
Set it for the night with raspisanie (mila_cron.py), e.g. 03:15."""
import argparse, collections, datetime, json, os, re, sys

LIMIT = 2048


def deeds(work, day):
    out = []
    try:
        for line in open(os.path.join(work, "dela.jsonl"), encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("дата") == day:
                out.append(r)
    except OSError:
        pass
    return out


def now_lines(work, day):
    d = datetime.date.fromisoformat(day)
    mark = re.compile(r"^-\s*(?:ТИК\s+)?%02d\.%02d\b" % (d.day, d.month))
    try:
        return [l.strip() for l in open(os.path.join(work, "NOW.md"), encoding="utf-8") if mark.match(l.strip())]
    except OSError:
        return []


def memory_changed(work, day, extra=()):
    d = datetime.date.fromisoformat(day); lo = datetime.datetime.combine(d, datetime.time()).timestamp(); hi = lo + 86400
    out = set()
    for m in [os.path.join(work, "memory")] + [os.path.expanduser(x) for x in extra]:   # extra: a second memory folder of the same Mila
        for root, dirs, files in os.walk(m):
            dirs[:] = [x for x in dirs if x not in ("days", "weeks", "months")]
            for f in files:
                if f.endswith(".md") and f != "MEMORY.md":
                    p = os.path.join(root, f)
                    try:
                        if lo <= os.stat(p).st_mtime < hi: out.add(os.path.relpath(p, m))
                    except OSError:
                        pass
    return sorted(out)


KEEP = (4, 3, 3)   # lines every section keeps on a big day (deeds, NOW, memory): a long list of deeds must not push the other two out


def render(day, ds, nl, mc):
    by_type = collections.Counter(r.get("тип") or "—" for r in ds)
    by_step = collections.Counter(r.get("ступень") or "—" for r in ds)
    cut = lambda s, n: s if len(s) <= n else s[:n - 1] + "…"
    head = ["# День %s" % day, "", cut("## Сделано — %d дел" % len(ds) + (": " + ", ".join("%s %d" % kv for kv in sorted(by_type.items())) if ds else ""), 200)]
    if ds:
        head.append(cut("Ступени: " + ", ".join("%s %d" % kv for kv in sorted(by_step.items())), 200))
    secs = [(head, ["- %s · %s · %s" % (str(r.get("дело"))[:70], r.get("ступень") or "—", str(r.get("улика"))[:60]) for r in ds[:12]],
             len(ds), "- …и ещё %%d (work/dela.jsonl, дата %s)" % day, None),
            (["", "## Ход дня (NOW.md)"], ["- " + l.lstrip("- ")[:130] for l in nl[:8]], len(nl), "- …и ещё %d", "- строк за день нет"),
            (["", "## Узнала (memory/)"], ["- " + x[:100] for x in mc[:10]], len(mc), "- …и ещё %d", "- новых и изменённых нет")]
    size = lambda ls: sum(len((l + "\n").encode("utf-8")) for l in ls)
    tail = "- …дальше обрезано: потолок 2 КБ"
    more = lambda sec, k: [sec[3] % (sec[2] - k)] if sec[2] > k else []
    body = lambda ks: [l for sec, k in zip(secs, ks) for l in sec[0] + (sec[1][:k] or ([sec[4]] if sec[4] and not sec[2] else [])) + more(sec, k)]
    full = [len(sec[1]) for sec in secs]
    if size(body(full)) <= LIMIT:
        return "\n".join(body(full)) + "\n"
    ks = [min(len(sec[1]), keep) for sec, keep in zip(secs, KEEP)]   # the ceiling: whole lines only, the cut said in the file
    room = LIMIT - size([tail])
    while size(body(ks)) > room and any(ks):   # even the kept lines do not fit: drop from the longest section
        i = max(range(3), key=lambda j: ks[j]); ks[i] -= 1
    grown = True
    while grown:
        grown = False
        for i in range(3):
            if ks[i] < full[i]:
                ks[i] += 1
                if size(body(ks)) > room: ks[i] -= 1
                else: grown = True
    return "\n".join(body(ks) + [tail]) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=os.path.expanduser("~/work"))
    ap.add_argument("--date", default=(datetime.date.today() - datetime.timedelta(days=1)).isoformat())
    ap.add_argument("--memory", action="append", default=[], metavar="DIR", help="one more memory folder of this Mila (may repeat)")
    a = ap.parse_args()
    try:
        datetime.date.fromisoformat(a.date)
    except ValueError:
        sys.exit("--date: YYYY-MM-DD")
    text = render(a.date, deeds(a.work, a.date), now_lines(a.work, a.date), memory_changed(a.work, a.date, a.memory))
    d = os.path.join(a.work, "memory", "days"); os.makedirs(d, mode=0o700, exist_ok=True)
    p = os.path.join(d, a.date + ".md"); tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: f.write(text)
    os.chmod(tmp, 0o600); os.replace(tmp, p)
    print(p)


if __name__ == "__main__":
    main()
