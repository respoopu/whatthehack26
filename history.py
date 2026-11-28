"""Progress stats and reminder status from the rig's session folders (sessions/<time>/).

Pure functions over plain dicts, so the web app and the tests share them. Old or broken
folders (no meta.json, empty or garbled trials.jsonl) load as "Unassigned" instead of failing."""
import json
import math
import os
from datetime import datetime, timedelta

TAKEN_BEFORE = timedelta(minutes=30)   # a session this long before a reminder still counts
TAKEN_AFTER = timedelta(hours=2)       # ... or this long after; later than that it's missed


def _rate(hits, n):
    return round(hits / n, 2) if n else None


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def _results(path):
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return out
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("event") == "result" and r.get("outcome") in ("hit", "near", "miss"):
            out.append(r)
    return out


def _folder_time(d, name):
    try:
        return datetime.strptime(name[-15:], "%Y%m%d_%H%M%S").timestamp()
    except ValueError:
        return os.path.getmtime(d)


def load_sessions(root="sessions"):
    if not os.path.isdir(root):
        return []
    out = []
    for name in os.listdir(root):
        d = os.path.join(root, name)
        if not os.path.isdir(d):
            continue
        meta = _read_json(os.path.join(d, "meta.json")) or {}
        started = meta.get("started")
        out.append({
            "dir": d,
            "user": meta["user"] if isinstance(meta.get("user"), str) else "Unassigned",
            "arm": meta.get("arm") if isinstance(meta.get("arm"), bool) else None,
            "started": float(started) if isinstance(started, (int, float)) else _folder_time(d, name),
            "demo": meta.get("demo") is True,
            "trials": _results(os.path.join(d, "trials.jsonl")),
        })
    return sorted(out, key=lambda s: s["started"])


def _dist(t):
    up, side = t.get("err_up"), t.get("err_side")
    if isinstance(up, (int, float)) and isinstance(side, (int, float)):
        return math.hypot(up, side)
    return None


def session_stats(sess):
    tr = sess["trials"]
    hits = sum(t["outcome"] == "hit" for t in tr)
    d = [x for x in map(_dist, tr) if x is not None]
    return {"started": sess["started"], "n": len(tr), "hits": hits, "misses": len(tr) - hits,
            "hit_rate": _rate(hits, len(tr)), "avg_dist": round(sum(d) / len(d), 2) if d else None,
            "arm": sess["arm"], "demo": sess["demo"]}


def _group(stats):
    n = sum(s["n"] for s in stats)
    dists = [s["avg_dist"] for s in stats if s["avg_dist"] is not None]
    return {"hit_rate": _rate(sum(s["hits"] for s in stats), n),
            "misses_per_session": round(sum(s["misses"] for s in stats) / len(stats), 2),
            "avg_dist": round(sum(dists) / len(dists), 2) if dists else None}


def user_stats(sessions, user):
    mine = [s for s in sessions if s["user"] == user and s["trials"]]
    stats = [session_stats(s) for s in mine]
    k = 3 if len(stats) >= 6 else len(stats) // 2
    trials = [t for s in mine for t in s["trials"]]

    def pooled(pred):
        tr = [t for s in mine if pred(s) for t in s["trials"]]
        return _rate(sum(t["outcome"] == "hit" for t in tr), len(tr))

    eyes = {}
    for e in ("eye_l", "eye_r"):
        tr = [t for t in trials if t.get("eye") == e]
        eyes[e] = _rate(sum(t["outcome"] == "hit" for t in tr), len(tr))
    times = [t["t"] for t in trials if isinstance(t.get("t"), (int, float))]
    return {"sessions": stats,
            "first": _group(stats[:k]) if k else None,
            "recent": _group(stats[-k:]) if k else None,
            "eyes": eyes,
            "with_arm": pooled(lambda s: s["arm"] is True),
            "without_arm": pooled(lambda s: s["arm"] is False),
            "last_drop": max(times) if times else None,
            "home_angle": None,
            "demo": any(s["demo"] for s in mine)}


def reminder_status(times, sessions, user, day, now):
    """[(HH:MM, taken|missed|due|upcoming)] for one person's reminders on `day` (local time)."""
    starts = [s["started"] for s in sessions if s["user"] == user and s["trials"]]
    out = []
    for hhmm in times:
        h, m = map(int, hhmm.split(":"))
        T = datetime(day.year, day.month, day.day, h, m)
        lo, hi = (T - TAKEN_BEFORE).timestamp(), (T + TAKEN_AFTER).timestamp()
        if any(lo <= st <= hi for st in starts):
            status = "taken"
        elif now > hi:
            status = "missed"
        elif now >= T.timestamp():
            status = "due"
        else:
            status = "upcoming"
        out.append((hhmm, status))
    return out
