import json
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QMarginsF, QMimeData, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QTextFormat
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QToolBar

from freeformlabel import printing
from freeformlabel.app import MainWindow
from freeformlabel.editor import MM
from freeformlabel.markdown import to_markdown


@pytest.fixture(scope="session")
def app():
    app = QApplication.instance() or QApplication([])
    palette = app.palette()  # a dark theme must never give white text
    palette.setColor(QPalette.ColorRole.Text, QColor("white"))
    app.setPalette(palette)
    return app


@pytest.fixture
def window(app):
    window = MainWindow()
    window.show()
    QTest.qWaitForWindowActive(window)
    window.view.focus_text()
    yield window
    window.doc.setModified(False)
    window.close()


def type_text(window, text):
    QTest.keyClicks(window.view.viewport(), text)


def pick(window, code):
    window.size_combo.setCurrentIndex(window.size_combo.findData(code))
    window._pick_label()


def test_default_is_11354(window):
    assert window.size_combo.currentData() == "11354"
    assert (window.view.width_mm, window.view.height_mm) == (57, 32)


def test_rotate_and_custom_size(window):
    window._rotate()
    assert (window.view.width_mm, window.view.height_mm) == (32, 57)
    assert window.size_combo.currentData() == "11354"
    window.width_spin.setValue(33)
    assert window.size_combo.currentText() == "Custom size"
    pick(window, "99010")
    assert (window.view.width_mm, window.view.height_mm) == (89, 28)


def test_formatting_applies_to_next_typed_text(window):
    type_text(window, "ab")
    QTest.keyClick(window.view.viewport(), Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(window.view.viewport(), Qt.Key.Key_U, Qt.KeyboardModifier.ControlModifier)
    window.pt_spin.setValue(20)
    type_text(window, "cd")
    assert window.doc.toPlainText() == "abcd"
    html = window.doc.toHtml()
    run = re.search(r'<span style="([^"]*)">cd</span>', html).group(1)
    assert "font-size:20pt" in run and "underline" in run
    assert re.search(r"font-weight:(700|bold)", run)


def test_fit_fills_label_without_wrapping(window):
    type_text(window, "Jane Smith")
    QTest.keyClick(window.view.viewport(), Qt.Key.Key_Return)
    type_text(window, "12345 Main Street")
    before = window.pt_spin.value()
    window.view.fit_text()
    assert window.pt_spin.value() > before
    assert not window.view.overflows()
    assert window.doc.lastBlock().layout().lineCount() == 1


def test_fit_shrinks_overflow(window):
    type_text(window, "many words " * 40)
    assert window.view.overflows()
    window.view.fit_text()
    assert not window.view.overflows()


def test_same_mixed_style_text_on_every_label_size(window):
    window.doc.setHtml('<p><b style="font-size:20pt">Plum jam</b></p>'
                       '<p><span style="font-size:10pt">Best before 2027</span></p>')
    for index in range(window.size_combo.count() - 1):
        window.size_combo.setCurrentIndex(index)
        window._pick_label()
        assert not window.view.overflows(), window.size_combo.currentText()
        assert window.view.line_count() == 2
    pick(window, "11354")
    sizes = [float(s) for s in re.findall(r"font-size:([\d.]+)pt[^>]*>(?:Plum|Best)", window.doc.toHtml())]
    assert sizes[0] / sizes[1] == pytest.approx(2, abs=0.15)


def test_auto_fit_can_be_disabled(window):
    type_text(window, "Hi")
    window.auto_fit.setChecked(False)
    pick(window, "99014")
    assert window.pt_spin.value() == 14


def test_save_and_load(window, tmp_path):
    pick(window, "99012")
    window.view.text.textCursor().insertText("Árvíztűrő")
    window._set_valign("bottom")
    path = tmp_path / "x.label"
    assert window._write(path)
    window.new()
    pick(window, "11354")
    window.load(path)
    assert window.doc.toPlainText() == "Árvíztűrő"
    assert window.size_combo.currentData() == "99012"
    assert window.view.valign == "bottom"
    assert not window.isWindowModified()


def test_bad_file_keeps_label(window, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: shown.append(args))
    type_text(window, "keep")
    path = tmp_path / "bad.label"
    path.write_text("[]")
    window.load(path)
    assert shown and window.doc.toPlainText() == "keep"


def test_pdf_is_label_sized(window, tmp_path):
    type_text(window, "Hello")
    path = tmp_path / "x.pdf"
    window.view.export_pdf(str(path))
    data = path.read_bytes()
    box = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)", data)
    assert float(box[1]) == pytest.approx(57 / 25.4 * 72, abs=0.6)
    assert float(box[2]) == pytest.approx(32 / 25.4 * 72, abs=0.6)
    with pytest.raises(OSError):
        window.view.export_pdf(str(tmp_path / "missing" / "x.pdf"))


