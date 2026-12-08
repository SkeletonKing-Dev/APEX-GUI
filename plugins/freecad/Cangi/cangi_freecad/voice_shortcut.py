"""A configurable press-and-release shortcut scoped to an APEX or CAD window."""
from .qt import QtCore, QtGui, QtWidgets


SHORTCUT_LABEL = "Alt+Space"
SHORTCUT_SETTING = "voice/shortcut"
MODIFIERS = (QtCore.Qt.ControlModifier, QtCore.Qt.AltModifier, QtCore.Qt.ShiftModifier, QtCore.Qt.MetaModifier)


def read_shortcut(settings=None):
    settings = settings if settings is not None else QtCore.QSettings("APEX", "APEX-GUI")
    return settings.value(SHORTCUT_SETTING, SHORTCUT_LABEL, type=str)


def chord(sequence):
    """Normalise a single Qt 5 or Qt 6 key combination to its integer form."""
    if sequence.count() != 1:
        return 0
    combination = sequence[0]
    return combination.toCombined() if hasattr(combination, "toCombined") else int(combination)


def combined(key, modifiers):
    value = int(key)
    for modifier in MODIFIERS:
        if modifiers & modifier:
            value |= getattr(modifier, "value", modifier)
    return value


class PushToTalkShortcut(QtCore.QObject):
    """Cancel on focus loss. Auto-repeat never starts or submits a recording."""

    def __init__(self, window, parent, mic, *, reveal=None, ready=None, follow_preferences=False):
        super().__init__(parent)
        self._window = window
        self._reveal = reveal or parent.show
        self._ready = ready or (lambda: True)
        self._mic = mic
        self._held_key = None
        self._app = QtWidgets.QApplication.instance()
        self._app.installEventFilter(self)
        self._key = 0
        self.set_shortcut(read_shortcut())
        self._timer = None
        if follow_preferences:
            self._settings = QtCore.QSettings("APEX", "APEX-GUI")
            self._timer = QtCore.QTimer(self)
            self._timer.timeout.connect(self._reload)
            self._timer.start(1200)

    def _reload(self):
        self._settings.sync()
        self.set_shortcut(read_shortcut(self._settings))

    def set_shortcut(self, text):
        key = chord(QtGui.QKeySequence.fromString(text, QtGui.QKeySequence.PortableText))
        if key != self._key:
            self._cancel()
            self._key = key

    def close(self):
        if self._timer is not None:
            self._timer.stop()
        self._app.removeEventFilter(self)
        self._cancel()

    def _cancel(self):
        if self._held_key is not None:
            self._held_key = None
            self._mic.cancel()

    def eventFilter(self, receiver, event):
        kind = event.type()
        if kind == QtCore.QEvent.ApplicationDeactivate or (
                kind == QtCore.QEvent.WindowDeactivate and receiver is self._window):
            self._cancel()
        if kind not in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            return False
        key = event.key()
        if self._held_key == key:
            if kind == QtCore.QEvent.KeyRelease and not event.isAutoRepeat():
                self._held_key = None
                self._mic.release()
            return True
        if (kind == QtCore.QEvent.KeyRelease or not self._key or not self._ready()
                or combined(key, event.modifiers()) != self._key
                or not isinstance(receiver, QtWidgets.QWidget) or receiver.window() is not self._window
                or isinstance(receiver, QtWidgets.QKeySequenceEdit)
                or isinstance(receiver.parentWidget(), QtWidgets.QKeySequenceEdit)):
            return False
        if kind == QtCore.QEvent.ShortcutOverride:
            event.accept()
        elif not event.isAutoRepeat() and self._mic.press():
            self._held_key = key
            self._reveal()
        return True
