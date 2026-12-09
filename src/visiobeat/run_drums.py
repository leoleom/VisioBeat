"""Launch the VisioBeat interface with camera drum detection attached."""
from .drum_detector import start_detector
from .interface import main


def run() -> None:
    main(start_detector)


if __name__ == "__main__":
    run()