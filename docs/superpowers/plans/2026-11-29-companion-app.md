# Companion Web App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A phone-friendly local web app with profiles, a per-person progress tracker, a remembered arm home angle, spoken dose reminders and a family view, fed by the session logs the rig already writes.

**Architecture:** The rig (`app.py`) tags each session with a user (`meta.json`). It logs `eye` and `arm_angle` per drop, and learns a per-user arm home angle into `profiles.json`. A separate Flask server (`web.py`) reads `sessions/` and `profiles.json` through pure functions in `history.py` and `profiles.py`, renders Jinja pages, and runs a reminder thread that speaks through the existing `Speaker`.

**Tech Stack:** Python 3 (existing `.venv`), Flask, Jinja templates, Chart.js 4.4.1 from jsDelivr, pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-companion-app-design.md`

## Global Constraints

- Flask is the only new dependency (add `flask>=3.0` to `requirements.txt`).
- `profiles.json` and `sessions/` are git-ignored, and their contents stay on the laptop.
- If `profiles.json` is missing or unreadable, `app.py` runs exactly as today (user "Guest", home = `arm_center`).
- Sample data is only under user "Demo" with `"demo": true`, and every page that shows it has a "demo data" badge.
- All 81 existing tests stay green. Run `.venv/bin/python -m pytest -q`.
- The reminder phrase is exactly `"{name}, it's time for your eye drops."`
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never stage `zones.json`, `aim.json`, `sessions/`, `models/` or `profiles.json`.

## Review Focus

1. Old or broken session folders (no `meta.json`, empty `trials.jsonl`, no `summary.json` after a crash) must load as "Unassigned" without crashing any page. Covered in Task 4.
2. A `profiles.json` that is corrupt, half-written, or missing keys must fall back to defaults in both `app.py` and `web.py`. Covered in Task 1.
3. `app.py` and `web.py` both write `profiles.json`. Each write must re-read the file first so neither overwrites the other's change, and must go through a temp file and rename. Covered in Task 1.
4. A reminder must be spoken once per day. It must not be spoken if the dose was already taken, or if the server starts more than 10 minutes after the reminder time. Covered in Task 5.
5. Names with spaces, or names that are unsafe (slashes, HTML), must round-trip through URLs, or be rejected without breaking any page. Covered in Task 5.

---

### Task 1: Profiles store and home-angle learning

**Files:**
- Create: `profiles.py`
- Test: `tests/test_profiles.py`
- Modify: `.gitignore` (add `profiles.json`)

**Interfaces:**
- Produces:
  - `load_profiles(path="profiles.json") -> dict`. Always returns `{"active": str|None, "users": {name: {"reminders": [str], "home_angle": int|None, "hit_angles": [int]}}}`, with missing keys filled in.
  - `save_profiles(p, path)`. Atomic: writes a temp file, then `os.replace`.
  - `valid_name(name) -> bool`. 1–30 characters; letters, digits, space, `-`, `'`; not just spaces.
  - `add_user(path, name) -> dict`.
  - `set_active(path, name) -> dict`.
  - `set_reminders(path, name, times) -> dict`.
  - `record_hit_angle(path, name, angle, lo, hi, keep=5) -> int|None`. Re-reads the file, appends, keeps the last `keep` angles, sets `home_angle` = median (rounded int, clamped to lo..hi), saves, and returns the new home.
  - `home_angle(p, name) -> int|None`.

  Each mutator reloads the file, applies its change, saves and returns the new dict. `add_user` and `set_active` create the user if missing. `set_reminders` keeps only valid `HH:MM` strings, sorted and with duplicates removed.

- [ ] **Step 1: Write the failing tests** in `tests/test_profiles.py` (use `tmp_path`):
  - `test_missing_file_gives_empty_defaults`: `load_profiles(missing) == {"active": None, "users": {}}`.
  - `test_corrupt_file_gives_defaults`: write `"{not json"` and get the same defaults. Write `{"users": {"A": {}}}` and get `users["A"] == {"reminders": [], "home_angle": None, "hit_angles": []}`.
  - `test_add_user_and_set_active_round_trip`: `add_user(p, "Alex")` then `set_active(p, "Sam")` gives `load_profiles(p)["active"] == "Sam"` with both users present.
  - `test_home_angle_is_median_of_last_five_hits`: record 120, 150, 140, 141, 139, 142 (lo=65, hi=180). The returned home after the last call is 141 and `hit_angles == [150, 140, 141, 139, 142]`.
  - `test_home_angle_clamped`: record 200 with hi=180 and get 180.
  - `test_record_does_not_lose_concurrent_change`: `add_user(p, "Alex")`, then `set_active(p, "Sam")` (a second writer), then `record_hit_angle(p, "Alex", 130, 65, 180)` leaves `active == "Sam"`.
  - `test_set_reminders_validates`: `set_reminders(p, "Alex", ["20:00", "8:00", "08:00", "25:00", "x"])` stores `["08:00", "20:00"]` (`"8:00"` is invalid: two-digit hours only).
  - `test_valid_name`: "Alex", "Mary-Jane O'Neil" are valid. "", "   ", "a/b", "<b>", 31×"a" are not.

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `.venv/bin/python -m pytest tests/test_profiles.py -q`
  Expected: FAIL, `ModuleNotFoundError: No module named 'profiles'`.

