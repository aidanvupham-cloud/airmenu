# Hand Mouse Controller

Local Windows desktop app that moves and clicks the mouse from a regular webcam using real-time hand tracking. This is a native desktop program, not a web app.

The interface is **AirMenu**: a frosted white / silver floating rail with amber-gold highlights. Summon it and the **Apps** panel opens first, so you can switch to a running window or launch a pinned app with one tap.

## What it does

- Tracks one hand with MediaPipe Tasks `HandLandmarker`.
- Defaults to a stable palm / knuckle cursor anchor so curling into a pinch does not pull the cursor down.
- Freezes the cursor as a pinch approaches, then unlocks on release or when a drag starts moving.
- Smooths motion with a One Euro Filter and a dead zone so hovering stays steady.
- Supports multi-monitor Windows desktops, including displays at negative X/Y.
- Enables per-monitor DPI awareness before Tk starts so the cursor can cover the real desktop and Monitor 2.
- Starts with OS mouse control **paused**. AirMenu still tracks the hand.

## Gestures

| Action | Gesture |
| --- | --- |
| Move cursor | Move the palm / index knuckle |
| Left click | Thumb + index pinch, then release |
| Click and drag | Hold the thumb + index pinch, move, then release |
| Double click | Two quick thumb + index pinches |
| Right click | Thumb + middle finger pinch |
| Scroll | Two-finger vertical slide (touch mode) |
| Summon / hide AirMenu | Two-finger swipe down, `F7`, or `Ctrl+Shift+A` |
| Pause / resume OS mouse | AirMenu **Link**, `Ctrl+Shift+Space`, or `F8` |
| Cycle monitors | `F9` or `Ctrl+Shift+M` |

If the hand leaves the frame or OS control is paused, any held mouse button is released automatically.

## AirMenu

The circular rail sits on the right edge of the desktop:

1. **Apps** (default panel whenever the menu is summoned)
2. Link / Control
3. Screens
4. Quick actions
5. Camera mini-window
6. Calibration
7. Hide

### Apps panel

- **Open windows**: on Windows, AirMenu enumerates visible top-level desktop windows with `EnumWindows`, skipping tool windows, invisible windows, and AirMenu itself. Tap a row to restore and focus that window (`ShowWindow` + `SetForegroundWindow`).
- **Pinned apps**: Browser, File Explorer, Calculator, Notepad, and Terminal by default. **+ Add App** opens a file dialog for `.exe` / `.lnk` / `.bat`. Each pin has a remove button.
- Demo / Linux mode shows realistic sample open windows so the panel is easy to try without Win32.

## Monitor modes

- **Edge Jump** (default with 2+ displays): full precision on one monitor. Hold the hand at a shared edge for about 0.3s to warp to the neighbor.
- **Span All Monitors**: one sweep crosses the whole virtual desktop.
- **Lock to Display N**: tap a display tile to stay on that screen. Switching displays warps the cursor to that monitor’s center.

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

Demo mode (synthetic hand, simulated dual monitors, sample apps, mouse is not moved):

```bat
python -m hand_mouse --demo
```

## Settings

AirMenu stores these in `%APPDATA%\HandMouseController\config.json`:

- Camera selector
- Mirror toggle
- Cursor anchor (`palm` or `index`)
- Pre-pinch lock
- Monitor mode and locked display
- Touch mode and two-finger scroll
- Active zone margin
- Smoothing
- Dead zone
- Pinch sensitivity
- Pinned apps list

## Tests

```bat
python -m pytest
```

## Requirements

Windows, Python 3.10–3.13, a webcam, and the free packages in `requirements.txt`. No paid APIs.
