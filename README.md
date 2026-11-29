# DropCoach: eye-drop aim and landing detector (prototype)

**Face mode (default).** A phone is fixed to the eye-drop bottle and held over a
**printed photo of a face**. The app finds the eyes (MediaPipe face landmarks),
works out where a drop would land right now, and:

- moves the arm-rest servo to correct the **up/down** aim (towards forehead/chin),
- says "move a little left/right" for sideways error,
- after a squeeze, finds the black drop on the print and says **HIT** (anywhere in
  an eye) or **MISS**, with a hint, and lights the ESP32 LEDs.

**Manual mode (`--manual-zones`).** The original setup: a fixed camera over a
paper/cardboard eye with click-drawn zones (pocket = HIT, eye = NEAR, plate = MISS)
and the guide ring that swings in after repeated misses.

Landing detection has no trained model: colour + "what changed since the before
picture". The drop is never tracked in mid-air.

## Setup (once)

**Mac / Linux**

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
mkdir -p models && curl -L -o models/face_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

The face model (`models/face_landmarker.task`, ~4 MB) is needed for face mode and
isn't in the repo. If you already had `opencv-python` installed, uninstall it first
(`pip uninstall opencv-python`): MediaPipe uses `opencv-contrib-python`, and both
can't be installed at once.

**Windows**

1. Install Python 3.12 from python.org. On the installer's first screen tick
   **"Add python.exe to PATH"**. (Avoid the Microsoft Store version.)
2. Unzip the project (right-click → Extract All; don't run it from inside the zip).
3. Double-click `setup_windows.bat`. It creates `.venv`, installs packages and
   runs the self-tests.
4. Run anything with `run.bat` from a terminal in the project folder:
   `run list_cameras.py`, `run tune_color.py --camera 1`,
   `run app.py --camera 1 --serial COM3`.

Windows notes:
- **Serial port** is `COM3`, `COM4`... Find it in Device Manager → Ports (COM & LPT)
  after plugging in the ESP32. If no port appears, install the USB driver for the
  chip next to the board's USB socket: CP210x (Silicon Labs) or CH340 (WCH).
- **Close Arduino IDE's Serial Monitor** before starting the app. On Windows only
  one program can hold a COM port ("Access is denied" / "PermissionError").
- **Camera permission:** Settings → Privacy & security → Camera → turn on
  "Let desktop apps access your camera".
- **Phone as camera:** no Continuity Camera on Windows. Use the DroidCam URL
  method below (works for Android and iPhone), or install the DroidCam Windows
  client, which makes the phone a normal camera number.
- Voice feedback uses Windows' built-in voice; the first line can take a second.

`list_cameras.py` (any OS) saves a snapshot from each camera number so you can
see which one is the phone.

ESP32: open `firmware/dropcoach_esp32/dropcoach_esp32.ino` in Arduino IDE, board
**ESP32 Dev Module**, install the **ESP32Servo** library, upload. On boot the
green, yellow and blue LEDs flash once each. Test in Serial Monitor (115200,
"Newline"): type `GUIDE IN`, `RESULT HIT`, `RESULT MISS`.

## Physical setup (this matters more than the code)

- **Plate flat, face up.** A tilted plate makes drops roll.
- **Drop surface: laminated or glossy paper**, not bare cardboard (it soaks up
  dye and warps). Cardboard is fine as the frame underneath.
- **Camera at 30-45 degrees from the side**, on a fixed stand, so the hand and
  bottle don't hide the plate from above. Tape the stand and the plate down.
- **Soft, even light from one side**, no direct lamp glare on the wet surface.
- **Dye: black food colouring.** Only new dark spots count, so dark eyes, hair
  and clothes on the print are fine. A drop that lands right on a black pupil
  barely changes the picture and can be missed; print the eyes with a lighter
  brown iris and keep dark objects (caps, sleeves, shadows) off the target.
- **Lock exposure/white balance** if your camera app allows it (DroidCam, iPhone
  Continuity Camera). Auto-exposure changes after the "before" picture cause
  false changes.

## Using a phone as the camera

**iPhone + Mac (Continuity Camera, nothing to install).** Same Apple ID, Wi-Fi and
Bluetooth on, iPhone in landscape, locked, on a stand. It appears as an extra
camera index (try `--camera 1`, then 2). Open Control Center on the Mac while
the app runs and **turn off Center Stage, Portrait and Studio Light**: Center
Stage moves the framing and breaks the zones.

**Any phone over Wi-Fi (DroidCam app, Android or iPhone).** Start the app on the
phone; it shows an IP and port. No computer client needed, pass the URL:

```bash
python app.py --camera http://192.168.1.23:4747/video/force/1280x720
```

Only one program can hold the stream; `force` takes it over (e.g. from the tuner).
If you only get 640x480, lower `min_blob_area` to ~15 and redraw zones.

If the laptop can't reach the phone (venue Wi-Fi often blocks device-to-device
traffic), turn on the phone's hotspot and join the laptop to it.

