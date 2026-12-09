from math import acos, degrees, sqrt

NOTE_NAMES = (
    "C",
    "C#",
    "D",
    "D#",
    "E",
    "F",
    "F#",
    "G",
    "G#",
    "A",
    "A#",
    "B",
)
BLACK_PITCH_CLASSES = frozenset((1, 3, 6, 8, 10))

ALL_KEYS = tuple(
    (f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}", midi)
    for midi in range(21, 109)
)
WHITE_KEYS = tuple(
    (note, midi) for note, midi in ALL_KEYS if midi % 12 not in BLACK_PITCH_CLASSES
)
BLACK_KEYS = tuple(
    (
        sum(white_midi < midi for _, white_midi in WHITE_KEYS),
        note,
        midi,
    )
    for note, midi in ALL_KEYS
    if midi % 12 in BLACK_PITCH_CLASSES
)
NOTE_TO_MIDI = dict(ALL_KEYS)
FINGER_JOINTS = (
    ("thumb", 2, 3, 4),
    ("index", 5, 6, 8),
    ("middle", 9, 10, 12),
    ("ring", 13, 14, 16),
    ("pinky", 17, 18, 20),
)
PIANO_TOP = 0.60
PIANO_BOTTOM = 0.86
_BLACK_KEY_HEIGHT = 0.55
_WHITE_KEY_WIDTH = 1 / len(WHITE_KEYS)


def finger_is_curled(
    landmarks: tuple[tuple[float, float, float], ...],
    mcp_id: int,
    pip_id: int,
    tip_id: int,
    was_curled: bool = False,
) -> bool:
    """Classify finger flexion with a small hysteresis band to reduce jitter."""
    mcp, pip, tip = landmarks[mcp_id], landmarks[pip_id], landmarks[tip_id]
    first = tuple(mcp[axis] - pip[axis] for axis in range(3))
    second = tuple(tip[axis] - pip[axis] for axis in range(3))
    first_length = sqrt(sum(value * value for value in first))
    second_length = sqrt(sum(value * value for value in second))
    if first_length == 0 or second_length == 0:
        return was_curled

    cosine = sum(a * b for a, b in zip(first, second))
    cosine /= first_length * second_length
    angle = degrees(acos(max(-1.0, min(1.0, cosine))))
    threshold = 155 if was_curled else 140
    return angle < threshold


def note_at(x: float, y: float) -> str | None:
    """Return the piano note under a normalized fingertip position."""
    if not 0 <= x <= 1 or not PIANO_TOP <= y <= PIANO_BOTTOM:
        return None

    black_key_bottom = PIANO_TOP + (PIANO_BOTTOM - PIANO_TOP) * _BLACK_KEY_HEIGHT
    if y <= black_key_bottom:
        black_key_width = _WHITE_KEY_WIDTH * 0.6
        for white_key_index, note, _ in BLACK_KEYS:
            center = white_key_index * _WHITE_KEY_WIDTH
            if center - black_key_width / 2 <= x <= center + black_key_width / 2:
                return note

    index = min(int(x / _WHITE_KEY_WIDTH), len(WHITE_KEYS) - 1)
    return WHITE_KEYS[index][0]


class PianoInputTracker:
    def __init__(
        self,
        min_downward_movement: float = 0.025,
        cooldown_seconds: float = 0.2,
    ) -> None:
        self._min_downward_movement = min_downward_movement
        self._cooldown_seconds = cooldown_seconds
        self._previous_positions: dict[tuple[int, str], tuple[float, float]] = {}
        self._last_presses: dict[tuple[int, str], float] = {}
        self._held_notes: dict[tuple[int, str], str] = {}

    def update(
        self,
        hand_index: int,
        finger_name: str,
        x: float,
        y: float,
        timestamp: float,
    ) -> str | None:
        finger_id = (hand_index, finger_name)
        previous = self._previous_positions.get(finger_id)
        self._previous_positions[finger_id] = (y, timestamp)
        note = note_at(x, y)

        if note is None:
            self._held_notes.pop(finger_id, None)
            return None

        downward_tap = False
        if previous is not None:
            previous_y, previous_timestamp = previous
            downward_tap = (
                timestamp - previous_timestamp <= 0.6
                and y - previous_y >= self._min_downward_movement
                and timestamp - self._last_presses.get(finger_id, float("-inf"))
                >= self._cooldown_seconds
            )

        if downward_tap:
            self._last_presses[finger_id] = timestamp
            self._held_notes[finger_id] = note
        elif self._held_notes.get(finger_id) != note:
            self._held_notes.pop(finger_id, None)

        return self._held_notes.get(finger_id)

    def release_unseen(self, seen_fingers: set[tuple[int, str]]) -> None:
        for finger_id in tuple(self._held_notes):
            if finger_id not in seen_fingers:
                del self._held_notes[finger_id]
        for finger_id in tuple(self._previous_positions):
            if finger_id not in seen_fingers:
                del self._previous_positions[finger_id]
                self._last_presses.pop(finger_id, None)

    @property
    def active_notes(self) -> set[str]:
        return set(self._held_notes.values())


class PianoPressDebouncer:
    def __init__(self, stable_seconds: float = 0.12) -> None:
        self._stable_seconds = stable_seconds
        self._pending: dict[str, tuple[int, float]] = {}
        self._active: dict[str, int] = {}

    def update(self, finger_id: str, midi_note: int, timestamp: float) -> bool:
        """Return True once a finger stays on the same note for the debounce time."""
        if self._active.get(finger_id) == midi_note:
            self._pending.pop(finger_id, None)
            return False

        pending = self._pending.get(finger_id)
        if pending is None or pending[0] != midi_note:
            self._pending[finger_id] = (midi_note, timestamp)
            return False

        if timestamp - pending[1] < self._stable_seconds:
            return False

        self._active[finger_id] = midi_note
        self._pending.pop(finger_id, None)
        return True

    def release(self, finger_id: str) -> None:
        self._pending.pop(finger_id, None)
        self._active.pop(finger_id, None)
