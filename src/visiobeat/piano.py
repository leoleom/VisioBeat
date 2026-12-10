import math
from array import array

SCALES = {
    "C Major": (0, 2, 4, 5, 7, 9, 11, 12),
    "C Minor": (0, 2, 3, 5, 7, 8, 10, 12),
}
NOTE_NAMES = ("C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B")
PIANO_KEYS = "awsedftgyhujk"
WHITE_SEMIS = (0, 2, 4, 5, 7, 9, 11, 12)
BLACK_AFTER = {1: 0, 3: 1, 6: 3, 8: 4, 10: 5}


def note_name(midi_note: int) -> str:
    return f"{NOTE_NAMES[midi_note % 12]}{midi_note // 12 - 1}"


def _make_sound(samples: array):
    from pygame import mixer

    return mixer.Sound(buffer=samples.tobytes())


def make_piano_sound(midi_note: int, sample_rate: int):
    count = round(0.4 * sample_rate)
    samples = array("h")
    frequency = 440 * 2 ** ((midi_note - 69) / 12)

    for index in range(count):
        time = index / sample_rate
        phase = math.tau * frequency * time
        signal = (math.sin(phase) + 0.22 * math.sin(2 * phase))
        signal *= 0.65 * math.exp(-8 * time)
        fade = min(index / 30, (count - 1 - index) / 70, 1)
        samples.append(round(26000 * max(-1.0, min(1.0, signal)) * fade))

    return _make_sound(samples)


def make_sustain_sound(midi_note: int, sample_rate: int):
    frequency = 440 * 2 ** ((midi_note - 69) / 12)
    cycle_samples = max(8, round(sample_rate / frequency))
    samples = array("h")
    harmonics = (1.0, 0.42, 0.22, 0.12, 0.07, 0.04)

    for index in range(cycle_samples * 16):
        phase = math.tau * (index % cycle_samples) / cycle_samples
        signal = sum(
            amplitude * math.sin(phase * harmonic)
            for harmonic, amplitude in enumerate(harmonics, start=1)
        )
        samples.append(round(7000 * signal))

    return _make_sound(samples)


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
