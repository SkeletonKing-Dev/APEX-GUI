from .qt import QtCore, QtWidgets


SHORTCUT_LABEL = "Alt+Space"


class PushToTalkShortcut(QtCore.QObject):
    """Alt+Space push-to-talk: press starts recording, releasing Space asks. Only while the main
    FreeCAD window has focus; switching away cancels the recording."""

    def __init__(self, window, dock, mic):
        super().__init__(dock)
        self._window = window
        self._dock = dock
        self._mic = mic
        self._held = False
        self._app = QtWidgets.QApplication.instance()
        self._app.installEventFilter(self)

    def close(self):
        self._app.removeEventFilter(self)
        self._cancel()

    def _cancel(self):
        if self._held:
            self._held = False
            self._mic.cancel()

    def eventFilter(self, receiver, event):
        kind = event.type()
        if kind == QtCore.QEvent.ApplicationDeactivate or (
                kind == QtCore.QEvent.WindowDeactivate and receiver is self._window):
            self._cancel()
            return False
        if kind not in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            return False
        if event.key() != QtCore.Qt.Key_Space:
            return False
        if kind == QtCore.QEvent.KeyRelease and self._held:
            if not event.isAutoRepeat():
                self._held = False
                self._mic.release()
            return True
        if kind == QtCore.QEvent.KeyPress and self._held:
            return True
        modifiers = QtCore.Qt.AltModifier
        if (kind == QtCore.QEvent.KeyRelease or event.modifiers() != modifiers
                or not isinstance(receiver, QtWidgets.QWidget) or receiver.window() is not self._window):
            return False
        if kind == QtCore.QEvent.ShortcutOverride:
            event.accept()
        elif not event.isAutoRepeat():
            self._dock.show()
            self._held = self._mic.press()
        return True