- [ ] **Step 3: Implement `profiles.py`** with the signatures above. Times match `^([01]\d|2[0-3]):[0-5]\d$`. Names match `^[A-Za-z0-9 '\-]{1,30}$`, after stripping, and must not be empty.

- [ ] **Step 4: Run the tests to verify they pass**
  Run: `.venv/bin/python -m pytest tests/test_profiles.py -q`
  Expected: 8 passed.

- [ ] **Step 5: Commit**
  ```bash
  git add profiles.py tests/test_profiles.py .gitignore
  git commit -m "feat: profiles store with per-user arm home angle"
  ```

### Task 2: Arm centres on the person's home angle, and drops log eye and arm angle

**Files:**
- Modify: `aim.py` (`AimController`)
- Modify: `face_mode.py` (`FaceMode.__init__`, `_on_result`)
- Modify: `vision.py` (`TrialResult`)
- Test: `tests/test_aim.py`, `tests/test_face_mode.py`

**Interfaces:**
- Produces:
  - `AimController(settings, home=None)`. `self.home` is `int(clamp(home, arm_min, arm_max))`, or `settings["arm_center"]` when home is None. `park()` and `target_for()` use `self.home` in place of `arm_center`.
  - `FaceMode(settings, tracker, send, say, home=None)` passes `home` through to the controller.
  - `TrialResult` gains `eye: str = None` (`"eye_l"`/`"eye_r"`) and `arm_angle: int = None`.
  - In face mode, `_on_result` sets `r.eye = ("eye_l", "eye_r")[e.eye]` and `r.arm_angle = self.ctrl.last_sent` for scored drops.

- [ ] **Step 1: Write the failing tests:**
  - In `tests/test_aim.py`:
    - `test_park_and_on_target_use_home`: `c = AimController(S, home=140)` gives `c.park() == 140`. Feeding 2 s of `up=0.0` plus one more sends nothing (already at home). After 2 s of `up=2.0`, the angle is `round(140 + 15*(2.0-0.5))`.
    - `test_home_clamped_and_default`: `AimController(S, home=500).home == S["arm_max"]` and `AimController(S).home == S["arm_center"]`.
  - In `tests/test_face_mode.py`: `test_scored_drop_logs_eye_and_arm_angle`. Build it like the existing scored-hit test in that file, with `home=120`. The result has `r.eye == r.zone == "eye_l"` (the hit lands in the left-eye zone) and `r.arm_angle == 120`.

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `.venv/bin/python -m pytest tests/test_aim.py tests/test_face_mode.py -q`
  Expected: the 3 new tests FAIL (unexpected keyword `home`).

- [ ] **Step 3: Implement** the interface above. If `test_scored_drop_logs_eye_and_arm_angle` shows that `e.eye` index 0 maps to `eye_r`, swap the tuple and add a ledger ruling.

- [ ] **Step 4: Run the full suite**
  Run: `.venv/bin/python -m pytest -q`
  Expected: all pass (81 + 3).

- [ ] **Step 5: Commit**
  ```bash
  git add aim.py face_mode.py vision.py tests/test_aim.py tests/test_face_mode.py
  git commit -m "feat: arm centres on a per-person home angle; drops log eye and arm angle"
  ```

### Task 3: The rig knows who is using it

**Files:**
- Modify: `app.py` (`Session`, `App.__init__`, `App.handle_result`, `main`)
- Test: `tests/test_app_face_smoke.py`

**Interfaces:**
- Consumes:
  - from Task 1: `load_profiles`, `add_user`, `record_hit_angle`, `home_angle`
  - from Task 2: `FaceMode(..., home=)`, `r.arm_angle`
