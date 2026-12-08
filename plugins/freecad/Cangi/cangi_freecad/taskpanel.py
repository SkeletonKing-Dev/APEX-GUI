"""Fields and buttons of the open task panel: listed for the guide, and outlined for a step.

A guide step may name what it uses in the panel a tool opens, by the label the user sees ("Length",
"Reversed", "OK"), or an entry of the panel shown when no tool is open ("New Body", "New Sketch").
The plugin finds it in FreeCAD's Tasks panel (Gui::TaskView::TaskView), outlines it with a frame
drawn on top (outline.py; for a label, also the input next to it) and scrolls it into view. Matching is by visible text, so
it works for any dialog without knowing its internals; normalize() and score() are pure (unit-tested).
"""
import logging
import re

from .hud_colors import DEFAULT_TOOL

log = logging.getLogger("cangi.taskpanel")

TASK_VIEW = "Gui::TaskView::TaskView"
MAX_FIELDS = 40
TEXT_CLASSES = ("QLabel", "QCheckBox", "QRadioButton", "QPushButton", "QToolButton", "QGroupBox")


def normalize(text):
    """'&OK' -> 'ok', 'Length:' -> 'length'."""
    text = re.sub(r"<[^>]+>", "", str(text or "")).replace("&", "")
    return " ".join(text.strip().rstrip(":").split()).lower()


def score(wanted, text):
    """How well a widget's text matches the wanted label: 3 exact, 2 starts with, 1 contains, 0 not."""
    a, b = normalize(wanted), normalize(text)
    if not a or not b:
        return 0
    if a == b:
        return 3
    if b.startswith(a) or a.startswith(b):
        return 2
    if len(a) >= 3 and a in b:
        return 1
    return 0


def _text_of(widget):
    for attr in ("text", "title"):
        try:
            value = getattr(widget, attr)()
            if value:
                return str(value)
        except Exception:
            continue
    return ""


def task_views(main_window):
    from .qt import QtWidgets
    return [w for w in main_window.findChildren(QtWidgets.QWidget)
            if w.metaObject().className() == TASK_VIEW and w.isVisible()]


def dialog_open(main_window):
    """True while a tool's task dialog is open (the Tasks panel itself always exists)."""
    try:
        import FreeCADGui as Gui
        return Gui.Control.activeDialog()
    except Exception:
        return bool(task_views(main_window))


def _texts(main_window):
    """(widget, text) for every visible widget with text in the task panel."""
    from .qt import QtWidgets
    out = []
    for view in task_views(main_window):
        for w in view.findChildren(QtWidgets.QWidget):
            if w.isVisible() and (w.metaObject().className() in TEXT_CLASSES
                                  or isinstance(w, QtWidgets.QAbstractButton)):
                text = _text_of(w)
                if normalize(text):
                    out.append((w, text))
    return out


def describe(main_window):
    """{"title", "fields"} of the open task panel, or None: for the guide's view of the app."""
    texts = _texts(main_window)
    if not texts:
        return None
    seen, fields = set(), []
    for _, text in texts:
        label = " ".join(re.sub(r"<[^>]+>", "", text).replace("&", "").split()).rstrip(":")
        if label and label.lower() not in seen and len(label) <= 60:
            seen.add(label.lower())
            fields.append(label)
    return {"title": "", "fields": fields[:MAX_FIELDS]}


def _containing_layout(layout, widget):
    """The (sub)layout that directly holds widget, searched recursively."""
    if layout is None:
        return None
    if layout.indexOf(widget) >= 0:
        return layout
    for i in range(layout.count()):
        child = layout.itemAt(i).layout()
        found = _containing_layout(child, widget) if child is not None else None
        if found is not None:
            return found
    return None


def input_next_to(label):
    """The input a label describes: its buddy, else the widget after it in its layout."""
    from .qt import QtWidgets
    try:
        buddy = label.buddy()
        if buddy is not None:
            return buddy
    except Exception:
        pass
    parent = label.parentWidget()
    layout = _containing_layout(parent.layout() if parent is not None else None, label)
    if layout is None:
        return None
    index = layout.indexOf(label)
    if isinstance(layout, QtWidgets.QGridLayout):
        row, col, _, _ = layout.getItemPosition(index)
        item = layout.itemAtPosition(row, col + 1)
    elif isinstance(layout, QtWidgets.QFormLayout):
        row, _ = layout.getWidgetPosition(label)
        item = layout.itemAt(row, QtWidgets.QFormLayout.FieldRole)
    else:
        item = layout.itemAt(index + 1) if index + 1 < layout.count() else None
    widget = item.widget() if item is not None else None
    return widget if widget is not None and widget.isVisible() else None


def find(main_window, wanted):
    """Widgets to outline for the wanted label ([] when not found): the best match and, for a label,
    the input next to it."""
    best, best_score = None, 0
    for widget, text in _texts(main_window):
        s = score(wanted, text)
        if s > best_score:
            best, best_score = widget, s
    if best is None:
        return []
    out = [best]
    if best.metaObject().className() == "QLabel":
        field = input_next_to(best)
        if field is not None:
            out.append(field)
    return out


def in_task_panel(widget):
    """True for a widget inside the Tasks panel, where entries ignore style sheets."""
    try:
        parent = widget.parentWidget()
        while parent is not None:
            if parent.metaObject().className() == TASK_VIEW:
                return True
            parent = parent.parentWidget()
    except (AttributeError, RuntimeError):
        pass
    return False


def _scroll_to(widget):
    from .qt import QtWidgets
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QtWidgets.QScrollArea):
            parent.ensureWidgetVisible(widget)
            return
        parent = parent.parentWidget()


class TaskPanelHighlight:
    """Outlines the task panel field a step names, and restores it afterwards.

    set(label) returns a note for the dock ("" when outlined or nothing to say). pending is True while
    the label is wanted but not found yet (the user has not opened the tool's panel yet); the HUD then
    checks again shortly."""

    def __init__(self, main_window, finder=find, outlines=None):
        self.main_window = main_window
        self._find = finder
        self._outlines = outlines
        self.color = DEFAULT_TOOL
        self._last = None
        self.pending = False

    def set(self, label):
        self._restore()
        self.pending = False
        if not label:
            self._last = None
            return ""
        try:
            widgets = self._find(self.main_window, label)
        except Exception:
            log.debug("task panel lookup failed", exc_info=True)
            widgets = []
        if widgets:
            if self._outlines is None:
                from .outline import Outlines
                self._outlines = Outlines()
            self._outlines.color = self.color
            for w in widgets:
                self._outlines.show(w)
            _scroll_to(widgets[-1])
            self._report(("found", label), logging.INFO, "outlining %r in the task panel", label)
            return ""
        self.pending = True
        if dialog_open(self.main_window):
            self._report(("missing", label), logging.INFO, "%r not found in the open task panel", label)
            return 'Look for "%s" in the Tasks panel.' % label
        self._report(("waiting", label), logging.DEBUG, "waiting for a task panel with %r", label)
        return ""

    def _report(self, key, level, msg, *args):
        if key != self._last:
            self._last = key
            log.log(level, msg, *args)

    def _restore(self):
        if self._outlines is not None:
            self._outlines.clear()
