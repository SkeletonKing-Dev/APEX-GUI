"""The Diagnostic brain page's widgets: the current hint and the design intent of the edited sketch
(Qt widgets only; the logic they show lives in intent.py, which is unit-tested).

The FreeCAD dock has its own copy in its plugin; both send the same diagnostic messages."""
import time

from PySide6 import QtCore, QtWidgets

from .intent import FIXED, LEVELS, RELATIONS, Echo, describe, intent_message, measured_offset, selection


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


def _label(text="", name=None, wrap=True):
    label = QtWidgets.QLabel(text)
    label.setWordWrap(wrap)
    label.setMinimumWidth(10)
    if name:
        label.setObjectName(name)
    return label


def _combo(items):
    """A dropdown that may shrink with its page instead of forcing it wider."""
    combo = QtWidgets.QComboBox()
    combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    for label, value in items:
        combo.addItem(label, value)
    return combo


class HintCard(QtWidgets.QFrame):
    """The brain's current hint (red: will break, amber: can move) or a short message (blue)."""

    def __init__(self, on_dismiss):
        super().__init__()
        self.setObjectName("ApexHint")
        self._finding = None
        self._title = _label(name="ApexHintTitle")
        self._text = _label()
        self._dismiss = QtWidgets.QPushButton("Dismiss")
        self._dismiss.clicked.connect(lambda *_: on_dismiss(self._finding))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._title, 1)
        row.addWidget(self._dismiss, 0, QtCore.Qt.AlignTop)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.addLayout(row)
        layout.addWidget(self._text)
        self.show_hint(None, None)

    def show_hint(self, hint, message):
        if hint:
            self._finding = hint["finding_id"]
            icon = "!" if hint.get("status") == "possible_violation" else "✕"
            self._title.setText("%s  %s" % (icon, hint["title"]))
            self._text.setText(hint["text"])
            self._text.setVisible(True)
            self._dismiss.setVisible(True)
            status = hint.get("status", "violated")
        elif message:
            self._finding = None
            self._title.setText("Clarify" if message.get("action") == "clarify" else "APEX")
            self._text.setText(message["text"])
            self._dismiss.setVisible(False)
            status = "message"
        else:
            self._finding = None
            self.setVisible(False)
            return
        self.setProperty("status", status)
        self.style().unpolish(self)   # re-apply the stylesheet for the new status
        self.style().polish(self)
        self.setVisible(True)


class Card(QtWidgets.QFrame):
    """A framed section with a bold header; body() is the layout to fill."""

    def __init__(self, title):
        super().__init__()
        self.setObjectName("ApexCard")
        self._layout = QtWidgets.QVBoxLayout(self)
        self._layout.setContentsMargins(8, 6, 8, 8)
        self._layout.addWidget(_label(title, "ApexSection"))

    def body(self):
        return self._layout


class DiagnosticPanel(Card):
    """Design intent for the holes of the edited sketch, and an on-demand check.

    Choosing an intent applies it at once. "Auto" leaves the intent to the brain, and the panel
    shows what it inferred. The dropdown mirrors the brain, so a change from the dashboard shows here.
    """

    def __init__(self, on_diagnostic):
        super().__init__("Design intent")
        self._send = on_diagnostic
        self._view = None
        self._echo = Echo(time.monotonic)
        self._scope = _label("Open a sketch to check it.", "ApexMuted")
        self._relation = _combo(RELATIONS)
        self._distance = QtWidgets.QDoubleSpinBox()
        self._distance.setRange(0.0, 100000.0)
        self._distance.setDecimals(2)
        self._distance.setSuffix(" mm")
        self._distance.setValue(40.0)
        self._distance.setMaximumWidth(110)
        self._headline = _label(name="ApexHeadline")
        self._holes = _label()
        self._holes.setTextFormat(QtCore.Qt.RichText)
        self._check = QtWidgets.QPushButton("Check now")
        self._level = _combo(LEVELS)

        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._relation, 1)
        row.addWidget(self._distance)
        actions = QtWidgets.QHBoxLayout()
        actions.addWidget(self._check)
        actions.addStretch(1)
        actions.addWidget(QtWidgets.QLabel("Hints:"))
        actions.addWidget(self._level)
        layout = self.body()
        layout.addWidget(self._scope)
        layout.addWidget(QtWidgets.QLabel("When the width changes, holes should"))
        layout.addLayout(row)
        layout.addWidget(self._headline)
        layout.addWidget(self._holes)
        layout.addLayout(actions)

        self._relation.currentIndexChanged.connect(lambda *_: self._relation_chosen())
        self._distance.editingFinished.connect(self._distance_changed)
        self._check.clicked.connect(lambda *_: self._send({"action": "check"}))
        self._level.currentIndexChanged.connect(
            lambda *_: self._send({"action": "feedback", "level": self._level.currentData()}))
        self._sync_distance()
        self.set_context(None)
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
        self._headline.setText(head[0])
        self._holes.setText("<br>".join(
            "%s: %s <span style='color:gray'>(%s)</span>" % (_esc(r["label"]), _esc(r["text"]), _esc(r["detail"]))
            for r in rows))
        self._holes.setVisible(bool(rows))

    def set_context(self, active):
        if active:
            self._scope.setText("Sketch %s in %s · revision %s" % (
                active.get("sketch"), active.get("document"), active.get("revision")))
        else:
            self._scope.setText("Open a sketch (double-click it) to check it.")
        self._check.setEnabled(bool(active))
