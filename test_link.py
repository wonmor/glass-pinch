import socket
import struct
import unittest

from glass_pinch import Frames, Touch


class Sink:
    def __init__(self):
        self.lines = []

    def sendall(self, data):
        self.lines += data.decode().splitlines()


def touch(target="auto", app=""):
    t = Touch(Sink(), Sink(), target)
    t.set_front_app(app)
    return t


class TouchTest(unittest.TestCase):
    def test_tap_on_screen(self):
        t = touch(app="com.example.app")
        for e in [("point", 0.5, 0.5, 1), ("down", 0.5, 0.5), ("up", 0.5, 0.5)]:
            t.handle(e)
        self.assertEqual(t.touch.lines, ["down touch 320 180", "up touch 320 180"])
        self.assertEqual(t.pointer.lines, ["c 0.5000 0.5000 1"])

    def test_tap_on_glass_cards(self):
        t = touch(app="com.google.glass.home")
        for e in [("down", 0.9, 0.1), ("up", 0.9, 0.1)]:
            t.handle(e)
        self.assertEqual(t.touch.lines, ["key 23"])

    def test_swipe_on_glass_cards(self):
        t = touch(target="pad")
        for e in [("down", 0.5, 0.5), ("move", 0.7, 0.5), ("up", 0.8, 0.5)]:
            t.handle(e)
        self.assertEqual(t.touch.lines, ["down pad 683 94", "move pad 956 94", "up pad 1093 94"])

    def test_app_change_during_a_pinch_waits(self):
        t = touch(app="com.example.app")
        t.handle(("down", 0, 0))
        t.set_front_app("com.google.glass.home")
        t.handle(("up", 0, 0))
        self.assertEqual(t.touch.lines[-1], "up touch 0 0")

    def test_back_and_lost_hand(self):
        t = touch()
        for e in [("back",), ("cancel",), ("hide",)]:
            t.handle(e)
        self.assertEqual((t.touch.lines, t.pointer.lines), (["key 4", "cancel"], ["h"]))


class FramesTest(unittest.TestCase):
    def test_keeps_newest_and_ends(self):
        a, b = socket.socketpair()
        with a, b:
            pictures = [b"one", b"two" * 50000, b"three"]
            stream = b"".join(struct.pack(">I", len(p)) + p for p in pictures)
            f = Frames(b, stream[:4])
            f.start()
            a.sendall(stream[4:])
            a.close()
            f.join(5)
            self.assertEqual(f.next(), b"three")
            self.assertIsNone(f.next())


if __name__ == "__main__":
    unittest.main()
