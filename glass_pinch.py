#!/usr/bin/env python3
"""Control Google Glass with your hand: move it to steer a floating pointer, pinch to tap."""
import argparse
import hashlib
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request

from gestures import Hand

HERE = os.path.dirname(os.path.abspath(__file__))
APK = os.path.join(HERE, "glass-pinch.apk")
PKG = "com.glasspinch"
VERSION = 1
MODEL = os.path.join(HERE, "models", "hand_landmarker.task")
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
SCREEN = (640, 360)
PAD = (1366, 187)          # the touchpad on the side of Glass
BACK, CENTER = 4, 23       # Android key codes; Glass treats CENTER as a tap
# Glass's own cards take touchpad gestures, not touches on the display
PAD_APPS = ("com.google.glass.", "com.google.android.glass.")


class Problem(Exception):
    pass


class Glass:
    """Talks to Glass over adb."""

    def __init__(self, serial=None):
        self.base = ["adb"] + (["-s", serial] if serial else [])
        self.injector = None
        self.ports = []

    def adb(self, *args, timeout=20):
        try:
            r = subprocess.run([*self.base, *args], capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError:
            raise Problem("adb is not installed. On Ubuntu: sudo apt install adb")
        except subprocess.TimeoutExpired:
            raise Problem("Glass did not answer. Unplug it, plug it in again and retry.")
        return r.returncode, (r.stdout + r.stderr).replace("\r", "").strip()

    def shell(self, command, timeout=20):
        return self.adb("shell", command, timeout=timeout)[1]

    def prepare(self):
        code, out = self.adb("get-state")
        if code:
            if "unauthorized" in out:
                raise Problem("Accept the USB debugging prompt on Glass, then run this again.")
            if "more than one" in out:
                raise Problem("More than one Android device is connected. Choose Glass with --serial (see: adb devices).")
            raise Problem("Glass is not connected. Plug it in and turn on USB debugging (Settings > Device info > Turn on debug).")
        found = re.search(r"versionCode=(\d+)", self.shell(f"dumpsys package {PKG}"))
        if not found or int(found[1]) < VERSION:
            print("Installing the helper on Glass…")
            code, out = self.adb("install", "-r", APK, timeout=90)
            if code or "Failure" in out:
                raise Problem(f"Could not install the helper on Glass: {out}")

    def forward(self, name):
        code, out = self.adb("forward", "tcp:0", f"localabstract:{name}")
        if code or not out.isdigit():
            raise Problem(f"Could not connect to Glass: {out}")
        self.ports.append(out)
        return int(out)

    def start_input(self):
        path = self.shell(f"pm path {PKG}").replace("package:", "").split("\n")[0]
        self.injector = subprocess.Popen(
            [*self.base, "shell", f"CLASSPATH={path} app_process /system/bin {PKG}.Injector"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        said = []
        timer = threading.Timer(15, self.injector.kill)
        timer.start()
        for line in self.injector.stdout:
            if line.strip() == "ready":
                timer.cancel()
                threading.Thread(target=self.injector.stdout.read, daemon=True).start()
                return socket.create_connection(("127.0.0.1", self.forward("glasspinch-input")), 5)
            said.append(line.strip())
        timer.cancel()
        raise Problem("Could not start touch control on Glass: " + " ".join(said[-3:]))

    def start_camera(self):
        out = self.shell(f"am startservice -n {PKG}/.PinchService")
        if "Error" in out:
            raise Problem(f"Could not start the helper on Glass: {out}")
        port = self.forward("glasspinch")
        for _ in range(20):
            s = socket.create_connection(("127.0.0.1", port), 5)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(6)
            try:
                head = s.recv(4, socket.MSG_WAITALL)
            except OSError:
                head = b""
            if len(head) == 4:
                return s, head
            s.close()
            time.sleep(0.3)
        raise Problem("The camera on Glass did not start. Close other camera apps on Glass and retry.")

    def front_app(self):
        m = re.search(r"mCurrentFocus=.*?\s([\w.]+)/", self.shell("dumpsys window windows | grep mCurrentFocus", timeout=5))
        return m[1] if m else ""

    def close(self):
        for port in self.ports:
            try:
                self.adb("forward", "--remove", f"tcp:{port}", timeout=5)
            except Problem:
                pass
        if self.injector:
            self.injector.terminate()


class Frames(threading.Thread):
    """Receives pictures and keeps only the newest, so a slow computer never adds delay."""

    def __init__(self, sock, head):
        super().__init__(daemon=True)
        self.sock, self.head = sock, head
        self.ready = threading.Condition()
        self.frame, self.ended = None, False

    def _read(self, n):
        data = bytearray()
        while len(data) < n:
            part = self.sock.recv(n - len(data))
            if not part:
                raise OSError("closed")
            data += part
        return bytes(data)

    def run(self):
        try:
            head = self.head
            while True:
                size = struct.unpack(">I", head)[0]
                if size > 4_000_000:
                    raise OSError("bad picture size")
                data = self._read(size)
                with self.ready:
                    self.frame = data
                    self.ready.notify()
                head = self._read(4)
        except OSError:
            with self.ready:
                self.ended = True
                self.ready.notify()

    def next(self):
        with self.ready:
            self.ready.wait_for(lambda: self.frame is not None or self.ended)
            data, self.frame = self.frame, None
            return data


class Touch:
    """Sends hand events to Glass, as touches on the display or as gestures on the side touchpad."""

    def __init__(self, pointer, touch, target="auto"):
        self.pointer, self.touch, self.target = pointer, touch, target
        self.pad = target == "pad"
        self.pinch_pad = self.pad    # does not change in the middle of a pinch
        self.start, self.swiping = None, False

    def set_front_app(self, name):
        if self.target == "auto" and name:
            self.pad = name.startswith(PAD_APPS)

    def _say(self, text):
        self.touch.sendall((text + "\n").encode())

    def _place(self, x, y):
        if self.pinch_pad:
            sx, sy = self.start
            px = min(max(PAD[0] * (0.5 + (x - sx)), 0), PAD[0] - 1)
            py = min(max(PAD[1] * (0.5 + (y - sy)), 0), PAD[1] - 1)
            return f"pad {px:.0f} {py:.0f}"
        return f"touch {x * (SCREEN[0] - 1):.0f} {y * (SCREEN[1] - 1):.0f}"

    def handle(self, event):
        kind, *a = event
        if kind == "point":
            self.pointer.sendall(f"c {a[0]:.4f} {a[1]:.4f} {a[2]}\n".encode())
        elif kind == "hide":
            self.pointer.sendall(b"h\n")
        elif kind == "back":
            self._say(f"key {BACK}")
        elif kind == "cancel":
            self._say("cancel")
        elif kind == "down":
            self.pinch_pad, self.start, self.swiping = self.pad, a, False
            if not self.pinch_pad:
                self._say("down " + self._place(*a))
        elif kind == "move":
            if self.pinch_pad and not self.swiping:
                self._say("down " + self._place(*self.start))
            self.swiping = True
            self._say("move " + self._place(*a))
        elif kind == "up":
            if self.pinch_pad and not self.swiping:
                self._say(f"key {CENTER}")
            else:
                self._say("up " + self._place(*a))


def get_model():
    if os.path.exists(MODEL):
        return
    print("Downloading the hand tracking model (8 MB)…")
    with urllib.request.urlopen(MODEL_URL, timeout=60) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise Problem("The downloaded hand tracking model is not the expected file.")
    os.makedirs(os.path.dirname(MODEL), exist_ok=True)
    with open(MODEL + ".part", "wb") as f:
        f.write(data)
    os.replace(MODEL + ".part", MODEL)


class Tracker:
    def __init__(self):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self.mp = mp
        self.hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=MODEL), running_mode=vision.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6, min_tracking_confidence=0.5))
        self.last = 0

    def __call__(self, picture, now):
        """The 21 points of the hand in a BGR picture, each from 0 to 1, or None."""
        import cv2
        self.last = max(self.last + 1, int(now * 1000))
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=cv2.cvtColor(picture, cv2.COLOR_BGR2RGB))
        found = self.hands.detect_for_video(image, self.last).hand_landmarks
        return [(p.x, p.y) for p in found[0]] if found else None


