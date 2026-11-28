# Face-aim mode: phone-on-bottle aiming, eye hit/miss, servo arm (design)

Status: draft for approval, 2026-11-28.

Background and history are in `docs/2026-11-28-arm-rest-and-camera-notes.md`.

## Intent

This is the hackathon demo for SteadyDrop (code repo: DropCoach).

**Setup:**

- The phone and the eye-drop bottle are fixed together.
- A person holds them above a **printed photo of a real face**.
- A **miniature, unloaded arm rest** sits next to it, standalone.

**What the app does:**

- **Before the drop:** it sees where the bottle is aimed relative to the eye.
  - Up/down error moves the miniature arm's servo. This shows the arm correction
    a user would need.
  - Left/right error is spoken ("move a little left").
- **After a squeeze:** it detects where the blue-dyed drop landed on the print and
  says **HIT** (in the eye) or **MISS**.

**Why:**

- The judges see the closed loop: sense aim, act on the arm, verify the landing.
- No markers appear in the picture.
- A camera fixed to the bottle is an early version of the bottle-mounted camera in
  the product vision.

## Goals

1. Find the face and both eyes automatically on the printed face (MediaPipe Face
   Landmarker). No zone clicking.
2. **Live aim error:** where the drop would land now, relative to the nearest eye,
   split along the face's own axes:
   - up/down: towards the forehead or the chin
   - left/right
3. **Servo:** the angle follows the up/down error, smoothed and clamped. It holds
   still when the aim is on the eye or the face is lost.
4. **Voice:** left/right reminders with a cooldown. A spoken result after each drop.
5. **HIT/MISS judging** with the camera moving in the hand. The existing dye plus
   change detector keeps working because every frame is first warped into a
   face-aligned frame.
6. **Aim-point calibration** from one test drop, saved to disk.
7. Keep session logging (`sessions/<timestamp>/`) with the outcome, landing
   position and error.

## Non-goals (team decisions)

- No eye/lower-lid split: the pocket and NEAR are gone. The outcomes are `hit`,
  `miss` and `off_face`.
- No support-configuration comparison (A/B/C), user profiles, comfort ratings or
  prompt-reduction levels. These remain pitch vision only.
- No guide-ring in/out logic in this mode. The servo is the arm.
- No mid-air drop tracking and no real-eye use.
- Safety engineering is deferred. The arm is an unloaded miniature and is never
  attached to a person.
- No full multi-servo arm (future).

## Anti-goals

These would make the demo a failure even if it technically works:

- **The arm twitching** on landmark jitter, or swinging wildly when the face is
  briefly lost.
- **False HITs** from leftover drops from earlier trials or from blue in the
  print.
- **Constant voice nagging.**

## Constraints

- **Camera:** a phone only.
  - Continuity Camera, which appears as a camera index.
  - Or DroidCam over Wi-Fi (`--camera http://...`), which adds about 100-200 ms
    of lag.
  - The phone needs about 15-30 cm to focus on the whole face. The face must be
    fully in frame for MediaPipe.
- **Python 3.14 venv.**
  - `mediapipe` 1.2.3 wheel exists for macOS arm64.
  - It requires `opencv-contrib-python`. Replace `opencv-python` 5.1.0 with
    `opencv-contrib-python` at the same version (both provide `cv2`, so only one
    can be installed).
  - The Face Landmarker model file (`face_landmarker.task`, a few MB) is
    downloaded once into `models/` and is not committed.
- **The print must have no blue** (choose a face with brown or dark eyes). The
  dye is blue.
- **The bottle nozzle should be out of frame.** If it can't be, the app trims a
  fixed band off one edge of the image (`image_trim` setting).
- **ESP32 firmware** over serial at 115200, line protocol. Servo on GPIO 13.
- Must run at 15 fps or more on the team's Mac.

## Approaches considered

- **A. Phone attached to the bottle, held together (chosen by the team).**
  - Pros: matches the demo story, needs no sticker, and previews the future
    bottle-mounted camera.
  - Cost: the camera moves, so frames must be re-aligned to the face, and the
    aim point needs a one-off calibration.
- **B. Phone fixed on a stand, coloured sticker on the bottle tip.**
  - Pros: sturdier; the hit/miss detector works unchanged.
  - Cons: doesn't match "hold the camera with the eyedrop"; the hand covers
    part of the face.
  - Kept as a fallback, because only the aim source and the alignment step
    differ.
- **Rejected:**
  - Side camera with a YOLO bottle detector (can't confirm a hit, angle
    problems).
  - Tracking the drop in mid-air (2-3 blurred frames at 30 fps).
  - Retraining MediaPipe (not possible).

