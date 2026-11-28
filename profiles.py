"""Household profiles: who uses the rig, their reminder times and their learned arm home angle.

Stored in profiles.json (git-ignored). Both the rig (app.py) and the web app (web.py) write it,
so every change re-reads the file first and saves through a temp file + rename."""
import json
import os
import re
import statistics

NAME_RE = re.compile(r"^[A-Za-z0-9 '\-]{1,30}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _user(u):
    u = u if isinstance(u, dict) else {}
    rem = u.get("reminders")
    hits = u.get("hit_angles")
    home = u.get("home_angle")
    return {"reminders": [t for t in rem if isinstance(t, str)] if isinstance(rem, list) else [],
            "home_angle": int(home) if isinstance(home, (int, float)) else None,
            "hit_angles": [int(a) for a in hits if isinstance(a, (int, float))] if isinstance(hits, list) else []}


def load_profiles(path="profiles.json"):
    """Always returns a well-formed dict, even if the file is missing, corrupt or half-written."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    users = raw.get("users") if isinstance(raw.get("users"), dict) else {}
    active = raw.get("active") if isinstance(raw.get("active"), str) else None
    return {"active": active, "users": {str(n): _user(u) for n, u in users.items()}}


def save_profiles(p, path="profiles.json"):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(p, f, indent=2)
    os.replace(tmp, path)


def valid_name(name):
    return isinstance(name, str) and bool(name.strip()) and bool(NAME_RE.match(name.strip()))


def _change(path, name, fn):
    p = load_profiles(path)
    u = p["users"].setdefault(name, _user({}))
    fn(p, u)
    save_profiles(p, path)
    return p


def add_user(path, name):
    return _change(path, name, lambda p, u: None)


def set_active(path, name):
    return _change(path, name, lambda p, u: p.update(active=name))


def set_reminders(path, name, times):
    def fn(p, u):
        u["reminders"] = sorted({t for t in times if isinstance(t, str) and TIME_RE.match(t)})
    return _change(path, name, fn)


def record_hit_angle(path, name, angle, lo, hi, keep=5):
    """A hit happened with the arm at `angle`: the home angle becomes the median of the last hits."""
    def fn(p, u):
        u["hit_angles"] = (u["hit_angles"] + [int(angle)])[-keep:]
        u["home_angle"] = int(min(max(round(statistics.median(u["hit_angles"])), lo), hi))
    return _change(path, name, fn)["users"][name]["home_angle"]


def home_angle(p, name):
    u = p["users"].get(name)
    return u["home_angle"] if u else None