def copy_html(html, text="plain"):
    mime = QMimeData()
    mime.setHtml(html)
    mime.setText(text)
    QApplication.clipboard().setMimeData(mime)


def press_paste(window, extra=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(window.view.viewport(), Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier | extra)


def format_of(window, text):
    return window.doc.find(text).charFormat()


def test_paste_keeps_formatting(window):
    copy_html('<html><body><!--StartFragment--><img src="x.png">'
              '<p style="text-align:center"><b style="font-size:24px;color:white">Plum</b> <i>jam</i></p>'
              '<ul><li><u>sugar</u></li></ul><h1>Big</h1><a href="http://x">link</a>'
              '<p style="font-family:Courier New;font-size:9pt">code</p><!--EndFragment--></body></html>')
    type_text(window, "x")
    QTest.keyClick(window.view.viewport(), Qt.Key.Key_Return)
    press_paste(window)
    lines = window.doc.toPlainText().split("\n")
    assert lines[:2] == ["x", "Plum jam"] and lines[2] == "• sugar"
    assert lines[3:] == ["Big", "link", "code"]
    plum = format_of(window, "Plum")
    assert plum.fontWeight() == 700 and plum.fontPointSize() == 18
    assert not plum.hasProperty(QTextFormat.Property.ForegroundBrush)
    assert window.doc.find("Plum").blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter
    assert format_of(window, "jam").fontItalic() and format_of(window, "jam").fontWeight() == 400
    assert format_of(window, "sugar").fontUnderline()
    assert format_of(window, "Big").fontPointSize() == 28
    assert not format_of(window, "link").fontUnderline()
    assert format_of(window, "code").fontFamilies() == ["Courier New"]
    assert window.pt_spin.value() == 9
    window.doc.undo()
    assert window.doc.toPlainText().strip() == "x"


def test_paste_without_formatting(window):
    copy_html("<b>bold</b>", "bold")
    press_paste(window, Qt.KeyboardModifier.ShiftModifier)
    assert window.doc.toPlainText() == "bold"
    assert format_of(window, "bold").fontWeight() == 400


def test_copy_and_paste_inside_the_app(window):
    window.doc.setHtml('<b style="font-size:20pt">Jam</b>')
    for key in (Qt.Key.Key_A, Qt.Key.Key_C):
        QTest.keyClick(window.view.viewport(), key, Qt.KeyboardModifier.ControlModifier)
    window.doc.clear()
    press_paste(window)
    assert window.doc.toPlainText() == "Jam"
    assert format_of(window, "Jam").fontPointSize() == 20
    assert format_of(window, "Jam").fontWeight() == 700


def test_markdown(window, tmp_path, monkeypatch):
    window.doc.setHtml(
        '<p align="center"><b style="font-size:20pt">Plum </b><b>jam</b></p>'
        '<p>a <i>it</i> <u>under</u> <s>st</s> <b><i>both</i></b> <b>trail </b>x H<sub>2</sub>O</p>'
        '<p></p><p>2 * 3 _x_ &lt;b&gt;</p><p># no</p><p>- no</p><p>1. no</p><p>1.5 kg</p>'
        '<p>line<br>break</p><p>ű ' + "long " * 30 + '</p>')
    path = tmp_path / "x.md"
    monkeypatch.setattr(window, "_ask_save", lambda *args: path)
    window.export_markdown()
    assert path.read_text(encoding="utf-8").split("\n\n") == [
        "**Plum jam**",
        "a *it* <u>under</u> ~~st~~ ***both*** **trail** x H<sub>2</sub>O",
        r"2 \* 3 \_x\_ \<b\>", r"\# no", r"\- no", r"1\. no", "1.5 kg",
        "line\\\nbreak", "ű " + ("long " * 30).strip() + "\n"]
    window.doc.clear()
    assert to_markdown(window.doc) == ""


def test_open_markdown(window, tmp_path):
    pick(window, "99012")
    path = tmp_path / "jam.md"
    path.write_text("# Plum *jam*\n\n_ital_ **bold** ~~gone~~ <u>**both**</u> &amp; ![i](x.png)\n\n"
                    "- one\n- two\n\n3. three\n\nline\\\nbreak\n", encoding="utf-8-sig")
    window.load(path)
    assert window.doc.toPlainText() == (
        "Plum jam\nital bold gone both &\n• one\n• two\n3. three\nline\nbreak")
    assert window.size_combo.currentData() == "99012" and not window.view.overflows()
    jam, body = format_of(window, "jam"), format_of(window, "ital")
    assert jam.fontItalic() and jam.fontWeight() == 700
    assert jam.fontPointSize() == pytest.approx(2 * body.fontPointSize(), abs=0.2)
    assert body.fontItalic() and not body.fontUnderline()
    both = format_of(window, "both")
    assert both.fontUnderline() and both.fontWeight() == 700
    assert format_of(window, "gone").fontStrikeOut()
    # Saving must not overwrite the Markdown file with label data.
    assert window.path is None and window._folder() == str(tmp_path)


def test_markdown_round_trip(window, tmp_path):
    window.doc.setHtml('<p>a <b><u>b</u></b> <i><s>c</s></i> H<sub>2</sub>O * _x_ # 5 &lt;b&gt; &amp;amp;</p>'
                       '<p># no</p><p>1. no</p><p>one<br>two</p>')
    text, markdown = window.doc.toPlainText(), to_markdown(window.doc)
    path = tmp_path / "x.md"
    path.write_text(markdown, encoding="utf-8")
    window.load(path)
    assert window.doc.toPlainText() == text
    assert to_markdown(window.doc) == markdown


def test_unreadable_markdown_keeps_label(window, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: shown.append(args))
    type_text(window, "keep")
    path = tmp_path / "bad.md"
    path.write_bytes(b"\xff\xfe\x00")
    window.load(path)
    assert shown and window.doc.toPlainText() == "keep"


SIZES = [("w167h288", "30256 Shipping", 167, 288), ("w162h90.1", "30334 2-1/4 in x 1-1/4 in", 162, 90),
         ("w162h90", "11354 Multi-Purpose", 162, 90), ("w79h252.2", "99010 Standard Address", 79, 252)]


def test_choose_media():
    assert printing.choose_media(SIZES, "11354", 57, 32).key == "w162h90"
    assert printing.choose_media(SIZES, None, 32, 57).key == "w162h90.1"
    assert printing.choose_media(SIZES, "99010", 89, 28).key == "w79h252.2"
    custom = printing.choose_media(SIZES, None, 50, 40)
    assert custom.key == "Custom.113x142" and not custom.exact


def test_clipping_uses_the_printers_blank_edges(window):
    pick(window, "99010")
    media = printing.choose_media(SIZES, "99010", 89, 28)._replace(margins=QMarginsF(4, 16, 3, 4))
    window.margin_spins["left"].setValue(2)
    window.auto_fit.setChecked(False)
    type_text(window, "Hi")
    assert not printing.is_clipped(window.view, media)  # left edge: narrow blank
    window.view.set_alignment(Qt.AlignmentFlag.AlignRight)
    assert printing.is_clipped(window.view, media)  # right edge: wide blank


@pytest.mark.skipif(os.name == "nt", reason="CUPS only")
def test_print_command_and_errors(window, tmp_path, monkeypatch):
    log = tmp_path / "log"
    lp = tmp_path / "lp"
    lp.write_text(f'#!/bin/sh\necho "$@" > {log}\nfor f; do :; done\ncp "$f" {tmp_path}/got.pdf\n'
                  'echo "request id is X-1"\n')
    lp.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    type_text(window, "Hi")
    media = printing.choose_media(SIZES, "11354", 57, 32)
    assert printing.print_label(window.view, "DYMO", media, 3) == "request id is X-1"
    assert log.read_text().startswith(
        "-d DYMO -n 1 -t FreeformLabel -o PageSize=w162h90 -o print-scaling=none ")
    data = (tmp_path / "got.pdf").read_bytes()
    assert re.search(rb"/Count 3\b", data)  # copies are pages: the DYMO driver ignores -n
    box = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)", data)
    assert (float(box[1]), float(box[2])) == (162, 90)
    lp.write_text("#!/bin/sh\necho 'no such printer' >&2\nexit 1\n")
    with pytest.raises(OSError, match="no such printer"):
        printing.print_label(window.view, "DYMO", media, 1)