macOS asks for camera permission for Terminal/VS Code the first time
(System Settings → Privacy & Security → Camera). Restart the terminal after allowing.

Live sources auto-retry for ~10 s if frames drop, so a Wi-Fi hiccup won't end the session.

## Run order (face mode)

1. **Rig:** fix the bottle to the phone so the nozzle sits at an **edge** of the
   picture, not over the face (if it shows, cut that edge off with `image_trim`
   in `settings.json`, e.g. `[0, 120, 0, 0]` trims 120 px off the bottom).
2. **Print** a life-size face photo with **light-brown or grey irises** (brown/dark eyes) and
   lay it flat, face up. Glossy or laminated paper wipes clean.
   Keep the face roughly upright in the phone's picture, and hold the rig still
   after squeezing until the result (calibration uses where the drop is then).
3. **Start:** `python app.py --camera 1 --serial /dev/cu.usbserial-XXXX`. Hold the
   rig 15-30 cm above the print so the whole face is in view. Eye and face
   outlines follow the print; the crosshair is where a drop would land.
4. **Calibrate once:** press **C**, then **SPACE**, hold steady until "Ready",
   give one black drop. The crosshair now sits where drops land (saved to
   `aim.json`). Redo it if you re-mount the bottle.
5. **Aim:** move the rig over the print. The arm servo follows up/down error and
   centres when the crosshair is on an eye; sideways error is spoken.
6. **Trials:** **SPACE**, hold steady until "Ready", give ONE drop, keep holding
   until the result. Wipe the print, SPACE again. **R** retakes the before
   picture, **D** shows debug masks, **Q** quits and writes the summary.

If the arm moves the wrong way set `arm_invert`; if left/right is spoken the
wrong way round set `side_invert`; tune `arm_gain` if it moves too far or not far enough, and `arm_update_s` (default: one move every 2 s) if it feels too twitchy or too slow. The arm aims at the lower half of the eye (`aim_target_down`, 0.25 iris widths below the iris centre); a drop anywhere in the eye still counts as a hit.

## Run order (manual mode, `--manual-zones`)

1. **Find your camera index.** `python app.py --camera 0 --manual-zones` (then 1, 2...). On a
   Mac with an iPhone nearby, Continuity Camera often shows up as 1 or 2.
2. **Tune the dye colour** with a few drops on a spare target:
   `python tune_color.py --camera 1` → click a drop, adjust sliders until only
   drops are white in the mask, press **S**. Saves to `settings.json`.
3. **Draw zones.** First run of `app.py` with no `zones.json` opens the editor
   on the live camera, so you can frame the plate and let focus settle first.
   Click around: (1) the whole plate, (2) the eye surface, (3) the lower-lid
   pocket. Enter after each (3+ points per zone). **F** freezes the picture if
   you'd rather click on a still. Press **Z** any time to redraw (e.g. after a bump).