- Produces:
  - `Session(root="sessions", meta=None)` writes `meta.json` = `meta` at creation.
  - `meta` = `{"user": str, "arm": bool(args.serial), "started": time.time(), "demo": False}`.
  - New flags: `--user NAME` and `--profiles PATH` (default `profiles.json`).
  - User resolution: `args.user`, else `profiles["active"]`, else `"Guest"`.
  - The user is added to profiles if missing (a name that fails `valid_name` falls back to `"Guest"`, with a printed warning).
  - Prints `[user] <name> (arm home <angle>)` at startup.
  - In face mode, `handle_result` calls `record_hit_angle(args.profiles, user, r.arm_angle, arm_min, arm_max)` when `r.outcome == "hit" and r.arm_angle is not None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_app_face_smoke.py`:
  - `test_session_tagged_with_user_and_home_learned`. Same video as `test_face_mode_session`, run with `--user Alex`:
    - `meta.json` has `user == "Alex"` and `arm is False`
    - the result line has `eye == "eye_l"` and `arm_angle == 90`
    - `load_profiles("profiles.json")["users"]["Alex"]["hit_angles"] == [90]`
  - `test_active_profile_used_and_home_parks_arm`. Pre-write `profiles.json` with `{"active": "Sam", "users": {"Sam": {"home_angle": 120}}}` and run without `--user`. `meta.json` has `user == "Sam"` and `FakeLink.sent[0] == "ARM 120"`.
  - The existing `test_face_mode_session` still passes. It has no profiles file, so the user is Guest and the arm parks at 90.

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `.venv/bin/python -m pytest tests/test_app_face_smoke.py -q`
  Expected: the 2 new tests FAIL (`unrecognized arguments: --user`, or no `meta.json`).

- [ ] **Step 3: Implement** in `app.py` as described in Interfaces.

- [ ] **Step 4: Run the full suite**
  Run: `.venv/bin/python -m pytest -q`
  Expected: all pass.

- [ ] **Step 5: Commit**
  ```bash
  git add app.py tests/test_app_face_smoke.py
  git commit -m "feat: sessions tagged with the user; arm home learned from hits"
  ```

### Task 4: Progress stats and reminder status (`history.py`)

**Files:**
- Create: `history.py`
- Test: `tests/test_history.py`

**Interfaces:**
- Produces:
  - `load_sessions(root="sessions") -> list[dict]`, sorted by `started`. Each item is `{"dir", "user", "arm", "started", "demo", "trials"}`.
    - `trials` holds only `event == "result"` lines.
    - Without `meta.json`: `user="Unassigned"`, `arm=None`, `demo=False`, and `started` parsed from a folder name `YYYYmmdd_HHMMSS`, else the folder's mtime.
    - Unreadable lines are skipped.
  - `session_stats(sess) -> dict`: `{"started", "n", "hits", "misses", "hit_rate", "avg_dist", "arm", "demo"}`.
    - `hit_rate` is None when n == 0.
    - `avg_dist` is the mean of `hypot(err_up, err_side)` over trials that have both, rounded to 2 places, or None.
  - `user_stats(sessions, user) -> dict`: `{"sessions", "first", "recent", "eyes", "with_arm", "without_arm", "last_drop", "home_angle", "demo"}`.
    - `sessions`: `session_stats` for that user's sessions with n ≥ 1.
    - `first` and `recent`: `{"hit_rate", "misses_per_session", "avg_dist"}` over the first and last k sessions, where k = 3 if there are 6 or more sessions, else count//2. Both are None when there are fewer than 2 sessions.
    - `eyes`: `{"eye_l": rate|None, "eye_r": rate|None}` over trials with `eye`.
    - `with_arm` and `without_arm`: pooled hit rate, or None.
    - `last_drop`: the max trial `t`, or None.
    - `home_angle` is left None here; `web.py` fills it in from profiles.
  - `reminder_status(times, sessions, user, day, now) -> list[tuple[str, str]]`. `day` is a `datetime.date`, and times are local `HH:MM`. Status, checked in this order:
    1. `"taken"` if any of the user's sessions with n ≥ 1 has `started` in [T−30 min, T+2 h]
    2. `"missed"` if now > T+2 h
    3. `"due"` if now ≥ T
    4. otherwise `"upcoming"`

