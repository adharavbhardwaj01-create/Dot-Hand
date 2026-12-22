#!/usr/bin/env python3
"""
DOTHAND: control your computer with hand gestures through the webcam.

Part of the DotShield family: black ground, white dots, one red signal for live state.
Frames stay in memory. Nothing is written to disk.

Run:   python dothand.py
Quit:  press Q in the preview window
"""

import math
import time

# =============================================================================
# CONFIG: tweak these
# =============================================================================
CAMERA_INDEX = 0                     # 0 = default webcam
CAM_WIDTH, CAM_HEIGHT = 640, 360     # lower = less CPU
ACTIVE_FPS = 30                      # loop rate while a hand is in view
IDLE_FPS = 5                         # loop rate after IDLE_SEC with no hand
IDLE_SEC = 3.0
MIRROR = True                        # flip the camera so movement feels natural

# The centre of the camera frame (x0, x1, y0, y1 as fractions) mapped to the full screen.
# A smaller box means less arm movement; a larger box means finer control.
ACTIVE_BOX = (0.2, 0.8, 0.2, 0.8)

# Cursor smoothing (One Euro filter, applied to the active-box coordinates 0..1).
# Lower SMOOTH_MIN_CUTOFF = steadier but laggier. Higher SMOOTH_BETA = less lag on fast moves.
SMOOTH_MIN_CUTOFF = 1.0
SMOOTH_BETA = 0.5

# Pinch distances are relative to hand size, so they hold at any distance from the camera.
PINCH_ON = 0.25                      # closer than this = pinched
PINCH_OFF = 0.40                     # further than this = released (the gap stops flicker)
HOLD_SEC = 0.30                      # pinch held longer than this = drag instead of click
CLICK_COOLDOWN = 0.35                # seconds between clicks, so one pinch never fires twice

# Scroll: two fingers up and down
SCROLL_DEADZONE = 0.015              # hand movement (fraction of frame height) ignored
SCROLL_GAIN = 12.0                   # scroll units per unit of movement
SCROLL_INVERT = False                # True = hand up scrolls down

# Closed fist = pause / resume
FIST_COOLDOWN = 1.0                  # seconds between toggles

# MediaPipe
DETECT_CONFIDENCE = 0.6
TRACK_CONFIDENCE = 0.5

