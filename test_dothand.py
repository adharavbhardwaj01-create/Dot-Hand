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


def fist():
    """All fingers curled, thumb away: a closed fist."""
    return hand()


def pinch_index(curled=True):
    """Thumb touching index. The other fingers are curled, as in a real pinch."""
    return hand(pinch='index')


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
        self.assertEqual(p.update(d.PINCH_ON + 0.05), (False, False))
        self.assertEqual(p.update(d.PINCH_ON - 0.05), (True, False))
        self.assertEqual(p.update(d.PINCH_ON + 0.05), (False, False))   # between ON and OFF: stays closed
        self.assertTrue(p.on)
        self.assertEqual(p.update(d.PINCH_OFF + 0.05), (False, True))


class ClickTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def test_quick_pinch_is_a_left_click(self):
        self.c.step(pinch_index(), 0.0)
        self.c.step(hand(index=True), 0.1)
        self.assertEqual(self.m.calls, ['left'])

    def test_click_fires_even_with_middle_finger_up(self):
        self.c.step(hand(index=True, middle=True, pinch='index'), 0.0)
        self.c.step(hand(index=True, middle=True), 0.1)
        self.assertEqual(self.m.calls, ['left'])

    def test_two_quick_pinches_give_a_double_click(self):
        # Two clicks close together: the system counts them as a double-click.
        self.c.step(pinch_index(), 0.0)
        self.c.step(hand(index=True), 0.1)
        self.c.step(pinch_index(), 0.4)
        self.c.step(hand(index=True), 0.5)
        self.assertEqual(self.m.calls, ['left', 'left'])

    def test_pinch_bounce_does_not_click_twice(self):
        self.c.step(pinch_index(), 0.0)
        self.c.step(hand(index=True), 0.05)     # click
        self.c.step(pinch_index(), 0.08)
        self.c.step(hand(index=True), 0.10)     # inside cooldown: suppressed
        self.assertEqual(self.m.calls, ['left'])

    def test_holding_a_pinch_does_nothing(self):
        self.c.step(pinch_index(), 0.0)
        for t in (0.2, 0.5, 0.9, 1.2):
            self.c.step(pinch_index(), t)
        self.c.step(hand(index=True), 1.3)      # released after a long hold
        self.assertEqual(self.m.calls, [])

    def test_right_click_on_middle_pinch(self):
        self.c.step(hand(middle=True, pinch='middle'), 0.0)
        self.c.step(hand(middle=True), 0.1)
        self.assertEqual(self.m.calls, ['right'])

    def test_cursor_slows_but_does_not_stop_during_pinch(self):
        _, gain, g = self.c.step(pinch_index(), 0.0)
        self.assertEqual(g, 'LEFT CLICK')
        self.assertEqual(gain, d.PINCH_CURSOR_GAIN)
        self.assertGreater(gain, 0)
        _, gain, _ = self.c.step(hand(index=True), 0.1)
        self.assertEqual(gain, 1.0)


class DragTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def test_holding_a_fist_drags(self):
        self.c.step(fist(), 0.0)
        self.assertEqual(self.m.calls, [])               # not held long enough yet
        _, _, g = self.c.step(fist(), 0.2)
        self.assertEqual(self.m.calls, ['down'])
        self.assertEqual(g, 'DRAG')
        self.c.step(hand(index=True), 0.5)               # open hand drops it
        self.assertEqual(self.m.calls, ['down', 'up'])

    def test_quick_fist_does_nothing(self):
        self.c.step(fist(), 0.0)
        self.c.step(hand(index=True), 0.05)
        self.assertEqual(self.m.calls, [])

    def test_drag_keeps_the_cursor_at_full_speed(self):
        self.c.step(fist(), 0.0)
        _, gain, g = self.c.step(fist(), 0.2)
        self.assertEqual(g, 'DRAG')
        self.assertEqual(gain, 1.0)

    def test_losing_hand_releases_the_drag(self):
        self.c.step(fist(), 0.0)
        self.c.step(fist(), 0.2)
        self.c.step(None, 0.3)
        self.assertEqual(self.m.calls, ['down', 'up'])

    def test_pinch_ends_a_drag_safely(self):
        self.c.step(fist(), 0.0)
        self.c.step(fist(), 0.2)                         # dragging
        self.c.step(pinch_index(), 0.3)                  # pinch while holding the fist
        self.assertEqual(self.m.calls, ['down', 'up'])

    def test_curled_pinch_is_not_a_drag(self):
        # Regression: a pinch with curled fingers was read as a fist and started a drag.
        self.c.step(pinch_index(), 0.0)
        for t in (0.1, 0.2, 0.3, 0.4):
            self.c.step(pinch_index(), t)
        self.assertNotIn('down', self.m.calls)

    def test_pinch_release_with_curled_fingers_is_a_click(self):
        # Regression: the click was lost because the fist check ran first.
        self.c.step(pinch_index(), 0.0)
        self.c.step(fist(), 0.1)
        self.assertEqual(self.m.calls, ['left'])


