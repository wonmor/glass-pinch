"""Turns hand landmarks into pointer positions and touches. No camera or adb code here, so it can be tested alone."""
import math

THUMB, INDEX, MIDDLE = 4, 8, 12
WRIST, INDEX_KNUCKLE, MIDDLE_KNUCKLE = 0, 5, 9
CLOSE, OPEN = 0.28, 0.42       # fingertip gap divided by palm length: pinch starts below, ends above
DRAG = 0.045                   # how far (part of the screen) a pinch moves before it is a drag, not a tap
CONFIRM = 2                    # pictures in a row before a pinch counts
LOST = 0.35                    # seconds without a hand before the pointer hides
REACH = (0.25, 0.25, 0.75, 0.8)  # part of the camera picture that covers the whole screen


class Smooth:
    """One Euro filter: steady when the hand is still, quick when it moves."""

    def __init__(self, min_cutoff=1.3, beta=2.5):
        self.min_cutoff, self.beta, self.value, self.speed, self.time = min_cutoff, beta, None, 0.0, None

    @staticmethod
    def _alpha(cutoff, dt):
        r = 2 * math.pi * cutoff * dt
        return r / (r + 1)

    def __call__(self, value, now):
        if self.value is None:
            self.value, self.time = value, now
            return value
        dt = max(now - self.time, 1e-3)
        self.speed += self._alpha(1.0, dt) * ((value - self.value) / dt - self.speed)
        self.value += self._alpha(self.min_cutoff + self.beta * abs(self.speed), dt) * (value - self.value)
        self.time = now
        return self.value


class Hand:
    """Feed it landmarks with update(); it returns a list of events:
    ("point", x, y, state), ("hide",), ("down"|"move"|"up", x, y), ("cancel",), ("back",)
    """

    def __init__(self, aspect=16 / 9):
        self.aspect = aspect
        self.reset()

    def reset(self):
        self.sx, self.sy = Smooth(), Smooth()
        self.pinch = 0             # 0 open, 1 index, 2 middle
        self.candidate, self.count = 0, 0
        self.start = None          # pointer place when the pinch began
        self.dragging = False
        self.seen = None

    def _gap(self, p, a, b):
        return math.hypot((p[a][0] - p[b][0]) * self.aspect, p[a][1] - p[b][1])

    def _wanted(self, p):
        palm = max(self._gap(p, WRIST, MIDDLE_KNUCKLE), 1e-6)
        index, middle = self._gap(p, THUMB, INDEX) / palm, self._gap(p, THUMB, MIDDLE) / palm
        if self.pinch:
            return self.pinch if (index if self.pinch == 1 else middle) < OPEN else 0
        if min(index, middle) >= CLOSE:
            return 0
        return 1 if index <= middle else 2

    def update(self, p, now):
        if p is None:
            if self.seen is None or now - self.seen < LOST:
                return []
            events = [("cancel",)] if self.pinch == 1 else []
            self.reset()
            return events + [("hide",)]
        self.seen = now
        # Follow the knuckles, not the fingertip: they stay put while the fingers close
        hx = (p[INDEX_KNUCKLE][0] + p[MIDDLE_KNUCKLE][0]) / 2
        hy = (p[INDEX_KNUCKLE][1] + p[MIDDLE_KNUCKLE][1]) / 2
        x0, y0, x1, y1 = REACH
        x = min(max(self.sx((hx - x0) / (x1 - x0), now), 0.0), 1.0)
        y = min(max(self.sy((hy - y0) / (y1 - y0), now), 0.0), 1.0)

        events = []
        wanted = self._wanted(p)
        self.count = self.count + 1 if wanted == self.candidate else 1
        self.candidate = wanted
        if wanted != self.pinch and self.count >= CONFIRM:
            if self.pinch == 1:
                events.append(("up", *((x, y) if self.dragging else self.start)))
            self.pinch, self.dragging, self.start = wanted, False, (x, y)
            if wanted == 1:
                events.append(("down", x, y))
            elif wanted == 2:
                events.append(("back",))
        elif self.pinch == 1:
            if not self.dragging and math.hypot(x - self.start[0], y - self.start[1]) > DRAG:
                self.dragging = True
            if self.dragging:
                events.append(("move", x, y))
        # Hold the pointer still during a tap, so it lands where you aimed
        px, py = self.start if self.pinch and not self.dragging else (x, y)
        return [("point", px, py, self.pinch)] + events
