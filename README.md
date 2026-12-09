# VisioBeat

VisioBeat is a CMSC 174 computer vision project exploring music-making through
body movement. The initial prototype will use hand tracking to play piano notes
through a laptop camera.

## Development setup

Use **Python 3.12.x**. The project is constrained to Python 3.12 in
`pyproject.toml` to keep its computer-vision dependencies compatible.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python -m visiobeat.run_piano
```

On Windows, activate the environment with `.venv\Scripts\activate` and run
`python -m visiobeat.run_piano`. The interface uses the webcam to trigger the
existing on-screen piano keys.

## Project layout

```text
assets/
  audio/       Piano samples and other audio assets
  images/      Application and instrument images
src/
  visiobeat/
<<<<<<< Updated upstream
    __init__.py
=======
    app.py     Placeholder application window
    hand_tracking.py  MediaPipe two-hand landmark tracking
    piano.py   Full 88-key piano layout and note mapping
>>>>>>> Stashed changes
    __main__.py
    app.py     Application window and entry point
    interface_demo.py
tests/         Automated tests
```

## VisioBeat interface

The interface supports mouse, computer-keyboard, and webcam input for Drums
and Piano. You can switch instruments, record a performance, replay it, and
save it as a WAV file. A simulated snare hit is available for testing.

### Run the interface

From the repository root, run:

```powershell
python -m pip install pygame
.venv\Scripts\activate
python -m visiobeat.run_piano
```

### Test the gesture input hook

1. Select **Drums** and click **Record**.
2. Press **F6** twice, with a pause between hits. Use **Fn + F6** if your
   laptop uses the function row for media controls.
3. Check that the snare flashes and plays on each press.
4. Click **Stop**, then **Replay**. Check that both hits play with the pause.
5. Click **Save WAV** to export the take and open it in a media player.

### Connect the webcam detectors

`interface_demo.main(start_detector=...)` accepts an optional detector starter.
The interface calls it with a `submit_hit` callback. The starter should launch
its camera loop in a background thread in the same Python process and return
promptly. The detector sends hit events through `submit_hit`. The interface
handles audio, visual feedback, and recording.

- **Drums (Nelle):** Start by sending `submit_hit("Snare")` once per detected
  strike. Confirm that the illustrated snare flashes, sounds, and records.
  Then match the remaining camera targets to the interface sound IDs:
  `Hi-Hat`, `Tom`, `Floor Tom`, `Crash`, and `Kick`.
- **Piano (Leona):** Start with one detected key. The hook accepts a MIDI note
  number, such as `60` for middle C. Once the camera targets are decided,
  agree on how to map those positions to pitches using the selected octave.
- **Integration:** The camera preview can use a separate window in the same
  process for the first test. Update the Camera badge once a real gesture can
  trigger a sound through the interface.
