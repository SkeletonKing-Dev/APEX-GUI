import time

from .intent import FIXED, LEVELS, RELATIONS, Echo, describe, intent_message, measured_offset, selection
from .plan import status_text
from .qt import QtCore, QtWidgets


class GuidePanel(QtWidgets.QWidget):
    """Ask box, status line, current instruction and navigation buttons."""

    def __init__(self, on_action):
        super().__init__()
        self._on_action = on_action
        self._input = QtWidgets.QLineEdit()
        self._input.setPlaceholderText("Ask for help, e.g. model a cube")
        ask = QtWidgets.QPushButton("Ask")
        self._status = QtWidgets.QLabel()
        self._text = QtWidgets.QLabel()
        for label in (self._status, self._text):
            label.setWordWrap(True)
        self._back = QtWidgets.QPushButton("Back")
        self._next = QtWidgets.QPushButton("Next")
        self._stop = QtWidgets.QPushButton("Stop")

        top = QtWidgets.QHBoxLayout()
        top.addWidget(self._input)
        top.addWidget(ask)
        nav = QtWidgets.QHBoxLayout()
        for b in (self._back, self._next, self._stop):
            nav.addWidget(b)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self._status)
        layout.addWidget(self._text)
        layout.addLayout(nav)
        layout.addStretch(1)

        self._input.returnPressed.connect(self._submit)
        ask.clicked.connect(lambda *_: self._submit())
        self._back.clicked.connect(lambda *_: on_action("back", ""))
        self._next.clicked.connect(lambda *_: on_action("next", ""))
        self._stop.clicked.connect(lambda *_: on_action("stop", ""))
        self.show_content([], {})

    def _submit(self):
        text = self._input.text().strip()
        if text:
            self._on_action("ask", text)

    def show_content(self, lines, status):
        self._text.setText("\n".join(lines))
        self._status.setText(status_text(status))
        for b in (self._back, self._next, self._stop):
            b.setEnabled(bool(lines))


class DiagnosticPanel(QtWidgets.QGroupBox):
    """Design intent for the holes of the edited sketch, an on-demand check, and dismissal.

    Choosing an intent applies it at once. "Auto" leaves the intent to the brain, and the panel
    shows what it inferred. The dropdown mirrors the brain, so a change from the dashboard shows here.
    """

    def __init__(self, on_diagnostic):
        super().__init__("Design intent")
        self._send = on_diagnostic
        self._finding = None
        self._view = None
        self._echo = Echo(time.monotonic)
        self._scope = QtWidgets.QLabel("Open a sketch to check it.")
        self._scope.setWordWrap(True)
        self._relation = QtWidgets.QComboBox()
        for label, value in RELATIONS:
            self._relation.addItem(label, value)
        self._distance = QtWidgets.QDoubleSpinBox()
        self._distance.setRange(0.0, 100000.0)
        self._distance.setDecimals(2)
        self._distance.setSuffix(" mm")
        self._distance.setValue(40.0)
        self._headline = QtWidgets.QLabel()
        self._headline.setWordWrap(True)
        self._holes = QtWidgets.QLabel()
        self._holes.setWordWrap(True)
        self._holes.setTextFormat(QtCore.Qt.RichText)
        self._check = QtWidgets.QPushButton("Check now")
        self._dismiss = QtWidgets.QPushButton("Dismiss hint")
        self._level = QtWidgets.QComboBox()
        for label, value in LEVELS:
            self._level.addItem(label, value)

        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._relation, 1)
        row.addWidget(self._distance)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(self._check)
        actions.addWidget(self._dismiss)
        actions.addStretch(1)
        actions.addWidget(QtWidgets.QLabel("Hints:"))
        actions.addWidget(self._level)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._scope)
        layout.addWidget(QtWidgets.QLabel("When the width changes, holes should"))
        layout.addLayout(row)
        layout.addWidget(self._headline)
        layout.addWidget(self._holes)
        layout.addLayout(actions)

        self._relation.currentIndexChanged.connect(lambda *_: self._relation_chosen())
        self._distance.editingFinished.connect(self._distance_changed)
        self._check.clicked.connect(lambda *_: self._send({"action": "check"}))
        self._dismiss.clicked.connect(lambda *_: self._send({"action": "dismiss", "finding_id": self._finding}))
        self._level.currentIndexChanged.connect(
            lambda *_: self._send({"action": "feedback", "level": self._level.currentData()}))
        self._sync_distance()
        self.set_context(None, None)
        self.set_intent(None)

    # ----- learner input: applied immediately --------------------------------------------------

    def _relation_chosen(self):
        rel = self._relation.currentData()
        offset = measured_offset(self._view, rel)
        if offset is not None:
            with _blocked(self._distance):
                self._distance.setValue(offset)
        self._sync_distance()
        self._apply(rel)

    def _distance_changed(self):
        rel = self._relation.currentData()
        if rel in FIXED:
            self._apply(rel)

    def _apply(self, rel):
        self._echo.sent(rel)
        self._send(intent_message(rel, self._distance.value()))

    def _sync_distance(self):
        self._distance.setEnabled(self._relation.currentData() in FIXED)

    # ----- brain output ----------------------------------------------------------------------

    def set_intent(self, view):
        """Mirror the intent in force and show what the brain inferred (view may be None)."""
        self._view = view
        rel, distance = selection(view)
        if self._echo.accept(rel):
            index = next((i for i, (_, v) in enumerate(RELATIONS) if v == rel), 0)
            with _blocked(self._relation):
                self._relation.setCurrentIndex(index)
            if distance is not None:
                with _blocked(self._distance):
                    self._distance.setValue(float(distance))
            self._sync_distance()
        head, rows = describe(view)
        self._headline.setText("<b>%s</b>" % _esc(head[0]))
        self._holes.setText("<br>".join(
            "%s: %s <span style='color:gray'>(%s)</span>" % (_esc(r["label"]), _esc(r["text"]), _esc(r["detail"]))
            for r in rows))
        self._holes.setVisible(bool(rows))

    def set_context(self, active, finding_id):
        self._finding = finding_id
        if active:
            self._scope.setText("Sketch %s in %s (revision %s)" % (
                active.get("sketch"), active.get("document"), active.get("revision")))
        else:
            self._scope.setText("Open a sketch to check it.")
        self._check.setEnabled(bool(active))
        self._dismiss.setEnabled(bool(finding_id))


class _blocked:
    """Change a widget without emitting its signals (programmatic updates are not learner input)."""

    def __init__(self, widget):
        self.widget = widget

    def __enter__(self):
        self._old = self.widget.blockSignals(True)

    def __exit__(self, *exc):
        self.widget.blockSignals(self._old)


def _esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
