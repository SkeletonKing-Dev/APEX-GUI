from .plan import status_text
from .qt import QtWidgets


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


RELATIONS = [("Not set", None), ("Stay centred", "centered_between_sides"),
             ("Fixed from left edge", "fixed_offset_from_left"),
             ("Fixed from right edge", "fixed_offset_from_right"), ("Free to move", "free_position")]
LEVELS = [("Instructional", "instructional"), ("Socratic", "socratic"), ("Confirmatory", "confirmatory")]


def intent_message(relation, distance_mm):
    """The dock's 'Set intent' request. Pure, so it is unit-tested without Qt."""
    if relation is None:
        return {"action": "clear_intent"}
    msg = {"action": "intent", "relation": relation, "source": "learner"}
    if relation in ("fixed_offset_from_left", "fixed_offset_from_right"):
        msg["distance_mm"] = float(distance_mm)
    return msg


class DiagnosticPanel(QtWidgets.QGroupBox):
    """Design intent for the holes of the edited sketch, an on-demand check, and dismissal."""

    def __init__(self, on_diagnostic):
        super().__init__("Design intent")
        self._send = on_diagnostic
        self._finding = None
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
        self._set = QtWidgets.QPushButton("Set intent")
        self._check = QtWidgets.QPushButton("Check now")
        self._dismiss = QtWidgets.QPushButton("Dismiss hint")
        self._level = QtWidgets.QComboBox()
        for label, value in LEVELS:
            self._level.addItem(label, value)

        intent = QtWidgets.QHBoxLayout()
        intent.addWidget(QtWidgets.QLabel("When the width changes, holes should"))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._relation, 1)
        row.addWidget(self._distance)
        row.addWidget(self._set)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(self._check)
        actions.addWidget(self._dismiss)
        actions.addWidget(QtWidgets.QLabel("Hints:"))
        actions.addWidget(self._level)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self._scope)
        layout.addLayout(intent)
        layout.addLayout(row)
        layout.addLayout(actions)

        self._relation.currentIndexChanged.connect(lambda *_: self._sync())
        self._set.clicked.connect(lambda *_: self._send(
            intent_message(self._relation.currentData(), self._distance.value())))
        self._check.clicked.connect(lambda *_: self._send({"action": "check"}))
        self._dismiss.clicked.connect(lambda *_: self._send({"action": "dismiss", "finding_id": self._finding}))
        self._level.currentIndexChanged.connect(
            lambda *_: self._send({"action": "feedback", "level": self._level.currentData()}))
        self._sync()
        self.set_context(None, None)

    def _sync(self):
        rel = self._relation.currentData()
        self._distance.setEnabled(rel in ("fixed_offset_from_left", "fixed_offset_from_right"))

    def set_context(self, active, finding_id):
        self._finding = finding_id
        if active:
            self._scope.setText("Sketch %s in %s (revision %s)" % (
                active.get("sketch"), active.get("document"), active.get("revision")))
        else:
            self._scope.setText("Open a sketch to check it.")
        self._check.setEnabled(bool(active))
        self._dismiss.setEnabled(bool(finding_id))
