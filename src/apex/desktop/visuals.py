"""The poster's compass mark and dimensioned sketch, drawn at native scale."""
from PySide6 import QtCore, QtGui, QtWidgets


def brand_pixmap(size, *, tile=False):
    mark = QtGui.QPixmap(size, size)
    mark.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(mark)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.scale(size / 64, size / 64)
    if tile:
        painter.fillRect(QtCore.QRectF(0, 0, 64, 64), QtGui.QColor("#0b3b46"))
    paper, blue = QtGui.QColor("#ffffff"), QtGui.QColor("#2e8df2")
    painter.setPen(QtGui.QPen(paper, 4))
    painter.drawLine(32, 16, 13, 52)
    painter.drawLine(32, 16, 51, 52)
    painter.setPen(QtGui.QPen(blue, 1.6, QtCore.Qt.DashLine))
    painter.drawLine(21, 39, 43, 39)
    painter.setPen(QtGui.QPen(blue, 1.6))
    painter.setBrush(paper)
    for x in (9, 47):
        painter.drawRect(QtCore.QRectF(x, 48, 8, 8))
    painter.setBrush(QtGui.QColor("#0e5753"))
    painter.setPen(QtGui.QPen(blue, 3))
    painter.drawEllipse(QtCore.QPointF(32, 16), 7.5, 7.5)
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(blue)
    painter.drawEllipse(QtCore.QPointF(32, 16), 1.8, 1.8)
    painter.end()
    return mark


class PlateIllustration(QtWidgets.QWidget):
    """Dimensioned sketch from the poster's CAD inset."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(200, 158)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.setAccessibleName("Sketch of an 80 by 50 millimetre plate with a circular hole")

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        scale = min(self.width() / 330, self.height() / 214)
        painter.translate((self.width() - 330 * scale) / 2, (self.height() - 214 * scale) / 2)
        painter.scale(scale, scale)

        painter.setPen(QtGui.QPen(QtGui.QColor("#dce7ef"), .8))
        for x in range(9, 330, 16):
            painter.drawLine(x, 10, x, 202)
        for y in range(10, 203, 16):
            painter.drawLine(9, y, 329, y)

        painter.setPen(QtGui.QPen(QtGui.QColor("#10302e"), 1.9))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRect(QtCore.QRectF(61, 32, 211.2, 132))
        painter.drawEllipse(QtCore.QPointF(166.6, 98), 30, 30)

        blue = QtGui.QColor("#1b6ee5")
        painter.setPen(QtGui.QPen(blue, 1.2, QtCore.Qt.DotLine))
        painter.drawLine(QtCore.QPointF(272.2, 32), QtCore.QPointF(324, 32))
        painter.drawLine(QtCore.QPointF(272.2, 12), QtCore.QPointF(272.2, 32))
        painter.setPen(QtGui.QPen(blue, 1.5))
        painter.drawEllipse(QtCore.QPointF(272.2, 32), 8.2, 8.2)
        painter.setPen(QtGui.QPen(QtGui.QColor("#8db9f1"), 1))
        painter.drawEllipse(QtCore.QPointF(272.2, 32), 14, 14)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(blue)
        painter.drawEllipse(QtCore.QPointF(272.2, 32), 2.6, 2.6)

        painter.setPen(QtGui.QPen(QtGui.QColor("#0b3b46"), .8))
        painter.drawLine(61, 175, 61, 189)
        painter.drawLine(272, 175, 272, 189)
        painter.drawLine(61, 182, 142, 182)
        painter.drawLine(192, 182, 272, 182)
        painter.drawLine(39, 32, 53, 32)
        painter.drawLine(39, 164, 53, 164)
        painter.drawLine(46, 32, 46, 85)
        painter.drawLine(46, 111, 46, 164)
        font = painter.font()
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QtCore.QRectF(140, 172, 54, 20), QtCore.Qt.AlignCenter, "80 mm")
        painter.drawText(QtCore.QRectF(17, 88, 48, 20), QtCore.Qt.AlignCenter, "50 mm")
        painter.end()