- [ ] **Step 1: Write the failing tests** in `tests/test_history.py`, using a `make_session(root, name, meta, trials)` helper that writes the folder:
  - `test_load_handles_legacy_and_broken_folders`. Three folders, all load:
    - one with no `meta.json` (named `20261128_153539`, empty `trials.jsonl`)
    - one with a garbage line
    - one valid
    The legacy folder has `user == "Unassigned"` and `started == datetime(2026,11,28,15,35,39).timestamp()`.
  - `test_session_stats_counts_and_distance`: 3 results (hit with err 0.3/0.4, miss with 3/4, miss with no err) give `n=3, hits=1, misses=2, hit_rate=0.33, avg_dist=2.75`.
  - `test_user_stats_first_vs_recent`. Six Alex sessions with hit rates 0.2, 0.2, 0.4, 0.6, 0.8, 1.0 (5 trials each), plus one Sam session:
    - `first["hit_rate"] == 0.27` and `recent["hit_rate"] == 0.8`
    - `first["misses_per_session"] == 3.67`
    - `len(sessions) == 6`
    - Sam's trials are not counted
  - `test_user_stats_too_few_sessions`: 1 session gives `first is None and recent is None`.
  - `test_arm_and_eye_split`: arm sessions at 1.0 and non-arm at 0.0 give `with_arm == 1.0` and `without_arm == 0.0`. Per-eye rates are computed from `eye`.
  - `test_reminder_status`, for day 2026-11-29 and reminders `["08:00", "13:00", "20:00"]`, one Alex session (n ≥ 1) started at 08:20, now = 15:30:
    - 08:00 `taken`
    - 13:00 `missed` (past 15:00)
    - 20:00 `upcoming`
    Also, a session with n == 0 at 08:20 does not count as taken, and now = 13:10 gives 13:00 `due`.

- [ ] **Step 2: Run the tests to verify they fail**
  Run: `.venv/bin/python -m pytest tests/test_history.py -q`
  Expected: FAIL, `No module named 'history'`.

- [ ] **Step 3: Implement `history.py`** with the signatures above. Round rates to 2 places.

- [ ] **Step 4: Run the tests to verify they pass**
  Run: `.venv/bin/python -m pytest tests/test_history.py -q`
  Expected: 6 passed.

- [ ] **Step 5: Commit**
  ```bash
  git add history.py tests/test_history.py
  git commit -m "feat: per-user progress stats and reminder status from session logs"
  ```

### Task 5: Web app, pages and spoken reminders (`web.py`)

**Files:**
- Create: `web.py`, `templates/base.html`, `templates/home.html`, `templates/user.html`, `templates/reminders.html`, `templates/family.html`
- Modify: `requirements.txt` (add `flask>=3.0`)
- Test: `tests/test_web.py`

**Interfaces:**
- Consumes:
  - from Task 1: `load_profiles`, `add_user`, `set_active`, `set_reminders`, `valid_name`
  - from Task 4: `load_sessions`, `user_stats`, `reminder_status`
- Produces:
  - `create_app(sessions_root="sessions", profiles_path="profiles.json") -> flask.Flask`, with routes:
    - `GET /`: profile picker, plus an add-person form that POSTs to `/users`
    - `POST /users`: adds a valid name, then redirects to `/u/<name>`; an invalid name gets a 400 with a message
    - `GET /u/<name>`: dashboard; 404 if the name is not in profiles
    - `POST /u/<name>/use`: sets active, then redirects back with "Next rig session: <name>"
    - `GET|POST /u/<name>/reminders`: the POST takes form fields `times` (list) or `add` and `remove`
    - `GET /family`
  - `check_reminders(profiles, sessions, now, spoken, say) -> list[str]`, a pure function:
    - speaks each `(user, date, time)` that is `due` and within 10 minutes of T and not in `spoken`
    - adds those to `spoken`
    - returns the spoken lines
  - `ReminderThread(sessions_root, profiles_path, say, interval=30)` is a daemon thread that reloads both files each tick.
  - `main()`: `create_app()`, starts `ReminderThread` with `Speaker().say`, prints `Open http://<lan-ip>:8000 on your phone`, and runs `app.run(host="0.0.0.0", port=8000)`.
- Pages:
  - mobile viewport, system font stack, large tap targets
  - the dashboard shows:
    - Chart.js line of hit rate per session (`https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js`), with non-arm sessions as hollow points
    - a bar chart of misses per session
    - first → recent numbers, per-eye rates, with/without arm, arm home angle, and a sessions list
  - "demo data" badge whenever `user_stats(...)["demo"]` is true
  - Jinja autoescape stays on, and links use `url_for`

- [ ] **Step 1: Install Flask**
  Run: `.venv/bin/pip install "flask>=3.0"` and add `flask>=3.0` to `requirements.txt`.
  Expected: `import flask` works.

