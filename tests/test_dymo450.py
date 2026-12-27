import os
import re
import subprocess
import threading
import time
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QFormLayout, QProxyStyle, QStyle
from PySide6.QtPrintSupport import QPrinterInfo
from PySide6.QtTest import QTest

from freeformlabel import dymo450, printing
from freeformlabel.app import MainWindow
from freeformlabel.editor import MM
from freeformlabel.printdialog import CalibrateDialog, PrintDialog
from freeformlabel.testpattern import TestPattern
from test_app import app, pick, type_text, window  # noqa: F401  (fixtures)

PARAMETERS = {"D": 1, "B": 1, "L": 2, "Q": 2}


def decode(data):
    """A small stand-in for the printer: returns (commands, pages of dot rows)."""
    at, width, commands, pages, rows = 0, 84, [], [], []
    while at < len(data):
        if data[at] == 0x16:
            rows.append("".join(f"{byte:08b}" for byte in data[at + 1:at + 1 + width]))
            at += 1 + width
        elif data[at] == 0x17:
            row, at = "", at + 1
            while len(row) < width * 8:
                row += str(data[at] >> 7) * ((data[at] & 127) + 1)
                at += 1
            assert len(row) == width * 8
            rows.append(row)
        else:
            assert data[at] == 0x1B
            while data[at + 1] == 0x1B:
                at += 1
            name = chr(data[at + 1])
            values = data[at + 2:at + 2 + PARAMETERS.get(name, 0)]
            at += 2 + len(values)
            commands.append((name, *values))
            if name == "D":
                width = values[0]
            if name == "G":
                pages.append(rows)
                rows = []
    return commands, pages


def ink(rows):
    ys = [y for y, row in enumerate(rows) if "1" in row]
    return (min(row.index("1") for row in rows if "1" in row),
            max(row.rfind("1") for row in rows), ys[0], ys[-1])


def test_job(window):  # noqa: F811
    type_text(window, "Plum jam")
    window.view.fit_text()
    stock = dymo450.media("11354", 57, 32)
    commands, pages = decode(dymo450.encode(window.view, stock, 3, "Dark"))
    assert commands == [("Q", 0, 0), ("B", 0), ("h",), ("g",), ("D", 84),
                        *[("L", 1, 119), ("G",)] * 3, ("E",)]
    assert len(pages) == 3 and pages[0] == pages[1] == pages[2]
    left, right, top, bottom = ink(pages[0])
    # 2 mm margin = 24 dots, less the 12 dots the head cannot reach, plus the space beside "P".
    assert 12 <= left <= 30 and right < 672 and bottom < 375 - 18


def test_fine_quality_doubles_the_rows(window):  # noqa: F811
    type_text(window, "Plum jam")
    stock = dymo450.media("11354", 57, 32)
    coarse = ink(decode(dymo450.encode(window.view, stock))[1][0])
    commands, pages = decode(dymo450.encode(window.view, stock, quality="Graphics (fine)"))
    assert ("i",) in commands and ("L", 2, 238) in commands
    fine = ink(pages[0])
    assert fine[:2] == pytest.approx(coarse[:2], abs=1)
    assert fine[2:] == pytest.approx([2 * y for y in coarse[2:]], abs=2)


@pytest.mark.parametrize("code, right_is", [("11354", "right"), ("99010", "up the feed")])
def test_shift_follows_the_reading_direction(window, code, right_is):  # noqa: F811
    window.auto_fit.setChecked(False)
    pick(window, code)
    type_text(window, "Hi")
    stock = dymo450.media(code, window.view.width_mm, window.view.height_mm)
    assert stock.exact
    before = ink(decode(dymo450.encode(window.view, stock))[1][0])
    after = ink(decode(dymo450.encode(window.view, stock, shift_mm=(2.54, 0)))[1][0])
    moved = [b - a for a, b in zip(before, after)]
    expected = [30, 30, 0, 0] if right_is == "right" else [0, 0, -30, -30]
    assert moved == pytest.approx(expected, abs=1)


def test_which_printers_can_be_driven():
    for text in ("LabelWriter_450 DYMO LabelWriter 450", "Kitchen Generic / Text Only"):
        assert dymo450.can_drive(text)
    for text in ("DYMO LabelWriter 550", "DYMO LabelWriter 4XL", "HP LaserJet",
                 "DYMO LabelMANAGER PnP"):
        assert not dymo450.can_drive(text)
    assert not dymo450.media("11353", 25, 13).exact
    assert not dymo450.media("11354", 40, 30).exact


