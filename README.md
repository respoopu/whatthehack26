# DropCoach: eye-drop landing detector (prototype)

A camera watches a cardboard eye plate. You give a dyed drop; the app finds where
it landed, says **HIT** (lower-lid pocket), **NEAR MISS** (on the eye, not in the
pocket) or **MISS**, speaks a coaching hint, lights the ESP32 LEDs, and swings
the guide ring in after repeated misses and back out after repeated hits.

No trained model: colour + "what changed since the before picture". Fast,
explainable, and needs no training data.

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
- **Dye: strong blue food colouring.** Print the iris brown or grey, never blue.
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

## Run order

1. **Find your camera index.** `python app.py --camera 0` (then 1, 2...). On a
   Mac with an iPhone nearby, Continuity Camera often shows up as 1 or 2.
2. **Tune the dye colour** with a few drops on a spare target:
   `python tune_color.py --camera 1` → click a drop, adjust sliders until only
   drops are white in the mask, press **S**. Saves to `settings.json`.
3. **Draw zones.** First run of `app.py` with no `zones.json` opens the editor
   on the live camera, so you can frame the plate and let focus settle first.
   Click around: (1) the whole plate, (2) the eye surface, (3) the lower-lid
   pocket. Enter after each (3+ points per zone). **F** freezes the picture if
   you'd rather click on a still. Press **Z** any time to redraw (e.g. after a bump).
4. **Run trials:** `python app.py --camera 1 --serial /dev/cu.usbserial-XXXX`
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
- `trials.jsonl`: one line per result (outcome, zone, drop position, number of
  drops, errors, hint, whether the guide was in).
- `trial_NNN.png`: annotated snapshot of each result (great for the pitch deck).
- `summary.json`: hit rate overall, first vs second half, with vs without the
  guide, error counts, guide in/out events and an **aid recommendation**.

Error types logged: `landed_on_eye_not_pocket`, `missed_eye`, `off_plate`,
`multiple_drops`.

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
- Moving the plate or camera after drawing zones breaks them; press **Z**.
  (If this becomes a problem, add four ArUco markers; nothing here needs rewriting.)
- Tip-too-close and bottle-angle errors need bottle tracking (phase 2).

## Files

| File | What |
|---|---|
| `app.py` | Live app: camera, overlay, keys, serial, voice, logging |
| `vision.py` | Drop detection + trial state machine (no GUI, testable) |
| `zones.py` | Polygon zones, click-to-draw editor, coaching hints |
| `coach.py` | Guide in/out logic, spoken feedback, session summary + aid recommendation |
| `hardware.py` | ESP32 serial link, text-to-speech |
| `tune_color.py` | Dye colour tuner |
| `list_cameras.py` | Shows which camera number is which |
| `camera.py` | Opens camera / phone URL / video file (DirectShow on Windows) |
| `setup_windows.bat`, `run.bat` | Windows setup and launcher |
| `settings.py` | Defaults (override in `settings.json`) |
| `firmware/dropcoach_esp32/` | ESP32 sketch |
| `tests/` | Synthetic-scene tests |
