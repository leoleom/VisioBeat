"""
Air Drums hand tracker for VisioBeat.

Tracks fingertips with the webcam and streams their positions to the interface,
which draws them as drumsticks on the kit and decides which drum was hit.
This module makes no sound and knows nothing about the drum layout.

Events sent through emit() (all thread-safe, plain tuples):
    ("stick", stick_id, x, y, vy, color_index)
        x, y = smoothed stick tip, 0..1 across the (mirrored) camera frame
        vy   = vertical speed in frame-heights/sec, positive = moving DOWN
    ("gone", stick_id)
        that stick/hand left the camera view

Usage (see run_drums.py):
    from interface_demo import main
    from drum_detector import start_detector
    main(start_detector)
"""
import atexit
import threading
import time

import cv2
import mediapipe as mp

# ---------------- Settings ----------------
CAM_INDEX = 0
FRAME_W, FRAME_H = 1280, 720
SHOW_PREVIEW = False  # True = also open a separate camera window (debugging)

SMOOTHING = 0.35      # 0 = raw/jittery, closer to 1 = smoother but laggier

# Each stick = (base_landmark, tip_landmark). 5->8 is the index finger.
STICKS_PER_HAND = [(5, 8)]
# STICKS_PER_HAND = [(5, 8), (9, 12)]  # two sticks on one hand
STICK_EXTEND = 0.4    # push the stick tip past the fingertip


def _run(emit, stop):
    hands = mp.solutions.hands.Hands(
        max_num_hands=2,
        model_complexity=0,
        min_detection_confidence=0.6,
        min_tracking_confidence=0.5,
    )
    cap = cv2.VideoCapture(CAM_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        print(f"[drum_detector] Could not open camera {CAM_INDEX}")
        hands.close()
        return

    state = {}  # stick_id -> (x, y, t)
    try:
        while not stop.is_set():
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)  # mirror so it feels natural
            now = time.time()

            result = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

            seen = set()
            if result.multi_hand_landmarks:
                for i, lm in enumerate(result.multi_hand_landmarks):
                    label = (result.multi_handedness[i].classification[0].label
                             if result.multi_handedness else str(i))

                    for si, (base_id, tip_id) in enumerate(STICKS_PER_HAND):
                        stick_id = f"{label}{si}"
                        if stick_id in seen:       # two hands with the same label
                            stick_id += f"-{i}"
                        seen.add(stick_id)

                        b, t = lm.landmark[base_id], lm.landmark[tip_id]
                        raw_x = t.x + (t.x - b.x) * STICK_EXTEND
                        raw_y = t.y + (t.y - b.y) * STICK_EXTEND

                        prev = state.get(stick_id)
                        if prev is None or now - prev[2] > 0.25:
                            x, y, vy = raw_x, raw_y, 0.0   # fresh / after a dropout
                        else:
                            px, py, pt = prev
                            x = SMOOTHING * px + (1 - SMOOTHING) * raw_x
                            y = SMOOTHING * py + (1 - SMOOTHING) * raw_y
                            vy = (y - py) / max(now - pt, 1e-3)
                        state[stick_id] = (x, y, now)

                        color_index = (0 if label == "Left" else 1) + 2 * si
                        emit(("stick", stick_id, x, y, vy, color_index))

            for stick_id in list(state):
                if stick_id not in seen:
                    del state[stick_id]
                    emit(("gone", stick_id))

            if SHOW_PREVIEW:
                h, w = frame.shape[:2]
                for stick_id, (x, y, _) in state.items():
                    cv2.circle(frame, (int(x * w), int(y * h)), 12, (0, 255, 0), 3)
                cv2.imshow("Air Drums camera", frame)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
    finally:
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