## Design

### Pipeline per frame

```
frame --trim--> MediaPipe landmarks (478 pts incl. iris) --none--> hold servo, show "no face"
                     |
                     +--> H = homography(current pts -> anchor pts)   [flat print => exact up to jitter]
                     +--> aim: aim point (image) -> anchor coords via H -> error vs nearest eye
                     |         -> up/down -> servo; left/right -> voice
                     +--> warp frame into anchor frame -> TrialRunner.step()  (existing detector)
```

**Aim, servo and voice run continuously** whenever a face is visible,
independent of trial state. Holding the rig over the print moves the arm even
with no trial running, which is the core demo moment. Judging only happens
inside a trial (SPACE or the ESP32 button, as now).

### Anchor frame (how the moving camera reuses the existing detector)

- When a trial starts (SPACE), the app waits for a face and records the current
  landmarks as the **anchor**.
- Every later frame is warped with `cv2.warpPerspective` into the anchor frame's
  pixel coordinates.
- The homography comes from `findHomography(current, anchor, RANSAC)` over the
  stable landmarks (face oval plus nose and brow points; not the lips).
- In anchor space the print looks still, so these keep working with only small
  tuning:
  - `MotionMeter`
  - the before-picture reference
  - `settle_frames`
  - occlusion
  - extra-drop detection
  - "the target was wiped"
- **Warped-in black border** (when part of the face leaves the frame) counts as
  change but not dye. That blocks judging, which is the safe direction.
- **Zones in anchor coordinates:**
  - `eye_l` and `eye_r` are lid-contour polygons from the landmarks. Either
    counts as HIT.
  - `face` is the face-oval polygon. Inside it but not in an eye counts as MISS.
  - Outside the face counts as `off_face`, also a MISS.
- **Zones are rebuilt each trial** from that trial's anchor, so a moved or swapped
  print is handled automatically.

### Aim point and calibration

- The aim point is the image pixel where a drop would land right now. Because the
  bottle is fixed to the phone, it is roughly a fixed offset from the image
  centre.
- That offset shrinks with distance in the same way the face does. So it is
  stored in **iris units**: pixel offset divided by the current iris diameter in
  pixels, from MediaPipe's iris landmarks. At runtime it is multiplied back by the
  current iris size, which corrects for holding the rig higher or lower.
- **Calibration (key C):**
  1. The next judged drop sets the aim offset: the drop's position in the image
     at judging time, minus the image centre, in iris units.
  2. It is saved to `aim.json`.
  3. The default before calibration is the image centre.
  4. The calibration trial is logged but not scored.
- **Aim error:**
  1. Map the aim point into anchor coordinates.
  2. Find the nearest eye's centre (the iris centre landmark).
  3. Take the error vector and split it along the face axes:
     - "up" = from the chin landmark towards the forehead landmark
     - "side" = perpendicular to that
  4. Express both parts in iris units.
  5. It counts as **on target** when the aim point is inside that eye's
     polygon.

### Servo control

- `angle = arm_center + arm_gain * up_error`.
  - Smoothed with an exponential moving average (EMA).
  - Clamped to `[arm_min, arm_max]`.
  - Zero error while on target (a deadband).
  - Sign set by `arm_invert`.
- **Sending rules:**
  - Send `ARM <deg>` only when the angle changes by at least `arm_min_step`
    (default 2) degrees.
  - Send at most 10 times a second.
  - When there is no face for more than about 0.5 s, hold the last angle. On
    `Q`, park the arm at `arm_center`.
- **Firmware (ESP32):**
  - Add `ARM <n>`, clamped to `ARM_MIN..ARM_MAX` constants in the sketch.
  - Keep `READY`, `RESULT HIT|MISS`, `PING` and the LEDs.
  - Keep `GUIDE IN/OUT` for the legacy mode.

### Voice

- **Side error:** if `|side| > side_tol` for 10 consecutive frames and
  `voice_cooldown_s` (default 4 s) has passed, say "Move a little left" or
  "Move a little right".
  - The direction is relative to the person in the print. `side_invert` flips it
    if it sounds wrong in the demo.
- **Up/down is not spoken:** the arm handles it. While the arm moves, the screen
  shows "Arm adjusting".
- **No face for more than 1.5 s:** "I can't see the face. Hold the phone a little
  higher." (with the cooldown)
- **After a drop:**
  - HIT: "Good. The drop landed in the eye."
  - MISS: "Missed the eye." plus the existing style of direction hint (too high,
    too low, to the side), computed from the landing point against the nearest
    eye along the face axes.

