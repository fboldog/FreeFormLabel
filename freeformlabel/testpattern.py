"""A test label that shows what the printer reaches and whether it is centred."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPen

from .editor import MM, Margins

FRAME_MM = 3  # usual distance of the frame from the label edge
RULER_MM = 7
TARGET_MM = 2.4  # from the frame to the middle of each target


class TestPattern:
    """Stands in for the label view when printing: a size and paint_text()."""

    __test__ = False  # not a pytest class

    def __init__(self, width_mm: float, height_mm: float, lines: list[str],
                 frame: Margins = Margins(*[FRAME_MM] * 4)):
        self.width_mm, self.height_mm, self.lines = width_mm, height_mm, lines
        self.frame = frame

    def paint_text(self, painter: QPainter) -> None:
        painter.save()
        painter.scale(MM, MM)  # millimetres from here on
        width, height = self.width_mm, self.height_mm
        pen = QPen(Qt.GlobalColor.black, 0.2)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        frame = QRectF(QPointF(self.frame.left, self.frame.top),
                       QPointF(width - self.frame.right, height - self.frame.bottom))
        painter.drawRect(frame)

        # Rulers start at the label edge, so the first visible mark is the limit.
        def length(inset, size):
            return min(max(RULER_MM, inset + 2), size / 2 - 1)

        first, last = self.ruler_positions()
        self._ruler(painter, QPointF(0, height / 2), QPointF(1, 0),
                    length(self.frame.left, width))
        self._ruler(painter, QPointF(width, height / 2), QPointF(-1, 0),
                    length(self.frame.right, width))
        self._ruler(painter, QPointF(first, 0), QPointF(0, 1),
                    length(self.frame.top, height))
        self._ruler(painter, QPointF(last, height), QPointF(0, -1),
                    length(self.frame.bottom, height))

        for target in self.targets():
            painter.drawEllipse(target, 1, 1)
            painter.drawLine(target - QPointF(1.4, 0), target + QPointF(1.4, 0))
            painter.drawLine(target - QPointF(0, 1.4), target + QPointF(0, 1.4))

        left = max(first, width - last) + 2
        self._text(painter, QRectF(left, frame.top() + 0.5, width - 2 * left,
                                   frame.height() - 1))
        painter.restore()

    def ruler_positions(self) -> tuple[float, float]:
        """Across the label: the top ruler and the bottom ruler, clear of the targets."""
        third = self.width_mm / 3
        return (min(self.frame.left + 6, third),
                self.width_mm - min(self.frame.right + 6, third))

    def targets(self) -> list[QPointF]:
        """Points of known position near the corners, to measure a photo by (mm).

        The label's own corners are round, so they are no use for that.
        """
        if self.width_mm < 30 or self.height_mm < 20:
            return []
        left, top = self.frame.left + TARGET_MM, self.frame.top + TARGET_MM
        right = self.width_mm - self.frame.right - TARGET_MM
        bottom = self.height_mm - self.frame.bottom - TARGET_MM
        return [QPointF(x, y) for x, y in ((left, top), (right, top), (right, bottom), (left, bottom))]

    @staticmethod
    def _ruler(painter, start: QPointF, inward: QPointF, length: float) -> None:
        """A mark every millimetre; the one at 5 mm is longest and numbered."""
        along = QPointF(inward.y(), inward.x())
        painter.drawLine(start, start + inward * length)
        for mm in range(int(length) + 1):
            at, half = start + inward * mm, 1.6 if mm == 5 else 0.8
            painter.drawLine(at - along * half, at + along * half)
            if mm == 5:
                if inward.x():
                    corner = at + QPointF(-1, 1.7)  # below the mark
                else:  # beside it, on the side away from the target
                    corner = at + QPointF(1.8 if inward.y() > 0 else -3.8, -1)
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