def track(frames, touch, preview=False, tracker=None):
    import cv2
    import numpy as np
    tracker = tracker or Tracker()
    hand, start, count, begun = None, time.monotonic(), 0, time.monotonic()
    while (data := frames.next()) is not None:
        picture = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if picture is None:
            continue
        hand = hand or Hand(picture.shape[1] / picture.shape[0])
        now = time.monotonic() - start
        points = tracker(picture, now)
        for event in hand.update(points, now):
            touch.handle(event)
        count += 1
        if preview:
            for x, y in points or []:
                cv2.circle(picture, (int(x * picture.shape[1]), int(y * picture.shape[0])), 3, (255, 163, 77), -1)
            cv2.putText(picture, f"{count / (time.monotonic() - begun):.0f} per second  {['open', 'TAP', 'BACK'][hand.pinch]}",
                        (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            cv2.imshow("Glass Pinch (press q to stop)", picture)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    return count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", choices=("auto", "screen", "pad"), default="auto",
                   help="screen: tap what the pointer is on. pad: act like the side touchpad. auto (default): pad on Glass's own cards, screen in apps")
    p.add_argument("--preview", action="store_true", help="show the camera picture on this computer")
    p.add_argument("--serial", help="which Android device to use, from: adb devices")
    a = p.parse_args()
    glass = Glass(a.serial)
    try:
        glass.prepare()
        get_model()
        tracker = Tracker()
        control = glass.start_input()
        camera, head = glass.start_camera()
        touch = Touch(camera, control, a.target)
        if a.target == "auto":
            def watch():
                while True:
                    try:
                        touch.set_front_app(glass.front_app())
                    except Problem:
                        pass
                    time.sleep(0.7)
            threading.Thread(target=watch, daemon=True).start()
        frames = Frames(camera, head)
        frames.start()
        print("Ready. Hold a hand in front of Glass. Press Ctrl+C to stop.")
        track(frames, touch, a.preview, tracker)
        print("Stopped.")
    except KeyboardInterrupt:
        print("\nStopped.")
    except (Problem, OSError) as e:
        sys.exit(f"{e}")
    finally:
        glass.close()


if __name__ == "__main__":
    main()
