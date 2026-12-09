"""Launch the VisioBeat interface with camera piano detection attached."""
from .piano_detector import start_detector
from .interface import main


def run() -> None:
    main(start_detector)


if __name__ == "__main__":
    run()
