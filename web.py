"""DropCoach companion web app: profiles, progress, reminders and a family view.

    .venv/bin/python web.py          then open the printed address on a phone on the same Wi-Fi

Reads the rig's session logs (sessions/) and the shared profiles.json. Spoken reminders
come from this laptop while web.py is running. There is no password: home Wi-Fi only."""
import os
import re
import socket
import threading
import time
from datetime import date, datetime

from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, url_for

from history import load_sessions, reminder_status, user_stats
from profiles import add_user, load_profiles, set_active, set_reminders, valid_name

REMINDER_LINE = "{name}, it's time for your eye drops."
STALE_S = 600  # don't announce a reminder more than 10 minutes late (e.g. the server started late)


def check_reminders(profiles, sessions, now, spoken, say):
    """Speak each due, untaken reminder once. `spoken` holds (user, date, time) already said."""
    day = date.fromtimestamp(now)
    lines = []
    for name, u in profiles["users"].items():
        for hhmm, status in reminder_status(u["reminders"], sessions, name, day, now):
            h, m = map(int, hhmm.split(":"))
            due_at = datetime(day.year, day.month, day.day, h, m).timestamp()
            key = (name, day.isoformat(), hhmm)
            if status == "due" and now - due_at < STALE_S and key not in spoken:
                spoken.add(key)
                lines.append(REMINDER_LINE.format(name=name))
    if lines:
        say(" ".join(lines))  # one call: a new line would cut off the previous one
    return lines


class ReminderThread(threading.Thread):
    def __init__(self, sessions_root, profiles_path, say, interval=30):
        super().__init__(daemon=True)
        self.args = (sessions_root, profiles_path, say, interval)
        self.spoken = set()

    def run(self):
        root, path, say, interval = self.args
        while True:
            try:
                check_reminders(load_profiles(path), load_sessions(root), time.time(), self.spoken, say)
            except Exception as e:  # keep reminding even if one tick fails
                print(f"[reminders] {e}")
            time.sleep(interval)


def next_dose(statuses):
    """(kind, sentence) for the welcome page, from today's reminder_status list."""
    if not statuses:
        return "none", "No reminders set"
    for t, st in statuses:
        if st == "due":
            return "due", "It's time for your eye drops"
    for t, st in statuses:
        if st == "upcoming":
            return "upcoming", f"Next eye drops at {t}"
    missed = [t for t, st in statuses if st == "missed"]
    if missed:
        return "missed", f"Missed today at {', '.join(missed)}"
    return "done", "All done for today"


def when(ts):
    if ts is None:
        return "never"
    d = datetime.fromtimestamp(ts)
    days = (date.today() - d.date()).days
    day = "Today" if days == 0 else "Yesterday" if days == 1 else f"{d.day} {d:%b}"
    return f"{day} {d:%H:%M}"


def pct(v):
    return "–" if v is None else f"{round(v * 100)}%"


LIVE_RECENT = 8  # results listed on the live screen
OUTCOME_LINE = {"hit": "In the eye!", "near": "Very close", "miss": "Missed the eye"}
SESSION_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def live_state(sessions):
    """What the rig is doing now: the newest real (non-demo) session and its results, for /api/live."""
    real = [s for s in sessions if not s["demo"]]
    if not real:
        return {"session": None}
    s = real[-1]
    name = os.path.basename(s["dir"])
    tr = s["trials"]
    hits = sum(t["outcome"] == "hit" for t in tr)

    def item(t):
        n = t.get("trial")
        img = os.path.join(s["dir"], f"trial_{n:03d}.png") if isinstance(n, int) else None
        return {"trial": n, "outcome": t["outcome"], "line": OUTCOME_LINE[t["outcome"]],
                "hint": t.get("hint") if isinstance(t.get("hint"), str) else None,
                "eye": {"eye_l": "left eye", "eye_r": "right eye"}.get(t.get("eye")),
                "t": t.get("t") if isinstance(t.get("t"), (int, float)) else None,
                "img": url_for("live_img", session=name, trial=n) if img and os.path.isfile(img) else None}

    return {"session": name, "user": s["user"], "started": s["started"], "arm": s["arm"],
            "running": not os.path.exists(os.path.join(s["dir"], "summary.json")),
            "n": len(tr), "hits": hits, "misses": len(tr) - hits,
            "recent": [item(t) for t in tr[-LIVE_RECENT:]][::-1]}  # newest first


