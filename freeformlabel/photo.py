"""Measures a photo of a printed test pattern.

The four targets have known positions, which gives the perspective of the photo.
The photo is straightened with it, and then the label's edges are searched for,
going outwards from the frame. All lengths are mm in the pattern's own
coordinates, where a perfectly centred label begins at 0.
"""

import math
from statistics import fmean, median
from typing import NamedTuple

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QPainter, QPolygonF, QTransform

from .editor import MM, Margins

SCALE = 12  # pixels per mm in the straightened photo
BORDER = 5  # mm kept around the label
SEARCH = 4  # mm that an edge may be out of place


class Gray:
    """Brightness of an image, by position in mm."""

    def __init__(self, image: QImage, scale: float, border: float):
        image = image.convertToFormat(QImage.Format.Format_Grayscale8)
        self.width, self.height = image.width(), image.height()
        self.rows = [bytes(image.constScanLine(y))[:self.width] for y in range(self.height)]
        self.scale, self.border = scale, border

    def at(self, x: float, y: float) -> int:
        column = round((x + self.border) * self.scale)
        row = round((y + self.border) * self.scale)
        if 0 <= column < self.width and 0 <= row < self.height:
            return self.rows[row][column]
        return 255


class Measurement(NamedTuple):
    image: QImage  # the straightened photo
    frame: Margins  # where the frame's sides were found, as distances from the ideal edges
    edges: Margins  # how far the label reaches past its ideal edges
    found: tuple[bool, bool, bool, bool]  # False: that edge is only a guess