def test_native_printing(window, tmp_path):
    """The Windows code path, drawn into a PDF instead of a printer."""
    pick(window, "99010")
    type_text(window, "Hi")
    media = printing.choose_media(SIZES, None, 89, 28)
    device = QPrinter(QPrinter.PrinterMode.HighResolution)
    device.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    path = tmp_path / "x.pdf"
    device.setOutputFileName(str(path))
    printing.print_native(window.view, device, media, 3)
    data = path.read_bytes()
    assert re.search(rb"/Count 3\b", data)
    box = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)", data)
    assert (float(box[1]), float(box[2])) == (79, 252)


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_windows_driver(window, tmp_path):
    name = "Microsoft Print to PDF"
    info = QPrinterInfo.printerInfo(name)
    if info.isNull():
        pytest.skip(f"{name} is not installed")
    window._set_size(210, 297)
    type_text(window, "Hi")
    media = printing.media_for(name, None, 210, 297)
    assert media.exact
    device = QPrinter(info, QPrinter.PrinterMode.HighResolution)
    path = tmp_path / "x.pdf"
    device.setOutputFileName(str(path))
    device.setOutputFormat(QPrinter.OutputFormat.NativeFormat)  # ".pdf" switched it to Qt's writer
    printing.print_native(window.view, device, media, 2)
    for _ in range(60):  # the spooler writes the file in the background
        if path.exists() and path.stat().st_size:
            return
        QTest.qWait(500)
    pytest.fail("the Windows driver wrote no file")


