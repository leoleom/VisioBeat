import cv2
import mediapipe as mp
import numpy as np
from numpy.typing import NDArray

FINGER_TIP_IDS = {
    "thumb": 4,
    "index": 8,
    "middle": 12,
    "ring": 16,
    "pinky": 20,
}
HAND_CONNECTIONS = tuple(mp.solutions.hands.HAND_CONNECTIONS)
MAX_NUM_HANDS = 2

Landmark = tuple[float, float]
HandLandmarks = tuple[Landmark, ...]


class HandTracker:
    def __init__(
        self,
        min_detection_confidence: float = 0.6,
        min_tracking_confidence: float = 0.5,
    ) -> None:
        self._hands = mp.solutions.hands.Hands(
            max_num_hands=MAX_NUM_HANDS,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence,
        )

    def landmarks(self, frame: NDArray[np.uint8]) -> list[HandLandmarks]:
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = self._hands.process(rgb_frame)
        if not result.multi_hand_landmarks:
            return []

        hands = []
        for hand in result.multi_hand_landmarks:
            if len(hands) >= MAX_NUM_HANDS:
                break
            hands.append(tuple((point.x, point.y) for point in hand.landmark))
        return hands

    def close(self) -> None:
        self._hands.close()
