def main() -> None:
    from .interface import main as launch_interface
    from .piano_detector import start_detector

    launch_interface(start_detector)