def margins(window):
    return tuple(spin.value() for spin in window.margin_spins.values())


def test_linked_and_separate_margins(window):
    type_text(window, "Hi")
    window.margin_spins["top"].setValue(3)
    assert margins(window) == tuple(window.view.margins) == (3, 3, 3, 3)
    window.link_margins.setChecked(False)
    window.margin_spins["left"].setValue(1.4)
    window.margin_spins["right"].setValue(0)
    assert margins(window) == tuple(window.view.margins) == (1.4, 3, 0, 3)
    area = window.view.text_area()
    assert (area.left() / MM, area.width() / MM) == pytest.approx((1.4, 55.6))
    assert window.view.text.pos().x() == area.left()
    assert not window.view.overflows()
    window.link_margins.setChecked(True)
    assert margins(window) == (1.4,) * 4


def test_vertical_alignment_uses_the_margins(window):
    type_text(window, "Hi")
    window.link_margins.setChecked(False)
    window.margin_spins["top"].setValue(5)
    window.margin_spins["bottom"].setValue(1)
    height = window.doc.size().height()
    for valign, expected in (("top", 5 * MM), ("bottom", 31 * MM - height),
                             ("middle", (5 + 31) / 2 * MM - height / 2)):
        window._set_valign(valign)
        assert window.view.text.pos().y() == pytest.approx(expected)


