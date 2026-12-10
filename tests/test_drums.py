import unittest

from visiobeat.drums import DrumHitTracker


class DrumHitTrackerTests(unittest.TestCase):
    def test_hit_requires_downward_speed_and_rearms_after_upward_motion(self):
        tracker = DrumHitTracker()

        self.assertFalse(tracker.update("left-index", "Snare", 0.5, 1.0))
        self.assertTrue(tracker.update("left-index", "Snare", 1.2, 1.1))
        self.assertFalse(tracker.update("left-index", "Snare", 1.5, 1.2))
        self.assertFalse(tracker.update("left-index", "Snare", -0.3, 1.3))
        self.assertTrue(tracker.update("left-index", "Snare", 1.2, 1.4))

    def test_cooldown_is_shared_between_sticks(self):
        tracker = DrumHitTracker()

        self.assertTrue(tracker.update("left-index", "Kick", 1.2, 1.0))
        self.assertFalse(tracker.update("right-index", "Kick", 1.2, 1.05))
        self.assertTrue(tracker.update("right-index", "Kick", 1.2, 1.11))

    def test_leaving_a_drum_rearms_that_stick(self):
        tracker = DrumHitTracker()

        self.assertTrue(tracker.update("left-index", "Tom", 1.2, 1.0))
        self.assertFalse(tracker.update("left-index", None, 0.0, 1.05))
        self.assertTrue(tracker.update("left-index", "Tom", 1.2, 1.11))


if __name__ == "__main__":
    unittest.main()
