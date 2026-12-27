"""The label itself: an editable rich-text document laid out at physical size.

Everything is laid out in units of 1/96 inch, independent of the monitor, and
the PDF paints this very layout. That is what makes the editor WYSIWYG.
"""

import math
from typing import NamedTuple

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QAbstractTextDocumentLayout, QColor, QFont, QGuiApplication, QImage,
    QKeySequence, QPageSize, QPainter, QPalette, QPdfWriter, QPen,
    QTextCharFormat, QTextCursor, QTextOption,
)
from PySide6.QtWidgets import (
    QGraphicsScene, QGraphicsTextItem, QGraphicsView, QStyle,
)

from .paste import insert_html

DPI = 96
MM = DPI / 25.4
MIN_PT, MAX_PT = 3.0, 400.0
TOP, MIDDLE, BOTTOM = "top", "middle", "bottom"


def _set_size(cursor: QTextCursor, size: float) -> None:
    fmt = QTextCharFormat()
    fmt.setFontPointSize(size)
    cursor.mergeCharFormat(fmt)


def pdf_writer(path: str, size: QSizeF, unit: QPageSize.Unit) -> QPdfWriter:
    writer = QPdfWriter(path)
    writer.setCreator("FreeformLabel")
    writer.setResolution(1200)
    writer.setPageSize(QPageSize(size, unit, "Label", QPageSize.SizeMatchPolicy.ExactMatch))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    return writer


class Margins(NamedTuple):
    """Blank edges in mm."""

    left: float
    top: float
    right: float
    bottom: float


DEFAULT_MARGINS = Margins(2.0, 2.0, 2.0, 2.0)


class LabelText(QGraphicsTextItem):
    cursorMoved = Signal()

    def __init__(self):
        super().__init__()
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setDefaultTextColor(QColor("black"))  # also in dark themes
        self.setAcceptDrops(False)

        self._metrics = QImage(1, 1, QImage.Format.Format_ARGB32)
        self._metrics.setDotsPerMeterX(round(DPI / 0.0254))
        self._metrics.setDotsPerMeterY(round(DPI / 0.0254))

        font = QFont("Arial")
        font.setPointSizeF(14)
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        self.setFont(font)
        self.prepare(self.document())

    def prepare(self, doc) -> None:
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        option.setUseDesignMetrics(True)
        doc.setDefaultTextOption(option)
        doc.documentLayout().setPaintDevice(self._metrics)

    def paste(self, formatted: bool = True) -> None:
        mime = QGuiApplication.clipboard().mimeData()
        cursor = self.textCursor()
        if not (formatted and mime.hasHtml()
                and insert_html(cursor, mime.html(), self.font().pointSizeF())):
            cursor.insertText(mime.text())
        self.setTextCursor(cursor)
        self.cursorMoved.emit()

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste()
        else:
            super().keyPressEvent(event)
        self.cursorMoved.emit()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self.cursorMoved.emit()

    def contextMenuEvent(self, event):
        event.accept()

    def paint(self, painter, option, widget=None):
        # Hide Qt's dashed focus frame.
        option.state &= ~(QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_Selected)
        super().paint(painter, option, widget)


