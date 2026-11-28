"""Fading-assistance coach: decides when the guide ring goes in or out, what to
say after each drop, and which aid to recommend at the end of a session."""
from collections import Counter

SPOKEN = {
    "hit": "Good. The drop landed in the pocket.",
    "near": "Close. The drop landed on the eye, not in the pocket.",
    "miss": "Missed the eye.",
}

# Face mode: anywhere in the eye is a hit; there is no pocket and no near miss.
SPOKEN_FACE = {
    "hit": "Good. The drop landed in the eye.",
    "miss": "Missed the eye.",
}


class Coach:
    def __init__(self, settings, face_mode=False):
        self.s = settings
        self.face_mode = face_mode  # no guide ring in face mode: the servo is the arm
        self.guide = False
        self.miss_streak = 0
        self.hit_streak = 0
        self.history = []          # list of TrialResult dicts
        self.guide_events = []     # (trial, "in"/"out")

    def on_result(self, r):
        """Returns (actions, speech). actions: list of "guide_in" / "guide_out"."""
        actions = []
        speech = [(SPOKEN_FACE if self.face_mode else SPOKEN)[r.outcome]]
        if r.hint:
            speech.append(r.hint)
        if "multiple_drops" in r.errors:
            speech.append("More than one drop. One is enough.")

        if r.outcome == "hit":
            self.hit_streak += 1
            self.miss_streak = 0
        else:
            self.miss_streak += 1
            self.hit_streak = 0

        if self.face_mode:
            return actions, " ".join(speech)
        if not self.guide and self.miss_streak >= self.s["guide_deploy_after_misses"]:
            self.guide = True
            self.hit_streak = 0
            actions.append("guide_in")
            self.guide_events.append((r.trial, "in"))
            speech.append("Bringing in the guide ring to help you line up.")
        elif self.guide and self.hit_streak >= self.s["guide_retract_after_hits"]:
            self.guide = False
            self.miss_streak = 0
            actions.append("guide_out")
            self.guide_events.append((r.trial, "out"))
            speech.append("Nice work. Removing the guide. Try the next one on your own.")
        return actions, " ".join(speech)

    def on_extra_drop(self, r):
        return "Extra drop detected. One drop is enough."

    def record(self, r):
        # replace if this trial was already recorded (extra drop updates)
        d = r.to_dict()
        self.history = [h for h in self.history if h["trial"] != d["trial"]] + [d]

    def summary(self):
        h = self.history
        n = len(h)
        outcomes = Counter(x["outcome"] for x in h)
        errors = Counter(e for x in h for e in x["errors"])
        unaided = [x for x in h if not x["guide_deployed"]]
        aided = [x for x in h if x["guide_deployed"]]

        def rate(xs):
            return round(sum(x["outcome"] == "hit" for x in xs) / len(xs), 2) if xs else None

        half = n // 2
        recs = []
        # Guide went in and never came back out, with enough trials to judge.
        if self.guide and len(aided) >= 3:
            recs.append("Accuracy stayed low even with the guide. Consider prescribing a "
                        "positioning aid that rests on the face, e.g. OptoAid, AutoDrop or GentleDrop.")
        if errors["multiple_drops"] >= 2:
            recs.append("Repeated multiple drops suggest squeeze control trouble. Consider a "
                        "squeeze aid (e.g. AutoSqueeze) or a smaller-drop tip (e.g. Nanodropper).")
        if errors["landed_on_eye_not_pocket"] >= max(2, n // 3) and not recs:
            recs.append("Drops mostly land on the eye surface. Re-teach pulling down the lower "
                        "lid to form a pocket and aiming into it.")
        if not recs and n:
            recs.append("Technique looks good. No aid needed; recheck at the next visit.")

        out = {
            "trials": n,
            "outcomes": dict(outcomes),
            "hit_rate": rate(h),
            "hit_rate_first_half": rate(h[:half]) if half else None,
            "hit_rate_second_half": rate(h[half:]) if half else None,
            "hit_rate_unaided": rate(unaided),
            "hit_rate_with_guide": rate(aided),
            "errors": dict(errors),
            "guide_events": self.guide_events,
            "guide_in_at_end": self.guide,
            "recommendations": recs,
        }
        if self.face_mode:
            for k in ("hit_rate_unaided", "hit_rate_with_guide", "guide_events", "guide_in_at_end"):
                del out[k]
        return out
