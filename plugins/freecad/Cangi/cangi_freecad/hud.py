import logging

from .panel import ChatPanel, DiagnosticPanel, HintCard
from .plan import IDLE, plan
from .qt import QtCore, QtWidgets
from .scene import SceneOverlay
from .style import DOCK, repolish
from .taskpanel import TaskPanelHighlight
from .toolbar import ToolbarHighlight
from .voice_shortcut import PushToTalkShortcut
from .hud_colors import read_colors, rgb

RECHECK_MS = 500   # how often a step's button or field that is not on screen yet is looked for again


log = logging.getLogger("cangi.hud")


class Hud:
    """Applies overlay frames: scene graphics, toolbar highlight and the APEX dock.

    on_guide(message)        sends a guide request (ask, next, back, stop, clear, goto)
    on_diagnostic(message)   sends a brain request (intent, check, dismiss, feedback)
    scope()                  the edited sketch {"document", "sketch", "revision"} or None
    on_rendered(finding_id)  called after a diagnostic finding was actually drawn
    on_voice(audio)          sends a push-to-talk recording (base64 PCM); None: no voice button or shortcut
    Routed steps are checked against scope() on every render, so a late frame for another
    sketch or an older revision is never drawn.
    """

    def __init__(self, main_window, on_guide, on_diagnostic=None, scope=None, on_rendered=None,
                 on_voice=None):
        self.main_window = main_window
        self.scope = scope or (lambda: None)
        self.on_rendered = on_rendered
        self._on_guide = on_guide
        self._on_voice = on_voice
        self._on_diagnostic = on_diagnostic or (lambda message: None)
        self._workspace = None
        send = self._on_diagnostic
        self.hint = HintCard(lambda finding: send({"action": "dismiss", "finding_id": finding}))
        self.diagnostics = DiagnosticPanel(send)
        self.panel = ChatPanel(on_guide, on_voice)
        self.scene = SceneOverlay()
        self.toolbar = ToolbarHighlight(main_window)
        self.task_panel = TaskPanelHighlight(main_window)
        self._field = None
        self._tool = None
        self._notes = ""
        self._lesson = None
        self._tool_note = self._field_note = ""
        self._check_queued = False

        title = QtWidgets.QLabel("APEX")
        title.setObjectName("ApexTitle")
        self._conn = QtWidgets.QLabel()
        self._conn.setObjectName("ApexConn")
        header = QtWidgets.QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._conn)
        workspace = QtWidgets.QPushButton("Workspace")
        workspace.setToolTip("Open the APEX-GUI workspace")
        workspace.clicked.connect(self.open_workspace)
        header.addWidget(workspace)

        root = QtWidgets.QWidget()
        root.setObjectName("ApexRoot")
        root.setStyleSheet(DOCK)
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.addLayout(header)
        layout.addWidget(self.hint)
        layout.addWidget(self.diagnostics)
        layout.addWidget(self.panel, 1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(root)
        self.dock = QtWidgets.QDockWidget("APEX", main_window)
        self.dock.setObjectName("CangiPanel")
        self.dock.setWidget(scroll)
        self.dock.setMinimumWidth(320)
        main_window.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.dock)
        mic = self.panel.voice_recorder()
        self._shortcut = PushToTalkShortcut(
            main_window, self.dock, mic, follow_preferences=True) if mic is not None else None
        self._steps = []
        self._status = IDLE
        self._drawn_finding = None
        self.set_connected(False)
        self._hud_settings = QtCore.QSettings("APEX", "APEX-GUI")
        self._hud_colors = None
        self._color_timer = QtCore.QTimer(self.dock)
        self._color_timer.timeout.connect(self._refresh_colors)
        self._refresh_colors()
        self._color_timer.start(1000)
        # Switching workbench shows other toolbar buttons: move the highlight to the step's tool.
        try:
            main_window.workbenchActivated.connect(lambda *_: self.rerender())
        except Exception:
            log.debug("workbenchActivated signal not available; highlight follows the next frame")

    def open_workspace(self):
        if self._workspace is None:
            from .workspace import WorkspaceWindow

            self._workspace = WorkspaceWindow(self.main_window, self._on_guide, self._on_diagnostic, self._on_voice)
        self._workspace.set_connected(self._online)
        active = self.scope()
        self._workspace.update_session(plan(self._steps, active), self._status, active, self._notes)
        self._workspace.show()
        self._workspace.raise_()
        self._workspace.activateWindow()

    def set_connected(self, online):
        self._online = online
        if self._workspace is not None:
            self._workspace.set_connected(online)
        self._conn.setText("● connected" if online else "○ offline (start apex run)")
        self._conn.setProperty("online", "true" if online else "false")
        repolish(self._conn)

    def apply(self, frame):
        self._steps = frame.get("steps", [])
        self._status = frame.get("status") or IDLE
        self.rerender()

    def rerender(self):
        active = self.scope()
        p = plan(self._steps, active)
        self.scene.show(p["markers"], p["regions"])
        self._tool, self._field = p["tool"], p["field"]
        self._highlight()
        self._watch()
        self.hint.show_hint(p["hint"], p["message"])
        self.diagnostics.set_context(active)
        self.diagnostics.set_intent(p["intent"])
        current = (p["chat"] or {}).get("active") or {}
        lesson = (current["lesson"], current["turn"]) if current.get("lesson") else None
        if lesson is not None and lesson != self._lesson:
            self.dock.show()
            self.dock.raise_()
        self._lesson = lesson
        self.panel.show_chat(p["chat"], self._status)
        if self._workspace is not None and self._workspace.isVisible():
            self._workspace.update_session(p, self._status, active, self._notes)
        if p["finding"] and p["finding"] != self._drawn_finding and self.on_rendered:
            self.on_rendered(p["finding"])
        self._drawn_finding = p["finding"]

    def _refresh_colors(self):
        self._hud_settings.sync()
        colors = read_colors(self._hud_settings)
        if colors != self._hud_colors:
            self._hud_colors = colors
            self.toolbar.color, self.task_panel.color = colors[0], colors[0]
            self.scene.color = tuple(channel / 255 for channel in rgb(colors[1]))
            self.rerender()

    def _highlight(self, only_pending=False):
        """Highlight the step's tool and task panel field; show the dock note only when it changes.
        only_pending: redo only what was not found yet (a found field is not scrolled to again)."""
        if not only_pending or self.toolbar.pending:
            self._tool_note = self.toolbar.set(self._tool)
        if not only_pending or self.task_panel.pending:
            self._field_note = self.task_panel.set(self._field)
        text = " ".join(n for n in (self._tool_note, self._field_note) if n)
        if text != self._notes:
            self._notes = text
            self.panel.show_tool_hint(text)
            if self._workspace is not None:
                self._workspace.show_tool_hint(text)

    def _watch(self):
        """The step's button or field is not on screen yet (a dialog not opened yet, or a new document
        whose Tasks panel and toolbars FreeCAD is still building): look again shortly."""
        if (self.toolbar.pending or self.task_panel.pending) and not self._check_queued:
            self._check_queued = True
            QtCore.QTimer.singleShot(RECHECK_MS, self._recheck)

    def _recheck(self):
        self._check_queued = False
        if self.toolbar.pending or self.task_panel.pending:
            self._highlight(only_pending=True)
            self._watch()

    def close(self):
        self._color_timer.stop()
        if self._workspace is not None:
            self._workspace.close()
            self._workspace.deleteLater()
            self._workspace = None
        if self._shortcut is not None:
            self._shortcut.close()
        self.apply({})
        self.main_window.removeDockWidget(self.dock)
        self.dock.deleteLater()
