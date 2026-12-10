# VisioBeat

VisioBeat is a computer-vision music project. It uses a webcam to control the
piano and drum kit shown in the interface. The application supports mouse,
computer-keyboard, and camera input, as well as recording, replay, and WAV
export.

## Requirements

- Python 3.12
- A webcam for gesture input
- An available audio output device for playback

## Run the full application on Windows

From PowerShell in the repository folder:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e .
visiobeat
```

The `visiobeat` command starts the interface and shared webcam detector for
**both Piano and Drums**. Switch between instruments with the tabs in the
interface. The camera preview is hidden while detection continues in the
background.

## Gesture controls

- **Piano:** Select **Keyboard**. The detector tracks all five fingertips on up
  to two hands. Curl a finger with its tip over a key and keep it steady briefly
  to start a note. Straighten the finger to release it. Finger markers appear
  on the piano; a ring indicates a curled finger.
- **Drums:** Select **Drums**. Strike downward with the index finger over a
  drum to trigger it.
- **Mouse and computer keyboard:** Click the instrument targets or use the
  shortcut letters shown on the interface.

You can record a performance, replay it, and save it with **Save WAV**. WAV
exports are ignored by Git. Instrument sounds are currently synthesized; the
piano notes are not sampled piano recordings.

## WSL notes

The webcam must be attached to WSL and appear as a `/dev/video*` device before
launching. Audio also requires a working WSLg/PulseAudio setup. Native Windows
Python is the recommended option if either device is unavailable in WSL.

## Project layout

```text
assets/
  audio/
  images/
src/
  visiobeat/
    app.py
    drums.py
    interface.py
    piano.py
    tracking.py
tests/
```