def test_dialog(window, monkeypatch):  # noqa: F811
    monkeypatch.setattr("freeformlabel.printing.installed_printers",
                        lambda: ["Laser", "DYMO direct"])
    monkeypatch.setattr(QPrinterInfo, "availablePrinterNames", lambda: ["Laser", "Far away"])
    monkeypatch.setattr("freeformlabel.printing.description",
                        lambda name: name + (" Generic / Text Only" if "DYMO" in name else " HP"))
    sent = []
    monkeypatch.setattr(dymo450, "send", lambda *args: sent.append(args))
    type_text(window, "Hi")
    dialog = PrintDialog(window, window.view, "11354")
    assert dialog.printer.currentText() == "DYMO direct"
    assert dialog.direct.isChecked() and not dialog.direct.isEnabled()
    dialog.show()
    QTest.keyClick(dialog.copies, Qt.Key.Key_Return)
    assert dialog.result() == PrintDialog.DialogCode.Accepted  # Enter prints
    dialog.right.setValue(1.5)
    dialog.density.setCurrentText("Dark")
    dialog.copies.setValue(2)
    assert dialog.print() == "2 labels"
    assert sent[0][0] == "DYMO direct" and len(decode(sent[0][1])[1]) == 2
    dialog.down.setValue(-0.5)
    dialog.test.click()
    assert len(decode(sent[1][1])[1]) == 1 and "3 mm" in dialog.info.text()
    dialog.printer.setCurrentText("Laser")
    assert not dialog.test.isEnabled()
    assert not dialog.direct.isChecked() and not dialog.density.isEnabled()

    dialog._search_network()
    listed = [dialog.printer.itemText(i) for i in range(dialog.printer.count())]
    assert listed == ["Laser", "DYMO direct", "Far away"]
    assert dialog.printer.currentText() == "Laser"

    again = PrintDialog(window, window.view, "11354")
    assert again.shift() == (1.5, -0.5) and again.density.currentText() == "Dark"
    pick(window, "99010")
    assert PrintDialog(window, window.view, "99010").shift() == (0, 0)


def test_pattern_frame_is_where_it_should_be(app):  # noqa: F811
    stock = dymo450.media("11354", 57, 32)
    rows = decode(dymo450.encode(TestPattern(57, 32, ["a", "b"]), stock))[1][0]
    dot = 25.4 / 300
    edge_x = (stock.width / 72 * 25.4 - 57) / 2 - stock.margins.left() / 72 * 25.4
    edge_y = (stock.height / 72 * 25.4 - 32) / 2 - stock.margins.top() / 72 * 25.4
    row = rows[round((edge_y + 5) / dot)]  # crosses only the frame's sides and one ruler
    assert row.index("1") * dot - edge_x == pytest.approx(3, abs=0.2)
    assert row.rindex("1") * dot - edge_x == pytest.approx(54, abs=0.2)
    lines = [y for y, row in enumerate(rows) if row.count("1") > 500]
    assert lines[0] * dot - edge_y == pytest.approx(3, abs=0.2)
    assert lines[-1] * dot - edge_y == pytest.approx(29, abs=0.2)


@pytest.mark.skipif(os.name != "nt" or not os.environ.get("CI"),
                    reason="installs a printer, so only on the Windows build server")
def test_windows_generic_queue_passes_data_unchanged(tmp_path):
    path, name = tmp_path / "out.prn", "FreeformLabel test"
    subprocess.run(["powershell", "-NoProfile", "-Command", f"""
        $ErrorActionPreference = 'Stop'
        Add-PrinterDriver -Name 'Generic / Text Only'
        Add-PrinterPort -Name '{path}'
        Add-Printer -Name '{name}' -DriverName 'Generic / Text Only' -PortName '{path}'"""],
        check=True, timeout=90)
    data = bytes(range(256)) * 50
    dymo450.send(name, data)
    for _ in range(60):
        if path.exists() and path.stat().st_size >= len(data):
            break
        time.sleep(0.5)
    assert re.fullmatch(re.escape(data), path.read_bytes(), re.DOTALL)


