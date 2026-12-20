# Hand Mouse Controller

Local Windows desktop app that moves and clicks the mouse from a regular webcam using real-time hand tracking. This is a native desktop program, not a web app.

## What it does

- Tracks one hand with MediaPipe Tasks `HandLandmarker`.
- Defaults to a stable palm / knuckle cursor anchor so curling into a pinch does not pull the cursor down.
- Freezes the cursor as a pinch approaches, then unlocks on release or when a drag starts moving.
- Smooths motion with a One Euro Filter and a dead zone so hovering stays steady.
- Supports multi-monitor Windows desktops, including displays at negative X/Y.
- Starts with OS mouse control **paused**. The holographic HUD still tracks the hand.

## Gestures

| Action | Gesture |
| --- | --- |
| Move cursor | Move the palm / index knuckle |
| Left click | Thumb + index pinch, then release |
| Click and drag | Hold the thumb + index pinch, move, then release |
| Double click | Two quick thumb + index pinches |
| Right click | Thumb + middle finger pinch |
| Pause / resume OS mouse | **Engage OS Link**, `Ctrl+Shift+Space`, or `F8` |
| Cycle monitors | `F9` or `Ctrl+Shift+M` |

If the hand leaves the frame or OS control is paused, any held mouse button is released automatically.

## Monitor modes

- **Edge Jump** (default with 2+ displays): full precision on one monitor. Hold the hand at a shared edge for about 0.3s to warp to the neighbor.
- **Span All Monitors**: one sweep crosses the whole virtual desktop.
- **Lock to Display N**: click a `MON` tile to stay on that screen.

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

Demo mode (synthetic hand, simulated dual monitors, mouse is not moved):

```bat
python -m hand_mouse --demo
```

## Settings

Calibration HUD stores these in `%APPDATA%\HandMouseController\config.json`:

- Camera selector
- Mirror toggle
- Cursor anchor (`palm` or `index`)
- Pre-pinch lock
- Monitor mode and locked display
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
