import sys

from PySide6.QtWidgets import QApplication, QLabel, QMainWindow


def main() -> None:
    application = QApplication(sys.argv)
    window = QMainWindow()
    window.setWindowTitle("VisioBeat")
    window.setCentralWidget(QLabel("Camera-based piano experience coming soon."))
    window.resize(800, 600)
    window.show()
    sys.exit(application.exec())
