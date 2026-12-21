# Hand Mouse Controller

Local Windows desktop app that moves and clicks the mouse from a regular webcam using real-time hand tracking. This is a native desktop program, not a web app.

The interface is **AirMenu**: a transparent floating rail of frosted circles with a silver / amber-gold slide-out. A compact hand-view mini-screen opens in the bottom-right corner on startup so you can see tracking immediately. Summon the menu from anywhere and the **Apps** panel opens first.

## What it does

- Tracks one hand with MediaPipe Tasks `HandLandmarker`.
- Defaults to a stable palm / knuckle cursor anchor so curling into a pinch does not pull the cursor down.
- Freezes the cursor as a pinch approaches, then unlocks on release or when a drag starts moving.
- Smooths motion with a One Euro Filter and a dead zone so hovering stays steady.
- Supports multi-monitor Windows desktops, including displays at negative X/Y.
- Enables per-monitor DPI awareness before Tk starts so the cursor can cover the real desktop and Monitor 2.
- Starts with OS mouse control **paused**. AirMenu still tracks the hand.
- OS cursor movement and clicks stay off until you enable **Link** (`F8`, `Ctrl+Shift+Space`, or the Link button).
- The default active zone margin is `0.19`, so moving the hand across the tracking box reaches every edge and corner of the physical screen without pushing the hand out of the webcam frame.
- Pinch clicks use palm-scaled distances, a short settle time after the hand appears, and reject fists, resting hands, and one-frame glitches.

## Gestures

| Action | Gesture |
| --- | --- |
| Move cursor | Index finger up, middle / ring / pinky curled (`Move: Index Up`) |
| Left click | Thumb + index pinch, then release (`Click: Thumb+Index`) |
| Click and drag | Hold thumb + middle pinch, move, then release (`Drag: Thumb+Middle`) |
| Double click | Two quick thumb + index pinches |
| Right click | Thumb + ring finger pinch |
| Scroll | Two-finger vertical slide (touch mode) |
| Summon AirMenu | Downward flick with two fingers or an open hand, `F7`, or `Ctrl+Shift+A` |
| Hide AirMenu | Upward flick, **Hide**, or `F7` |
| Pause / resume OS mouse | AirMenu **Link**, `Ctrl+Shift+Space`, or `F8` (starts paused) |
| Cycle monitors | `F9` or `Ctrl+Shift+M` |
| Quit | Tray icon, or `Ctrl+Shift+Q` |

If the hand leaves the frame or OS control is paused, any held mouse button is released automatically.

## AirMenu

On Windows the tracker runs in the background. Summoning opens only the borderless, always-on-top translucent menu on the active monitor, near the cursor. The desktop shows through around the circles and between the rail and the panel. Hide clears the screen completely.

The circular rail:

1. **Apps** (default panel whenever the menu is summoned)
2. Link / Control
3. Screens
4. Macros
5. Camera mini-window (shown on startup; **Cam** or **×** toggles it)
6. Calibration, including **Sound Effects** and **Update Now**
7. Hide

### Apps panel

- **Open windows**: on Windows, AirMenu enumerates visible top-level desktop windows with `EnumWindows`, skipping tool windows, invisible windows, and AirMenu itself. Tap a row to restore and focus that window (`ShowWindow` + `SetForegroundWindow`).
- **Pinned apps**: Browser, File Explorer, Calculator, Notepad, and Terminal by default. **+ Add App** opens a file dialog for `.exe` / `.lnk` / `.bat`. Each pin has a remove button.
- Demo / Linux mode shows realistic sample open windows so the panel is easy to try without Win32.
- Original crystalline UI chimes play for summon, dismiss, select, hover, and pinch-click. They are synthesized in-app, and **Sound Effects** is saved in config.

### Macros panel

Tap a macro to fire it at the previously active Windows app. Starter macros: Copy, Paste, Undo, Switch App, New Tab, Close Tab, Screenshot, Play / Pause, and Mute. **+ Add Macro** saves a name and key combo such as `ctrl+shift+t`, `win+d`, `alt+f4`, or `f5`. Each row has a delete `×`. Macros persist in `%APPDATA%\HandMouseController\config.json`.

## Monitor modes

- **Edge Jump** (default with 2+ displays): full precision on one monitor. Hold the hand at a shared edge for about 0.3s to warp to the neighbor.
- **Span All Monitors**: one sweep crosses the whole virtual desktop.
- **Lock to Display N**: tap a display tile to stay on that screen. Switching displays warps the cursor to that monitor’s center.

## Windows setup

1. Install [Python 3.10–3.13](https://www.python.org/downloads/) and tick **Add python.exe to PATH**. Keep the Tcl/Tk option enabled.
2. Download or clone [github.com/aidanvupham-cloud/airmenu](https://github.com/aidanvupham-cloud/airmenu) and unzip it.
3. Double-click `run.bat`.

`run.bat` creates a local `.venv`, installs `requirements.txt`, and launches the app. On first run the official `hand_landmarker.task` model is downloaded automatically.

## Updates

Future updates do not need Git.

- Double-click `update.bat`. It checks `aidanvupham-cloud/airmenu` on `main`, downloads the latest zip, and replaces app files while keeping `.venv`, downloaded models, and `%APPDATA%\HandMouseController\config.json`.
- Or open AirMenu, tap **Tune**, then **Check for Updates** or **Update Now**. Restart AirMenu after a successful update.
- `requirements.txt` is reinstalled only when that file actually changed.

The updater stores the installed commit in `.airmenu_version`. Use `update.bat --force` to reinstall even when the commit already matches.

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
- Sound Effects
- Show camera on start
- Active zone margin
- Smoothing
- Dead zone
- Pinch sensitivity
- Pinned apps list
- Macros list

## Tests

```bat
python -m pytest
```

## Requirements

Windows, Python 3.10–3.13, a webcam, and the free packages in `requirements.txt`. No paid APIs.
