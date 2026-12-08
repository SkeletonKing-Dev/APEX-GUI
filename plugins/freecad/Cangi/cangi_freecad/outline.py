"""A highlight frame drawn over a widget, for widgets that ignore style sheets.

FreeCAD's Tasks panel entries (New Body, New Sketch: QSint::ActionLabel) paint themselves, so a style
sheet on them shows nowhere except in their hover tooltip, which inherits it. Outlines puts a separate,
mouse-transparent frame on top of the widget instead and keeps it in place when the widget moves,
resizes, scrolls or hides. The widget's own style is never touched.
"""
from .qt import QtCore, QtWidgets
from .hud_colors import DEFAULT_TOOL, rgb

NAME = "apexOutline"
STYLE = "#apexOutline { border: 2px solid %s; background: rgba(%d, %d, %d, 40); }"
MARGIN = 2
FOLLOW = (QtCore.QEvent.Move, QtCore.QEvent.Resize, QtCore.QEvent.Show, QtCore.QEvent.Hide)


class Outlines(QtCore.QObject):
    def __init__(self):
        super().__init__()
        self._frames = {}
        self.color = DEFAULT_TOOL

    def show(self, widget):
        parent = widget.parentWidget()
        if parent is None or widget in self._frames:
            return
        frame = QtWidgets.QFrame(parent)
        frame.setObjectName(NAME)
        frame.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        frame.setFocusPolicy(QtCore.Qt.NoFocus)
        frame.setStyleSheet(STYLE % (self.color, *rgb(self.color)))
        self._frames[widget] = frame
        widget.installEventFilter(self)
        self._place(widget, frame)

    def clear(self):
        for widget, frame in self._frames.items():
            try:
                widget.removeEventFilter(self)
            except RuntimeError:
                pass
            try:
                frame.hide()
                frame.deleteLater()
            except RuntimeError:
                pass
        self._frames = {}

    def eventFilter(self, obj, event):
        frame = self._frames.get(obj)
        if frame is not None and event.type() in FOLLOW:
            try:
                self._place(obj, frame)
            except RuntimeError:
                pass
        return False

    @staticmethod
    def _place(widget, frame):
        frame.setGeometry(widget.geometry().adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN))
        frame.setVisible(widget.isVisible())
        frame.raise_()