class PointingTests(unittest.TestCase):
    def test_index_only_pointing_moves_at_full_speed(self):
        c = d.Controller(FakeMouse())
        _, gain, g = c.step(hand(index=True), 0.0)
        self.assertEqual(gain, 1.0)
        self.assertEqual(g, 'CURSOR')

    def test_index_and_middle_up_still_points_before_scroll_starts(self):
        c = d.Controller(FakeMouse())
        _, gain, g = c.step(hand(index=True, middle=True), 0.0)
        self.assertEqual(gain, 1.0)
        self.assertEqual(g, 'CURSOR')


class ScrollTests(unittest.TestCase):
    def setUp(self):
        self.m = FakeMouse()
        self.c = d.Controller(self.m)

    def _start(self):
        self.c.step(hand(index=True, middle=True), 0.0)
        self.c.step(hand(index=True, middle=True), 0.2)

    def test_two_fingers_up_scrolls_up(self):
        self._start()
        _, gain, g = self.c.step(hand(index=True, middle=True, lift=0.1), 0.25)
        self.assertEqual(self.m.calls, [('scroll', 1)])
        self.assertEqual(g, 'SCROLL')
        self.assertEqual(gain, d.PINCH_CURSOR_GAIN)

    def test_two_fingers_down_scrolls_down(self):
        # The synthetic wrist is fixed, so keep the move small enough that fingers still count as extended.
        self._start()
        self.c.step(hand(index=True, middle=True, lift=-0.05), 0.25)
        self.assertEqual(self.m.calls, [('scroll', -1)])

    def test_small_movement_inside_deadzone_is_ignored(self):
        self._start()
        self.c.step(hand(index=True, middle=True, lift=0.005), 0.25)
        self.assertEqual(self.m.calls, [])


class NoPauseTests(unittest.TestCase):
    def test_no_pause_state_exists(self):
        c = d.Controller(FakeMouse())
        self.assertFalse(hasattr(c, 'paused'))

    def test_fist_never_stops_the_cursor(self):
        c = d.Controller(FakeMouse())
        for t in (0.0, 0.5, 1.0, 2.0):
            _, gain, _ = c.step(fist(), t)
            self.assertEqual(gain, 1.0)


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
        for i in range(90):
            v = f(i * 0.01, i / 30.0)
        self.assertAlmostEqual(v, 0.89, delta=0.05)


class CursorFollowerTests(unittest.TestCase):
    def test_converges_on_target(self):
        f = d.CursorFollower(0, 0)
        f.set_target(500, 300)
        for _ in range(240):
            f.update(1 / 120)
        self.assertLess(abs(f.x - 500), 2)
        self.assertLess(abs(f.y - 300), 2)

    def test_still_hand_does_not_drift(self):
        f = d.CursorFollower(100, 100)
        f.set_target(100.4, 100.3)
        self.assertIsNone(f.update(1 / 120))
        self.assertEqual((f.x, f.y), (100.0, 100.0))

    def test_inactive_follower_holds_position(self):
        f = d.CursorFollower(0, 0)
        f.active = False
        f.set_target(400, 400)
        self.assertIsNone(f.update(1 / 120))
        self.assertEqual((f.x, f.y), (0.0, 0.0))
        f.active = True
        f.update(1 / 120)
        self.assertGreater(f.x, 0)

    def test_low_gain_slows_but_does_not_stop(self):
        full = d.CursorFollower(0, 0)
        full.set_target(400, 0)
        slow = d.CursorFollower(0, 0)
        slow.set_target(400, 0)
        slow.gain = d.PINCH_CURSOR_GAIN
        full.update(1 / 120)
        slow.update(1 / 120)
        self.assertGreater(slow.x, 0)            # still moving
        self.assertLess(slow.x, full.x)          # but more slowly

    def test_big_moves_are_faster_than_small_ones(self):
        small = d.CursorFollower(0, 0)
        small.set_target(10, 0)
        big = d.CursorFollower(0, 0)
        big.set_target(400, 0)
        small.update(1 / 120)
        big.update(1 / 120)
        self.assertGreater(big.x / 400, small.x / 10)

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
        self.assertEqual(d.box_coords(0.0, 1.0), (0.0, 1.0))


if __name__ == '__main__':
    unittest.main()