def create_app(sessions_root="sessions", profiles_path="profiles.json"):
    app = Flask(__name__)
    app.jinja_env.filters.update(when=when, pct=pct)

    def profile(name):
        p = load_profiles(profiles_path)
        if name not in p["users"]:
            abort(404)
        return p

    @app.get("/")
    def home():
        p = load_profiles(profiles_path)
        return render_template("home.html", users=sorted(p["users"]), active=p["active"], error=None)

    @app.post("/users")
    def users():
        name = request.form.get("name", "").strip()
        if not valid_name(name):
            p = load_profiles(profiles_path)
            return render_template("home.html", users=sorted(p["users"]), active=p["active"],
                                   error="Use up to 30 letters, numbers, spaces, - or '."), 400
        add_user(profiles_path, name)
        return redirect(url_for("user", name=name))

    @app.get("/u/<name>")
    def user(name):
        p = profile(name)
        sessions = load_sessions(sessions_root)
        doses = reminder_status(p["users"][name]["reminders"], sessions, name, date.today(), time.time())
        kind, line = next_dose(doses)
        return render_template("welcome.html", name=name, kind=kind, line=line, active=p["active"],
                               using=request.args.get("using") == "1",
                               demo=user_stats(sessions, name)["demo"])

    @app.get("/u/<name>/progress")
    def progress(name):
        p = profile(name)
        st = user_stats(load_sessions(sessions_root), name)
        st["home_angle"] = p["users"][name]["home_angle"]
        chart = {"labels": [when(s["started"]).rsplit(" ", 1)[0] for s in st["sessions"]],  # date only
                 "hit": [s["hit_rate"] for s in st["sessions"]],
                 "misses": [s["misses"] for s in st["sessions"]],
                 "arm": [s["arm"] is not False for s in st["sessions"]]}
        return render_template("progress.html", name=name, st=st, chart=chart)

    @app.post("/u/<name>/use")
    def use(name):
        profile(name)
        set_active(profiles_path, name)
        return redirect(url_for("user", name=name, using=1))

    @app.route("/u/<name>/reminders", methods=["GET", "POST"])
    def reminders(name):
        times = profile(name)["users"][name]["reminders"]
        if request.method == "POST":
            add, remove = request.form.get("add"), request.form.get("remove")
            new = [t for t in times if t != remove] + ([add] if add else [])
            times = set_reminders(profiles_path, name, new)["users"][name]["reminders"]
            return redirect(url_for("reminders", name=name))
        return render_template("reminders.html", name=name, times=times)

    @app.get("/api/live")
    def api_live():
        r = jsonify(live_state(load_sessions(sessions_root)))
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.get("/live/img/<session>/<int:trial>.png")
    def live_img(session, trial):
        if not SESSION_NAME.match(session):
            abort(404)
        return send_from_directory(os.path.abspath(os.path.join(sessions_root, session)), f"trial_{trial:03d}.png")

    @app.get("/live")
    def live():
        return render_template("live.html")

    @app.get("/family")
    def family():
        p, sessions, now = load_profiles(profiles_path), load_sessions(sessions_root), time.time()
        rows = []
        for name in sorted(p["users"]):
            st = user_stats(sessions, name)
            recent = st["recent"]["hit_rate"] if st["recent"] else (st["sessions"][-1]["hit_rate"]
                                                                    if st["sessions"] else None)
            rows.append({"name": name, "last": st["last_drop"], "rate": recent, "demo": st["demo"],
                         "doses": reminder_status(p["users"][name]["reminders"], sessions, name, date.today(), now)})
        return render_template("family.html", rows=rows)

    return app


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # UDP connect sends nothing; it just picks the Wi-Fi address
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    from hardware import Speaker
    ReminderThread("sessions", "profiles.json", Speaker().say).start()
    print(f"Open http://{lan_ip()}:8000 on your phone (same Wi-Fi). No password: home network only.")
    create_app().run(host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