@pytest.mark.skipif(os.name == "nt", reason="CUPS only")
def test_installed_printers(tmp_path, monkeypatch):
    asked = []

    class Cups(BaseHTTPRequestHandler):
        answer = (b"\x01\x01\0\0\0\0\0\x01\x01\x47\0\x12attributes-charset\0\x05utf-8"
                  b"\x04\x42\0\x0cprinter-name\0\x02HP\x04\x42\0\x0cprinter-name\0\x04DYMO\x03")

        def do_POST(self):
            asked.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.answer)))
            self.end_headers()
            self.wfile.write(self.answer)

        def log_message(self, *args):
            pass

    server = HTTPServer(("localhost", 0), Cups)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.delenv("CUPS_SERVER", raising=False)
    monkeypatch.setattr(printing, "HTTPConnection",
                        lambda host, port, timeout: HTTPConnection(host, server.server_port,
                                                                   timeout=timeout))
    assert printing.installed_printers() == ["HP", "DYMO"]
    assert asked[0][2:4] == b"\x40\x02"

    # Any other answer, or none: fall back to lpstat.
    lpstat = tmp_path / "lpstat"
    lpstat.write_text("#!/bin/sh\nprintf 'HP accepting requests since x\\n"
                      "Old not accepting requests since x -\\n\\tRejecting Jobs\\n'\n")
    lpstat.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    for answer in (b"", b"<html>", Cups.answer[:-20]):
        Cups.answer = answer
        assert printing.installed_printers() == ["HP", "Old"]
    server.shutdown()
    server.server_close()
    assert printing.installed_printers() == ["HP", "Old"]


@pytest.mark.parametrize("code, shift", [("11354", (-0.4, -0.5)), ("11354", (0, 0)),
                                         ("99010", (0, 0)), ("99010", (0.7, -0.3))])
def test_smallest_margins_are_just_enough(window, code, shift):  # noqa: F811
    """A solid block inside these margins prints whole; 0.3 mm further out it does not."""
    pick(window, code)
    stock = dymo450.media(code, window.view.width_mm, window.view.height_mm)
    smallest = printing.smallest_margins(window.view, stock, shift)

    class Block:
        width_mm, height_mm = window.view.width_mm, window.view.height_mm

        def __init__(self, left, top, right, bottom):
            self.area = QRectF(left * MM, top * MM, (self.width_mm - left - right) * MM,
                               (self.height_mm - top - bottom) * MM)

        def paint_text(self, painter):
            painter.fillRect(self.area, Qt.GlobalColor.black)

    def printed_mm(block):
        left, right, top, bottom = ink(decode(dymo450.encode(block, stock, shift_mm=shift))[1][0])
        size = [(right - left + 1) / 300 * 25.4, (bottom - top + 1) / 300 * 25.4]
        return size if code == "11354" else size[::-1]

    whole = Block(*smallest)
    assert printed_mm(whole) == pytest.approx(
        [whole.area.width() / MM, whole.area.height() / MM], abs=0.12)
    for side in range(4):
        if smallest[side] >= 0.3:
            wider = Block(*[mm - 0.3 * (i == side) for i, mm in enumerate(smallest)])
            wanted = [wider.area.width() / MM, wider.area.height() / MM][side % 2]
            assert printed_mm(wider)[side % 2] < wanted - 0.1


def test_smallest_margins_on_11354(window):  # noqa: F811
    stock = dymo450.media("11354", 57, 32)
    assert printing.smallest_margins(window.view, stock, (-0.4, -0.5)) == (1.4, 2.2, 0, 1.2)


@pytest.fixture
def direct(window, monkeypatch):  # noqa: F811
    """Opens the print window for a LabelWriter; .sent collects what would be printed."""
    monkeypatch.setattr("freeformlabel.printing.installed_printers", lambda: ["DYMO direct"])
    monkeypatch.setattr("freeformlabel.printing.description",
                        lambda name: name + " Generic / Text Only")

    def open_dialog():
        dialog = PrintDialog(window, window.view, window.size_combo.currentData())
        dialog.calibrated.connect(window._use_margins)
        return dialog

    open_dialog.sent = []
    monkeypatch.setattr(dymo450, "send", lambda printer, data: open_dialog.sent.append(data))
    return open_dialog


def calibrate(dialog, monkeypatch, gaps):
    def fill_in(self):
        for spin, gap in zip(self.gaps, gaps):
            spin.setValue(gap)
        return True

    monkeypatch.setattr(CalibrateDialog, "exec", fill_in)
    dialog.calibrate.click()


