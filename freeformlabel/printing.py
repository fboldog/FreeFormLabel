"""Print straight to a label printer: CUPS on Linux, the printer driver on Windows.

Label drivers feed most labels narrow side first and leave a fixed edge blank.
A PDF of any other page size gets shrunk, shifted or put on the wrong paper. So
the page is built exactly as the driver defines it, with the label turned to
match, and nothing scales it afterwards.
"""

import math
import os
import shutil
import subprocess
import tempfile
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import QMarginsF, QSizeF
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter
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
    return os.name == "nt" or shutil.which("lp") is not None


def description(printer: str) -> str:
    """Queue name and driver name, to recognise the printer by."""
    return f"{printer} {QPrinterInfo.printerInfo(printer).makeAndModel()}"


def installed_printers() -> list[str]:
    """Printers set up on this computer, without searching the network.

    Qt's own list and lpstat make CUPS search for a full second every time.
    """
    if os.name == "nt":
        return QPrinterInfo.availablePrinterNames()
    try:
        return _ask_cups()
    except (OSError, HTTPException, ValueError, IndexError):  # not at its usual address
        return _ask_lpstat()


def _ask_cups() -> list[str]:
    """Send CUPS-Get-Printers, a small binary IPP message, to the local server."""
    if os.environ.get("CUPS_SERVER"):
        raise OSError("another server is in use")

    def attribute(tag, name, value):
        return (bytes([tag]) + len(name).to_bytes(2, "big") + name
                + len(value).to_bytes(2, "big") + value)

    request = (b"\x01\x01\x40\x02\0\0\0\x01\x01"  # IPP 1.1, operation 0x4002, request 1
               + attribute(0x47, b"attributes-charset", b"utf-8")
               + attribute(0x48, b"attributes-natural-language", b"en")
               + attribute(0x44, b"requested-attributes", b"printer-name") + b"\x03")
    connection = HTTPConnection("localhost", 631, timeout=2)
    try:
        connection.request("POST", "/", request, {"Content-Type": "application/ipp"})
        response = connection.getresponse()
        data = response.read()
    finally:
        connection.close()
    status = int.from_bytes(data[2:4], "big")
    if status == 0x0406:  # not found: no printers at all
        return []
    if response.status != 200 or len(data) < 9 or status >= 0x0100:
        raise ValueError("unexpected answer from CUPS")

    names, at = [], 8
    while data[at] != 0x03:  # end of attributes
        if data[at] < 0x10:  # start of the next printer
            at += 1
            continue
        fields = []
        at += 1
        for _ in range(2):  # attribute name, then its value
            length = int.from_bytes(data[at:at + 2], "big")
            fields.append(data[at + 2:at + 2 + length])
            at += 2 + length
        if fields[0] == b"printer-name":
            names.append(fields[1].decode())
    return names


