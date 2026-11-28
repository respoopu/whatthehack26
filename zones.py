"""Hand-drawn polygon zones on the camera image, plus the click-to-draw editor."""
import json
import os

import cv2
import numpy as np

# Classification priority: the first zone containing the drop wins.
# The editor asks you to draw them in reverse order (biggest first).
ZONE_DEFS = [
    {"name": "pocket", "label": "Lower-lid pocket (TARGET)", "outcome": "hit", "color": [60, 200, 60]},
    {"name": "eye", "label": "Eye surface (cornea / white)", "outcome": "near", "color": [0, 190, 255]},
    {"name": "plate", "label": "Whole eye plate (lids, skin, brow)", "outcome": "miss", "color": [200, 200, 200]},
]


class Zones:
    def __init__(self, zones, size=None, outside="off_plate"):
        # zones: list of dicts {name, label, outcome, color, points:[[x,y],...]}
        # size: [width, height] of the camera image the zones were drawn on
        # outside: zone name reported for a drop that is in no zone
        self.zones = zones
        self.size = list(size) if size else None
        self.outside = outside
        for z in self.zones:
            z["np"] = np.array(z["points"], dtype=np.int32)

    # ---------- persistence ----------
    @classmethod
    def load(cls, path):
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls(data["zones"], data.get("size"), data.get("outside", "off_plate"))

    def save(self, path):
        data = {"size": self.size,
                "zones": [{k: v for k, v in z.items() if k != "np"} for z in self.zones]}
        if self.outside != "off_plate":
            data["outside"] = self.outside
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    # ---------- queries ----------
    def get(self, name):
        for z in self.zones:
            if z["name"] == name:
                return z
        return None

    def classify(self, pt):
        """Return the first zone (in priority order) containing pt, or None (off plate)."""
        p = (float(pt[0]), float(pt[1]))
        for z in self.zones:
            if cv2.pointPolygonTest(z["np"], p, False) >= 0:
                return z
        return None

    def roi_mask(self, shape):
        """Mask of the area we watch: the plate polygon (or union of all zones)."""
        m = np.zeros(shape[:2], np.uint8)
        plate = self.get("plate")
        polys = [plate["np"]] if plate else [z["np"] for z in self.zones]
        for p in polys:  # one at a time: fillPoly on overlapping polygons leaves the overlap as a hole
            cv2.fillPoly(m, [p], 255)
        return m

    @staticmethod
    def centroid(z):
        M = cv2.moments(z["np"])
        if M["m00"] == 0:
            return z["np"].mean(axis=0)
        return np.array([M["m10"] / M["m00"], M["m01"] / M["m00"]])

    def offset_hint(self, pt):
        """Coaching hint from where the drop landed relative to the pocket.

        'Up' is defined as the direction from the pocket towards the eye centre,
        so it works whatever angle the camera is at."""
        pocket, eye = self.get("pocket"), self.get("eye")
        if pocket is None or eye is None:
            return None, None
        pc, ec = self.centroid(pocket), self.centroid(eye)
        up = ec - pc
        n = np.linalg.norm(up)
        if n < 1e-6:
            return None, None
        up /= n
        d = np.array(pt, float) - pc
        along = float(d @ up)
        side = float(d[0] * up[1] - d[1] * up[0])
        tol = 0.5 * np.sqrt(cv2.contourArea(pocket["np"]) / np.pi)
        dist = float(np.linalg.norm(d))
        if along > tol:
            return "Too high. Aim lower, into the pocket of the lower lid.", dist
        if along < -tol:
            return "Too low. Aim a little higher.", dist
        if abs(side) > tol:
            return "Off to the side. Line the tip up over the middle of the eye.", dist
        return None, dist

    # ---------- drawing ----------
    def draw(self, img, alpha=0.18):
        overlay = img.copy()
        for z in reversed(self.zones):  # big first so small ones sit on top
            if z["name"] != "plate":
                cv2.fillPoly(overlay, [z["np"]], z["color"])
        cv2.addWeighted(overlay, alpha, img, 1 - alpha, 0, img)
        for z in self.zones:
            cv2.polylines(img, [z["np"]], True, z["color"], 2, cv2.LINE_AA)
            x, y = z["np"].min(axis=0)
            cv2.putText(img, z["name"], (int(x), int(y) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        z["color"], 1, cv2.LINE_AA)


def edit_zones(window, snapshot, read_frame=None):
    """Click-to-draw editor. Returns Zones, or None if cancelled.

    read_frame: optional callable returning (ok, frame). If given, the editor shows the
    live camera so you can frame the plate and let focus/exposure settle while drawing.
    Click points around each zone. Enter = next zone, Backspace = undo,
    F = freeze/unfreeze the picture, Esc = cancel."""
    order = list(reversed(ZONE_DEFS))  # plate -> eye -> pocket
    done = []
    pts = []
    frozen = read_frame is None
    frame = snapshot
    seen_visible = False

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            pts.append([x, y])

    def finish(result, why=None):
        cv2.setMouseCallback(window, lambda *a: None)
        if why:
            print(f"[zones] {why}")
        return result

    cv2.setMouseCallback(window, on_mouse)
    i = 0
    while i < len(order):
        zd = order[i]
        if not frozen:
            ok, f = read_frame()
            if ok and f is not None:
                if f.shape[:2] != frame.shape[:2] and (done or pts):
                    done.clear(); pts.clear(); i = 0; zd = order[0]  # resolution changed: start over
                    print("[zones] camera resolution changed, restarting zone drawing")
                frame = f
        img = frame.copy()
        for z in done:
            cv2.polylines(img, [np.array(z["points"], np.int32)], True, z["color"], 2, cv2.LINE_AA)
        if pts:
            cv2.polylines(img, [np.array(pts, np.int32)], len(pts) > 2, zd["color"], 2, cv2.LINE_AA)
            for p in pts:
                cv2.circle(img, tuple(p), 4, zd["color"], -1)
        view = "FROZEN" if frozen else "LIVE"
        _banner(img, [f"ZONE {i + 1}/{len(order)}: click around  {zd['label']}   ({len(pts)} points, need 3+)",
                      f"[{view}] Enter = done with this zone   Backspace = undo   "
                      + ("F = freeze/unfreeze   " if read_frame else "") + "Esc = cancel"])
        cv2.imshow(window, img)
        k = cv2.waitKey(1 if read_frame else 20) & 0xFF
        if k in (13, 10):
            if len(pts) >= 3:
                done.append({**zd, "points": [list(p) for p in pts]})
                pts.clear()
                i += 1
            else:
                print(f"[zones] need at least 3 points for {zd['name']} (have {len(pts)})")
        elif k in (8, 127):
            if pts:
                pts.pop()
        elif k in (ord("f"), ord("F")) and read_frame:
            frozen = not frozen
        elif k == 27:
            return finish(None, "Esc pressed")
        # Closing the window cancels. Only trust this once the window has reported itself
        # visible, since some backends don't support the property and always return -1.
        try:
            vis = cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE)
        except cv2.error:
            vis = 0 if seen_visible else -1
        if vis >= 1:
            seen_visible = True
        elif seen_visible:
            return finish(None, "window closed")
    finish(None)
    # store in priority order (pocket, eye, plate)
    return Zones(list(reversed(done)), size=[frame.shape[1], frame.shape[0]])


def _banner(img, lines):
    h = 26 * len(lines) + 10
    cv2.rectangle(img, (0, 0), (img.shape[1], h), (0, 0, 0), -1)
    for j, t in enumerate(lines):
        cv2.putText(img, t, (10, 24 + 26 * j), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
