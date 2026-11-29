# SteadyDrop (DropCoach): product, camera and detection notes (2026-11-28)

These are reference notes from the design discussions of 2026-11-28 and the
team's pitch PDF ("SteadyDrop — Hackathon Pitch & Competitive Differentiation").
The code repo is still called DropCoach. Updated 2026-11-29 with the hardware
bring-up, arm tuning and aim-target changes, and the companion web app (see
"2026-11-29 changes" below).

Face mode (the printed-face demo) is built on branch `face-aim-mode`; its design
is in `docs/superpowers/specs/2026-11-28-face-aim-design.md`. Items marked
**(proposal)** are suggestions that have not been agreed.

## Pitch summary (from the PDF)

- **Product:** SteadyDrop, "AI-personalised ergonomic assistance for
  independent eye-drop administration".
  - Tagline: "Personalising assistance. Preserving independence."
- **Name risk:** the University of Illinois Chicago used "Steady Drop" in 2023.
  The pitch suggests "ErgoDrop AI", subject to a name check.
- **Target users:** older adults on long-term eye drops, especially glaucoma
  patients.
  - They can still grip and squeeze the bottle but struggle to hold a
    consistent position. Causes include reduced upper-limb endurance, mild
    instability, poor coordination and unfamiliarity with the technique.
  - Out of scope: severe tremor, weak grip, severe upper-limb disability.
- **Solution:** an adjustable forearm/tricep cradle, computer vision,
  personalised audio coaching, and outcome-based adaptive learning.
  - The system compares the person's performance across comfortable support
    configurations and remembers which one works best.
  - The principle is "minimum effective assistance".
- **Defensible differentiator (narrow on purpose):**
  - Choosing the external forearm support from measured outcomes.
  - Personalised reduction of voice prompts.
  - Re-checking over repeat sessions.
  - It must beat a plain fixed armrest. That is the main comparison.
  - AI guidance, audio feedback and auto-dispensing are **not** novel: UW
    SmartDrop already does them.
- **AI loop:** Sense → Decide → Act → Verify → Update.
  - The prototype uses CV plus adaptive optimisation. It is **not** a trained
    clinical prediction model.
  - A contextual bandit or predictive model is listed as future work.
- **Learning steps:**
  - *Observe:* track a coloured marker near the bottle nozzle. Measure
    alignment and movement variability.
  - *Evaluate:* detect coloured practice liquid landing on a white target.
    Record hit/miss, landing error, comfort, and how much help was needed.
  - *Adapt:* compare these conditions, using repeated hits as the primary
    outcome:
    - no support
    - coaching only
    - fixed support
    - configurations A/B/C

    Reject any configuration that is uncomfortable. If nothing improves,
    don't force a recommendation.
  - *Learn:* save each user's profile ("Posture Memory", later an
    "Independence Passport"). Reduce non-essential prompts once performance
    holds. Restore them if it drops.
- **Voice coaching is a primary channel, not an extra.**
  - Short directional prompts when the aim stays off.
  - "Rest your forearm" when instability is seen.
  - Announce the recommended configuration between attempts.
  - Ask the user to pause and reposition when tracking is lost.
  - Compare three guidance levels: full, corrective-only and minimal.
  - Use macOS `say` with a cooldown and a direction mapping calibrated per user.
- **What the pitch's demo shows:**
  1. Baseline attempts with coloured water on a target.
  2. The bottle's path and where the stain landed.
  3. A spoken prompt, then a re-test.
  4. A comparison of support configurations.
  5. Python sends the chosen configuration to the microcontroller, and the
     miniature servo cradle moves.
  6. Real results are shown and the saved profile is reloaded.

  "The persuasive moment is the measured reason for choosing a configuration,
  not merely servo movement."
- **Results to report:**
  - hit rate
  - landing error
  - bottle instability
  - comfort
  - number of prompts
  - a repeat run of the chosen configuration

  Don't invent improvements or claim clinical effect.
- **Honest answers prepared for judges:**
  - No real-eye verification yet.
  - Doesn't remove tremor.
  - The motorised miniature is unloaded and not ready for patients.
  - A fixed support is the comparison to beat.
- **Commercial idea:** clinics or occupational therapists use the camera and
  motor system to find the right setting, then the patient takes home a
  cheaper locked passive support.

## Product concept (as discussed)

- The person rests their upper arm on a padded arm rest and holds and squeezes
  the bottle themselves. The person only adjusts their arm; the app moves the
  arm rest.
