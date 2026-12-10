import math
import random
from array import array

PADS = ("Hi-Hat", "Snare", "Tom", "Floor Tom", "Crash")
KICK = "Kick"
DRUMS = PADS + (KICK,)
DRUM_KEYS = {
    "Hi-Hat": "a",
    "Snare": "s",
    "Tom": "d",
    "Floor Tom": "f",
    "Crash": "g",
    "Kick": "space",
}

STRIKE_SPEED = 1.0
REARM_SPEED = -0.2
STRIKE_COOLDOWN = 0.10


def make_drum_sound(sound_id: str, sample_rate: int) -> object:
    duration = {
        "Kick": 0.24,
        "Snare": 0.19,
        "Hi-Hat": 0.09,
        "Tom": 0.32,
        "Floor Tom": 0.42,
        "Crash": 0.90,
    }[sound_id]
    count = round(duration * sample_rate)
    samples = array("h")
    last_noise = 0.0

    for index in range(count):
        time = index / sample_rate

        if sound_id == "Kick":
            phase = math.tau * (68 * time + 2.2 * (1 - math.exp(-50 * time)))
            body = math.sin(phase) * math.exp(-15 * time)
            attack = math.sin(math.tau * 370 * time) * math.exp(-60 * time)
            signal = 0.70 * body + 0.26 * attack
        elif sound_id in ("Tom", "Floor Tom"):
            pitch, decay = (170, 9) if sound_id == "Tom" else (108, 7)
            phase = math.tau * (
                pitch * time + 0.02 * pitch * (1 - math.exp(-25 * time))
            )
            body = math.sin(phase) * math.exp(-decay * time)
            click = random.uniform(-1, 1) * math.exp(-140 * time)
            signal = 0.78 * body + 0.16 * click
        else:
            noise = random.uniform(-1, 1)
            bright_noise = (noise - last_noise) / 2
            last_noise = noise

            if sound_id == "Snare":
                body = math.sin(math.tau * 185 * time) * math.exp(-40 * time)
                signal = 0.60 * noise * math.exp(-22 * time) + 0.26 * body
            elif sound_id == "Hi-Hat":
                signal = 0.55 * bright_noise * math.exp(-60 * time)
            else:
                signal = (
                    0.50
                    * bright_noise
                    * (1 + 1.4 * math.exp(-25 * time))
                    * math.exp(-3.6 * time)
                )

        fade = min(index / 30, (count - 1 - index) / 70, 1)
        samples.append(round(26000 * max(-1.0, min(1.0, signal)) * fade))

    from pygame import mixer

    return mixer.Sound(buffer=samples.tobytes())


class DrumHitTracker:
    def __init__(self) -> None:
        self._disarmed: dict[str, set[str]] = {}
        self._last_strike: dict[str, float] = {}

    def update(
        self,
        stick_id: str,
        target: str | None,
        vertical_speed: float,
        timestamp: float,
    ) -> bool:
        disarmed = self._disarmed.setdefault(stick_id, set())
        if target is None or vertical_speed < REARM_SPEED:
            disarmed.clear()
        else:
            disarmed.intersection_update({target})

        if (
            target is None
            or target in disarmed
            or vertical_speed <= STRIKE_SPEED
            or timestamp - self._last_strike.get(target, 0.0) <= STRIKE_COOLDOWN
        ):
            return False

        self._last_strike[target] = timestamp
        disarmed.add(target)
        return True

    def release(self, stick_id: str) -> None:
        self._disarmed.pop(stick_id, None)
