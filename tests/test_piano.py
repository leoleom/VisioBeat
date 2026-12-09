import unittest

from visiobeat.piano import (
    ALL_KEYS,
    BLACK_KEYS,
    FINGER_JOINTS,
    PIANO_BOTTOM,
    PIANO_TOP,
    WHITE_KEYS,
    PianoInputTracker,
    PianoPressDebouncer,
    finger_is_curled,
    note_at,
)


class PianoNoteMappingTests(unittest.TestCase):
    def test_piano_has_the_standard_88_key_range(self):
        self.assertEqual(len(ALL_KEYS), 88)
        self.assertEqual((ALL_KEYS[0][0], ALL_KEYS[0][1]), ("A0", 21))
        self.assertEqual((ALL_KEYS[-1][0], ALL_KEYS[-1][1]), ("C8", 108))
        self.assertEqual(len(WHITE_KEYS), 52)
        self.assertEqual(len(BLACK_KEYS), 36)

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

    def test_white_keys_map_across_the_full_range(self):
        for expected_note in ("A0", "C4", "G4", "C8"):
            index = next(
                index
                for index, (note, _) in enumerate(WHITE_KEYS)
                if note == expected_note
            )
            x = (index + 0.5) / len(WHITE_KEYS)
            self.assertEqual(note_at(x, 0.82), expected_note)

    def test_black_keys_take_priority_only_in_their_upper_key_area(self):
        boundary, note, _ = BLACK_KEYS[0]
        x = boundary / len(WHITE_KEYS)
        self.assertEqual(note_at(x, PIANO_TOP + 0.02), note)
        self.assertEqual(note_at(x, PIANO_BOTTOM - 0.01), "B0")

    def test_returns_no_note_outside_the_keyboard_or_frame(self):
        self.assertIsNone(note_at(0.5, PIANO_TOP - 0.01))
        self.assertIsNone(note_at(0.5, PIANO_BOTTOM + 0.01))
        self.assertIsNone(note_at(-0.1, 0.9))
        self.assertIsNone(note_at(1.1, 0.9))

    def test_downward_tap_holds_key_until_finger_leaves(self):
        tracker = PianoInputTracker()
        a0_x = 0.5 / len(WHITE_KEYS)
        b0_x = 1.5 / len(WHITE_KEYS)

        self.assertIsNone(tracker.update(0, "index", a0_x, 0.55, 0.0))
        self.assertEqual(tracker.update(0, "index", a0_x, 0.7, 0.1), "A0")
        self.assertEqual(tracker.update(0, "index", a0_x, 0.7, 0.2), "A0")
        self.assertEqual(tracker.active_notes, {"A0"})

        self.assertIsNone(tracker.update(0, "index", b0_x, 0.7, 0.3))
        self.assertEqual(tracker.active_notes, set())
        self.assertIsNone(tracker.update(0, "index", a0_x, 0.55, 0.4))

    def test_lost_finger_releases_held_key(self):
        tracker = PianoInputTracker()
        a0_x = 0.5 / len(WHITE_KEYS)
        tracker.update(0, "index", a0_x, 0.55, 0.0)
        tracker.update(0, "index", a0_x, 0.7, 0.1)

        tracker.release_unseen(set())

        self.assertEqual(tracker.active_notes, set())


if __name__ == "__main__":
    unittest.main()
