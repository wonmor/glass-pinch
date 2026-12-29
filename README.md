# Glass Pinch

Control **Google Glass (Explorer Edition)** with your bare hand, using its own camera. A pointer floats on the
display and follows your hand. Pinch to tap.

> **Early version.** The hand tracking, gestures and computer side are tested with photos and simulated hands.
> It has not been tried on a real Glass yet. Reports are welcome.

| Do this | On Glass |
|---|---|
| Move your hand | The pointer moves. Nothing is pressed. |
| Pinch thumb and index finger | Tap |
| Pinch, move, let go | Drag or swipe |
| Pinch thumb and middle finger | Back |

Glass has no eye tracking, so your hand does the pointing, as with hand control on Meta Quest. The pointer is a
white ring that closes into a blue dot when you pinch, and orange for back. It holds still during a tap, so the tap lands
where you aimed.

## Use it

You need a Glass XE on Android 4.4 with USB debugging on, a USB cable, and a Linux computer with Python 3.

    sudo apt install adb python3-venv
    git clone https://github.com/wonmor/glass-pinch
    cd glass-pinch
    ./run.sh

The first run sets up hand tracking and installs a small helper on Glass. Press Ctrl + C to stop.

| Option | Does |
|---|---|
| `--preview` | Shows what the camera sees, with your hand marked |
| `--target screen` | Always taps what the pointer is on |
| `--target pad` | Always acts like the touchpad on the side of Glass |
| `--serial ID` | Chooses a device when several are connected |

By default it picks the target itself. Glass's own cards only understand the side touchpad, so there a pinch
taps the card you see, wherever the pointer is. In other apps it taps what you point at.

## How it works

Glass is too slow to track hands itself. The helper sends its camera pictures (about 640 pixels wide) over USB, the computer finds
your hand with [MediaPipe](https://github.com/google-ai-edge/mediapipe), and sends back the pointer and taps.
On a Pixelbook Go it handled about 20 pictures a second.

- Camera pictures stay between Glass and your computer. They are not saved or sent anywhere.
- The camera is on only while the program runs. When it stops or the cable comes out, the helper stops too.
- The helper accepts connections only from USB debugging, so other apps on Glass cannot watch or tap through it.

## Good to know

- It works only while Glass is plugged in.
- Other camera apps cannot use the camera at the same time, including [Glass Capture](https://github.com/wonmor/glass-capture).
- Glass gets warm and its battery drains faster with the camera on.
- Good light and a plain background help. Keep your whole hand in view.
- To adjust the feel, change the numbers at the top of `gestures.py`.
- To remove the helper: `adb uninstall com.glasspinch`

## Develop

    .venv/bin/python -m unittest test_gestures test_link
    android/build.sh    # rebuilds glass-pinch.apk; uninstall the old helper first

MIT licence. MediaPipe and its hand model are downloaded separately (Apache 2.0). Google Glass is a trademark of
Google LLC, and Meta Quest of Meta Platforms, Inc. This project is not affiliated with either.