### Screen

- The live frame with:
  - eye and face polygons drawn back into the image using the inverse
    homography
  - an aim crosshair and an error arrow to the nearest eye
  - a servo angle bar and the side cue
  - trial state and the last result, as now
- The debug view (D) shows the warped anchor-space masks.

### Code layout

- **`face.py` (new):**
  - `FaceTracker`: wraps the MediaPipe Face Landmarker in VIDEO mode and returns
    a 478x2 array or `None`.
  - Pure geometry helpers, all testable with fake landmarks:
    - landmark index sets
    - stable-point homography
    - zones from landmarks (returns a `Zones`)
    - face axes, iris size, nearest eye
    - aim error
- **`aim.py` (new):**
  - `AimController`: EMA, deadband, clamp, rate-limited `ARM` commands, holding
    still on face loss.
  - `SideCue`: debounced left/right speech with a cooldown.
  - Aim calibration load/save.
- **`zones.py`:** `Zones` is reused as-is. Face zones use outcomes `hit` / `miss`
  and names `eye_l`, `eye_r`, `face`. `offset_hint` gets a variant that uses the
  face axes.
- **`vision.py`:**
  - `TrialRunner` is reused on warped frames.
  - `_judge` must stop assuming the zone names `pocket`, `near` and
    `landed_on_eye_not_pocket`, and handle `off_face`.
  - Make the outcome and error mapping come from the zone outcomes.
- **`app.py`:**
  - The face mode becomes the default.
  - `--manual-zones` keeps today's click-drawn zones as a fallback, using a fixed
    camera.
  - Face mode adds the tracker, anchor, warp, aim and voice steps. Key C
    calibrates. Keys G (guide) and M (off plate) apply only in manual mode.
- **`coach.py`:** spoken lines for the new outcomes. Guide in/out logic is not
  used in face mode. The summary drops the guide comparison in face mode.
- **`settings.py`** (new defaults):
  - `image_trim`
  - `arm_center`, `arm_min`, `arm_max`, `arm_gain`, `arm_invert`,
    `arm_min_step`, `arm_ema`
  - `side_tol`, `side_invert`, `voice_cooldown_s`
  - `face_lost_hold_s`
- **`firmware/dropcoach_esp32`:** the `ARM <n>` command.
- **`requirements.txt`:** swap to `opencv-contrib-python` and add `mediapipe`.
  Plus a small script or README step to download the model.

### Testing

- **Unit tests with synthetic landmarks** (no MediaPipe needed):
  - homography recovery under a known warp
  - zones from landmarks
  - face axes and split errors
  - iris-unit calibration round trip
  - `AimController` deadband, clamp, rate limit and hold on loss
  - `SideCue` debounce and cooldown
- **Moving-camera detection test:**
  1. Take the existing synthetic plate scene.
  2. Warp each frame by a slowly changing known homography (simulated hand
     drift).
  3. Feed fake landmarks transformed by the same homography.
  4. Assert HIT/MISS is correct and there are no false results without a drop.
- **Existing tests stay green.** Manual-zone mode is unchanged apart from
  outcome naming.
- **Manual check with the real phone and printed face** (not automatable):
  - landmarks lock on
  - the arm follows up/down
  - a left/right cue is spoken
  - one calibration drop, then 10 drops, compared with what the team sees by
    eye

## Calls I made (please check)

1. **Either eye counts as HIT.** Aim and hints use whichever eye is nearest the
   aim point.
2. **Calibration is one real drop with key C,** stored in iris units so holding
   the rig higher or lower doesn't break it.
3. **Up/down is not spoken,** only acted on by the arm. Left/right is only
   spoken.
4. **The existing paper-eye mode stays** behind `--manual-zones` as a demo-day
   fallback, rather than being deleted.
5. **The print must contain no blue.**
6. **Keep the nozzle at an edge of the picture, not over the face.** The app
   never tracks the drop in mid-air.
   - It predicts the landing from the calibrated aim point.
   - It judges the landing from the blue stain.
   - A nozzle that sits over the face would look like something covering the
     face once frames are aligned to the face, so the app would never judge.
   - An edge strip is trimmed off with `image_trim`.

## Left to the builder

- Exact landmark indices for the stable set, lids, iris and axes.
- Default gains, tolerances and thresholds. Tune on the real rig. `motion_thresh`
  and `diff_thresh` may need loosening for a handheld camera.
- Warp resolution (anchor-frame size), and whether MediaPipe runs on a
  downscaled frame for speed.
- How the overlay looks, within the elements listed above.
