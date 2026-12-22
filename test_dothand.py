"""Tests for the gesture logic. Run with:  python -m unittest test_dothand -v"""
import random
import unittest
from collections import namedtuple

import dothand as d

P = namedtuple('P', 'x y')


def hand(index=False, middle=False, ring=False, pinky=False,
         tip=(0.5, 0.5), lift=0.0, pinch=None):
    """Synthetic 21-landmark hand. Wrist at (0.5, 0.8); a finger is up if its tip is at y 0.5."""
    lm = [P(0.2, 0.9)] * 21          # thumb far away by default
    lm[0] = P(0.5, 0.8)              # wrist
    lm[9] = P(0.5, 0.6)              # middle knuckle -> hand scale 0.2
    for tip_i, pip_i, up in ((8, 6, index), (12, 10, middle), (16, 14, ring), (20, 18, pinky)):
        lm[pip_i] = P(0.5, 0.6)
        lm[tip_i] = P(0.5, 0.5 - lift) if up else P(0.5, 0.68)
    if index:
        lm[8] = P(tip[0], tip[1] - lift)
    if pinch == 'index':
        lm[4] = P(lm[8].x + 0.01, lm[8].y + 0.01)
    elif pinch == 'middle':
        lm[4] = P(lm[12].x + 0.01, lm[12].y + 0.01)
    return lm


class FakeMouse:
    def __init__(self):
        self.calls = []

    def move(self, x, y): self.calls.append(('move', x, y))
    def left_click(self): self.calls.append('left')
    def right_click(self): self.calls.append('right')
    def drag_start(self): self.calls.append('down')
    def drag_end(self): self.calls.append('up')
    def scroll(self, n): self.calls.append(('scroll', n))


class PinchTests(unittest.TestCase):
    def test_hysteresis_stops_flicker(self):
        p = d.Pinch()
        self.assertEqual(p.update(0.3), (False, False))   # above ON: stays open
        self.assertEqual(p.update(0.2), (True, False))    # closes below ON
        self.assertEqual(p.update(0.3), (False, False))   # between ON and OFF: stays closed
        self.assertTrue(p.on)
        self.assertEqual(p.update(0.45), (False, True))   # opens above OFF


class ClickTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def test_quick_pinch_clicks_once(self):
        self.c.step(hand(index=True, pinch='index'), 0.0)
        self.c.step(hand(index=True), 0.1)
        self.assertEqual(self.m.calls, ['left'])

    def test_cooldown_blocks_double_click(self):
        self.c.step(hand(index=True, pinch='index'), 0.0)
        self.c.step(hand(index=True), 0.1)               # click 1
        self.c.step(hand(index=True, pinch='index'), 0.2)
        self.c.step(hand(index=True), 0.25)              # inside cooldown: suppressed
        self.assertEqual(self.m.calls, ['left'])
        self.c.step(hand(index=True, pinch='index'), 0.6)
        self.c.step(hand(index=True), 0.7)               # after cooldown: fires
        self.assertEqual(self.m.calls, ['left', 'left'])

    def test_hold_becomes_drag_and_drops_on_release(self):
        self.c.step(hand(index=True, pinch='index'), 0.0)
        self.c.step(hand(index=True, pinch='index'), 0.2)     # not held long enough yet
        self.assertEqual(self.m.calls, [])
        _, _, g = self.c.step(hand(index=True, pinch='index'), 0.35)
        self.assertEqual(self.m.calls, ['down'])
        self.assertEqual(g, 'DRAG')
        self.c.step(hand(index=True), 0.5)
        self.assertEqual(self.m.calls, ['down', 'up'])        # drop, no click

    def test_right_click_on_middle_pinch(self):
        self.c.step(hand(middle=True, pinch='middle'), 0.0)
        self.c.step(hand(middle=True), 0.1)
        self.assertEqual(self.m.calls, ['right'])

    def test_cursor_freezes_during_quick_pinch(self):
        _, move, g = self.c.step(hand(index=True, pinch='index'), 0.0)
        self.assertFalse(move)
        self.assertEqual(g, 'PINCH')
        _, move, _ = self.c.step(hand(index=True), 0.1)
        self.assertTrue(move)

    def test_losing_hand_releases_a_held_drag(self):
        self.c.step(hand(index=True, pinch='index'), 0.0)
        self.c.step(hand(index=True, pinch='index'), 0.4)     # dragging
        self.c.step(None, 0.5)                                # hand leaves frame
        self.assertEqual(self.m.calls, ['down', 'up'])


class ScrollTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def test_two_fingers_up_scrolls_up(self):
        self.c.step(hand(index=True, middle=True), 0.0)
        _, move, g = self.c.step(hand(index=True, middle=True, lift=0.1), 0.05)
        self.assertEqual(self.m.calls, [('scroll', 1)])
        self.assertFalse(move)
        self.assertEqual(g, 'SCROLL')

    def test_two_fingers_down_scrolls_down(self):
        # The synthetic wrist is fixed, so keep the downward move small enough that the
        # fingers still count as extended (a real hand moves as a unit).
        self.c.step(hand(index=True, middle=True), 0.0)
        self.c.step(hand(index=True, middle=True, lift=-0.05), 0.05)
        self.assertEqual(self.m.calls, [('scroll', -1)])

    def test_small_movement_inside_deadzone_is_ignored(self):
        self.c.step(hand(index=True, middle=True), 0.0)
        self.c.step(hand(index=True, middle=True, lift=0.005), 0.05)
        self.assertEqual(self.m.calls, [])


class FistTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def test_fist_toggles_pause_with_cooldown(self):
        open_hand = hand(index=True)
        fist = hand()
        self.c.step(open_hand, 0.0)
        _, _, g = self.c.step(fist, 0.1)
        self.assertTrue(self.c.paused)
        self.assertEqual(g, 'PAUSED')
        self.c.step(open_hand, 0.2)
        self.c.step(fist, 0.3)                 # inside cooldown: still paused
        self.assertTrue(self.c.paused)
        self.c.step(open_hand, 1.5)
        self.c.step(fist, 1.6)                 # after cooldown: resumes
        self.assertFalse(self.c.paused)

    def test_paused_ignores_pinch(self):
        self.c.step(hand(index=True), 0.0)
        self.c.step(hand(), 0.1)                       # pause
        self.c.step(hand(index=True, pinch='index'), 0.2)
        self.c.step(hand(index=True), 0.3)
        self.assertEqual(self.m.calls, [])


class SmoothingTests(unittest.TestCase):
    def test_one_euro_reduces_jitter(self):
        random.seed(1)
        f = d.OneEuro()
        raw, out = [], []
        for i in range(120):
            x = 0.5 + random.uniform(-0.01, 0.01)
            raw.append(x)
            out.append(f(x, i / 30.0))
        def spread(v):
            mean = sum(v[30:]) / len(v[30:])
            return sum((a - mean) ** 2 for a in v[30:]) ** 0.5
        self.assertLess(spread(out), spread(raw))

    def test_one_euro_tracks_steady_motion(self):
        f = d.OneEuro()
        v = 0.0
        for i in range(90):                    # hand moving steadily right
            v = f(i * 0.01, i / 30.0)
        self.assertAlmostEqual(v, 0.89, delta=0.05)


class BoxTests(unittest.TestCase):
    def test_active_box_maps_to_full_range(self):
        x0, x1, y0, y1 = d.ACTIVE_BOX
        self.assertEqual(d.box_coords(x0, y0), (0.0, 0.0))
        self.assertEqual(d.box_coords(x1, y1), (1.0, 1.0))
        self.assertEqual(d.box_coords(0.0, 1.0), (0.0, 1.0))   # outside is clamped


if __name__ == '__main__':
    unittest.main()
