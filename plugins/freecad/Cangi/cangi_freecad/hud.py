import FreeCAD
import FreeCADGui as Gui

from .panel import DiagnosticPanel, GuidePanel
from .plan import IDLE, plan
from .qt import QtCore, QtWidgets
from .scene import SceneOverlay
from .toolbar import ToolbarHighlight
from .voice_shortcut import PushToTalkShortcut


class Hud:
    """Applies overlay frames: scene graphics, toolbar highlight and the APEX dock.

    on_diagnostic(message)   sends a brain request (intent, check, dismiss, feedback)
    scope()                  the edited sketch {"document", "sketch", "revision"} or None
    on_rendered(finding_id)  called after a diagnostic finding was actually drawn
    Routed steps are checked against scope() on every render, so a late frame for another
    sketch or an older revision is never drawn.
    """

    def __init__(self, main_window, on_action, on_diagnostic=None, scope=None, on_rendered=None,
                 on_voice=None):
        self.main_window = main_window
        self.scope = scope or (lambda: None)
        self.on_rendered = on_rendered
        self.panel = GuidePanel(on_action, on_voice)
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
        mic = self.panel.voice_recorder()
        self._shortcut = PushToTalkShortcut(main_window, self.dock, mic) if mic is not None else None
        self._steps = []
        self._status = IDLE
        self._drawn_finding = None
        self._tool = None
        self._lines = []
        self._toolbar_hint = ""
        self._toolbar_timer = QtCore.QTimer(self.dock)
        self._toolbar_timer.setInterval(300)
        self._toolbar_timer.timeout.connect(self._refresh_toolbar)

    def apply(self, frame):
        self._steps = frame.get("steps", [])
        self._status = frame.get("status") or IDLE
        self.rerender()

    def rerender(self):
        active = self.scope()
        p = plan(self._steps, active)
        self.scene.show(p["markers"], p["regions"])
        self._tool, self._lines = p["tool"], p["lines"]
        self._refresh_toolbar()
        self._show_panel()
        if self._tool:
            self._toolbar_timer.start()
        else:
            self._toolbar_timer.stop()
        self.diagnostics.set_context(active, p["finding"])
        if p["finding"] and p["finding"] != self._drawn_finding and self.on_rendered:
            self.on_rendered(p["finding"])
        self._drawn_finding = p["finding"]

    def _refresh_toolbar(self):
        target, prerequisite = self._toolbar_target()
        hint = "\n".join(filter(None, [prerequisite, self.toolbar.set(target)]))
        if hint != self._toolbar_hint:
            self._toolbar_hint = hint
            self._show_panel()

    def _show_panel(self):
        status = self._status
        if self._toolbar_hint:
            status = dict(status, text="\n".join(filter(None, [status.get("text"), self._toolbar_hint])))
        self.panel.show_content(self._lines, status)

    def _toolbar_target(self):
        if not self._tool:
            return None, ""
        command, subtle = self._tool
        document = FreeCAD.ActiveDocument
        if command.startswith(("Sketcher_", "PartDesign_", "Part_")) and document is None:
            return ("Std_New", subtle), "Click the highlighted New Document button first."
        if command.startswith(("Sketcher_Create", "Sketcher_Constrain")) or command == "Sketcher_Dimension":
            view = Gui.ActiveDocument
            if view is not None and view.getInEdit() is None:
                if any(obj.TypeId == "Sketcher::SketchObject" for obj in document.Objects):
                    return None, "Double-click the sketch in the model tree to show its drawing tools."
                return ("Sketcher_NewSketch", subtle), "Click Create Sketch first to show its drawing tools."
        return self._tool, ""

    def close(self):
        if self._shortcut is not None:
            self._shortcut.close()
        self.apply({})
        self.main_window.removeDockWidget(self.dock)
        self.dock.deleteLater()
