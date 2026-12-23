"""Tests for the gesture logic. Run with:  python -m unittest test_dothand -v"""
import random
import unittest
from collections import namedtuple

import dothand as d

P = namedtuple('P', 'x y')


def hand(index=False, middle=False, ring=False, pinky=False,
         tip=(0.5, 0.5), lift=0.0, pinch=None):
    """Synthetic 21-landmark hand. Wrist at (0.5, 0.8); an extended finger has its tip at y 0.5."""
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
        self.assertEqual(p.update(d.PINCH_ON + 0.05), (False, False))   # open, above ON
        self.assertEqual(p.update(d.PINCH_ON - 0.05), (True, False))    # closes below ON
        self.assertEqual(p.update(d.PINCH_ON + 0.05), (False, False))   # between ON and OFF: stays closed
        self.assertTrue(p.on)
        self.assertEqual(p.update(d.PINCH_OFF + 0.05), (False, True))   # opens above OFF


class ClickTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def test_quick_pinch_clicks_once(self):
        self.c.step(hand(index=True, pinch='index'), 0.0)
        self.c.step(hand(index=True), 0.1)
        self.assertEqual(self.m.calls, ['left'])

    def test_click_fires_even_with_middle_finger_up(self):
        # Regression: a release with the middle finger up used to be swallowed by the scroll check.
        self.c.step(hand(index=True, middle=True, pinch='index'), 0.0)
        self.c.step(hand(index=True, middle=True), 0.1)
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

    def test_drag_releases_even_with_middle_finger_up(self):
        # Regression: a stuck mouse button happened when the release was swallowed by scroll.
        self.c.step(hand(index=True, middle=True, pinch='index'), 0.0)
        self.c.step(hand(index=True, middle=True, pinch='index'), 0.4)
        self.c.step(hand(index=True, middle=True), 0.5)
        self.assertEqual(self.m.calls, ['down', 'up'])

    def test_right_click_on_middle_pinch(self):
        self.c.step(hand(middle=True, pinch='middle'), 0.0)
        self.c.step(hand(middle=True), 0.1)
        self.assertEqual(self.m.calls, ['right'])

    def test_cursor_freezes_during_quick_pinch(self):
        _, move, g = self.c.step(hand(index=True, pinch='index'), 0.0)
        self.assertFalse(move)
        self.assertEqual(g, 'LEFT CLICK')
        _, move, _ = self.c.step(hand(index=True), 0.1)
        self.assertTrue(move)

    def test_losing_hand_releases_a_held_drag(self):
        self.c.step(hand(index=True, pinch='index'), 0.0)
        self.c.step(hand(index=True, pinch='index'), 0.4)     # dragging
        self.c.step(None, 0.5)                                # hand really gone
        self.assertEqual(self.m.calls, ['down', 'up'])


class PointingTests(unittest.TestCase):
    def test_pointing_keeps_the_cursor_moving_when_middle_is_up(self):
        # Regression: index+middle up used to freeze the cursor straight away.
        m = FakeMouse()
        c = d.Controller(m)
        c.step(hand(index=True, middle=True), 0.0)
        _, move, g = c.step(hand(index=True, middle=True), 0.05)
        self.assertTrue(move)
        self.assertEqual(g, 'CURSOR')

    def test_index_only_pointing_moves_cursor(self):
        m = FakeMouse()
        c = d.Controller(m)
        _, move, g = c.step(hand(index=True), 0.0)
        self.assertTrue(move)
        self.assertEqual(g, 'CURSOR')


class ScrollTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def _start(self):
        # Hold the pose long enough for scrolling to latch.
        self.c.step(hand(index=True, middle=True), 0.0)
        self.c.step(hand(index=True, middle=True), 0.2)

    def test_two_fingers_up_scrolls_up(self):
        self._start()
        _, move, g = self.c.step(hand(index=True, middle=True, lift=0.1), 0.25)
        self.assertEqual(self.m.calls, [('scroll', 1)])
        self.assertFalse(move)
        self.assertEqual(g, 'SCROLL')

    def test_two_fingers_down_scrolls_down(self):
        # The synthetic wrist is fixed, so keep the downward move small enough that the
        # fingers still count as extended (a real hand moves as a unit).
        self._start()
        self.c.step(hand(index=True, middle=True, lift=-0.05), 0.25)
        self.assertEqual(self.m.calls, [('scroll', -1)])

    def test_small_movement_inside_deadzone_is_ignored(self):
        self._start()
        self.c.step(hand(index=True, middle=True, lift=0.005), 0.25)
        self.assertEqual(self.m.calls, [])


class FistTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def test_fist_pauses_only_when_held(self):
        self.c.step(hand(index=True), 0.0)
        _, _, g = self.c.step(hand(), 0.1)        # fist starts, not held yet
        self.assertFalse(self.c.paused)
        self.assertEqual(g, 'FIST')
        self.c.step(hand(), 0.8)                  # held 0.7 s
        self.assertTrue(self.c.paused)
        self.assertEqual(self.c.gesture, 'PAUSED')

    def test_quick_fist_does_nothing(self):
        self.c.step(hand(index=True), 0.0)
        self.c.step(hand(), 0.1)
        self.c.step(hand(index=True), 0.2)        # opened again before the hold time
        self.assertFalse(self.c.paused)

    def test_one_hold_toggles_once(self):
        self.c.step(hand(index=True), 0.0)
        self.c.step(hand(), 0.1)
        self.c.step(hand(), 0.8)                  # paused
        self.c.step(hand(), 1.2)                  # still held: no second toggle
        self.assertTrue(self.c.paused)

    def test_second_hold_resumes(self):
        self.c.step(hand(index=True), 0.0)
        self.c.step(hand(), 0.1)
        self.c.step(hand(), 0.8)                  # paused
        self.c.step(hand(index=True), 1.1)        # open
        self.c.step(hand(), 1.2)
        self.c.step(hand(), 1.9)                  # held again
        self.assertFalse(self.c.paused)

    def test_paused_ignores_pinch(self):
        self.c.step(hand(index=True), 0.0)
        self.c.step(hand(), 0.1)
        self.c.step(hand(), 0.8)                  # paused
        self.c.step(hand(pinch='index'), 1.0)
        self.c.step(hand(index=True), 1.1)
        self.assertEqual(self.m.calls, [])


class PinchPoseTests(unittest.TestCase):
    def test_pinch_with_curled_fingers_is_not_a_fist(self):
        # Regression: a thumb-index pinch often has the other fingers curled, which used to pause.
        m = FakeMouse()
        c = d.Controller(m)
        for i in range(30):                        # one second of holding the pinch
            c.step(hand(pinch='index'), i * 0.03)
        self.assertFalse(c.paused)
        self.assertIn(c.gesture, ('LEFT CLICK', 'DRAG'))   # held long enough becomes a drag

    def test_left_click_with_curled_fingers(self):
        # Regression: the click was lost because the fist check ran first.
        m = FakeMouse()
        c = d.Controller(m)
        c.step(hand(pinch='index'), 0.0)
        c.step(hand(), 0.1)                        # release with curled fingers
        self.assertEqual(m.calls, ['left'])
        self.assertFalse(c.paused)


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
            tail = v[30:]
            mean = sum(tail) / len(tail)
            return sum((a - mean) ** 2 for a in tail) ** 0.5
        self.assertLess(spread(out), spread(raw))

    def test_one_euro_tracks_steady_motion(self):
        f = d.OneEuro()
        v = 0.0
        for i in range(90):                    # hand moving steadily right
            v = f(i * 0.01, i / 30.0)
        self.assertAlmostEqual(v, 0.89, delta=0.05)


class CursorFollowerTests(unittest.TestCase):
    def test_converges_on_target(self):
        f = d.CursorFollower(0, 0)
        f.set_target(500, 300)
        for _ in range(240):                      # 2 seconds at 120 Hz
            f.update(1 / 120)
        self.assertLess(abs(f.x - 500), 2)
        self.assertLess(abs(f.y - 300), 2)

    def test_still_hand_does_not_drift(self):
        f = d.CursorFollower(100, 100)
        f.set_target(100.4, 100.3)                # sub-pixel hand noise
        self.assertIsNone(f.update(1 / 120))
        self.assertEqual((f.x, f.y), (100.0, 100.0))

    def test_inactive_follower_holds_position(self):
        f = d.CursorFollower(0, 0)
        f.active = False
        f.set_target(400, 400)
        self.assertIsNone(f.update(1 / 120))
        self.assertEqual((f.x, f.y), (0.0, 0.0))
        f.active = True                           # resumes from where it was
        f.update(1 / 120)
        self.assertGreater(f.x, 0)

    def test_big_moves_are_faster_than_small_ones(self):
        small = d.CursorFollower(0, 0)
        small.set_target(10, 0)
        big = d.CursorFollower(0, 0)
        big.set_target(400, 0)
        small.update(1 / 120)
        big.update(1 / 120)
        self.assertGreater(big.x / 400, small.x / 10)   # fraction of the way covered

    def test_returns_integer_position_on_change(self):
        f = d.CursorFollower(0, 0)
        f.set_target(50, 0)
        pos = f.update(1 / 120)
        self.assertIsInstance(pos, tuple)
        self.assertTrue(all(isinstance(v, int) for v in pos))


class BoxTests(unittest.TestCase):
    def test_active_box_maps_to_full_range(self):
        x0, x1, y0, y1 = d.ACTIVE_BOX
        self.assertEqual(d.box_coords(x0, y0), (0.0, 0.0))
        self.assertEqual(d.box_coords(x1, y1), (1.0, 1.0))
        self.assertEqual(d.box_coords(0.0, 1.0), (0.0, 1.0))   # outside is clamped


if __name__ == '__main__':
    unittest.main()
