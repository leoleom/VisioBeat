import unittest

from visiobeat.piano import (
    PianoPressDebouncer,
    note_name,
)
from visiobeat.tracking import FINGER_JOINTS, finger_is_curled


class PianoImplementationTests(unittest.TestCase):
    def test_curled_finger_state_uses_hysteresis(self):
        landmarks = [(0.0, 0.0, 0.0)] * 21
        landmarks[5] = (0.0, 0.0, 0.0)
        landmarks[6] = (0.0, 1.0, 0.0)
        landmarks[8] = (0.7, 0.3, 0.0)
        points = tuple(landmarks)

        self.assertTrue(finger_is_curled(points, 5, 6, 8))

        landmarks[8] = (0.0, 2.0, 0.0)
        points = tuple(landmarks)
        self.assertFalse(finger_is_curled(points, 5, 6, 8, was_curled=True))

    def test_finger_joint_map_includes_all_five_fingers(self):
        self.assertEqual(
            tuple(finger_name for finger_name, *_ in FINGER_JOINTS),
            ("thumb", "index", "middle", "ring", "pinky"),
        )

    def test_midi_note_name_is_formatted_for_display(self):
        self.assertEqual(note_name(60), "C4")
        self.assertEqual(note_name(61), "D♭4")

    def test_press_requires_same_note_to_remain_stable(self):
        debouncer = PianoPressDebouncer(stable_seconds=0.12)

        self.assertFalse(debouncer.update("left-index", 60, 0.0))
        self.assertFalse(debouncer.update("left-index", 61, 0.08))
        self.assertFalse(debouncer.update("left-index", 61, 0.18))
        self.assertTrue(debouncer.update("left-index", 61, 0.21))
        self.assertFalse(debouncer.update("left-index", 61, 0.4))

    def test_releasing_finger_allows_same_note_to_be_pressed_again(self):
        debouncer = PianoPressDebouncer(stable_seconds=0.1)
        self.assertFalse(debouncer.update("right-thumb", 48, 1.0))
        self.assertTrue(debouncer.update("right-thumb", 48, 1.1))
        debouncer.release("right-thumb")
        self.assertFalse(debouncer.update("right-thumb", 48, 1.2))
        self.assertTrue(debouncer.update("right-thumb", 48, 1.31))

if __name__ == "__main__":
    unittest.main()
