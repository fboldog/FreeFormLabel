"""Print straight to a label printer through CUPS (Linux).

Label drivers feed most labels narrow side first and leave a fixed edge blank.
A PDF of any other page size gets shrunk, shifted or put on the wrong paper. So
the page is built exactly as the driver defines it, with the label turned to
match, and CUPS is told not to scale it.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import QMarginsF, QSizeF
from PySide6.QtGui import QImage, QPageSize, QPainter
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo

TOLERANCE_PT = 4  # drivers round label sizes by up to about a millimetre


class Media(NamedTuple):
    key: str  # the driver's PageSize value
    name: str
    width: float  # points, as fed into the printer
    height: float
    margins: QMarginsF = QMarginsF()  # unprintable edges, points
    exact: bool = True  # the driver knows this label


def available() -> bool:
    return shutil.which("lp") is not None


def choose_media(sizes, code: str | None, width_mm: float, height_mm: float) -> Media:
    """Pick from (key, name, width, height): by label code, then by size."""
    width, height = sorted((width_mm / 25.4 * 72, height_mm / 25.4 * 72))

    def error(size):
        short, long = sorted(size[2:4])
        return max(abs(short - width), abs(long - height))

    close = [size for size in sizes if error(size) <= TOLERANCE_PT]
    named = [size for size in close if code and code in size[1].split()]
    if close:
        return Media(*min(named or close, key=error))
    width, height = round(width), round(height)
    return Media(f"Custom.{width}x{height}", "Custom size", width, height, exact=False)


def media_for(printer: str, code: str | None, width_mm: float, height_mm: float) -> Media:
    info = QPrinterInfo.printerInfo(printer)
    pages = {page.key(): page for page in info.supportedPageSizes()}
    sizes = []
    for key, page in pages.items():
        points = page.size(QPageSize.Unit.Point)
        sizes.append((key, page.name(), points.width(), points.height()))
    media = choose_media(sizes, code, width_mm, height_mm)
    if media.exact:
        probe = QPrinter(info, QPrinter.PrinterMode.HighResolution)
        probe.setPageSize(pages[media.key])
        media = media._replace(margins=probe.pageLayout().minimumMargins())
    return media


def _paint(painter: QPainter, view, media: Media, dpi: float) -> None:
    from .editor import DPI, MM
    width, height = view.width_mm * MM, view.height_mm * MM
    painter.scale(dpi / 72, dpi / 72)
    painter.translate(media.width / 2, media.height / 2)
    if (width > height) != (media.width > media.height):
        painter.rotate(-90)  # drivers' widest blank edge ends up on the right
    painter.scale(72 / DPI, 72 / DPI)
    painter.translate(-width / 2, -height / 2)
    view.paint_text(painter)


def write_pages(view, media: Media, path: str, copies: int = 1) -> None:
    """Write the label once per copy.

    The DYMO driver claims to make copies itself but ignores the number, so
    "lp -n" prints one label. Separate pages work with every driver.
    """
    from .editor import pdf_writer
    writer = pdf_writer(path, QSizeF(media.width, media.height), QPageSize.Unit.Point)
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(f"Cannot write to {path}")
    for copy in range(copies):
        if copy:
            writer.newPage()
        painter.save()
        _paint(painter, view, media, writer.resolution())
        painter.restore()
    if not painter.end():
        raise OSError(f"Cannot write to {path}")


def is_clipped(view, media: Media) -> bool:
    """True if any text falls on the edge the printer cannot reach."""
    scale = 200 / 72
    image = QImage(round(media.width * scale), round(media.height * scale),
                   QImage.Format.Format_Grayscale8)
    image.fill(255)
    painter = QPainter(image)
    _paint(painter, view, media, 200)
    painter.end()
    left, right = int(media.margins.left() * scale), int(media.margins.right() * scale)
    top, bottom = int(media.margins.top() * scale), int(media.margins.bottom() * scale)
    width, height = image.width(), image.height()
    for y in range(height):
        row = bytes(image.constScanLine(y))[:width]
        if top <= y < height - bottom:
            row = row[:left] + row[width - right:]
        if row and min(row) < 128:
            return True
    return False


def command(printer: str, media: Media, path: str) -> list[str]:
    return ["lp", "-d", printer, "-n", "1", "-t", "FreeformLabel",
            "-o", f"PageSize={media.key}", "-o", "print-scaling=none", path]


def print_label(view, printer: str, media: Media, copies: int) -> str:
    """Queue the label; returns lp's message with the job number."""
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "label.pdf")
        write_pages(view, media, path, copies)
        # lp copies the file into the CUPS queue before it returns.
        try:
            result = subprocess.run(command(printer, media, path),
                                    capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired as error:
            raise OSError("CUPS did not answer within 30 seconds") from error
    if result.returncode:
        raise OSError(result.stderr.strip() or "lp failed")
    return result.stdout.strip()