class LabelView(QGraphicsView):
    """Shows one label, zoomed to fill the window."""

    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QColor("#8a8f98"))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.width_mm, self.height_mm = 57.0, 32.0
        self.margins = DEFAULT_MARGINS
        self.valign = MIDDLE
        self.paper = self.scene().addRect(QRectF())
        self.paper.setBrush(QColor("white"))
        self.guide = self.scene().addRect(QRectF())  # shows the margins on screen only
        guide_pen = QPen(QColor("#c3cad4"), 1, Qt.PenStyle.DashLine)
        guide_pen.setCosmetic(True)
        self.guide.setPen(guide_pen)
        self.text = LabelText()
        self.text.document().setDocumentMargin(0)  # the item's position makes the margins
        self.scene().addItem(self.text)
        self.text.document().contentsChanged.connect(self.relayout)
        self.relayout()

    # --- geometry ---------------------------------------------------------

    def set_geometry(self, width_mm: float, height_mm: float, margins: Margins) -> None:
        self.width_mm, self.height_mm, self.margins = width_mm, height_mm, margins
        self.relayout()
        self.zoom_to_label()

    def set_valign(self, valign: str) -> None:
        self.valign = valign
        self.relayout()

    def text_area(self) -> QRectF:
        """The label inside its margins, in layout units; never narrower than 1 mm."""
        left, top, right, bottom = self.margins
        return QRectF(left * MM, top * MM, max(1, self.width_mm - left - right) * MM,
                      max(0, self.height_mm - top - bottom) * MM)

    def relayout(self) -> None:
        area = self.text_area()
        if self.text.textWidth() != area.width():
            self.text.setTextWidth(area.width())

        spare = area.height() - self.text.document().size().height()
        # Overflowing text always starts at the top, so its start stays visible.
        factor = {TOP: 0, MIDDLE: 0.5, BOTTOM: 1}[self.valign] if spare > 0 else 0
        self.text.setPos(area.left(), area.top() + spare * factor)

        self.paper.setRect(0, 0, self.width_mm * MM, self.height_mm * MM)
        self.guide.setRect(area)
        pen = QPen(QColor("#d32f2f" if self.overflows() else "#555555"), 2)
        pen.setCosmetic(True)
        self.paper.setPen(pen)
        self.changed.emit()

    def overflows(self) -> bool:
        return self.text.document().size().height() > self.text_area().height() + 0.01

    def zoom_to_label(self) -> None:
        rect = self.paper.rect()
        pad = max(rect.width(), rect.height()) * 0.06
        rect = rect.adjusted(-pad, -pad, pad, pad)
        self.setSceneRect(rect)
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.zoom_to_label()

    def mousePressEvent(self, event):
        if self.itemAt(event.position().toPoint()) is self.text:
            super().mousePressEvent(event)
        else:  # clicking the blank part of the label starts typing at the end
            cursor = self.text.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.text.setTextCursor(cursor)
            self.focus_text()
            self.text.cursorMoved.emit()

    def focus_text(self) -> None:
        self.setFocus()
        self.text.setFocus()

    # --- formatting -------------------------------------------------------

    def merge_format(self, fmt: QTextCharFormat) -> None:
        cursor = self.text.textCursor()
        cursor.mergeCharFormat(fmt)
        if cursor.block().length() == 1:  # empty line: resize the line too
            cursor.mergeBlockCharFormat(fmt)
        self.text.setTextCursor(cursor)
        self.focus_text()

    def set_alignment(self, alignment: Qt.AlignmentFlag) -> None:
        cursor = self.text.textCursor()
        fmt = cursor.blockFormat()
        fmt.setAlignment(alignment)
        cursor.mergeBlockFormat(fmt)
        self.focus_text()

    def line_count(self, doc=None) -> int:
        doc = doc or self.text.document()
        doc.size()  # forces layout
        count, block = 0, doc.begin()
        while block.isValid():
            count += block.layout().lineCount()
            block = block.next()
        return count

    def fit_text(self, max_lines: int | None = None) -> None:
        """Scale all text to the largest size that fits.

        Relative sizes are kept, and the text never wraps onto more lines than
        max_lines (default: as many as it has now).
        """
        doc = self.text.document()
        if doc.isEmpty():
            return
        default = doc.defaultFont().pointSizeF()
        runs, block = [], doc.begin()
        while block.isValid():
            if block.length() == 1:
                size = block.charFormat().fontPointSize() or default
                runs.append((block.position(), 0, size))
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                size = fragment.charFormat().fontPointSize() or default
                runs.append((fragment.position(), fragment.length(), size))
                it += 1
            block = block.next()

        def apply(target, scale):
            cursor = QTextCursor(target)
            cursor.beginEditBlock()
            for position, length, size in runs:
                size = math.floor(min(MAX_PT, max(MIN_PT, size * scale)) * 10) / 10
                cursor.setPosition(position)
                if length:
                    cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
                    _set_size(cursor, size)
                else:
                    fmt = QTextCharFormat()
                    fmt.setFontPointSize(size)
                    cursor.mergeBlockCharFormat(fmt)
            cursor.endEditBlock()

        max_lines = max_lines or self.line_count()
        trial = doc.clone()
        self.text.prepare(trial)
        area = self.text_area()
        trial.setTextWidth(area.width())

        def fits(scale):
            apply(trial, scale)
            return self.line_count(trial) <= max_lines and trial.size().height() <= area.height()

        sizes = [size for _, _, size in runs]
        low, high = MIN_PT / max(sizes), MAX_PT / min(sizes)
        for _ in range(16):
            middle = math.sqrt(low * high)
            if fits(middle):
                low = middle
            else:
                high = middle
        apply(doc, low)

    # --- output -----------------------------------------------------------

    def paint_text(self, painter: QPainter) -> None:
        """Paint the text, without the cursor, in layout units (1/96 inch)."""
        painter.translate(self.text.pos())
        context = QAbstractTextDocumentLayout.PaintContext()
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Text, QColor("black"))
        context.palette = palette
        self.text.document().documentLayout().draw(painter, context)

    def export_pdf(self, path: str) -> None:
        """Write a one-page vector PDF whose page is the size of the label."""
        size = QSizeF(self.width_mm, self.height_mm)
        writer = pdf_writer(path, size, QPageSize.Unit.Millimeter)
        painter = QPainter()
        if not painter.begin(writer):
            raise OSError(f"Cannot write to {path}")
        painter.scale(writer.resolution() / DPI, writer.resolution() / DPI)
        self.paint_text(painter)
        if not painter.end():
            raise OSError(f"Cannot write to {path}")

    # --- save / load ------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
            "margin_mm": max(self.margins),  # for versions before 0.2
            "margins_mm": self.margins._asdict(),
            "valign": self.valign,
            "html": self.text.document().toHtml(),
        }

    def load_dict(self, data: dict) -> None:
        # Read everything first, so a bad file leaves the label untouched.
        width, height = float(data["width_mm"]), float(data["height_mm"])
        if "margins_mm" in data:
            margins = Margins(*(float(data["margins_mm"][side]) for side in Margins._fields))
        else:
            margins = Margins(*[float(data["margin_mm"])] * 4)
        valign, html = data["valign"], data["html"]
        if not (5 <= width <= 300 and 5 <= height <= 300 and all(0 <= margin <= 20 for margin in margins)):
            raise ValueError("label size out of range")
        if valign not in (TOP, MIDDLE, BOTTOM) or not isinstance(html, str):
            raise ValueError("not a label file")
        self.valign = valign
        self.text.document().setHtml(html)
        self.set_geometry(width, height, margins)
