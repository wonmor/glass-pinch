import random
import unittest

from gestures import Hand


def hand(x=0.5, y=0.5, index=0.8, middle=0.9):
    """Landmarks for a hand with the given fingertip gaps, in palm lengths (palm = 0.2 of the picture height)."""
    p = [(x, y)] * 21
    p[0] = (x, y + 0.2)
    p[4] = (x, y - 0.05)
    p[8] = (x, y - 0.05 - index * 0.2)
    p[12] = (x + middle * 0.2 * 9 / 16, y - 0.05)
    return p


class Player:
    def __init__(self):
        self.h, self.t, self.events = Hand(), 0.0, []

    def play(self, frames):
        out = []
        for f in frames:
            self.t += 1 / 20
            out += self.h.update(f, self.t)
        self.events += out
        return out

    def names(self):
        return [e[0] for e in self.events if e[0] not in ("point", "move")]


class Gestures(unittest.TestCase):
    def test_moving_only_hovers(self):
        p = Player()
        out = p.play([hand(x=0.3 + i * 0.01) for i in range(40)])
        self.assertEqual({e[0] for e in out}, {"point"})
        self.assertGreater(out[-1][1], out[0][1] + 0.5)

    def test_pinch_taps_where_aimed(self):
        p = Player()
        aim = p.play([hand(x=0.4)] * 10)[-1]
        p.play([hand(x=0.405, index=0.1)] * 4 + [hand(x=0.4)] * 4)
        self.assertEqual(p.names(), ["down", "up"])
        down, up = [e for e in p.events if e[0] in ("down", "up")]
        self.assertEqual(down[1:], up[1:])
        self.assertAlmostEqual(down[1], aim[1], delta=0.02)

    def test_pinch_and_move_drags(self):
        p = Player()
        p.play([hand(y=0.6)] * 5 + [hand(y=0.6, index=0.1)] * 3)
        out = p.play([hand(y=0.6 - i * 0.02, index=0.1) for i in range(12)])
        self.assertTrue(any(e[0] == "move" for e in out))
        p.play([hand(y=0.36)] * 3)
        down, up = [e for e in p.events if e[0] in ("down", "up")]
        self.assertLess(up[2], down[2] - 0.2)

    def test_middle_pinch_is_back_once(self):
        p = Player()
        p.play([hand()] * 5 + [hand(middle=0.1)] * 20 + [hand()] * 5)
        self.assertEqual(p.names(), ["back"])

    def test_one_bad_picture_does_nothing(self):
        p = Player()
        p.play([hand()] * 5 + [hand(index=0.1)] + [hand()] * 5)
        self.assertEqual(p.names(), [])

    def test_hovering_near_the_limit_does_not_repeat(self):
        p, r = Player(), random.Random(1)
        p.play([hand()] * 5 + [hand(index=0.1)] * 3 + [hand(index=r.uniform(0.2, 0.4)) for _ in range(60)] + [hand()] * 3)
        self.assertEqual(p.names(), ["down", "up"])

    def test_losing_the_hand_cancels(self):
        p = Player()
        p.play([hand()] * 5 + [hand(index=0.1)] * 4 + [None] * 3)
        self.assertEqual(p.names(), ["down"])
        p.play([None] * 10)
        self.assertEqual(p.names(), ["down", "cancel", "hide"])

    def test_shaky_still_hand_is_steady(self):
        p, r = Player(), random.Random(2)
        out = p.play([hand(x=0.5 + r.gauss(0, 0.002), y=0.5 + r.gauss(0, 0.002)) for _ in range(80)])[20:]
        self.assertLess(max(e[1] for e in out) - min(e[1] for e in out), 0.02)


if __name__ == "__main__":
    unittest.main()
