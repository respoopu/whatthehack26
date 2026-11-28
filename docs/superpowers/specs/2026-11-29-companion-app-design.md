# DropCoach companion web app: design

Date: 2026-11-29. Status: draft for team review.

## Why

The rig (camera, arm rest, voice) helps someone land a drop. Judges and families will ask
whether it actually helps over time. A small web app answers that from the data the rig already
logs. It shows each person's hit rate and misses going down across sessions, remembers each
person's arm position, reminds them when a dose is due, and gives family members one page to
check on everyone.

## Goals

1. **Profiles.** A "Who's using it?" picker for several people in one home. No passwords.
2. **Progress tracker per person:**
   - hit rate for each session
   - misses per session
   - first sessions compared with recent ones
   - average distance from the aim target
   - left eye vs right eye
3. **Remembered arm position.** Each person gets their own home angle for the arm, learned from
   the arm angle at their hits. The next session starts there.
4. **Spoken reminders.** Daily times per person. At each time the laptop says
   "<Name>, it's time for your eye drops."
5. **Family view.** One page that shows, for everyone:
   - last drop
   - today's reminders, each marked taken or missed
   - recent hit rate

## Non-goals (for the hackathon)

- Real logins, accounts, cloud hosting or access from outside the home Wi-Fi. The pitch calls
  these future work.
- A native phone app. The phone opens the laptop's page, and "Add to Home Screen" makes it look
  like an app.
- Starting or stopping the rig from the phone. The laptop keyboard still runs `app.py` (see
  Calls I made).

## Anti-goals

- Numbers that look made up. Any sample data is labelled "demo data" on screen and kept under its
  own "Demo" profile.
- Breaking the rig. If the web app isn't running, `app.py` must behave exactly as today.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A. Flask server in this repo, server-rendered HTML pages plus one small chart library** (picked) | Same Python and same files as the rig. One extra dependency. Phone-friendly pages. Fastest to build tonight. |
| B. Separate React app with a JSON API | Nicer UI, but a second toolchain and build step, and twice the code for the same screens. |
| C. Streamlit dashboard | Quickest charts, but it looks like a data tool rather than a product. Reminders and a family view are awkward in it, and it's clumsy on a phone. |

## Design

### Data (all local files, no database)

- **`profiles.json`** (git-ignored, like `sessions/`):
  ```json
  {"active": "Alex",
   "users": {"Alex": {"reminders": ["08:00", "20:00"], "home_angle": 141, "hit_angles": [140, 142, 141]}}}
  ```
- **Each session folder gets a `meta.json`** written at session start:
  `{"user": "Alex", "arm": true, "started": <unix time>, "demo": false}`.
  - `arm` is whether a `--serial` port was given, so sessions with and without the arm can be
    compared.
  - Old sessions without `meta.json` are listed as "Unassigned" and left out of the charts.
- **Two new fields on each logged drop** (`TrialResult`):
  - `eye`: `"eye_l"` or `"eye_r"`, the nearest eye
  - `arm_angle`: the angle last sent to the servo when the drop landed

### Rig changes (`app.py`, `face_mode.py`, `aim.py`)

- **Who is using it.** `app.py --user NAME` sets the user. Without it, `app.py` uses
  `profiles.json`'s `active` (set from the phone's picker). Without that, it uses "Guest".
  `app.py` prints the user at startup.
- **Home angle.** `AimController` takes the person's home angle in place of `arm_center` for both
  parking and the on-target position. Corrections then happen around their home. Today, on target
  always means back to 132.
- **Learning.**
  - After each scored HIT in face mode, record `arm_angle` in that user's `hit_angles` (keep the
    last 5).
  - Set `home_angle` to the median, clamped to `arm_min`–`arm_max`.
  - Misses and calibration drops don't count.
  - With no hits yet, the home is `arm_center`.
- **One home for both eyes.** Both eyes sit at nearly the same height and the arm only moves up and
  down, so one number per person is enough. It also stops the arm jumping when the aim crosses
  between eyes. Per-eye hit rates still appear in the tracker.

### Web app (`web.py`, `history.py`, `templates/`)

- **`history.py`** has pure functions, tested without Flask:
  - `load_sessions(root)` reads every session folder (`meta.json`, `trials.jsonl`,
    `summary.json`) into plain records.
  - `user_stats(sessions, user)` gives the per-session series and the first-vs-recent comparison
    (the first 3 sessions vs the last 3, or halves when there are fewer than 6).
  - `reminder_status(profile, sessions, day, now)` marks each reminder time as one of:
    - `taken`: a session by that user with at least one scored drop, starting between 30 minutes
      before and 2 hours after the reminder
    - `missed`: 2 hours have passed with no such session
    - `upcoming`
- **`web.py`** (Flask):
  - runs with `.venv/bin/python web.py`
  - serves on port 8000 on all interfaces, and prints the laptop's address for the phone
- **Pages, mobile-first:**
  ```
  /            Who's using it?   [Alex] [Sam] [Demo]   [+ Add person]
  /u/Alex      Alex                          [Use the rig as Alex]
               Hit rate  ▁▃▄▆▇  62% → 85%    Misses/session  5 → 1
               Avg distance from target  0.9 → 0.4 iris
               Left eye 80%   Right eye 88%   Arm home 141°
               Sessions: 29 Nov 20:05  8/10 hits  arm on ...
  /u/Alex/reminders   08:00 [x]  20:00 [x]  [+ add time]
  /family      Alex   last drop 20:07   08:00 taken  20:00 taken   85%
               Sam    last drop yesterday  08:00 MISSED               60%
  ```
  - "Use the rig as Alex" sets `active` in `profiles.json`. The next `app.py` start picks it up.
  - Sessions with `arm: false` are shown greyed. When there are both kinds, the page shows "with
    arm: X% / without: Y%".
- **Reminders.**
  - A background thread in `web.py` checks once a minute and speaks with the existing `Speaker`.
  - Each reminder speaks once per day, and only if that dose isn't already taken.
  - Reminders only work while `web.py` is running on the laptop. The pitch says the final product
    has a speaker built in.
- **Charts.** Chart.js from a CDN, at a pinned version.

### Demo data

`seed_demo.py` writes about 8 sessions under the user "Demo", with `"demo": true` in `meta.json`.
The hit rate rises from about 40% to about 85%, and the early sessions have no arm. Every page that
shows a demo profile has a "demo data" badge. Real sessions recorded with friends tomorrow show
without the badge.

## Constraints

- Python and the existing `.venv`. Flask is the only new dependency.
- `profiles.json` and `sessions/` stay git-ignored. Health data stays on the laptop.
- Open on the home Wi-Fi with no password. That's acceptable for the demo, and the doc says so.
- The existing 81 tests stay green. New logic gets tests:
  - stats
  - reminder status
  - home-angle learning
  - controller centring on the home angle
  - a Flask test-client smoke test of each page

## Calls I made (check these)

1. **No passwords.** Picking a profile is enough.
2. **No remote start of the rig from the phone.** The phone sets who's next, and the laptop starts
   `app.py`. A phone start button is a possible stretch goal.
3. **One remembered arm angle per person.** Not one per eye.
4. **A reminder counts as "taken"** if a session with a scored drop starts between 30 minutes
   before and 2 hours after it.
5. **"Before vs after" compares the first 3 sessions with the last 3,** plus with-arm vs
   without-arm when both exist.

## Left to the builder

Page styling, exact chart look, form layout, and how the laptop's address is found and printed.