# =============================================================================
# Smoothing
# =============================================================================
class OneEuro:
    """Adaptive low-pass filter: steady when the hand is still, responsive when it moves."""

    def __init__(self, min_cutoff=SMOOTH_MIN_CUTOFF, beta=SMOOTH_BETA, d_cutoff=1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.x = None
        self.dx = 0.0
        self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x, t):
        if self.x is None:
            self.x, self.t = x, t
            return x
        dt = max(t - self.t, 1e-3)
        self.t = t
        dx = (x - self.x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self.dx = a_d * dx + (1.0 - a_d) * self.dx
        cutoff = self.min_cutoff + self.beta * abs(self.dx)
        a = self._alpha(cutoff, dt)
        self.x = a * x + (1.0 - a) * self.x
        return self.x


# =============================================================================
# Hand geometry (pure functions on MediaPipe landmarks: .x and .y, 0..1)
# =============================================================================
def _d(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def hand_scale(lm):
    """Wrist to middle knuckle: a stable measure of hand size in the frame."""
    return max(_d(lm[0], lm[9]), 1e-6)


def pinch_ratio(lm, a, b):
    """Distance between two landmarks, relative to hand size."""
    return _d(lm[a], lm[b]) / hand_scale(lm)


FINGERS = {'index': (8, 6), 'middle': (12, 10), 'ring': (16, 14), 'pinky': (20, 18)}


def finger_extended(lm, tip, pip):
    """A finger is extended when its tip sits clearly further from the wrist than its middle joint."""
    return _d(lm[0], lm[tip]) > 1.15 * _d(lm[0], lm[pip])


def read_pose(lm):
    return {name: finger_extended(lm, tip, pip) for name, (tip, pip) in FINGERS.items()}


class Pinch:
    """Pinch with hysteresis: closes below PINCH_ON, opens above PINCH_OFF."""

    def __init__(self):
        self.on = False

    def update(self, ratio):
        """Returns (pressed, released) edges for this frame."""
        before = self.on
        if self.on:
            if ratio > PINCH_OFF:
                self.on = False
        elif ratio < PINCH_ON:
            self.on = True
        return (self.on and not before), (before and not self.on)


# =============================================================================
# Gesture controller: pure logic, no screen access, so it can be tested
# =============================================================================
class Controller:
    def __init__(self, mouse):
        self.m = mouse
        self.index = Pinch()
        self.middle = Pinch()
        self.dragging = False
        self.press_t = 0.0
        self.last_click = -1e9
        self.last_right = -1e9
        self.last_fist_t = -1e9
        self.fist_prev = False
        self.paused = False
        self.scroll_y = None
        self.scroll_acc = 0.0
        self.gesture = 'CURSOR'

    def _end_drag(self):
        if self.dragging:
            self.m.drag_end()
            self.dragging = False

    def release_all(self):
        """Never leave a button held down when the hand disappears or the app quits."""
        self._end_drag()
        self.index.on = False
        self.middle.on = False
        self.scroll_y = None
        self.scroll_acc = 0.0

    def step(self, lm, now):
        """
        Feed one frame of landmarks (or None).
        Returns (point, move, gesture): point is the index tip (0..1, mirrored frame),
        move says whether the cursor should follow it this frame, gesture is the label to show.
        """
        if lm is None:
            self.release_all()
            self.gesture = 'NO HAND'
            return None, False, self.gesture

        pose = read_pose(lm)
        fist = not any(pose.values())
        if fist and not self.fist_prev and now - self.last_fist_t >= FIST_COOLDOWN:
            self.last_fist_t = now
            self.paused = not self.paused
        self.fist_prev = fist

        point = (lm[8].x, lm[8].y)

        if self.paused or fist:
            self._end_drag()
            self.index.on = False
            self.middle.on = False
            self.scroll_y = None
            self.gesture = 'PAUSED' if self.paused else 'FIST'
            return point, False, self.gesture

        index_press, index_release = self.index.update(pinch_ratio(lm, 4, 8))
        middle_press, _ = self.middle.update(pinch_ratio(lm, 4, 12))

        # Right click: thumb + middle pinch. Index pinch takes priority.
        if middle_press and not self.index.on and now - self.last_right >= CLICK_COOLDOWN:
            self.m.right_click()
            self.last_right = now

        # Scroll: index and middle up, ring and pinky down. The cursor holds still while scrolling.
        scrolling = pose['index'] and pose['middle'] and not pose['ring'] and not pose['pinky']
        if scrolling and not self.index.on and not self.middle.on:
            ys = (lm[8].y + lm[12].y) / 2.0
            if self.scroll_y is not None:
                self.scroll_acc += ys - self.scroll_y
                if abs(self.scroll_acc) > SCROLL_DEADZONE:
                    sign = 1 if SCROLL_INVERT else -1      # hand up (y falls) = scroll up
                    n = int(round(sign * self.scroll_acc * SCROLL_GAIN))
                    if n != 0:
                        self.m.scroll(n)
                        self.scroll_acc = 0.0
            self.scroll_y = ys
            self.gesture = 'SCROLL'
            return point, False, self.gesture
        self.scroll_y = None
        self.scroll_acc = 0.0

        # Left click, quick pinch or pinch-and-hold drag.
        if index_press:
            self.press_t = now
        if self.index.on and not self.dragging and now - self.press_t >= HOLD_SEC:
            self.m.drag_start()
            self.dragging = True
        if index_release:
            if self.dragging:
                self._end_drag()
            elif now - self.last_click >= CLICK_COOLDOWN:
                self.m.left_click()
                self.last_click = now

        if self.dragging:
            self.gesture = 'DRAG'
        elif self.index.on:
            self.gesture = 'PINCH'
        elif self.middle.on:
            self.gesture = 'RIGHT CLICK'
        else:
            self.gesture = 'CURSOR'

        # Freeze the cursor during a quick pinch so the click lands where you aimed.
        move = self.dragging or not self.index.on
        return point, move, self.gesture


class Mouse:
    """Thin wrapper over pyautogui so the controller can be tested without a screen."""

    def __init__(self, pag):
        self.pag = pag

    def move(self, x, y):
        self.pag.moveTo(x, y, duration=0)

    def left_click(self):
        self.pag.click(button='left')

    def right_click(self):
        self.pag.click(button='right')

    def drag_start(self):
        self.pag.mouseDown(button='left')

    def drag_end(self):
        self.pag.mouseUp(button='left')

    def scroll(self, n):
        self.pag.scroll(n)


def box_coords(x, y):
    """Map a camera-frame point into the active box, clamped to 0..1."""
    x0, x1, y0, y1 = ACTIVE_BOX
    nx = min(max((x - x0) / (x1 - x0), 0.0), 1.0)
    ny = min(max((y - y0) / (y1 - y0), 0.0), 1.0)
    return nx, ny


# =============================================================================
# DotShield identity: 5x7 dot-matrix face, black ground, one red signal colour
# =============================================================================
BLANK = ['00000'] * 7
FONT = {
    'A': ['01110', '10001', '10001', '11111', '10001', '10001', '10001'],
    'B': ['11110', '10001', '10001', '11110', '10001', '10001', '11110'],
    'C': ['01110', '10001', '10000', '10000', '10000', '10001', '01110'],
    'D': ['11110', '10001', '10001', '10001', '10001', '10001', '11110'],
    'E': ['11111', '10000', '10000', '11110', '10000', '10000', '11111'],
    'F': ['11111', '10000', '10000', '11110', '10000', '10000', '10000'],
    'G': ['01110', '10001', '10000', '10111', '10001', '10001', '01111'],
    'H': ['10001', '10001', '10001', '11111', '10001', '10001', '10001'],
    'I': ['11111', '00100', '00100', '00100', '00100', '00100', '11111'],
    'J': ['00111', '00010', '00010', '00010', '00010', '10010', '01100'],
    'K': ['10001', '10010', '10100', '11000', '10100', '10010', '10001'],
    'L': ['10000', '10000', '10000', '10000', '10000', '10000', '11111'],
    'M': ['10001', '11011', '10101', '10101', '10001', '10001', '10001'],
    'N': ['10001', '11001', '10101', '10011', '10001', '10001', '10001'],
    'O': ['01110', '10001', '10001', '10001', '10001', '10001', '01110'],
    'P': ['11110', '10001', '10001', '11110', '10000', '10000', '10000'],
    'Q': ['01110', '10001', '10001', '10001', '10101', '10010', '01101'],
    'R': ['11110', '10001', '10001', '11110', '10100', '10010', '10001'],
    'S': ['01111', '10000', '10000', '01110', '00001', '00001', '11110'],
    'T': ['11111', '00100', '00100', '00100', '00100', '00100', '00100'],
    'U': ['10001', '10001', '10001', '10001', '10001', '10001', '01110'],
    'V': ['10001', '10001', '10001', '10001', '10001', '01010', '00100'],
    'W': ['10001', '10001', '10001', '10101', '10101', '10101', '01010'],
    'X': ['10001', '10001', '01010', '00100', '01010', '10001', '10001'],
    'Y': ['10001', '10001', '01010', '00100', '00100', '00100', '00100'],
    'Z': ['11111', '00001', '00010', '00100', '01000', '10000', '11111'],
    ' ': BLANK,
}

WINDOW = 'DOTHAND'
WHITE_BGR = (255, 255, 255)
RED_BGR = (33, 25, 215)          # #d71921 in BGR
DIM_BGR = (115, 115, 115)
RED_STATES = {'PINCH', 'DRAG', 'RIGHT CLICK', 'PAUSED'}   # red only for live state


def dot_text(cv2, img, text, x, y, pitch, color):
    """Draw text as a 5x7 dot matrix. Returns nothing; draws onto img."""
    for n, ch in enumerate(text.upper()):
        rows = FONT.get(ch, BLANK)
        for r, row in enumerate(rows):
            for c, bit in enumerate(row):
                if bit == '1':
                    cx = int(x + (n * 6 + c) * pitch + pitch / 2)
                    cy = int(y + r * pitch + pitch / 2)
                    cv2.circle(img, (cx, cy), max(1, int(pitch * 0.4)), color, -1)


def render_preview(cv2, np, frame, lm, gesture, fps, mode):
    h, w = frame.shape[:2]
    img = (frame.astype(np.float32) * 0.35).astype(np.uint8)   # dim the camera feed

    # Active box as a dotted outline
    x0, x1, y0, y1 = ACTIVE_BOX
    bx0, bx1, by0, by1 = int(x0 * w), int(x1 * w), int(y0 * h), int(y1 * h)
    for x in range(bx0, bx1, 8):
        cv2.circle(img, (x, by0), 1, DIM_BGR, -1)
        cv2.circle(img, (x, by1), 1, DIM_BGR, -1)
    for y in range(by0, by1, 8):
        cv2.circle(img, (bx0, y), 1, DIM_BGR, -1)
        cv2.circle(img, (bx1, y), 1, DIM_BGR, -1)

    if lm is not None:
        for p in lm:
            cv2.circle(img, (int(p.x * w), int(p.y * h)), 2, WHITE_BGR, -1)
        tip = {'PINCH': 8, 'DRAG': 8, 'RIGHT CLICK': 12}.get(gesture)
        if tip is not None:
            cv2.circle(img, (int(lm[tip].x * w), int(lm[tip].y * h)), 5, RED_BGR, -1)

    dot_text(cv2, img, 'DOTHAND', 14, 14, 4, WHITE_BGR)
    dot_text(cv2, img, gesture, 14, h - 60, 4,
             RED_BGR if gesture in RED_STATES else WHITE_BGR)
    cv2.putText(img, f'{fps:4.1f} FPS  |  {mode}  |  0 FRAMES SAVED  |  Q TO QUIT',
                (14, h - 14), cv2.FONT_HERSHEY_PLAIN, 1.0, DIM_BGR, 1, cv2.LINE_AA)
    return img


# =============================================================================
# Main loop
# =============================================================================
def main():
    import cv2
    import mediapipe as mp
    import numpy as np
    import pyautogui

    pyautogui.PAUSE = 0
    # Corner targets are valid here; Q in the preview window is the exit.
    pyautogui.FAILSAFE = False
    sw, sh = pyautogui.size()

    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        raise SystemExit('DOTHAND: no camera found. Check CAMERA_INDEX and that no other app is using the webcam.')
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAM_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_HEIGHT)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)          # always the newest frame: lower latency

    hands = mp.solutions.hands.Hands(
        static_image_mode=False,
        max_num_hands=1,
        model_complexity=0,                      # lightest model: cheapest on CPU
        min_detection_confidence=DETECT_CONFIDENCE,
        min_tracking_confidence=TRACK_CONFIDENCE,
    )

    ctrl = Controller(Mouse(pyautogui))
    fx, fy = OneEuro(), OneEuro()
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)

    fps = 0.0
    last = time.monotonic()
    last_hand = last
    try:
        while True:
            t0 = time.monotonic()
            ok, frame = cap.read()
            if not ok:
                raise SystemExit('DOTHAND: the camera stopped sending frames.')
            if MIRROR:
                frame = cv2.flip(frame, 1)

            res = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            lm = res.multi_hand_landmarks[0].landmark if res.multi_hand_landmarks else None
            if lm is not None:
                last_hand = t0

            point, move, gesture = ctrl.step(lm, t0)
            if lm is None:
                fx, fy = OneEuro(), OneEuro()        # fresh filter for the next hand
            else:
                nx, ny = box_coords(*point)
                sx, sy = fx(nx, t0), fy(ny, t0)      # filter every frame, move only when allowed
                if move:
                    ctrl.m.move(int(sx * (sw - 1)), int(sy * (sh - 1)))

            now = time.monotonic()
            fps = 0.9 * fps + 0.1 / max(now - last, 1e-3)
            last = now
            mode = 'ACTIVE' if t0 - last_hand < IDLE_SEC else 'IDLE'

            cv2.imshow(WINDOW, render_preview(cv2, np, frame, lm, gesture, fps, mode))
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

            # Efficiency: cap the loop rate. Idle runs slower.
            target = 1.0 / (ACTIVE_FPS if mode == 'ACTIVE' else IDLE_FPS)
            spare = target - (time.monotonic() - t0)
            if spare > 0:
                time.sleep(spare)
    except KeyboardInterrupt:
        pass
    finally:
        ctrl.release_all()
        hands.close()
        cap.release()
        cv2.destroyAllWindows()


if __name__ == '__main__':
    import sys
    import traceback
    try:
        main()
    except SystemExit as e:
        # Clean, expected messages (for example "no camera found") are printed by the app.
        if e.code not in (None, 0):
            print(e.code)
            input('\nPress Enter to close...')
    except BaseException:
        # Unexpected crash: show the full error so the window does not vanish unread.
        traceback.print_exc()
        print('\nDOTHAND stopped because of the error above.')
        input('Press Enter to close...')
        sys.exit(1)
