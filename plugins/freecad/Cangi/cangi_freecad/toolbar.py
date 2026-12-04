from .qt import QtCore, QtGui, QtWidgets


class ButtonOutline(QtWidgets.QWidget):
    def __init__(self, button, subtle):
        super().__init__(button)
        self.subtle = subtle
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WA_NoSystemBackground)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setGeometry(button.rect())
        self.show()
        self.raise_()

    def paintEvent(self, _):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        bounds = QtCore.QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if not self.subtle:
            painter.setPen(QtGui.QPen(QtGui.QColor("#322000"), 5))
            painter.drawRoundedRect(bounds, 4, 4)
        painter.setPen(QtGui.QPen(QtGui.QColor("#ffcf24"), 2 if self.subtle else 3))
        painter.drawRoundedRect(bounds, 4, 4)


class ToolbarHighlight:
    """Paints click-through outlines over the buttons for an active command."""

    def __init__(self, main_window):
        self.main_window = main_window
        self._outlines = {}
        self._tool = None

    def set(self, tool):
        """Set the active tool and return a hint for grouped or hidden actions."""
        if not tool:
            self._restore()
            self._tool = None
            return ""
        command, subtle = tool
        commands = {command, "PartDesign_NewSketch"} if command == "Sketcher_NewSketch" else {command}
        direct = []
        grouped = []
        for button in self.main_window.findChildren(QtWidgets.QToolButton):
            if not button.isVisible():
                continue
            action = button.defaultAction()
            if action is not None and action.objectName() in commands:
                direct.append(button)
                continue
            menu = button.menu()
            if menu is not None:
                for item in menu.actions():
                    if item.isVisible() and item.objectName() in commands:
                        grouped.append((button, item.text().replace("&", "")))
                        break
        targets = direct or [button for button, _ in grouped]
        if self._tool != tool or self._outlines.keys() != set(targets):
            self._restore()
            for button in targets:
                self._outlines[button] = ButtonOutline(button, subtle)
        else:
            for button, outline in self._outlines.items():
                outline.setGeometry(button.rect())
                outline.raise_()
        self._tool = tool
        if direct:
            return ""
        if grouped:
            button, label = grouped[0]
            return f"Open the {button.text().replace('&', '')} dropdown and choose {label}."
        return "This tool is outside the visible toolbar. Check the workbench or sketch edit mode."

    def _restore(self):
        for outline in self._outlines.values():
            try:
                outline.hide()
                outline.deleteLater()
            except RuntimeError:
                pass
        self._outlines = {}
