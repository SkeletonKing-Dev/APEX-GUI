"""Small styled widgets shared by the desktop pages (the object names are styled in window.THEME)."""
from PySide6 import QtCore, QtWidgets


def label(text="", role=None):
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(True)
    if role:
        widget.setObjectName(role)
    return widget


def button(text, action, primary=False):
    widget = QtWidgets.QPushButton(text)
    if primary:
        widget.setObjectName("WorkspacePrimary")
    widget.clicked.connect(lambda *_: action())
    return widget


def card(layout, title, *, role="WorkspaceCard"):
    frame = QtWidgets.QFrame()
    frame.setObjectName(role)
    content = QtWidgets.QVBoxLayout(frame)
    content.setContentsMargins(0, 14, 14, 13)
    if role in ("WorkspaceMetricCell", "WorkspaceMetricFirst"):
        content.setContentsMargins(18 if role == "WorkspaceMetricCell" else 0, 5, 8, 5)
    content.setSpacing(8)
    content.addWidget(label(title, "WorkspaceSection"))
    layout.addWidget(frame)
    return content
