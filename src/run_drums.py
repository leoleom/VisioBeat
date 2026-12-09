"""Launch the VisioBeat interface with camera drum detection attached."""
from drum_detector import start_detector
from interface_demo import main

if __name__ == "__main__":
    main(start_detector)