- [ ] **Step 2: Write the failing tests** in `tests/test_web.py`, with a fixture building `create_app(tmp sessions, tmp profiles)` and its `test_client()`:
  - `test_pages_render_with_no_data`: `/` and `/family` return 200 with empty dirs.
  - `test_add_user_and_dashboard`:
    - POST `/users` with `name="Mary Jane"` redirects to `/u/Mary%20Jane`
    - GET of that URL is 200 and contains "Mary Jane"
    - POST `name="<b>x"` returns 400
    - GET `/u/Nobody` returns 404
  - `test_use_sets_active`: POST `/u/Alex/use` gives `load_profiles(p)["active"] == "Alex"`.
  - `test_reminders_add_remove`: POST `add=08:00`, then `add=20:00`, then `remove=08:00` stores `["20:00"]`. The page shows "20:00".
  - `test_dashboard_shows_stats_and_demo_badge`: a demo session for "Demo" with 2 hits out of 4 gives a page containing "demo data" and "50%".
  - `test_family_shows_taken_and_missed`: Alex has reminders and one session; `/family` contains "taken" and "missed".
  - `test_check_reminders_once_and_not_stale`, with `say` collecting lines and Alex reminders `["08:00"]`:
    - now = 08:00:30 speaks `"Alex, it's time for your eye drops."` once, and a second call with the same `spoken` set speaks nothing
    - now = 08:15 with a fresh set speaks nothing (stale)
    - a session that already took the dose (started 07:50) speaks nothing at 08:00:30

- [ ] **Step 3: Run the tests to verify they fail**
  Run: `.venv/bin/python -m pytest tests/test_web.py -q`
  Expected: FAIL, `No module named 'web'`.

- [ ] **Step 4: Implement `web.py` and the templates.** Find the LAN IP with `socket.socket(AF_INET, SOCK_DGRAM).connect(("10.255.255.255", 1))` (sends nothing); fall back to `127.0.0.1`.

- [ ] **Step 5: Run the full suite**
  Run: `.venv/bin/python -m pytest -q`
  Expected: all pass.

- [ ] **Step 6: Manual check.** Run `.venv/bin/python web.py` and open `http://127.0.0.1:8000`. Pages render and charts draw. Stop the server.

- [ ] **Step 7: Commit**
  ```bash
  git add web.py templates requirements.txt tests/test_web.py
  git commit -m "feat: companion web app - profiles, progress, reminders, family view"
  ```

### Task 6: Demo data and docs

**Files:**
- Create: `seed_demo.py`
- Modify: `README.md` (a "Companion web app" section), `docs/2026-11-28-arm-rest-and-camera-notes.md` (one line under next steps)
- Test: `tests/test_seed_demo.py`

**Interfaces:**
- Consumes:
  - from Task 1: `add_user`, `set_reminders`
  - from Task 4: `load_sessions`, `user_stats`
- Produces: `seed(sessions_root="sessions", profiles_path="profiles.json", now=None)`.
  - First it deletes only the `sessions/demo_*` folders whose `meta.json` has `"demo": true`.
  - It writes 8 sessions named `demo_<YYYYmmdd_HHMMSS>`, one per day ending yesterday, each at 20:05 local time.
    - each has `meta {"user": "Demo", "arm": i >= 3, "demo": true}` and 10 trials
    - the hit counts are `[4, 4, 5, 6, 7, 8, 8, 9]`
    - `err_up`/`err_side` are drawn with `random.Random(7)`, shrinking over the sessions
    - `eye` alternates
  - It adds user "Demo" with reminders `["08:00", "20:00"]`.
  - `main()` calls `seed()` and prints what it wrote.

- [ ] **Step 1: Write the failing test** `test_seed_is_labelled_and_rerunnable` in `tests/test_seed_demo.py`. Seed twice into tmp dirs:
  - there are exactly 8 Demo sessions
  - `user_stats(...)["demo"] is True`
  - `first["hit_rate"] < recent["hit_rate"]`
  - `without_arm < with_arm`
  - a non-demo folder in the same root is untouched

- [ ] **Step 2: Run the test to verify it fails**
  Run: `.venv/bin/python -m pytest tests/test_seed_demo.py -q`
  Expected: FAIL, `No module named 'seed_demo'`.

- [ ] **Step 3: Implement `seed_demo.py`, then write the docs.**
  - README section:
    - `web.py` run command
    - opening it on the phone (same Wi-Fi)
    - `--user`
    - `seed_demo.py` and the "demo data" badge
    - reminders only while `web.py` runs
    - no password, so home Wi-Fi only
  - Notes doc: one line under next steps.

- [ ] **Step 4: Run the full suite**
  Run: `.venv/bin/python -m pytest -q`
  Expected: all pass.

- [ ] **Step 5: Commit**
  ```bash
  git add seed_demo.py tests/test_seed_demo.py README.md docs/2026-11-28-arm-rest-and-camera-notes.md
  git commit -m "feat: labelled demo data for the companion app; docs"
  ```
