"""Reusable illustration and status tiles for the APEX workspace."""
import math

from .qt import QtCore, QtGui, QtWidgets


class PlateIllustration(QtWidgets.QWidget):
    """Isometric drawing of the plate used in the guide examples."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(210, 160)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setAccessibleName("Example CAD model, a plate with a circular hole")

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        scale = min(self.width() / 315, self.height() / 215)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(scale, scale)

        def point(x, y, z=0):
            return QtCore.QPointF((x - y) * .88, (x + y) * .44 - z)

        def outline(points, color, fill=None):
            painter.setPen(QtGui.QPen(QtGui.QColor(color), 1.2))
            painter.setBrush(QtGui.QColor(fill) if fill else QtCore.Qt.NoBrush)
            painter.drawPolygon(QtGui.QPolygonF([point(*value) for value in points]))

        painter.setPen(QtGui.QPen(QtGui.QColor("#244351"), .65))
        for col in range(-120, 141, 20):
            painter.drawLine(point(col, -96, -19), point(col, 96, -19))
        for row in range(-80, 81, 20):
            painter.drawLine(point(-135, row, -19), point(135, row, -19))

        a, b, c, d = (-90, -53), (90, -53), (90, 53), (-90, 53)
        outline([(*b, 0), (*c, 0), (*c, -18), (*b, -18)], "#569a9a", "#132f38")
        outline([(*c, 0), (*d, 0), (*d, -18), (*c, -18)], "#75c3b9", "#1e4750")
        outline([a, b, c, d], "#a0ead4", "#285760")

        def ring(z):
            return [(29 * math.cos(i * math.tau / 56), 29 * math.sin(i * math.tau / 56), z) for i in range(56)]

        outline(ring(0), "#96e7d0", "#112630")
        outline(ring(-6), "#4f8b96", "#0e202b")
        painter.setPen(QtGui.QPen(QtGui.QColor("#e5be7f"), 1, QtCore.Qt.DotLine))
        painter.drawLine(point(-126, 0), point(125, 0))
        painter.drawLine(point(0, -74), point(0, 83))
        painter.setPen(QtGui.QColor("#c0dedb"))
        font = painter.font()
        font.setPixelSize(11)
        painter.setFont(font)
        painter.drawText(point(44, 73, -12), "80 × 50 mm")
        painter.end()