- **Hardware today:** one servo, which moves the whole tricep section.
- **Servo axis:** up and down along the face (forehead to chin).
- **Left/right error:** handled by a voice reminder, not the motor.
- **Future improvement:** full-arm control with more servos and joints. Out of
  scope for the hackathon.
- **Future camera:** an attachment that mounts the camera on the bottle, looking
  from the nozzle. Not developed yet.
- The concept picture is an AI-generated illustration, not the prototype.

## Demo setup (current decisions)

- **Target:** a **printed photo of a real human face**, so face and eye
  detection is needed. The practice eye dome is no longer in the demo.
- **Camera:** a USB webcam (Creative Live! Cam, `--camera 0` on the MacBook)
  with a **top-down view of the face**, mounted rigidly to the eye-drop bottle.
  Replaced the phone/DroidCam setup on 2026-11-29; DroidCam still works.
- **Liquid:** **black**-dyed water on the print (2026-11-29: green was too
  faint; strong blue beaded on the glossy print and looked black to the camera,
  brightness ~10-45, so detection now looks for new dark spots, V <= 60).
  Limits: a drop dead on the pupil can be missed, and any new dark object or
  shadow on the print counts as a drop. Landing
  anywhere in the eye is a HIT; anywhere else is a MISS.
- **Voice:** from the MacBook speakers (macOS `say`). Not from the ESP32.

- **The miniature arm is shown standalone,** not attached to a person.
- **Demo moment:** someone holds the camera together with the eye-drop
  bottle above the printed face. The CV works out where the bottle is aimed
  relative to the eye, and the miniature arm's servo moves to show the arm
  correction needed (up/down). Left/right is spoken.
