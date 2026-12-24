# DOTHAND

Control your computer with hand gestures through the webcam. Built on the DotShield look: black
ground, white dots, one red signal for live state. Frames stay in memory and are never saved.

## Requirements
- Python 3.10 or 3.11 (MediaPipe 0.10.21 ships wheels for these versions)
- A webcam
- Windows, macOS, or Linux with a desktop session

## Setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### Permissions
- **macOS:** allow your terminal (or IDE) under *System Settings > Privacy & Security* for both
  **Camera** and **Accessibility**. Without Accessibility, the cursor will not move.
- **Windows:** run as the same user as the windows you control. Apps that run as administrator
  will not respond to a normal-user process.
- **Linux:** needs an X11 session. pyautogui does not work on pure Wayland.

## Run from source

```bash
python dothand.py
```

A preview window opens. Press **Q** in it to quit.

## Build the Windows .exe

Double-click `build_exe.bat` (or run it from a terminal). It creates a build environment,
installs the requirements and PyInstaller, and writes `dist\DOTHAND.exe`. It needs Python 3.11
(or 3.10) on Windows.

Or let GitHub build it: push a tag such as `v0.1.0`. The workflow in `.github/workflows/build-exe.yml`
runs the tests, builds the exe on Windows, and attaches it to the release. You can also run it
manually from the Actions tab.

Windows SmartScreen may warn that the exe is unsigned. Choose *More info*, then *Run anyway*.
The exe asks for camera access the first time you run it.

## Gestures

| Gesture | Action |
|---|---|
| Index finger up, move hand | Move the cursor |
| Quick pinch, thumb + index | Left click |
| Two quick pinches | Double-click |
| Pinch thumb + middle finger | Right click |
| Closed fist, hold about half a second, then move | Drag. Open your hand to drop |
| Index + middle up, move hand up/down | Scroll |

Holding a pinch does nothing. A click only happens on a quick pinch.
The cursor slows down during a click or scroll, but it never stops dead.
There is no pause. Lower your hand out of the camera's view to stop the cursor.

## Settings

All settings are in the **CONFIG** block at the top of `dothand.py`:

- `ACTIVE_BOX`: the part of the camera frame that maps to the full screen. Widen it if you have to raise your hand high; shrink it for finer control. The preview shows OUT OF RANGE when your fingertip is outside it.
- `PREVIEW_SCALE`: how much bigger the preview window is shown.
- `SMOOTH_MIN_CUTOFF` / `SMOOTH_BETA`: cursor smoothing. Raise `SMOOTH_MIN_CUTOFF` to follow faster, lower it to steady a jittery cursor.
- `FOLLOW_SLOW` / `FOLLOW_FAST` / `SNAP_PX`: how the cursor settles. Lower `FOLLOW_SLOW` for a steadier resting cursor. Raise `FOLLOW_FAST` for quicker big moves.
- `CURSOR_DEADZONE_PX`: ignores tiny hand tremor. Raise it if the cursor creeps when you're still.
- `PINCH_ON` / `PINCH_OFF`: how close the fingers must be to pinch, and how far apart to release. Raise `PINCH_ON` if clicks trigger by accident; lower it if pinches are missed.
- `CLICK_MAX_SEC`: how long a pinch can be held and still count as a click.
- `CLICK_COOLDOWN`: minimum gap between clicks. Raise it if one pinch fires twice.
- `DRAG_START_SEC`: how long a fist must be held before a drag starts.
- `PINCH_CURSOR_GAIN`: how slowly the cursor moves during a click or scroll. Lower it to steady the cursor more; `0` stops it completely.
- `SCROLL_GAIN` / `SCROLL_DEADZONE` / `SCROLL_INVERT`: scroll speed, the dead zone, and direction.
- `MIRROR`: flip the camera so movement feels natural.
- `CAMERA_INDEX`: pick a different camera if you have more than one.
- `ACTIVE_FPS` / `IDLE_FPS` / `IDLE_SEC`: loop rates. Lower them to save CPU.

## Efficiency
- The camera runs at 640×360 by default, and only the newest frame is processed.
- The cursor is driven at 120 Hz, separate from the camera rate, so it moves smoothly.
- The lightest MediaPipe model is used.
- The loop slows to `IDLE_FPS` when no hand has been seen for `IDLE_SEC`.
- The status line shows the live FPS, the mode, and `0 FRAMES SAVED`. Nothing is written to disk.

## Tests

```bash
python -m unittest test_dothand -v
```

The tests cover the gesture logic (clicks, double-click, drag, right click, scroll, smoothing) with
synthetic hand landmarks, so they run without a camera or a screen.

## Troubleshooting
- **`no camera found`:** change `CAMERA_INDEX` to `1`, and close other apps that use the webcam.
- **Cursor jitters:** lower `SMOOTH_MIN_CUTOFF` (e.g. `0.6`).
- **Cursor lags behind fast moves:** raise `SMOOTH_BETA` (e.g. `1.0`).
- **Cursor sticks at the edge:** your hand has left the box. The preview shows OUT OF RANGE. Widen `ACTIVE_BOX`.
- **Clicks misfire:** lower `PINCH_ON` (e.g. `0.2`), or raise `CLICK_COOLDOWN`.
- **Scroll goes the wrong way:** set `SCROLL_INVERT = True`.
- **Double-click doesn't register:** pinch the two clicks within about half a second. Windows also needs the clicks in the same spot.
- **`mediapipe` fails to install:** check your Python version (3.10 or 3.11).
