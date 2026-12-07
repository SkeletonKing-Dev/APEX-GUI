import logging

from .panel import ChatPanel, DiagnosticPanel, HintCard
from .plan import IDLE, plan
from .qt import QtCore, QtWidgets
from .scene import SceneOverlay
from .style import DOCK, repolish
from .taskpanel import TaskPanelHighlight
from .toolbar import ToolbarHighlight


log = logging.getLogger("cangi.hud")


class Hud:
    """Applies overlay frames: scene graphics, toolbar highlight and the APEX dock.

    on_guide(message)        sends a guide request (ask, next, back, stop, clear, goto)
    on_diagnostic(message)   sends a brain request (intent, check, dismiss, feedback)
    scope()                  the edited sketch {"document", "sketch", "revision"} or None
    on_rendered(finding_id)  called after a diagnostic finding was actually drawn
    Routed steps are checked against scope() on every render, so a late frame for another
    sketch or an older revision is never drawn.
    """

    def __init__(self, main_window, on_guide, on_diagnostic=None, scope=None, on_rendered=None):
        self.main_window = main_window
        self.scope = scope or (lambda: None)
        self.on_rendered = on_rendered
        send = on_diagnostic or (lambda message: None)
        self.hint = HintCard(lambda finding: send({"action": "dismiss", "finding_id": finding}))
        self.diagnostics = DiagnosticPanel(send)
        self.panel = ChatPanel(on_guide)
        self.scene = SceneOverlay()
        self.toolbar = ToolbarHighlight(main_window)
        self.task_panel = TaskPanelHighlight(main_window)
        self._field = None
        self._field_check = False

        title = QtWidgets.QLabel("APEX")
        title.setObjectName("ApexTitle")
        self._conn = QtWidgets.QLabel()
        self._conn.setObjectName("ApexConn")
        header = QtWidgets.QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._conn)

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
        self._steps = []
        self._status = IDLE
        self._drawn_finding = None
        self.set_connected(False)
        # Switching workbench shows other toolbar buttons: move the highlight to the step's tool.
        try:
            main_window.workbenchActivated.connect(lambda *_: self.rerender())
        except Exception:
            log.debug("workbenchActivated signal not available; highlight follows the next frame")

    def set_connected(self, online):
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
        self._field = p["field"]
        notes = [self.toolbar.set(p["tool"]), self.task_panel.set(self._field)]
        self.panel.show_tool_hint(" ".join(n for n in notes if n))
        self._watch_field()
        self.hint.show_hint(p["hint"], p["message"])
        self.diagnostics.set_context(active)
        self.diagnostics.set_intent(p["intent"])
        self.panel.show_chat(p["chat"], self._status)
        if p["finding"] and p["finding"] != self._drawn_finding and self.on_rendered:
            self.on_rendered(p["finding"])
        self._drawn_finding = p["finding"]

    def _watch_field(self):
        """The step's field is in a panel the user has not opened yet: look again shortly."""
        if self.task_panel.pending and not self._field_check:
            self._field_check = True
            QtCore.QTimer.singleShot(500, self._recheck_field)

    def _recheck_field(self):
        self._field_check = False
        if self._field and self.task_panel.pending:
            note = self.task_panel.set(self._field)
            if not self.task_panel.pending or note:
                self.rerender()
            else:
                self._watch_field()

    def close(self):
        self.apply({})
        self.main_window.removeDockWidget(self.dock)
        self.dock.deleteLater()
