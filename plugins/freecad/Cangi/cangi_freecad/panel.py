"""APEX dock sections: the current hint, design intent, and the guide chat (Qt widgets only;
the logic they show lives in intent.py, chatview.py and plan.py, which are unit-tested)."""
import time

from . import chatview
from .intent import FIXED, LEVELS, RELATIONS, Echo, describe, intent_message, measured_offset, selection
from .plan import status_text
from .qt import QtCore, QtWidgets
from .style import repolish


class _blocked:
    """Change a widget without emitting its signals (programmatic updates are not learner input)."""

    def __init__(self, widget):
        self.widget = widget

    def __enter__(self):
        self._old = self.widget.blockSignals(True)

    def __exit__(self, *exc):
        self.widget.blockSignals(self._old)


# The guide's learner levels (apex.guide.prompts.LEVELS); basic is the default.
GUIDE_LEVELS = (("Beginner (explain everything)", "basic"), ("Intermediate", "intermediate"),
                ("Advanced (brief)", "advanced"))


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
    """A dropdown that may shrink with the dock instead of forcing it wider."""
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
        repolish(self)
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


class ChatPanel(Card):
    """The guide conversation, mirrored with the dashboard: ask (typed or push-to-talk), step, jump to a
    step, clear. on_voice(base64 pcm) -> bool sends a recording; None hides the voice button."""

    def __init__(self, on_guide, on_voice=None):
        super().__init__("Guide")
        self._send = on_guide
        self._log = QtWidgets.QTextBrowser()
        self._log.setOpenLinks(False)
        self._log.setMinimumHeight(140)
        self._log.anchorClicked.connect(self._clicked)
        self._step = QtWidgets.QFrame()
        self._step.setObjectName("ApexStep")
        self._step_head = _label(name="ApexStepHead")
        self._step_text = _label(name="ApexStepText")
        step_layout = QtWidgets.QVBoxLayout(self._step)
        step_layout.setContentsMargins(6, 4, 6, 4)
        step_layout.addWidget(self._step_head)
        step_layout.addWidget(self._step_text)
        self._tool_hint = _label(name="ApexToolHint")
        self._tool_hint.setVisible(False)
        self._status = _label(name="ApexMuted")
        self._level = _combo(GUIDE_LEVELS)
        self._level.setToolTip("How much the guide spells out. Applies to the next question.")
        self._back = QtWidgets.QPushButton("Back")
        self._next = QtWidgets.QPushButton("Next")
        self._next.setObjectName("ApexPrimary")
        self._stop = QtWidgets.QPushButton("Stop")
        self._clear = QtWidgets.QPushButton("Clear")
        self._input = QtWidgets.QLineEdit()
        self._input.setMinimumWidth(60)
        self._input.setPlaceholderText("Ask for help, e.g. make a plate with a centred hole")
        ask = QtWidgets.QPushButton("Ask")
        ask.setObjectName("ApexPrimary")

        nav = QtWidgets.QHBoxLayout()
        for b in (self._back, self._next, self._stop, self._clear):
            b.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
            b.setMinimumWidth(40)
        for b in (self._back, self._next, self._stop):
            nav.addWidget(b)
        nav.addStretch(1)
        nav.addWidget(self._clear)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self._input, 1)
        top.addWidget(ask)
        self._mic = None
        if on_voice is not None:
            from .mic import Microphone
            from .recorder import MISSING
            self._mic = Microphone(self, on_voice, self._voice_status)
            speak = QtWidgets.QPushButton("Hold to Ask")
            speak.setToolTip("Hold this button or your voice shortcut while you speak, then release to ask. Transcribed on this "
                             "computer." if self._mic.available
                             else MISSING)
            speak.setEnabled(self._mic.available)
            speak.pressed.connect(self._mic.press)
            speak.released.connect(self._mic.release)
            top.addWidget(speak)
        level_row = QtWidgets.QHBoxLayout()
        level_row.addWidget(_label("Explain for", "ApexMuted", wrap=False))
        level_row.addWidget(self._level, 1)
        layout = self.body()
        layout.addLayout(level_row)
        layout.addWidget(self._log, 1)
        layout.addWidget(self._step)
        layout.addWidget(self._tool_hint)
        layout.addWidget(self._status)
        layout.addLayout(nav)
        layout.addLayout(top)

        self._input.returnPressed.connect(self._submit)
        ask.clicked.connect(lambda *_: self._submit())
        self._back.clicked.connect(lambda *_: self._send({"action": "back"}))
        self._next.clicked.connect(lambda *_: self._send({"action": "next"}))
        self._stop.clicked.connect(lambda *_: self._send({"action": "stop"}))
        self._clear.clicked.connect(lambda *_: self._send({"action": "clear"}))
        self._level.currentIndexChanged.connect(
            lambda *_: self._send({"action": "level", "level": self._level.currentData()}))
        self.show_chat(None, {})

    def voice_recorder(self):
        """The microphone for the push-to-talk shortcut, or None when voice is off or unavailable."""
        return self._mic if self._mic is not None and self._mic.available else None

    def _voice_status(self, text):
        self._status.setText(text)
        self._status.setVisible(bool(text))

    def hideEvent(self, event):
        if self._mic is not None:
            self._mic.cancel()
        super().hideEvent(event)

    def show_tool_hint(self, text):
        """Why the step's tool is not highlighted, e.g. it is in another workbench ("" hides it)."""
        self._tool_hint.setText(text or "")
        self._tool_hint.setVisible(bool(text))

    def _submit(self):
        text = self._input.text().strip()
        if text:
            self._input.clear()
            self._send({"action": "ask", "text": text})

    def _clicked(self, url):
        index = chatview.goto_index(url.toString())
        if index is not None:
            self._send({"action": "goto", "index": index})

    def show_chat(self, state, status):
        html = chatview.render(state)
        if html != getattr(self, "_html", None):
            self._html = html
            self._log.setHtml(html)
            bar = self._log.verticalScrollBar()
            bar.setValue(bar.maximum())
        step = chatview.current_step(state)
        self._step.setVisible(step is not None)
        if step:
            self._step_head.setText(step[0])
            self._step_text.setText(step[1])
        level = (state or {}).get("level") or GUIDE_LEVELS[0][1]
        index = self._level.findData(level)
        if index >= 0 and index != self._level.currentIndex():
            with _blocked(self._level):
                self._level.setCurrentIndex(index)
        active = bool(state and state.get("active"))
        self._back.setEnabled(active and state["active"]["index"] > 0)
        self._next.setEnabled(active)
        current = (state or {}).get("active") or {}
        is_finish = current.get("lesson") and current["index"] == current["total"] - 1
        self._next.setText("Finish" if is_finish else "Next")
        self._stop.setEnabled(active)
        self._clear.setEnabled(bool(state and state.get("turns")))
        text = status_text(status or {})
        self._status.setText(text)
        self._status.setVisible(bool(text) and (status or {}).get("state") != "thinking")
