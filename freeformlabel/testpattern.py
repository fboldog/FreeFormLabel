"""A test label that shows what the printer reaches and whether it is centred."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPen

from .editor import MM

FRAME_MM = 3  # distance of the frame from every label edge
RULER_MM = 7


class TestPattern:
    """Stands in for the label view when printing: a size and paint_text()."""

    __test__ = False  # not a pytest class

    def __init__(self, width_mm: float, height_mm: float, lines: list[str]):
        self.width_mm, self.height_mm, self.lines = width_mm, height_mm, lines

    def paint_text(self, painter: QPainter) -> None:
        painter.save()
        painter.scale(MM, MM)  # millimetres from here on
        width, height = self.width_mm, self.height_mm
        pen = QPen(Qt.GlobalColor.black, 0.2)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(FRAME_MM, FRAME_MM, width - 2 * FRAME_MM, height - 2 * FRAME_MM))

        # Rulers start at the label edge, so the first visible mark is the limit.
        across, down = min(RULER_MM, width / 2 - 1), min(RULER_MM, height / 2 - 1)
        side = min(9, width / 3)
        self._ruler(painter, QPointF(0, height / 2), QPointF(1, 0), across)
        self._ruler(painter, QPointF(width, height / 2), QPointF(-1, 0), across)
        self._ruler(painter, QPointF(side, 0), QPointF(0, 1), down)
        self._ruler(painter, QPointF(width - side, height), QPointF(0, -1), down)

        left = side + 2
        self._text(painter, QRectF(left, FRAME_MM + 0.5, width - 2 * left,
                                   height - 2 * FRAME_MM - 1))
        painter.restore()

    @staticmethod
    def _ruler(painter, start: QPointF, inward: QPointF, length: float) -> None:
        """A mark every millimetre; the one at 5 mm is longest and numbered."""
        along = QPointF(inward.y(), inward.x())
        painter.drawLine(start, start + inward * length)
        for mm in range(int(length) + 1):
            at, half = start + inward * mm, 1.6 if mm == 5 else 0.8
            painter.drawLine(at - along * half, at + along * half)
            if mm == 5:
                corner = at + QPointF(abs(along.x()) * 1.8 - abs(inward.x()),
                                      abs(along.y()) * 1.7 - abs(inward.y()))
                TestPattern._line(painter, QRectF(corner.x(), corner.y(), 2, 2), "5", 1.9)

    def _text(self, painter, area: QRectF) -> None:
        if area.width() < 14:
            return  # small labels only have room for the rulers
        row = min(area.height() / len(self.lines), 4.2)
        top = area.center().y() - row * len(self.lines) / 2
        for number, line in enumerate(self.lines):
            self._line(painter, QRectF(area.x(), top + number * row, area.width(), row), line,
                       row * 0.75)

    @staticmethod
    def _line(painter, area: QRectF, text: str, size_mm: float) -> None:
        """Centred text, made smaller if it is too wide."""
        painter.save()
        painter.scale(0.01, 0.01)  # fonts only come in whole pixels
        box = QRectF(area.x() * 100, area.y() * 100, area.width() * 100, area.height() * 100)
        font = QFont("Arial")
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        font.setPixelSize(round(size_mm * 100))
        painter.setFont(font)
        needed = painter.fontMetrics().horizontalAdvance(text)
        if needed > box.width():
            font.setPixelSize(max(1, int(font.pixelSize() * box.width() / needed)))
            painter.setFont(font)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip, text)
        painter.restore()