- Camera height about 15-30 cm (a phone can't focus closer than about 8-10 cm). Frame
  the whole face so MediaPipe can find it.

## Team decisions (resolved 2026-11-28)

These override the pitch where they differ:

1. **No configuration comparison** (no A/B/C, fixed support or no-support
   conditions, no profiles). Too much work for the hackathon. The servo only
   needs to move the arm so the drop lands in the right place.
   **Updated 2026-11-29:** household profiles were added after all, for the
   companion web app (decision 9). There is still no condition comparison.
2. **A coloured sticker on the bottle is fine** (ArUco is still out).
3. **The prototype is a miniature, unloaded arm,** shown standalone. Holding the
   camera and bottle above the eye makes the arm move, to show the correction
   the user's arm would need.
4. **Microcontroller: ESP32** (as in the repo). Not Arduino. The board turned
   out to be an **ESP32-S3** (see 2026-11-29 changes).
5. **Camera setup A:** the camera is attached to the bottle and held together
   above the print. B (fixed camera plus sticker) is the fallback.
6. **No separate lower-lid result.** Landing anywhere in the eye is a HIT; the
   pocket and NEAR outcomes are dropped. **Updated 2026-11-29:** the arm now
   *aims* at the lower half of the eye (nearer the lower-lid pocket), but
   scoring is unchanged.
7. **(2026-11-29) Audio stays on the MacBook speakers.** No speaker or buzzer on
   the ESP32: every result already has a voice line, and the LEDs show it too.
8. **(2026-11-29) Calibrate once.** With the bottle fixed to the camera, one
   calibration drop is reused for all tests and the demo.
9. **(2026-11-29) Companion web app.** A phone-friendly site served from the
   laptop, with:
   - household profiles (no passwords)
   - a progress tracker
   - a remembered arm position per person
   - spoken dose reminders from the laptop
   - a family view
   Real remote access for family members (hosting, accounts) is future work.

## What exists in the code vs what the pitch needs

*Written 2026-11-28, before face mode was built. As of 2026-11-29 every item
under "Missing" except the mm landing error is built (face mode: auto zones from
MediaPipe, iris-unit aim error split along the face's axes, `ARM <angle>`
servo control, voice cooldown, aim calibration). The dye is now black (2026-11-29).*

**Exists (repo DropCoach):**

- Blue-dye landing detection. Synthetic stress test: 599/600 correct.
- Zone classification into pocket = HIT, eye = NEAR, plate = MISS. Zones are
  hand-drawn in a live editor.
- A coaching hint (too high / too low / to the side).
- Spoken feedback.
- A servo that swings in/out after repeated misses/hits.
- A per-session log and summary with an aid recommendation (with vs without the
  guide).

**Missing:**

- **Auto zones from a printed face.** MediaPipe landmarks → pocket = band along
  the lower lid, eye = eye outline, plate = face outline. Re-detecting every frame
  also fixes "paper moved, zones didn't".
- **Landing error in mm,** not just a zone. Use iris width (about 11.7 mm) on the
  print as the scale.
- **Up/down vs left/right split along the face's own axis** from landmarks.
  Up/down goes to the servo; left/right goes to voice.
- **Continuous servo control.** The firmware only knows `GUIDE IN` and
  `GUIDE OUT` (GPIO 13, angles 100 and 10). It needs something like
  `ARM <angle>` with limits.
- **Aim estimate before the drop:** where the bottle is pointing relative to the
  pocket. How depends on the camera setup chosen.
- **Voice cooldown** so left/right reminders don't repeat every frame.

**Dropped for the hackathon (pitch features, team decision 1):**

- condition comparison
- comfort ratings
- prompt-reduction levels

(User profiles were dropped here too, then built on 2026-11-29 for the companion
web app.)

These stay in the pitch as product vision only.

## Camera options considered (history)

### 1. Fixed overhead camera over a paper eye (built)

- Classical OpenCV, no trained model. It looks for pixels that are dye-coloured
  AND changed since the "before" picture, then checks them against polygon zones.
- Stress test: 599/600 correct. The one failure was very diluted dye.
- Weaknesses:
  - Any blue object counts as a drop.
  - Drops that touch merge.
  - Drops on a zone border can go either way.
- Real 10-trial session: drop positions were accurate. Wrong outcomes came from
  the paper moving while the zones stayed put.
- ArUco markers would fix the moving paper, but are **rejected** for the demo.
- Auto-detecting a hand-drawn eye is superseded by the printed face plus
  MediaPipe.

### 2. External camera 30-45 degrees to the side, watching the face and bottle

The idea was to combine a Roboflow eyedrop-bottle dataset with MediaPipe Face
Landmarker.

- MediaPipe can't be retrained to add a bottle class. One camera doesn't need
  one model: run MediaPipe and a small YOLO bottle detector on the same frame.
- A single merged YOLO model (auto-label eyes with MediaPipe, train on eye,
  bottle and tip) is possible but loses the lid points. Not worth it now.
- The Roboflow page blocks automated access, so its contents are unverified. If
  it is mostly close-ups, expect to label 100-200 of your own frames.
- Risks:
  - A tilted-back head seen from the side is a steep angle where face trackers
    fail.
  - The hand and bottle cover the eye at the key moment.
  - The bottle tip is tiny in the frame.
- A clear drop on a real eye isn't visible from there. This camera can coach aim
  but can't confirm a hit.

### 3. Camera on the bottle, looking from the nozzle (future product part)

- MediaPipe needs a whole face in view, so very close range won't work.
  - At about 15-30 cm the printed face fits in frame.
  - An attachment would set the right distance.
- **Team test:** with the bottle beside the phone camera, focusing on the eye
  leaves the forming drop too blurry to see.
- **Mid-air tracking: mostly not feasible at phone stream rates.**
  - A 3 cm fall takes about 80 ms, which is 2-3 blurred frames at 30 fps.
  - The forming drop is far inside the focus distance.
  - A clear drop does glint against a dark iris.
  - **(proposal)** Use the burst of change near the nozzle only to time the
    release, and judge the landing instead.
- **Moving camera:** this breaks the "before picture" comparison. Options:
  - Re-align the before picture using face landmarks (accurate, because a flat
    print gives a good homography).
  - Or detect by colour alone (the print has no blue).
- **Iris as a ruler:** iris width is about 11.7 mm, which gives distance and mm
  per pixel. This corrects for the offset between the camera and the nozzle.
- **Real eye (future):** time the release and check where the nozzle aimed at
  that instant. Confirm with a blink or spillover.
- **Hardware for the real product:**
  - USB endoscope camera: 5-8 mm, LEDs, focuses at a few cm.
  - ESP32-CAM: has Wi-Fi lag.

## Setup notes

- The venv runs Python 3.14.5 with `opencv-contrib-python` 5.1.0.95 (replaced `opencv-python`) and numpy 2.5.5.
- `mediapipe` 1.2.3 has a macOS arm64 wheel for Python 3.14.
  - It depends on `opencv-contrib-python`, which clashes with `opencv-python`
    because both provide `cv2`.
  - Uninstall `opencv-python` first, or pin contrib at the same version.
- **Phone as a camera:**
  - Continuity Camera (iPhone and Mac) shows up as a camera index. Turn off
    Center Stage, Portrait and Studio Light.
  - Or use DroidCam over Wi-Fi:
    `--camera http://<ip>:4747/video/force/1280x720`.
  - Lock exposure where possible.

- **Firmware upload (ESP32-S3):** see "2026-11-29 changes" for the exact
  `arduino-cli` command and board package version.

## 2026-11-29 changes

### Why the servo didn't move (solved)

The app printed `ARM <angle>` lines, but the servo stayed still. The board was
running an Espressif example program (it printed `example: print -> stdout`), so
the DropCoach firmware had never been uploaded. Two other traps:

- The app only sends to the board with `--serial <port>`. Without it, commands
  are printed and nothing else.
- The board has two USB-C ports. Use the one labelled **UART**. The firmware's
  `Serial` is on that port; commands sent through the **USB** port never reach
  it, and GPIO 19 (yellow LED) is also a data pin of the USB port.

### Board, wiring and firmware

- **Board:** ESP32-S3 dev board (ESP32-S3-WROOM-1), on the Mac as
  `/dev/cu.usbserial-1410` (UART port, USB-C cable).
- **Servo (SG90):**

  | Servo wire | ESP32-S3 pin |
  |---|---|
  | orange (signal) | GPIO 13 |
  | red (power) | 5V (VIN) |
  | brown (ground) | GND |

  The jumper extension changes colours (servo brown/red/orange become
  brown/black/red jumpers), so trace by position, not colour.
- **LEDs:** green GPIO 18 (hit), yellow GPIO 19 (miss flashes), blue GPIO 21,
  each through 220 ohm. Button GPIO 4 and knob GPIO 34 are unused in face mode
  (GPIO 34 can't read analog on the S3).
- **Toolchain:** `brew install arduino-cli`, ESP32 board package
  **3.3.13** (version 4.0.0 breaks ESP32Servo 3.2.1), library ESP32Servo 3.2.1.
  Upload:

  ```
  arduino-cli compile --upload -p /dev/cu.usbserial-1410 --fqbn esp32:esp32:esp32s3 firmware/dropcoach_esp32
  ```

- **Firmware behaviour:**
  - The servo is **not driven at power-up**. It stays limp until the first
    `ARM`/`GUIDE` command, which jumps straight to that angle (a hobby servo has
    no position feedback).
  - After that, every move is slewed at **60 degrees per second**.
  - `SERVO OFF` makes it go limp. `PING` answers `PONG`.
  - The LEDs flash green, yellow, blue once at boot as a wiring check.

### Arm range (groupmates hot-glued the 3D-printed parts)

Found by hand with `servo_jog.py --serial <port>` (type an angle, `+5`/`-5` to
nudge, `off`, `q`):

| | Angle | Set in |
|---|---|---|
| Lowest safe | 65 | firmware `ARM_MIN`, `settings.json` `arm_min` |
| Highest | 180 (the servo's own limit) | firmware `ARM_MAX`, `settings.json` `arm_max` |
| Centre (neutral) | 132 | firmware `ARM_CENTER`, `settings.json` `arm_center` |

If the arm is rebuilt, rerun `servo_jog.py` and update both places.

### Arm and voice tuning

- **Calmer arm:** following every frame made the arm twitchy. It now watches the
  aim for `arm_update_s` (**2 s**), then makes one move to the median aim of that
  window, skipped if under `arm_min_step` (**3 degrees**). Together with the
  firmware slew, the user sees a few deliberate moves instead of jitter. Raise
  `arm_update_s` to 3 if it still feels busy; lower `arm_gain` (15 degrees per
  iris width) if each move is too large.
- **Left/right voice was inverted** on this rig: `side_invert` is `true` in
  `settings.json`.
- **Aim target in the lower half of the eye:** the arm aims
  `aim_target_down` = **0.25** iris widths below the iris centre, towards the
  chin along the face's own axis (so it works with a tilted print). The arm,
  left/right cues, on-screen arrow and miss hints all use it. Scoring is
  unchanged: a drop anywhere in the eye is a HIT. Keep it under about 0.4, or
  the target nears the lid edge. On a flat print the lower half of the eye
  stands in for the real lower-lid pocket, which only exists when the lid is
  pulled down.

### Audio

- Voice comes from the MacBook speakers and works (`say` tested).
- The 37-in-1 sensor kit has no speaker: "Bigsound" is a microphone module, and
  the buzzers can only beep. The ESP32-S3 has no audio output of its own.
- If speech ever has to come from the device: a DFPlayer Mini MP3 module plus a
  small speaker, playing pre-recorded clips of the app's dozen fixed phrases.
  Not planned.

### Calibration

One calibration covers every test, as long as the bottle stays fixed to the
camera. It is saved in `aim.json` (git-ignored, so it lives on the laptop that
calibrated) and loaded on every start. The offset is stored in iris widths, so
it holds at different heights above the face.

- Point the camera straight down, the direction the drop falls. A tilted camera
  makes the landing spot shift with height.
- Keep the nozzle close to the lens and just out of the picture (crop with
  `image_trim` if it shows).
- Recalibrate if the mount is bumped or re-glued, the camera is swapped, or you
  run on another laptop (or copy `aim.json`).

### Companion web app

Built in the evening of 2026-11-29. Design and plan:
- `docs/superpowers/specs/2026-11-29-companion-app-design.md`
- `docs/superpowers/plans/2026-11-29-companion-app.md`

Usage is in the README ("Companion web app").

**Why:** to show judges and families that the rig helps over time, using the
data the rig already logs.

```bash
.venv/bin/python web.py          # prints http://<laptop-ip>:8000 for the phone (same Wi-Fi)
.venv/bin/python seed_demo.py    # optional: a "Demo" profile, always badged "demo data"
```

**Who's using it**
- `app.py --user NAME` tags the session.
- Without `--user`, the session goes to the person last picked on the phone.
  Otherwise it is "Guest".
- Each session folder now has a `meta.json` with the user, whether the arm was
  connected, and the start time.
- Each logged drop now has `eye` and `arm_angle`.

**Pages**
1. **Who's using it?** A list of names, plus "Add someone new".
2. **Welcome page,** after tapping a name:
   - large text with the next eye drops ("Next eye drops at 20:00", "It's time for
     your eye drops", "All done for today")
   - three big buttons: **Start my eye drops**, **My reminders**, **See my
     progress**
   - stats are kept off this page on purpose
3. **Progress:**
   - a plain sentence first ("You're getting better! 43% at first, 83% now")
   - then charts of hit rate and misses per session, distance from the target,
     each eye, and with vs without the arm rest
   - the full session list is folded away
4. **Reminders:** daily times per person. The laptop says "<Name>, it's time for
   your eye drops." This only works while `web.py` is running.
   - A dose counts as taken if a session with a scored drop starts between 30
     minutes before and 2 hours after the reminder.
   - Otherwise it is marked missed once the 2 hours have passed.
5. **Family:** everyone's last drop, today's reminders marked taken or missed,
   and their recent hit rate.

**Look**
- White background with brown accents. It stays light even in phone dark mode.
- Large text: 24 px body, 28 px buttons, 44 px headings, 76 px tall buttons.
- Atkinson Hyperlegible, a font designed for readers with low vision.

**Remembered arm position**
- After each HIT, the arm angle is saved to `profiles.json`.
- The person's home angle is the median of their last 5 hits.
- The arm parks there and treats it as on target: their own centre instead of
  132 for everyone.
- It only learns with the arm connected (`--serial`) and a named person. Guest
  always starts at 132.

**Data and safety of the file**
- `profiles.json` is git-ignored and stays on the laptop.
- Both programs write it through a uniquely named temp file and rename it into
  place.
- A file that can't be read is copied to `profiles.json.bad` instead of being
  wiped.
- Bad hand-edited values are ignored.
- There is no password, so use it on a home network only.

**Known limits**
- Chart.js and the font load from the internet. Offline, the numbers still show,
  but the charts are blank and the phone's normal font is used.
- Doses are matched by when a session starts, not when the drop lands.
- Restarting `web.py` within 10 minutes of a reminder repeats it.
- The demo profile's 08:00 and 20:00 reminders speak while `web.py` runs. Remove
  them on Demo's reminders page if that's unwanted.
- "Start my eye drops" sets who's next; `app.py` is still started on the laptop.

### Next steps

1. Mount the bottle to the webcam (camera straight down, nozzle beside the lens).
2. On the demo laptop:
   `.venv/bin/python app.py --camera 0 --serial /dev/cu.usbserial-1410`
3. Calibrate with black water on the printed face: **C**, **SPACE**, one drop,
   hold still until "Aim calibrated."
4. Practice drops: check HIT and MISS are detected and spoken; tune the dye range
   with `tune_color.py` and `min_blob_area` if needed.
5. Run practice sessions per person (`--user NAME`, or pick them in the web app,
   see README "Companion web app"), some with the arm and some without, so the
   progress charts show real data alongside the labelled demo profile.
6. Before the demo: start `web.py`, open it on a phone, add the team's names,
   and decide whether to keep the Demo profile's reminders.

## Deferred

- **Safety (never moving toward the eye, loaded arm):** skipped for now by team
  decision. The pitch makes safety claims (unloaded miniature, a manual support
  for people, dye only on the target), and the demo should keep to them. Partly
  covered since 2026-11-29: travel limits (65-180) in both app and firmware, a
  slewed 60 degree/s servo, and no movement at power-up.