def test_calibration(window, direct, monkeypatch):  # noqa: F811
    type_text(window, "Hi")
    dialog = direct()
    calibrate(dialog, monkeypatch, (3.6, 3.3, 2.4, 2.2))  # left, top, right, bottom
    assert dialog.shift() == pytest.approx((-0.6, -0.5), abs=0.051)
    limits = printing.smallest_margins(window.view, dialog.current, dialog.shift())
    assert window.view.margins == pytest.approx([mm + 0.3 for mm in limits])
    assert not window.link_margins.isChecked()

    # A second round starts from the first result.
    before = dialog.shift()
    calibrate(dialog, monkeypatch, (2.8, 3, 3.2, 3))
    assert dialog.shift() == pytest.approx((before[0] + 0.2, before[1]))
    calibrated = window.view.margins

    # Remembered for this size only, also by a new window.
    assert direct().shift() == dialog.shift()
    pick(window, "99012")
    assert window.view.margins == (2, 2, 2, 2) and direct().shift() == (0, 0)
    pick(window, "11354")
    assert window.view.margins == calibrated
    assert MainWindow().view.margins == calibrated


def test_calibration_warns_about_impossible_gaps(direct):
    dialog = CalibrateDialog(direct())
    assert "⚠" not in dialog.outcome.text()
    dialog.gaps[0].setValue(5)
    assert "left and right" in dialog.outcome.text()


def test_whole_frame_prints_on_every_known_label(window, direct):  # noqa: F811
    for code in dymo450.STOCK:
        pick(window, code)
        dialog = direct()
        assert dialog.current.exact
        limits = printing.smallest_margins(window.view, dialog.current)
        assert all(inset >= limit + 0.5 for inset, limit in zip(dialog.frame(), limits)), code
        assert dialog.print_pattern()
    pick(window, "99010")
    assert direct().frame() == (3, 3, 7, 3)


@pytest.mark.parametrize("code", ["11354", "99010"])
def test_position_survives_turning_the_label(window, direct, code):  # noqa: F811
    """The paper must move the same way, whichever way up the label is written."""
    pick(window, code)

    class Dot:
        def __init__(self):
            self.width_mm, self.height_mm = window.view.width_mm, window.view.height_mm

        def paint_text(self, painter):
            painter.fillRect(QRectF((self.width_mm / 2 - 1) * MM, (self.height_mm / 2 - 1) * MM,
                                    2 * MM, 2 * MM), Qt.GlobalColor.black)

    def where():
        dialog = direct()
        return ink(decode(dymo450.encode(Dot(), dialog.current, shift_mm=dialog.shift()))[1][0])

    centred = where()
    dialog = direct()
    dialog.right.setValue(1.5)
    dialog.down.setValue(-0.7)
    dialog.print_pattern()
    moved = where()
    assert moved != centred
    window._rotate()
    assert where() == pytest.approx(moved, abs=1)
    direct().print_pattern()  # saving it again must not change it
    window._rotate()
    assert direct().shift() == (1.5, -0.7)


class NarrowFields(QProxyStyle):
    """Lays out forms like KDE's Breeze style."""

    def styleHint(self, hint, option=None, widget=None, data=None):
        if hint == QStyle.StyleHint.SH_FormLayoutFieldGrowthPolicy:
            return QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint.value
        return super().styleHint(hint, option, widget, data)


@pytest.fixture(params=["plain", "like Breeze"])
def style(request, app):  # noqa: F811
    before = app.style().objectName()
    if request.param == "like Breeze":
        app.setStyle(NarrowFields("Fusion"))
    yield
    app.setStyle(before)


def test_windows_grow_and_shrink_with_their_texts(style, window, direct, app):  # noqa: F811
    def settle(dialog, label):
        for _ in range(5):
            app.processEvents()
        assert label.height() >= label.heightForWidth(label.width())
        assert dialog.rect().contains(label.geometry())
        return dialog.height()

    type_text(window, "Hi")
    dialog = direct()
    dialog.show()
    short = settle(dialog, dialog.info)
    dialog.right.setValue(-9)  # adds a warning
    assert "⚠" in dialog.info.text()
    assert settle(dialog, dialog.info) > short
    dialog.resize(700, dialog.height())
    settle(dialog, dialog.info)
    dialog.resize(420, dialog.height())
    dialog.right.setValue(0)
    assert settle(dialog, dialog.info) == short

    calibration = CalibrateDialog(dialog)
    calibration.show()
    short = settle(calibration, calibration.outcome)
    calibration.gaps[0].setValue(9)
    calibration.gaps[1].setValue(9)
    assert settle(calibration, calibration.outcome) > short
