"""Drive a DYMO LabelWriter 450 without DYMO's driver.

The app makes the dots itself and sends the printer's own commands through any
print queue as raw data, for example Windows' built-in "Generic / Text Only".

Commands: LabelWriter 450 Series Technical Reference. The order of commands and
the blank edges below follow DYMO's CUPS driver, whose output is known to print
correctly. The 550 and 5XL speak another language, the 4XL has a wider head.
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QImage, QPainter

from .printing import TOLERANCE_PT, Media, paint_label

HEAD_DOTS, DPI = 672, 300
ROW_BYTES = HEAD_DOTS // 8
DENSITIES = {"Light": b"\x1bc", "Medium": b"\x1bd", "Normal": b"\x1be", "Dark": b"\x1bg"}
# name: (command, dot rows per inch)
QUALITIES = {"Text (fast)": (b"\x1bh", 300), "Graphics (fine)": (b"\x1bi", 600)}

# Points, as fed: width, length, and the blank edges left and top of the first dot.
STOCK = {
    "11352": (72.0, 153.12, 4.08, 6.48),
    "11354": (162.0, 90.0, 2.88, 4.32),
    "11355": (54.0, 144.0, 4.08, 16.32),
    "11356": (117.12, 252.0, 4.08, 16.56),
    "99010": (78.96, 252.0, 4.32, 16.56),
    "99012": (101.28, 251.04, 4.32, 16.08),
    "99014": (153.12, 285.84, 4.32, 15.36),
    "99015": (153.12, 198.0, 2.88, 15.84),
    "99017": (36.0, 144.0, 2.88, 16.08),
    "99018": (107.76, 538.56, 4.08, 15.84),
    "99019": (166.56, 538.56, 4.08, 15.84),
    "S0929120": (72.0, 72.0, 4.08, 7.2),
}
BOTTOM = 4.32


def is_plain_queue(description: str) -> bool:
    """A queue without a real driver: only raw data makes sense there."""
    return "generic / text only" in description.lower()


def can_drive(description: str) -> bool:
    """description: queue name and driver name."""
    text = description.lower()
    if re.search(r"550|5xl|4xl|labelmanager|labelpoint", text):
        return False
    return "labelwriter" in text or "dymo" in text or is_plain_queue(text)


def media(code: str | None, width_mm: float, height_mm: float) -> Media:
    short, long = sorted((width_mm / 25.4 * 72, height_mm / 25.4 * 72))
    stock = STOCK.get(code)
    exact = stock is not None and all(
        abs(a - b) <= TOLERANCE_PT for a, b in zip(sorted(stock[:2]), (short, long)))
    # Labels are fed narrow side first, except 11354.
    width, length, left, top = stock if exact else (short, long, 4.08, 16 if long > 130 else 6)
    right = max(0.0, width - left - HEAD_DOTS / DPI * 72)
    return Media("raw", f"{code} label" if exact else "Custom size", width, length,
                 QMarginsF(left, top, right, BOTTOM), exact)


def _rows(view, stock: Media, rows_per_inch: int, shift_mm) -> list[bytes]:
    """The label as rows of b"0" and b"1", one character per dot."""
    margins = stock.margins
    height = int((stock.height - margins.top() - margins.bottom()) / 72 * rows_per_inch)
    image = QImage(HEAD_DOTS, height, QImage.Format.Format_Grayscale8)
    image.fill(255)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    painter.scale(DPI / 72, rows_per_inch / 72)
    painter.translate(-margins.left(), -margins.top())
    paint_label(painter, view, stock, shift_mm)
    painter.end()
    dots = b"1" * 128 + b"0" * 128  # darker than half grey prints
    return [bytes(image.constScanLine(y))[:HEAD_DOTS].translate(dots) for y in range(height)]


def _encode_row(row: bytes) -> bytes:
    packed = bytearray(b"\x17")  # run-length encoded
    for run in re.finditer(rb"0{1,128}|1{1,128}", row):
        black = 0x80 if row[run.start()] == ord("1") else 0
        packed.append(black | (len(run[0]) - 1))
    plain = b"\x16" + int(row, 2).to_bytes(ROW_BYTES, "big")
    return min(bytes(packed), plain, key=len)


def encode(view, stock: Media, copies: int = 1, density: str = "Normal",
           quality: str = "Text (fast)", shift_mm=(0.0, 0.0)) -> bytes:
    mode, rows_per_inch = QUALITIES[quality]
    rows = _rows(view, stock, rows_per_inch, shift_mm)
    while rows and b"1" not in rows[-1]:
        rows.pop()
    length = round(stock.height / 72 * rows_per_inch)
    page = (b"\x1bL" + length.to_bytes(2, "big")
            + b"".join(map(_encode_row, rows)) + b"\x1bG")  # to the next label
    start = (b"\x1b" * 312  # ends anything a broken-off job left unfinished
             + b"\x1bQ\0\0"  # undocumented, but DYMO's driver always sends it
             + b"\x1bB\0" + mode + DENSITIES[density] + b"\x1bD" + bytes([ROW_BYTES]))
    return start + page * copies + b"\x1bE"  # out to the tear-off edge


def send(printer: str, data: bytes) -> None:
    """Queue data unchanged, past any driver."""
    if os.name == "nt":
        _send_windows(printer, data)
        return
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "label.bin"
        path.write_bytes(data)
        try:
            result = subprocess.run(
                ["lp", "-d", printer, "-t", "FreeformLabel", "-o", "raw", str(path)],
                capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired as error:
            raise OSError("CUPS did not answer within 30 seconds") from error
    if result.returncode:
        raise OSError(result.stderr.strip() or "lp failed")


def _send_windows(printer: str, data: bytes) -> None:
    import ctypes
    from ctypes import wintypes as w

    class DocInfo(ctypes.Structure):
        _fields_ = [("name", w.LPCWSTR), ("output", w.LPCWSTR), ("datatype", w.LPCWSTR)]

    spool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    spool.OpenPrinterW.argtypes = [w.LPCWSTR, ctypes.POINTER(w.HANDLE), w.LPVOID]
    spool.StartDocPrinterW.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(DocInfo)]
    spool.StartDocPrinterW.restype = w.DWORD
    spool.WritePrinter.argtypes = [w.HANDLE, ctypes.c_char_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    for name in ("StartPagePrinter", "EndPagePrinter", "EndDocPrinter", "AbortPrinter",
                 "ClosePrinter"):
        getattr(spool, name).argtypes = [w.HANDLE]

    def check(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    handle = w.HANDLE()
    check(spool.OpenPrinterW(printer, ctypes.byref(handle), None))
    try:
        info = DocInfo("FreeformLabel", None, "RAW")
        check(spool.StartDocPrinterW(handle, 1, ctypes.byref(info)))
        try:
            check(spool.StartPagePrinter(handle))
            written = w.DWORD()
            check(spool.WritePrinter(handle, data, len(data), ctypes.byref(written)))
            if written.value != len(data):
                raise OSError("Windows did not accept the whole label")
            check(spool.EndPagePrinter(handle))
            check(spool.EndDocPrinter(handle))
        except OSError:
            spool.AbortPrinter(handle)  # never leave half a label in the queue
            raise
    finally:
        spool.ClosePrinter(handle)
