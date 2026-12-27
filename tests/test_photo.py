import random

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygonF, QTransform
from PySide6.QtTest import QTest

from freeformlabel import photo
from freeformlabel.editor import MM, Margins
from freeformlabel.photodialog import PhotoDialog, load_photo
from freeformlabel.testpattern import TestPattern
from test_app import app  # noqa: F401  (fixture)

LINES = ["11354 · 57 × 32 mm", "Normal · Text (fast)", "Right +0.0 · Down +0.0 mm"]
PATTERNS = {
    "11354": TestPattern(57, 32, LINES),
    "99010": TestPattern(89, 28, LINES, Margins(3, 3, 7, 3)),
    "upright": TestPattern(32, 57, LINES),
}


def fake_photo(pattern, offset, corners, backing="#c4c4c8", table="#2a2622"):
    """The label with its print moved by offset (mm), seen in perspective."""
    scale, border = 24, 8
    flat = QImage(round((pattern.width_mm + 2 * border) * scale),
                  round((pattern.height_mm + 2 * border) * scale), QImage.Format.Format_RGB32)
    flat.fill(QColor(table))
    painter = QPainter(flat)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    painter.scale(scale, scale)
    painter.translate(border, border)
    label = QRectF(0, 0, pattern.width_mm, pattern.height_mm)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(backing))
    painter.drawRect(label.adjusted(-2, -3.5, 2, 3.5))
    painter.setBrush(QColor("#ececf0"))
    painter.drawRoundedRect(label, 2, 2)
    painter.translate(*offset)
    painter.scale(1 / MM, 1 / MM)
    pattern.paint_text(painter)
    painter.resetTransform()
    shade = QLinearGradient(0, 0, flat.width(), flat.height())  # light from one side
    shade.setColorAt(0, QColor(0, 0, 0, 0))
    shade.setColorAt(1, QColor(0, 0, 0, 70))
    painter.fillRect(flat.rect(), shade)
    painter.end()

    outline = QPolygonF([QPointF(0, 0), QPointF(flat.width(), 0),
                         QPointF(flat.width(), flat.height()), QPointF(0, flat.height())])
    camera = QTransform.quadToQuad(outline, QPolygonF([QPointF(*corner) for corner in corners]))
    result = QImage(2000, 1500, QImage.Format.Format_RGB32)
    result.fill(QColor(table))
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setTransform(camera)
    painter.drawImage(0, 0, flat)
    painter.end()
    targets = [camera.map(QPointF((p.x() + offset[0] + border) * scale,
                                  (p.y() + offset[1] + border) * scale))
               for p in pattern.targets()]
    return result, targets


CAMERAS = {
    "above": {"11354": [(100, 200), (1900, 200), (1900, 1350), (100, 1350)],
              "99010": [(60, 450), (1940, 450), (1940, 1240), (60, 1240)],
              "upright": [(500, 30), (1430, 30), (1430, 1450), (500, 1450)]},
    "tilted": {"11354": [(180, 260), (1840, 170), (1930, 1330), (90, 1280)],
               "99010": [(140, 480), (1900, 400), (1960, 1230), (60, 1190)],
               "upright": [(540, 60), (1400, 40), (1470, 1440), (470, 1400)]},
}
CAMERAS["upside down"] = {code: corners[2:] + corners[:2]
                          for code, corners in CAMERAS["tilted"].items()}


@pytest.mark.parametrize("camera", CAMERAS)
@pytest.mark.parametrize("code", PATTERNS)
def test_measures_a_photo(app, code, camera):  # noqa: F811
    pattern, offset = PATTERNS[code], (0.6, -0.4)
    image, targets = fake_photo(pattern, offset, CAMERAS[camera][code])
    rough = random.Random(1)
    millimetre = 1900 / (max(pattern.width_mm, pattern.height_mm) + 16)
    clicks = [p + QPointF(rough.uniform(-0.6, 0.6), rough.uniform(-0.6, 0.6)) * millimetre * 0.7
              for p in targets]
    rough.shuffle(clicks)
    result = photo.measure(image, clicks, pattern)
    assert all(result.found)
    gaps = [line + edge for line, edge in zip(result.frame, result.edges)]
    left, top, right, bottom = pattern.frame
    assert gaps == pytest.approx([left + 0.6, top - 0.4, right - 0.6, bottom + 0.4], abs=0.15)


def test_says_when_an_edge_cannot_be_seen(app):  # noqa: F811
    pattern = PATTERNS["11354"]
    image, targets = fake_photo(pattern, (0, 0), CAMERAS["above"]["11354"],
                                backing="#ececf0", table="#ececf0")
    assert not any(photo.measure(image, targets, pattern).found)


def test_impossible_clicks(app):  # noqa: F811
    pattern = PATTERNS["11354"]
    image, targets = fake_photo(pattern, (0, 0), CAMERAS["above"]["11354"])
    for clicks in ([targets[0]] * 4, targets[:3] + [targets[0]],
                   [QPointF(x, 100) for x in (10, 200, 300, 900)]):
        with pytest.raises(ValueError):
            photo.measure(image, clicks, pattern)


def test_photo_window(app, tmp_path):  # noqa: F811
    pattern = PATTERNS["11354"]
    image, targets = fake_photo(pattern, (0.5, 0), CAMERAS["tilted"]["11354"])
    path = tmp_path / "photo.jpg"
    assert image.save(str(path), quality=85)
    dialog = PhotoDialog(None, load_photo(str(path)), pattern)
    dialog.show()

    def click(point):
        QTest.mouseClick(dialog.view.viewport(), Qt.MouseButton.LeftButton,
                         pos=dialog.view.mapFromScene(point))

    for _ in range(4):  # four times the same place
        click(targets[0])
    assert "rectangle" in dialog.help.text() and not dialog.ok.isEnabled()
    for target in targets:
        click(target)
    assert dialog.ok.isEnabled()
    assert dialog.gaps() == pytest.approx((3.5, 3, 2.5, 3), abs=0.15)

    top = dialog.lines["top"]
    start = dialog.view.mapFromScene(QPointF(300, top.position()))
    view = dialog.view.viewport()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(view, start - QPoint(0, 20))
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=start - QPoint(0, 20))
    assert dialog.gaps().top > 3.5

    line = dialog.lines["left"]
    before = dialog.gaps()
    line.setPos(line.pos() + QPointF(-photo.SCALE, 50))  # 1 mm out; sideways has no effect
    assert dialog.gaps() == pytest.approx(before._replace(left=before.left + 1))
    assert line.pos().y() == 0
    dialog.start()
    assert not dialog.ok.isEnabled() and not dialog.lines


def test_not_a_photo(app, tmp_path):  # noqa: F811
    path = tmp_path / "x.jpg"
    path.write_text("no")
    with pytest.raises(OSError):
        load_photo(str(path))
