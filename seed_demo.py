"""Write clearly labelled DEMO sessions for the companion web app.

    .venv/bin/python seed_demo.py

Creates 8 sessions for the profile "Demo" (one per evening, ending yesterday) whose hit rate
rises from 40% to 90%; the first three are without the arm rest. Every page that shows them
carries a "demo data" badge. Re-running replaces only the previous demo sessions."""
import json
import os
import random
import shutil
import time
from datetime import datetime, timedelta

from profiles import add_user, record_hit_angle, set_reminders
from settings import load_settings

HITS = [4, 4, 5, 6, 7, 8, 8, 9]   # out of 10 drops per session
ARM_FROM = 3                      # sessions 0-2 without the arm rest, then with it


def _clear(root):
    if not os.path.isdir(root):
        return
    for name in os.listdir(root):
        d = os.path.join(root, name)
        meta = os.path.join(d, "meta.json")
        if name.startswith("demo_") and os.path.isfile(meta):
            try:
                with open(meta, encoding="utf-8") as f:
                    is_demo = json.load(f).get("demo") is True
            except (OSError, ValueError):
                is_demo = False
            if is_demo:
                shutil.rmtree(d)


def seed(sessions_root="sessions", profiles_path="profiles.json", now=None):
    _clear(sessions_root)
    rng = random.Random(7)
    today = datetime.fromtimestamp(now or time.time()).replace(hour=20, minute=5, second=0, microsecond=0)
    written, hit_angles = [], []
    for i, hits in enumerate(HITS):
        start = today - timedelta(days=len(HITS) - i)
        d = os.path.join(sessions_root, f"demo_{start:%Y%m%d_%H%M%S}")
        os.makedirs(d)
        arm = i >= ARM_FROM
        with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"user": "Demo", "arm": arm, "started": start.timestamp(), "demo": True}, f, indent=2)
        outcomes = ["hit"] * hits + ["miss"] * (10 - hits)
        rng.shuffle(outcomes)
        shrink = 1.0 - 0.08 * i   # aim gets closer to the target over the sessions
        with open(os.path.join(d, "trials.jsonl"), "w", encoding="utf-8") as f:
            for k, o in enumerate(outcomes):
                eye = ("eye_l", "eye_r")[k % 2]
                angle = 132 + rng.randint(-6, 10) if arm else None
                if o == "hit" and angle is not None:
                    hit_angles.append(angle)
                spread = rng.uniform(0.1, 0.5) if o == "hit" else rng.uniform(1.3, 2.6)
                up, side = rng.choice((-1, 1)) * spread * shrink, rng.uniform(-0.4, 0.4) * shrink
                f.write(json.dumps({
                    "event": "result", "trial": k + 1, "outcome": o, "zone": eye if o == "hit" else "face",
                    "drops": 1, "errors": [], "guide_deployed": False, "err_up": round(up, 2),
                    "err_side": round(side, 2), "eye": eye, "arm_angle": angle,
                    "t": start.timestamp() + 40 * k}) + "\n")
        written.append(d)
    add_user(profiles_path, "Demo")
    s = load_settings()
    for a in hit_angles[-5:]:  # the remembered arm position, learned as the rig would
        record_hit_angle(profiles_path, "Demo", a, s["arm_min"], s["arm_max"])
    set_reminders(profiles_path, "Demo", ["08:00", "20:00"])
    return written


def main():
    for d in seed():
        print(f"[demo] wrote {d}")
    print('[demo] profile "Demo" added (labelled "demo data" in the web app). Re-run any time to reset it.')


if __name__ == "__main__":
    main()
