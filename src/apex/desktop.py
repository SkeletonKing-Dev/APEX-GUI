"""Standalone Qt workspace and its loopback-only APEX service."""
import argparse
import importlib.util
import logging
from dataclasses import replace

from PySide6 import QtGui

from cangi_freecad.plan import plan
from cangi_freecad.qt import QtCore, QtWidgets
from cangi_freecad.workspace import WorkspaceWindow, button, label

from .app import ApexApp
from .brain.api import BrainAPI
from .guide.api import GuideAPI
from .guide.llm import LLMConfig, LOCAL_BASE_URL, OpenAICompatClient
from .rag.index import KnowledgeBase


class DesktopSession:
    def __init__(self, settings, port=None):
        self.settings = settings
        self.default_model = LLMConfig.local().model
        self.core = None
        self.guide = None
        self.brain = None
        self.frame = {}
        self.last_display = None
        self.error = ""

        transcriber = None
        if importlib.util.find_spec("faster_whisper") is not None:
            from .guide.voice import WhisperTranscriber
            transcriber = WhisperTranscriber()
        self.transcriber = transcriber
        self.window = WorkspaceWindow(None, self.send_guide, self.send_diagnostic,
                                      self.send_audio if transcriber else None, self.settings_panel(port))
        self.timer = QtCore.QTimer(self.window)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(200)
        self.start_core()

    def settings_panel(self, port):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        form = QtWidgets.QFormLayout()
        self.model = QtWidgets.QLineEdit(self.settings.value("model", self.default_model, type=str))
        self.model.setAccessibleName("Ollama model")
        self.port = QtWidgets.QSpinBox()
        self.port.setAccessibleName("CAD connection port")
        self.port.setRange(1, 65535)
        self.port.setValue(port if port is not None else self.settings.value("port", 8765, type=int))
        form.addRow("Ollama model", self.model)
        form.addRow("CAD connection port", self.port)
        layout.addLayout(form)
        layout.addWidget(label("For Chat, run Ollama on this computer and install the model named above. "
                               "Set the CAD adapter to the same port.", "WorkspaceMuted"))
        self.connection_detail = label(role="WorkspaceMuted")
        layout.addWidget(self.connection_detail)
        layout.addWidget(button("Save and apply", self.apply_settings), 0, QtCore.Qt.AlignLeft)
        return panel

    def model_config(self):
        return replace(LLMConfig.local(), base_url=LOCAL_BASE_URL, model=self.model.text().strip() or self.default_model)

    def start_core(self):
        config = self.model_config()
        try:
            core = ApexApp(port=self.port.value(), chat=OpenAICompatClient(config),
                           guide_backend=f"Ollama · {config.model}",
                           guide_level=self.settings.value("guideLevel", "basic", type=str),
                           knowledge=KnowledgeBase.load(), transcribe=self.transcriber)
        except OSError as exc:
            self.error = f"Could not start APEX on port {self.port.value()}. {exc}"
        else:
            core.pipeline.presenter.sinks.append(self)
            self.core = core
            self.guide = GuideAPI(core.guide)
            self.brain = BrainAPI(core.brain)
            core.start()
            self.error = ""
        self.refresh()

    def apply_settings(self):
        config = self.model_config()
        self.model.setText(config.model)
        self.settings.setValue("model", config.model)
        self.settings.setValue("port", self.port.value())
        self.settings.sync()
        if self.core is None:
            self.start_core()
        else:
            self.core.guide.client = OpenAICompatClient(config)
            self.core.guide.backend = f"Ollama · {config.model}"
            if self.core.hub_address[1] != self.port.value():
                self.error = "The new CAD port will be used after you reopen APEX-GUI."
            else:
                self.error = ""
            self.refresh()

    def send(self, frame):
        # Published by the core's worker threads. Only the Qt timer touches widgets.
        self.frame = frame

    def active_snapshot(self):
        if self.core is None or not self.core.pipeline.hub.client_count():
            return None
        state = self.core.brain.state
        focus = state.focus
        return state.latest(focus) if focus else None

    def send_guide(self, message):
        if self.guide is None:
            return False
        snapshot = self.active_snapshot()
        if snapshot:
            message = dict(message, platform=snapshot.platform)
        sent = self.guide.send(message)
        if sent and message.get("action") == "level":
            self.settings.setValue("guideLevel", self.guide.state()["level"])
        return sent

    def send_audio(self, audio):
        return self.send_guide({"action": "ask_audio", "audio": audio})

    def send_diagnostic(self, message):
        snapshot = self.active_snapshot()
        if snapshot:
            self.brain.send(dict(message, op="diagnostic", scope=snapshot.scope.to_dict()))

    def refresh(self):
        count = self.core.pipeline.hub.client_count() if self.core else 0
        snapshot = self.active_snapshot()
        scope = dict(snapshot.scope.to_dict(), revision=snapshot.revision) if snapshot else None
        frame = self.frame
        chat = self.guide.state() if self.guide else {}
        display = (count, scope, frame, chat, self.error)
        if display == self.last_display:
            return
        self.last_display = display
        view = plan(frame.get("steps", []), scope)
        view["chat"] = chat
        if self.core is None:
            status = self.error
        elif count:
            status = "Your CAD adapter is connected."
        else:
            status = "APEX is ready. Open your CAD application to connect a model, or ask a general question in Chat."
        self.window.set_desktop_status(self.core is not None, count, status)
        address = ":%d" % self.core.hub_address[1] if self.core else ""
        detail = f"Local CAD connection · 127.0.0.1{address}" if address else "Local CAD connection unavailable"
        self.connection_detail.setText(f"{detail}\n{self.error}" if self.error else detail)
        self.window.update_session(view, frame.get("status", {}), scope, "")

    def close(self):
        self.timer.stop()
        if self.core is not None:
            self.core.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Open the standalone APEX-GUI desktop workspace.")
    parser.add_argument("--port", type=int, help="override the local CAD connection port")
    args = parser.parse_args(argv)
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    logging.basicConfig(level=logging.WARNING)
    app = QtWidgets.QApplication([])
    app.setApplicationName("APEX-GUI")
    app.setOrganizationName("APEX")
    mark = QtGui.QPixmap(64, 64)
    mark.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(mark)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(QtGui.QColor("#80b8ff"))
    painter.drawRoundedRect(0, 0, 64, 64, 14, 14)
    painter.setPen(QtGui.QColor("#132237"))
    font = painter.font()
    font.setPixelSize(40)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(mark.rect(), QtCore.Qt.AlignCenter, "A")
    painter.end()
    app.setWindowIcon(QtGui.QIcon(mark))
    session = DesktopSession(QtCore.QSettings(), args.port)
    app.aboutToQuit.connect(session.close)
    session.window.setWindowTitle("APEX-GUI")
    session.window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
