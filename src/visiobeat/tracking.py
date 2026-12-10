"""Shared webcam tracking for piano fingers and drumsticks."""

import atexit
from math import acos, degrees, sqrt
import threading
import time

import cv2
import mediapipe as mp

# ---------------- Settings ----------------
CAM_INDEX = 0
FRAME_W, FRAME_H = 640, 360
SHOW_PREVIEW = False  # True = also open a separate camera window (debugging)

SMOOTHING = 0.35
PIANO_SMOOTHING = 0.65
FINGER_EXTEND = 0.4

FINGER_JOINTS = (
    ("thumb", 2, 3, 4),
    ("index", 5, 6, 8),
    ("middle", 9, 10, 12),
    ("ring", 13, 14, 16),
    ("pinky", 17, 18, 20),
)


def finger_is_curled(
    landmarks: tuple[tuple[float, float, float], ...],
    mcp_id: int,
    pip_id: int,
    tip_id: int,
    was_curled: bool = False,
) -> bool:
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


def _run(emit, stop):
    hands = mp.solutions.hands.Hands(
        max_num_hands=2,
        model_complexity=0,
        min_detection_confidence=0.6,
        min_tracking_confidence=0.5,
    )
    cap = cv2.VideoCapture(CAM_INDEX)
    cap.set(
        cv2.CAP_PROP_FOURCC,
        cv2.VideoWriter_fourcc(*"MJPG"),
    )
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        print(f"Could not open camera {CAM_INDEX}")
        cap.release()
        hands.close()
        return

    state = {}                                              
    stick_state = {}                                        # index diner's stick position and velocity state
    curl_states = {}
    try:
        while not stop.is_set():
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            now = time.time()

            result = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

            seen = set()
            if result.multi_hand_landmarks:
                for i, lm in enumerate(result.multi_hand_landmarks):
                    if result.multi_handedness:
                        label = result.multi_handedness[i].classification[0].label
                        hand_index = 0 if label == "Left" else 1
                    else:
                        label = str(i)
                        hand_index = i

                    landmarks = tuple(
                        (point.x, point.y, point.z) for point in lm.landmark
                    )

                    for fi, (finger_name, base_id, pip_id, tip_id) in enumerate(
                        FINGER_JOINTS
                    ):
                        finger_id = f"{label}-{finger_name}"
                        if finger_id in seen:
                            finger_id += f"-{i}"
                        seen.add(finger_id)

                        tip = landmarks[tip_id]
                        raw_x, raw_y = tip[0], tip[1]

                        prev = state.get(finger_id)
                        if prev is None or now - prev[2] > 0.25:
                            x, y, vy = raw_x, raw_y, 0.0
                        else:
                            px, py, pt = prev
                            x = PIANO_SMOOTHING * px + (1 - PIANO_SMOOTHING) * raw_x
                            y = PIANO_SMOOTHING * py + (1 - PIANO_SMOOTHING) * raw_y
                            vy = (y - py) / max(now - pt, 1e-3)
                        state[finger_id] = (x, y, now)

                        curled = finger_is_curled(
                            landmarks,
                            base_id,
                            pip_id,
                            tip_id,
                            curl_states.get(finger_id, False),
                        )
                        curl_states[finger_id] = curled
                        channel_index = fi * 2 + hand_index
                        emit(("finger", finger_id, x, y, curled, channel_index))

                        if finger_name == "index":
                            base = landmarks[base_id]                                                       # get the base joint coordinates
                            raw_stick_x = tip[0] + (tip[0] - base[0]) * FINGER_EXTEND                       # extend the stick position based on the tip and base joint coordinates
                            raw_stick_y = tip[1] + (tip[1] - base[1]) * FINGER_EXTEND                           
                            previous_stick = stick_state.get(finger_id)                                     # retrieve the previous stick state for this finger
                            if (
                                previous_stick is None                                                      
                                or now - previous_stick[2] > 0.25
                            ):
                                
                                 # reset stick position and velocity 
                                 # if no previous stick state or previous state is old 
                                stick_x, stick_y, stick_vy = (                                             
                                    raw_stick_x,                                                            
                                    raw_stick_y,
                                    0.0,
                                )

                            else:
                                previous_x, previous_y, previous_time = previous_stick                       # retrieve the previous stick position and time

                                """ Smooth the stick position by controlling previous position and 
                                current position with a smoothing factor."""
                                stick_x = (
                                    SMOOTHING * previous_x
                                    + (1 - SMOOTHING) * raw_stick_x
                                )
                                stick_y = (
                                    SMOOTHING * previous_y
                                    + (1 - SMOOTHING) * raw_stick_y
                                )
                                stick_vy = (stick_y - previous_y) / max(                                       # calculate vertical velocity of stick; bigger value means faster movement downwards
                                    now - previous_time,
                                    1e-3,
                                )
                            stick_state[finger_id] = (stick_x, stick_y, now)                                   # save current stick state for this finger
                            color_index = hand_index

                            # sends the stick position, velocity, and color index 
                            # to the interface for rendering
                            emit(
                                (
                                    "stick",
                                    finger_id,
                                    stick_x,
                                    stick_y,
                                    stick_vy,
                                    color_index,
                                )
                            )

            """ Send a "gone" event for each finger that is no longer detected. """
            for finger_id in list(state):
                if finger_id not in seen:
                    del state[finger_id]
                    stick_state.pop(finger_id, None)        # erase the stick's history
                    curl_states.pop(finger_id, None)        
                    emit(("gone", finger_id))               # tell the interface that this finger is gone

            if SHOW_PREVIEW:
                h, w = frame.shape[:2]
                for finger_id, (x, y, _) in state.items():
                    color = (
                        (0, 255, 255)
                        if curl_states.get(finger_id, False)
                        else (0, 255, 0)
                    )
                    cv2.circle(frame, (int(x * w), int(y * h)), 10, color, 2)
                cv2.imshow("Air Piano camera", frame)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
    finally:
        for finger_id in state:
            emit(("gone", finger_id))
        cap.release()
        hands.close()
        if SHOW_PREVIEW:
            cv2.destroyAllWindows()


def start_detector(emit):
    """Called by the interface. Starts the camera worker and returns right away."""
    stop = threading.Event()
    thread = threading.Thread(target=_run, args=(emit, stop), daemon=True)
    thread.start()
    atexit.register(stop.set)
    return thread
