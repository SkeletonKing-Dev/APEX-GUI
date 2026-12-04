from .panel import DiagnosticPanel, GuidePanel
from .plan import IDLE, plan
from .qt import QtCore, QtWidgets
from .scene import SceneOverlay
from .toolbar import ToolbarHighlight


class Hud:
    """Applies overlay frames: scene graphics, toolbar highlight and the APEX dock.

    on_diagnostic(message)   sends a brain request (intent, check, dismiss, feedback)
    scope()                  the edited sketch {"document", "sketch", "revision"} or None
    on_rendered(finding_id)  called after a diagnostic finding was actually drawn
    Routed steps are checked against scope() on every render, so a late frame for another
    sketch or an older revision is never drawn.
    """

    def __init__(self, main_window, on_action, on_diagnostic=None, scope=None, on_rendered=None):
        self.main_window = main_window
        self.scope = scope or (lambda: None)
        self.on_rendered = on_rendered
        self.panel = GuidePanel(on_action)
        self.diagnostics = DiagnosticPanel(on_diagnostic or (lambda message: None))
        self.scene = SceneOverlay()
        self.toolbar = ToolbarHighlight(main_window)
        container = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.diagnostics)
        layout.addWidget(self.panel)
        self.dock = QtWidgets.QDockWidget("APEX", main_window)
        self.dock.setObjectName("CangiPanel")
        self.dock.setWidget(container)
        main_window.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.dock)
        self._steps = []
        self._status = IDLE
        self._drawn_finding = None

    def apply(self, frame):
        self._steps = frame.get("steps", [])
        self._status = frame.get("status") or IDLE
        self.rerender()

    def rerender(self):
        active = self.scope()
        p = plan(self._steps, active)
        self.scene.show(p["markers"], p["regions"])
        self.toolbar.set(p["tool"])
        self.panel.show_content(p["lines"], self._status)
        self.diagnostics.set_context(active, p["finding"])
        self.diagnostics.set_intent(p["intent"])
        if p["finding"] and p["finding"] != self._drawn_finding and self.on_rendered:
            self.on_rendered(p["finding"])
        self._drawn_finding = p["finding"]

    def close(self):
        self.apply({})
        self.main_window.removeDockWidget(self.dock)
        self.dock.deleteLater()
