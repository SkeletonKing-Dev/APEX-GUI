"""Offline screen walkthroughs shared by the desktop app and the FreeCAD workspace."""
from pathlib import Path

from .qt import QtCore, QtGui, QtWidgets

VIDEO_DIR = Path(__file__).with_name("tutorial_clips")
TUTORIALS = (
    ("connect", "Connect a CAD application", "Find the CAD connection status and check the connection port."),
    ("chat", "Ask a question in Chat", "Choose the CAD application, enter a question, and send it to the guide."),
    ("history", "Open chat history", "Open the history sidebar and start a separate conversation."),
    ("guide", "Follow a guide", "Check the current step and navigate through the guide."),
    ("diagnostics", "Check a sketch", "Choose a design relationship and use Check now to review a finding."),
    ("voice", "Ask by voice", "Set up local transcription and use Hold to Ask."),
    ("skills", "Start a skill lesson", "Select a skill and start its guided CAD lesson."),
    ("settings", "Configure APEX", "Find the model, CAD, and appearance settings."),
    ("profile", "Set up your profile", "Save your display name and preferred explanation level."),
    ("session", "Review a session", "Open the session report and find the export action."),
    ("tutorial", "Try the interactive tour", "Advance the tour and load an example question into Chat."),
)


class TutorialVideoDialog(QtWidgets.QDialog):
    def __init__(self, title, filename, parent):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(800, 580)
        self.setMinimumSize(430, 335)
        layout = QtWidgets.QVBoxLayout(self)

        self.screen = QtWidgets.QLabel()
        self.screen.setAlignment(QtCore.Qt.AlignCenter)
        self.screen.setMinimumSize(350, 220)
        self.screen.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        self.screen.setAccessibleName(title + " recording")
        self.screen.setStyleSheet("background: #0e3741; color: white;")
        layout.addWidget(self.screen, 1)
        self.movie = QtGui.QMovie(str(filename), b"gif", self)
        self.movie.frameChanged.connect(self._show_frame)
        self.movie.finished.connect(self._sync_controls)

        buttons = QtWidgets.QHBoxLayout()
        self.play = QtWidgets.QPushButton("Pause")
        self.play.clicked.connect(self._toggle_play)
        self.replay = QtWidgets.QPushButton("Replay")
        self.replay.clicked.connect(self._restart)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(self.accept)
        for button in (self.play, self.replay):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)

        self.finished.connect(self._stop)
        if self.movie.isValid():
            self.movie.start()
        else:
            self.screen.setText("This tutorial recording is unavailable.")
            self.play.setEnabled(False)
            self.replay.setEnabled(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "movie"):
            self._show_frame()

    def _show_frame(self, *_):
        frame = self.movie.currentPixmap()
        if not frame.isNull():
            self.screen.setPixmap(frame.scaled(self.screen.size(), QtCore.Qt.KeepAspectRatio,
                                               QtCore.Qt.SmoothTransformation))

    def _sync_controls(self):
        self.play.setText("Pause" if self.movie.state() == QtGui.QMovie.Running else "Play")

    def _toggle_play(self):
        state = self.movie.state()
        if state == QtGui.QMovie.NotRunning:
            self._restart()
        else:
            self.movie.setPaused(state == QtGui.QMovie.Running)
            self._sync_controls()

    def _restart(self):
        self.movie.stop()
        self.movie.start()
        self._sync_controls()

    def _stop(self, *_):
        self.movie.stop()
