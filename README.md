# Hand Mouse Controller

Local Windows desktop app that moves and clicks the mouse from a regular webcam using real-time hand tracking. This is a native desktop program, not a web app.

## What it does

- Tracks one hand with MediaPipe Tasks `HandLandmarker` and maps the index finger to the Windows cursor.
- Smooths motion with a One Euro Filter and a dead zone so hovering stays steady.
- Uses an adjustable active tracking box so comfortable hand motion reaches every screen edge.
- Mirrors the camera by default, with a toggle.
- Starts **paused** so the mouse is never taken over until you press Start.

## Gestures

| Action | Gesture |
| --- | --- |
| Move cursor | Point with the index finger |
| Left click | Thumb + index pinch, then release |
| Click and drag | Hold the thumb + index pinch, move, then release |
| Double click | Two quick thumb + index pinches |
| Right click | Thumb + middle finger pinch |
| Pause / resume | **Start/Pause** button, `Ctrl+Shift+Space`, or `F8` |

If the hand leaves the frame or tracking is paused, any held mouse button is released automatically.

## Windows setup

1. Install [Python 3.10–3.13](https://www.python.org/downloads/) and tick **Add python.exe to PATH**. Keep the Tcl/Tk option enabled.
2. Unzip this project.
3. Double-click `run.bat`.

`run.bat` creates a local `.venv`, installs `requirements.txt`, and launches the app. On first run the official `hand_landmarker.task` model is downloaded automatically.

Manual start:

```bat
py -3 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m hand_mouse
```

Demo mode (no webcam, synthetic hand, mouse is not moved):

```bat
python -m hand_mouse --demo
```

## Settings

The right-hand panel stores these in `%APPDATA%\HandMouseController\config.json`:

- Camera selector
- Mirror toggle
- Active zone margin
- Smoothing
- Dead zone
- Pinch sensitivity

## Tests

```bat
python -m pytest
```

## Requirements

Windows, Python 3.10–3.13, a webcam, and the free packages in `requirements.txt`. No paid APIs.