def test_margins_are_saved(window, tmp_path):
    type_text(window, "Hi")
    window.link_margins.setChecked(False)
    window.margin_spins["left"].setValue(1.4)
    path = tmp_path / "x.label"
    window._write(path)
    window.link_margins.setChecked(True)
    window.load(path)
    assert margins(window) == (1.4, 2, 2, 2) and not window.link_margins.isChecked()

    data = json.loads(path.read_text(encoding="utf-8"))
    del data["margins_mm"]  # a file from the first version
    path.write_text(json.dumps({**data, "margin_mm": 1.5}))
    window.load(path)
    assert margins(window) == (1.5,) * 4 and window.link_margins.isChecked()


def test_margins_larger_than_the_label(window):
    type_text(window, "Hi")
    pick(window, "11353")
    window.margin_spins["left"].setValue(20)
    assert window.view.overflows()
    window.view.fit_text()


def test_justified_text(window, tmp_path):
    def right_ends():
        """Where the ink of each line ends, in the text area (0 to 1)."""
        area, layout = window.view.text_area(), window.doc.begin().layout()
        image = QImage(round(window.view.width_mm * MM * 4), round(window.view.height_mm * MM * 4),
                       QImage.Format.Format_Grayscale8)
        image.fill(255)
        painter = QPainter(image)
        painter.scale(4, 4)
        window.view.paint_text(painter)
        painter.end()
        top = window.view.text.y() + layout.position().y()
        ends = []
        for number in range(layout.lineCount()):
            line = layout.lineAt(number)
            rows = range(round((top + line.y()) * 4), round((top + line.y() + line.height()) * 4))
            ink = max(x for y in rows for x in range(image.width())
                      if image.pixelColor(x, y).value() < 128)
            ends.append((ink / 4 - area.left()) / area.width())
        return ends

    window.auto_fit.setChecked(False)
    window.doc.setPlainText("one two three four five six seven eight nine ten eleven twelve "
                            "thirteen fourteen\u2028short line\u2028end")
    ragged = right_ends()
    assert len(ragged) >= 4 and min(ragged[:-3]) < 0.97
    justify = window.halign[Qt.AlignmentFlag.AlignJustify]
    justify.trigger()
    ends = right_ends()
    assert all(end == pytest.approx(1, abs=0.02) for end in ends[:-3])
    assert ends[-3:] == pytest.approx(ragged[-3:], abs=0.02)  # these lines end early on purpose

    window._show_format()
    assert justify.isChecked()
    window.view.fit_text()
    data = window.view.to_dict()
    window.halign[Qt.AlignmentFlag.AlignLeft].trigger()
    window.view.load_dict(data)
    assert window.doc.begin().blockFormat().alignment() & Qt.AlignmentFlag.AlignJustify


def test_every_button_is_visible_with_a_wide_font(app, monkeypatch):
    before = app.font()
    font = app.font()
    font.setPointSizeF(before.pointSizeF() * 1.25)
    app.setFont(font)
    try:
        window = MainWindow()
        screen = window.screen()
        monkeypatch.setattr(type(screen), "availableGeometry", lambda self: QRect(0, 0, 3000, 2000))
        window.resize(500, 600)  # too narrow with any font
        window.show()
        QTest.qWait(50)
        for bar in window.findChildren(QToolBar):
            assert bar.width() >= bar.sizeHint().width()
            for action in bar.actions():
                assert bar.widgetForAction(action).isVisible(), action.text()
        assert window.width() > 500
        window.resize(900, 600)  # afterwards the size is the user's choice
        window.hide()
        window.show()
        assert window.width() == 900
        window.close()
    finally:
        app.setFont(before)
