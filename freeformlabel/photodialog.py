"""Calibration from a photo: click the targets, then check the edges that were found."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QGraphicsItem, QGraphicsLineItem, QGraphicsScene,
    QGraphicsView, QLabel, QVBoxLayout,
)

from .editor import Margins
from .photo import BORDER, SCALE, measure

MAX_PIXELS = 4000  # longest side; more detail does not help


def photo_filter() -> str:
    formats = sorted(bytes(name).decode() for name in QImageReader.supportedImageFormats())
    return "Photos ({})".format(" ".join(f"*.{name}" for name in formats))


def load_photo(path: str) -> QImage:
    reader = QImageReader(path)
    reader.setAutoTransform(True)  # phones store the rotation separately
    size = reader.size()
    if max(size.width(), size.height()) > MAX_PIXELS:
        reader.setScaledSize(size.scaled(QSize(MAX_PIXELS, MAX_PIXELS),
                                         Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise OSError(f"{reader.errorString()}\n\nSave the photo as JPEG or PNG and try again.")
    return image


class PhotoView(QGraphicsView):
    clicked = Signal(QPointF)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setMinimumSize(720, 460)
        self.picking = True

    def show_image(self, image: QImage) -> None:
        self.scene().clear()
        self.scene().addPixmap(QPixmap.fromImage(image))
        self.scene().setSceneRect(0, 0, image.width(), image.height())
        self.fit()

    def fit(self):
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def mousePressEvent(self, event):
        if self.picking:
            if event.button() == Qt.MouseButton.LeftButton:
                self.clicked.emit(self.mapToScene(event.position().toPoint()))
        else:
            super().mousePressEvent(event)


class EdgeLine(QGraphicsLineItem):
    """One label edge on the straightened photo; can be dragged across it."""

    def __init__(self, side: str, position: float, image: QImage, sure: bool):
        self.upright = side in ("left", "right")
        if self.upright:
            super().__init__(0, 0, 0, image.height())
            self.setPos(position, 0)
        else:
            super().__init__(0, 0, image.width(), 0)
            self.setPos(0, position)
        pen = QPen(QColor("#00c853" if sure else "#ff6d00"), 2)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setCursor(Qt.CursorShape.SplitHCursor if self.upright else Qt.CursorShape.SplitVCursor)
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)

    def boundingRect(self):
        margin = SCALE * 0.6  # easier to grab than a thin line
        return QRectF(self.line().p1(), self.line().p2()).adjusted(-margin, -margin, margin, margin)

    def shape(self):
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return QPointF(value.x(), 0) if self.upright else QPointF(0, value.y())
        return super().itemChange(change, value)

    def position(self) -> float:
        return self.pos().x() if self.upright else self.pos().y()


class PhotoDialog(QDialog):
    def __init__(self, parent, photo: QImage, pattern):
        super().__init__(parent)
        self.setWindowTitle("Calibrate from a photo")
        self.photo, self.pattern = photo, pattern
        self.help = QLabel(wordWrap=True)
        self.view = PhotoView()
        self.view.clicked.connect(self._clicked)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.again = buttons.addButton("Start again", QDialogButtonBox.ButtonRole.ResetRole)
        self.again.clicked.connect(lambda: self.start())
        self.ok = buttons.addButton("Use this", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.help)
        layout.addWidget(self.view, 1)
        layout.addWidget(buttons)
        self.resize(900, 680)
        self.start()

    def start(self, problem: str = "") -> None:
        self.points, self.lines, self.measurement = [], {}, None
        self.view.picking = True
        self.view.setCursor(Qt.CursorShape.CrossCursor)
        self.view.show_image(self.photo)
        self.ok.setEnabled(False)
        self.help.setText((f"<p>⚠ {problem}</p>" if problem else "") +
                          "<p><b>Click the four round targets</b>, in any order. "
                          "Near the middle is enough.</p>")

    def _clicked(self, point: QPointF) -> None:
        self.points.append(point)
        pen = QPen(QColor("#ff1744"), 2)
        pen.setCosmetic(True)
        size = self.photo.width() / 120
        self.view.scene().addEllipse(point.x() - size, point.y() - size, 2 * size, 2 * size, pen)
        if len(self.points) == 4:
            self._measure()

    def _measure(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.measurement = measure(self.photo, self.points, self.pattern)
        except ValueError as error:
            self.start(str(error))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.view.picking = False
        self.view.unsetCursor()
        self.view.show_image(self.measurement.image)
        left, top, right, bottom = self.measurement.edges
        positions = (-left, -top, self.pattern.width_mm + right, self.pattern.height_mm + bottom)
        for side, position, sure in zip(Margins._fields, positions, self.measurement.found):
            line = EdgeLine(side, (position + BORDER) * SCALE, self.measurement.image, sure)
            self.view.scene().addItem(line)
            self.lines[side] = line
        text = ("<p><b>Check the four lines.</b> They should lie on the edges of the white label, "
                "not of the backing paper. Drag a line if it does not.</p>")
        missing = [side for side, sure in zip(Margins._fields, self.measurement.found) if not sure]
        if missing:
            text += (f"<p>⚠ Not found: {', '.join(missing)}. Drag the orange line onto the edge.</p>")
        self.help.setText(text)
        self.ok.setEnabled(True)

    def gaps(self) -> Margins:
        """From each side of the printed frame to the edge of the label, in mm."""
        at = {side: line.position() / SCALE - BORDER for side, line in self.lines.items()}
        frame = self.measurement.frame
        return Margins(frame.left - at["left"], frame.top - at["top"],
                       frame.right + at["right"] - self.pattern.width_mm,
                       frame.bottom + at["bottom"] - self.pattern.height_mm)