def _ask_lpstat() -> list[str]:
    try:
        result = subprocess.run(["lpstat", "-a"], capture_output=True, text=True, timeout=5,
                                env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return []
    # "NAME accepting requests since …"; indented lines give a reason
    return [line.split()[0] for line in result.stdout.splitlines()
            if line.strip() and not line[0].isspace()]


def default_printer(names: list[str]) -> str:
    """The first printer that looks like a label printer, else the system default."""
    def is_label_printer(text):
        return any(word in text.lower() for word in ("label", "dymo", "brother ql"))

    # Names first: asking a network printer for its model can take seconds.
    for text_of in (str, description):
        for name in names:
            if is_label_printer(text_of(name)):
                return name
    return QPrinterInfo.defaultPrinterName()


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


def paint_label(painter: QPainter, view, media: Media, shift_mm=(0.0, 0.0)) -> None:
    """Paint the label onto the paper as fed; painter units are points.

    shift_mm moves the text right and down, as seen when reading the label.
    """
    from .editor import DPI, MM
    width, height = view.width_mm * MM, view.height_mm * MM
    painter.translate(media.width / 2, media.height / 2)
    if (width > height) != (media.width > media.height):
        painter.rotate(-90)  # drivers' widest blank edge ends up on the right
    painter.scale(72 / DPI, 72 / DPI)
    painter.translate(-width / 2 + shift_mm[0] * MM, -height / 2 + shift_mm[1] * MM)
    view.paint_text(painter)


def _paint(painter: QPainter, view, media: Media, dpi: float, shift_mm=(0.0, 0.0)) -> None:
    painter.scale(dpi / 72, dpi / 72)
    paint_label(painter, view, media, shift_mm)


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


def rotated_shift(shift_mm, clockwise: bool):
    """The same movement of the paper, as (right, down) seen after turning the label."""
    right, down = shift_mm
    return (-down, right) if clockwise else (down, -right)


def smallest_margins(view, media: Media, shift_mm=(0.0, 0.0)):
    """The smallest margins (mm, as the label is read) that keep all text printable."""
    from .editor import Margins
    left, top, right, bottom = (points / 72 * 25.4 for points in (
        media.margins.left(), media.margins.top(), media.margins.right(), media.margins.bottom()))
    width, height = media.width / 72 * 25.4, media.height / 72 * 25.4
    if (view.width_mm > view.height_mm) != (media.width > media.height):  # turned, see paint_label
        left, top, right, bottom = bottom, left, top, right
        width, height = height, width
    # The label is centred on the driver's paper, which can differ a little in size.
    beside, above = (width - view.width_mm) / 2, (height - view.height_mm) / 2
    needed = (left - beside - shift_mm[0], top - above - shift_mm[1],
              right - beside + shift_mm[0], bottom - above + shift_mm[1])
    return Margins(*(max(0, math.ceil(round(mm * 10, 3)) / 10) for mm in needed))


def is_clipped(view, media: Media, shift_mm=(0.0, 0.0)) -> bool:
    """True if any text falls where the printer cannot reach, on the paper or beside it."""
    scale, around = 200 / 72, 160  # pixels per point; pixels kept beside the paper (20 mm)
    width, height = round(media.width * scale), round(media.height * scale)
    image = QImage(width + 2 * around, height + 2 * around, QImage.Format.Format_Grayscale8)
    image.fill(255)
    painter = QPainter(image)
    painter.translate(around, around)
    _paint(painter, view, media, 200, shift_mm)
    painter.end()
    left = around + int(media.margins.left() * scale)
    right = around + width - int(media.margins.right() * scale)
    top = around + int(media.margins.top() * scale)
    bottom = around + height - int(media.margins.bottom() * scale)
    for y in range(image.height()):
        row = bytes(image.constScanLine(y))[:image.width()]
        if top <= y < bottom:
            row = row[:left] + row[right:]
        if min(row) < 128:
            return True
    return False


def command(printer: str, media: Media, path: str) -> list[str]:
    return ["lp", "-d", printer, "-n", "1", "-t", "FreeformLabel",
            "-o", f"PageSize={media.key}", "-o", "print-scaling=none", path]


def print_label(view, printer: str, media: Media, copies: int) -> str:
    """Queue the label; returns a short message for the user."""
    if os.name == "nt":
        info = QPrinterInfo.printerInfo(printer)
        if info.isNull():
            raise OSError(f"Printer not found: {printer}")
        device = QPrinter(info, QPrinter.PrinterMode.HighResolution)
        print_native(view, device, media, copies)
        return "1 label" if copies == 1 else f"{copies} labels"
    return _print_cups(view, printer, media, copies)


def _driver_page(printer: str, media: Media) -> QPageSize:
    if media.exact:
        for page in QPrinterInfo.printerInfo(printer).supportedPageSizes():
            if page.key() == media.key:
                return page
    return QPageSize(QSizeF(media.width, media.height), QPageSize.Unit.Point, media.name,
                     QPageSize.SizeMatchPolicy.ExactMatch)


def print_native(view, device: QPrinter, media: Media, copies: int) -> None:
    """Draw through the system's printer driver, one page per copy."""
    device.setDocName("FreeformLabel")
    device.setFullPage(True)  # measure from the paper's corner, not the printable area
    device.setPageSize(_driver_page(device.printerName(), media))
    device.setPageOrientation(QPageLayout.Orientation.Portrait)  # _paint turns the text itself
    page = device.pageLayout().fullRect(QPageLayout.Unit.Point)
    if max(abs(page.width() - media.width), abs(page.height() - media.height)) > TOLERANCE_PT:
        raise OSError(f"The printer did not accept the paper “{media.name}”.")
    painter = QPainter()
    if not painter.begin(device):
        raise OSError("The printer did not start the job. Is it connected and turned on?")
    done = True
    for copy in range(copies):
        if copy:
            done = done and device.newPage()
        painter.save()
        _paint(painter, view, media, device.resolution())
        painter.restore()
    if not (painter.end() and done) or device.printerState() == QPrinter.PrinterState.Error:
        raise OSError("The printer reported an error.")


def _print_cups(view, printer: str, media: Media, copies: int) -> str:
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
