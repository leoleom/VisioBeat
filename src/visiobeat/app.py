def main() -> None:
    from .interface import main as launch_interface
    from .tracking import start_detector

    launch_interface(start_detector)