4. **Run trials:** `python app.py --camera 1 --manual-zones --serial /dev/cu.usbserial-XXXX`
   - **SPACE** or the ESP32 button: new trial. Keep hands off while it takes
     the "before" picture (a second or so), then it says "Ready".
   - Give one drop. When the hand leaves and the scene settles (~0.4 s) it judges.
   - For ~8 s after a result it still watches for a second squeeze (logged as
     `multiple_drops`). Wiping or swapping the target ends that early, so it
     won't be mistaken for an extra drop.
   - Wipe **and dry** (or swap) the target, then SPACE for the next trial. A
     wet film left behind changes as it dries and can block the next judgement.
   - **M** if the drop missed the plate entirely (the camera can't see that).
   - **D** shows the debug masks (what changed / what looks like dye).
   - **G** toggles the guide by hand. **R** retakes the "before" picture.
   - **Q** quits and writes the session summary.

Find the serial port: `ls /dev/cu.*` on Mac. Without `--serial` the app still
runs and just prints what it would send.

## What gets logged

`sessions/<timestamp>/`:
- `meta.json`: who used the rig (`--user`, or the person picked in the web app)
  and whether the arm was connected.
- `trials.jsonl`: one line per result (outcome, zone, drop position, number of
  drops, errors, hint, whether the guide was in; face mode also logs the nearest
  eye and the arm angle).
- `trial_NNN.png`: annotated snapshot of each result (great for the pitch deck).
- `summary.json`: hit rate overall, first vs second half, with vs without the
  guide, error counts, guide in/out events and an **aid recommendation**.

Error types logged: `landed_on_eye_not_pocket`, `missed_eye`, `off_plate`,
`multiple_drops`.

## Companion web app (phone)

```bash
.venv/bin/python web.py
```

It prints an address like `http://192.168.1.23:8000`; open it on a phone on the
same Wi-Fi ("Add to Home Screen" makes it look like an app).

- **Who's using it?** Pick or add a person, then **Use the rig as ...**. The next
  `app.py` start logs the session under that person (`app.py --user NAME` overrides).
- **Welcome page:** after tapping a name, big text with the next reminder and three
  big buttons (Start my eye drops, My reminders, See my progress). White with brown accents and
  the Atkinson Hyperlegible font, for people with low vision.
- **See my progress** (kept off the welcome page): hit rate and misses per session, first sessions vs recent, distance
  from the aim target, each eye, with vs without the arm rest.
- **Remembered arm position:** after each HIT the arm angle is saved; the person's
  home angle is the median of their last 5 hits. Their next session parks the arm
  there and treats it as on-target, instead of 132 for everyone. It only learns
  with the arm connected (`--serial`) and a named person; Guest always starts at 132.
- **Reminders:** daily times per person. The laptop says "<Name>, it's time for
  your eye drops." Only while `web.py` is running. A reminder counts as taken if a
  session with a scored drop starts from 30 min before to 2 h after it.
- **Live results (for the demo):** run `web.py` and `app.py` at the same time on the
  same laptop. Every page checks the newest session every 1.5 s. When the rig scores
  a drop, a big green **HIT** / red **MISS** banner (with the coaching hint) drops in
  on any page, and the progress page redraws itself. **Live** (top right, red dot
  while a session is running) is a full-screen view: the last result, the session's
  hit/miss tally, the rig's picture of the drop and a list of this session's drops.
  Demo-data sessions never show as live.
- **Family view:** everyone's last drop, today's reminders (taken / missed) and
  recent hit rate.
- **Demo data:** `.venv/bin/python seed_demo.py` adds a "Demo" profile with 8
  sessions showing improvement. It is always badged **demo data**; re-running
  replaces only the demo sessions.

Profiles live in `profiles.json` (git-ignored, next to `sessions/`). There is no
password, so use it on a home network only.

## Tuning (`settings.json`)

| Symptom | Change |
|---|---|
| Drop not detected | Re-run `tune_color.py`; lower `diff_thresh` (e.g. 20) |
| Random blobs on iris/lid line | Narrow the dye range; raise `min_blob_area` |
| Splash counted as a 2nd drop | Raise `multi_drop_ratio` (e.g. 0.5) |
| Judges while hand is still over plate | Lower `occlusion_frac` |
| Never judges (stuck on "Ready") | Press D: if "changed" is full of speckle, the camera's exposure is drifting. Lock it, or raise `diff_thresh` |
| Judges too slowly / too early | Lower / raise `settle_frames` |
| Guide too eager / too slow | `guide_deploy_after_misses`, `guide_retract_after_hits` |
| Red "Press R" bar appears | Lighting changed or something was left on the plate after the before picture. Press R |
| Second squeezes missed / logged too late | `extra_drop_window_frames` (default 240 ≈ 8 s) |

`min_blob_area` is in pixels and assumes 1280x720. Zones are stored in pixels
along with the resolution they were drawn at; if the camera resolution changes,
the app makes you redraw them.

## Testing without the rig

```bash
python -m pytest -q tests          # detector, state machine, coach, serial parsing, scripted app run
python app.py --camera recording.mp4 --headless   # replay a recorded trial, print results
```

Record a few real trials on your phone early on and replay them with
`--headless` while you tune, so you don't need to keep making drops.

**Measure your own accuracy for the pitch:** do 20-30 drops, note what you saw
by eye for each, and compare with `trials.jsonl`.

## Known limits

- Two drops landing on the same spot merge into one blob (counted as one).
- A drop that lands off the plate isn't seen; press **M**.
- Manual mode: moving the plate or camera after drawing zones breaks them; press **Z**.
  Face mode re-finds the face every frame, so the print and phone can move.
- Clear drops aren't detected: landing detection needs coloured practice liquid.
- Tip-too-close and bottle-angle errors need bottle tracking (phase 2).

## Files

| File | What |
|---|---|
| `app.py` | Live app: camera, overlay, keys, serial, voice, logging |
| `vision.py` | Drop detection + trial state machine (no GUI, testable) |
| `face.py` | MediaPipe face tracker + face geometry (eye zones, aim error, homography) |
| `face_mode.py` | Face mode: aligns frames to the face, judges drops, drives aim/servo/voice |
| `aim.py` | Servo angle from aim error, spoken left/right cues, aim calibration |
| `zones.py` | Polygon zones, click-to-draw editor, coaching hints |
| `coach.py` | Guide in/out logic, spoken feedback, session summary + aid recommendation |
| `hardware.py` | ESP32 serial link, text-to-speech |
| `web.py`, `templates/` | Companion web app: profiles, progress, reminders, family view |
| `history.py` | Progress stats and reminder status from `sessions/` |
| `profiles.py` | Household profiles and the learned arm home angle (`profiles.json`) |
| `seed_demo.py` | Labelled demo sessions for the web app |
| `tune_color.py` | Dye colour tuner |
| `list_cameras.py` | Shows which camera number is which |
| `camera.py` | Opens camera / phone URL / video file (DirectShow on Windows) |
| `setup_windows.bat`, `run.bat` | Windows setup and launcher |
| `settings.py` | Defaults (override in `settings.json`) |
| `firmware/dropcoach_esp32/` | ESP32 sketch |
| `tests/` | Synthetic-scene tests |