def straighten(photo: QImage, points: list[QPointF], pattern, scale: float = SCALE,
               border: float = BORDER) -> QImage:
    """points: the pattern's targets in the photo, in the pattern's order."""
    goal = [QPointF((p.x() + border) * scale, (p.y() + border) * scale) for p in pattern.targets()]
    transform = QTransform.quadToQuad(QPolygonF(points), QPolygonF(goal))
    if not isinstance(transform, QTransform):
        raise ValueError("The four points do not form a rectangle.")
    image = QImage(round((pattern.width_mm + 2 * border) * scale),
                   round((pattern.height_mm + 2 * border) * scale), QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setTransform(transform)
    painter.drawImage(0, 0, photo)
    painter.end()
    return image


def in_order(photo: QImage, points: list[QPointF], pattern) -> list[QPointF]:
    """Sort four points, clicked in any order, to match the pattern's targets.

    The photo may be upside down. The printed text shows which way round it is.
    """
    centre = QPointF(fmean(p.x() for p in points), fmean(p.y() for p in points))
    around = sorted(points, key=lambda p: math.atan2(p.y() - centre.y(), p.x() - centre.x()))
    for i in range(4):  # every corner must turn the same way
        a, b, c = around[i], around[(i + 1) % 4], around[(i + 2) % 4]
        if (b.x() - a.x()) * (c.y() - b.y()) - (b.y() - a.y()) * (c.x() - b.x()) <= 0:
            raise ValueError("The four points do not form a rectangle.")

    scale = 4
    ideal = QImage(round(pattern.width_mm * scale), round(pattern.height_mm * scale),
                   QImage.Format.Format_RGB32)
    ideal.fill(Qt.GlobalColor.white)
    painter = QPainter(ideal)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    painter.scale(scale / MM, scale / MM)
    pattern.paint_text(painter)
    painter.end()
    ink = [255 - value for row in Gray(ideal, scale, 0).rows for value in row]
    mean_ink = fmean(ink)

    def likeness(order):
        # Straighten finely, then shrink, so that thin lines are not lost.
        fine = straighten(photo, order, pattern, SCALE, 0)
        small = fine.scaled(ideal.width(), ideal.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
        dark = [255 - value for row in Gray(small, scale, 0).rows for value in row]
        mean = fmean(dark)
        spread = math.sqrt(sum((value - mean) ** 2 for value in dark)) or 1
        return sum((a - mean_ink) * (b - mean) for a, b in zip(ink, dark)) / spread

    return max((around[turn:] + around[:turn] for turn in range(4)), key=likeness)


def centre_targets(photo: QImage, points: list[QPointF], pattern) -> list[QPointF]:
    """Move roughly clicked points to the exact middle of the targets."""
    ring = [(math.cos(k * math.pi / 12), math.sin(k * math.pi / 12)) for k in range(24)]
    arms = [step / 10 for step in range(-14, 15, 2)]
    dark = ring + [(a, 0) for a in arms] + [(0, a) for a in arms]
    light = [(r * math.cos(t), r * math.sin(t)) for r in (0.5, 0.65, 1.35, 1.5)
             for t in (math.pi / 4 + k * math.pi / 2 for k in range(4))]
    reach = [step / SCALE for step in range(-round(1.4 * SCALE), round(1.4 * SCALE) + 1)]
    for _ in range(2):  # the second round has the right perspective
        gray = Gray(straighten(photo, points, pattern), SCALE, BORDER)

        def contrast(x, y):
            return (fmean(gray.at(x + dx, y + dy) for dx, dy in light)
                    - fmean(gray.at(x + dx, y + dy) for dx, dy in dark))

        exact = []
        for target in pattern.targets():
            _, x, y = max((contrast(target.x() + dx, target.y() + dy), target.x() + dx,
                           target.y() + dy) for dx in reach for dy in reach)
            exact.append(QPointF((x + BORDER) * SCALE, (y + BORDER) * SCALE))
        ideal = [QPointF((p.x() + BORDER) * SCALE, (p.y() + BORDER) * SCALE)
                 for p in pattern.targets()]
        back = QTransform.quadToQuad(QPolygonF(ideal), QPolygonF(points))
        points = [back.map(p) for p in exact]
    return points


def find_edges(straight: QImage, pattern) -> Measurement:
    gray = Gray(straight, SCALE, BORDER)
    width, height = pattern.width_mm, pattern.height_mm
    first, last = pattern.ruler_positions()
    sides = (  # inset of the frame, position along the side, rulers to avoid
        (pattern.frame.left, lambda out, along: (-out, along), height, [height / 2]),
        (pattern.frame.top, lambda out, along: (along, -out), width, [first]),
        (pattern.frame.right, lambda out, along: (width + out, along), height, [height / 2]),
        (pattern.frame.bottom, lambda out, along: (along, height + out), width, [last]))
    frame, edges, found = [], [], []
    for inset, place, length, rulers in sides:
        results = []
        corner = min(5, length / 4)
        along = corner
        while along <= length - corner:
            if all(abs(along - ruler) > 2.5 for ruler in rulers):
                results.append(_search(gray, inset, place, along))
            along += 0.8
        line = median(result[0] for result in results)
        hits = [result[1] for result in results if result[1] is not None]
        edge = median(hits) if hits else 0.0
        agree = sum(abs(hit - edge) < 0.4 for hit in hits)
        sure = agree >= max(3, len(results) * 0.4)
        frame.append(-line)
        edges.append(edge if sure else 0.0)
        found.append(sure)
    return Measurement(straight, Margins(*frame), Margins(*edges), tuple(found))


def _search(gray: Gray, inset: float, place, along: float):
    """(frame line, label edge or None) in a strip across one side; outwards is positive."""
    step = 1 / SCALE
    start = -inset - 1
    count = round((inset + 1 + SEARCH) / step)
    strip = [fmean(gray.at(*place(start + i * step, along + k * 0.1)) for k in range(-3, 4))
             for i in range(count)]
    line = min(range(round(2 / step)), key=strip.__getitem__)

    # The first clear change of brightness outside the line. The backing paper can be
    # darker or, when it reflects a lamp, brighter than the label.
    behind, ahead = round(0.45 / step), round(0.25 / step)
    begin = line + round(0.5 / step)

    def change(i):
        return abs(fmean(strip[i - behind:i]) - fmean(strip[i + 1:i + 1 + ahead]))

    changes = {i: change(i) for i in range(begin + behind, count - ahead - 1)}
    noise = median(changes.values()) if changes else 0
    limit = max(6, 2.5 * noise)
    for i, value in changes.items():
        if value > limit and value >= max(changes.get(i + k, 0) for k in range(1, 6)):
            return start + line * step, start + i * step
    return start + line * step, None


def measure(photo: QImage, clicks: list[QPointF], pattern) -> Measurement:
    """clicks: the four targets, roughly, in any order."""
    points = centre_targets(photo, in_order(photo, clicks, pattern), pattern)
    return find_edges(straighten(photo, points, pattern), pattern)
