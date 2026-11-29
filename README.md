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
python -m visiobeat
```

On Windows, activate the environment with `.venv\Scripts\activate`.

The starter window uses PySide6. Camera capture, hand tracking, and piano sound
are planned modules; they are not implemented yet.

## Project layout

```text
assets/
  audio/       Piano samples and other audio assets
  images/      Application and instrument images
src/
  visiobeat/
    app.py     Application window and entry point
    __main__.py
tests/         Automated tests
```
