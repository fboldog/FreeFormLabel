"""The print window and the calibration of a directly driven LabelWriter."""

import math
import os

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, Signal
from PySide6.QtPrintSupport import QPrinterInfo
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSpinBox,
)

from . import dymo450, printing
from .editor import Margins
from .photodialog import PhotoDialog, load_photo, photo_filter
from .settings import save_margins, settings
from .testpattern import FRAME_MM, TestPattern


# Breeze keeps fields narrow, but Qt works out the height of wrapped texts for the full width.
FIELDS_GROW = QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow


class FittingDialog(QDialog):
    """Keeps its height right for its texts; Qt does not do that for wrapped labels."""

    def _fit_height(self):
        height = self.layout().totalHeightForWidth(self.width())
        if height > 0 and height != self.height():
            self.setMinimumHeight(height)
            self.resize(self.width(), height)

    def event(self, event):
        result = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest and self.isVisible():  # a text changed
            self._fit_height()
        return result

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_height()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isVisible() and event.size().width() != event.oldSize().width():
            self._fit_height()


class PrintDialog(FittingDialog):
    """Choose printer and copies; shows the paper that will be used.

    A LabelWriter 450 can also be driven directly, with settings of its own.
    They are remembered, the position separately for each label size.
    """

    calibrated = Signal(Margins)  # margins that suit this printer and label

    def __init__(self, parent, view, code):
        super().__init__(parent)
        self.setWindowTitle("Print label")
        self.view, self.code = view, code
        self.settings = settings()
        self.media = {}  # filled when a printer is chosen: asking offline ones is slow
        names = printing.installed_printers()
        self.printer = QComboBox()
        self.printer.addItems(names)
        saved = self.settings.value("printer", "")
        if saved and saved not in names and os.name != "nt":
            names = self._search_network()  # it was found on the network last time
        self.printer.setCurrentText(saved if saved in names else printing.default_printer(names))
        self.search = QPushButton("Search network")
        self.search.setAutoDefault(False)  # Enter prints
        self.search.setToolTip("Also list printers that are not set up on this computer")
        self.search.clicked.connect(self._search_network)
        self.search.setVisible(os.name != "nt")  # Windows lists only installed printers
        printer_row = QHBoxLayout()
        printer_row.addWidget(self.printer, 1)
        printer_row.addWidget(self.search)
        self.copies = QSpinBox(minimum=1, maximum=999)
        self.info = QLabel(wordWrap=True)

        self.direct = QCheckBox("Print directly, without the DYMO driver")
        self.direct.setToolTip("For the LabelWriter 450 family only")
        self.density = QComboBox()
        self.density.addItems(list(dymo450.DENSITIES))
        self.density.setCurrentText(self.settings.value("dymo450/density", "Normal"))
        self.quality = QComboBox()
        self.quality.addItems(list(dymo450.QUALITIES))
        self.quality.setCurrentText(self.settings.value("dymo450/quality", "Text (fast)"))
        self.size_key = "dymo450/shift/{:g}x{:g}".format(*sorted((view.width_mm, view.height_mm)))
        self.right, self.down = _shift_spin(), _shift_spin()
        self._load_shift()
        self.right.setToolTip("Negative numbers move the text left")
        self.down.setToolTip("Negative numbers move the text up")

        self.test = QPushButton("Print test pattern")
        self.test.setAutoDefault(False)
        self.test.setToolTip("Prints one label with rulers, to find the blank edges and centre the text")
        self.test.clicked.connect(self._print_test)
        self.calibrate = QPushButton("Calibrate…")
        self.calibrate.setAutoDefault(False)
        self.calibrate.setToolTip("Works out the position and the margins from a test label")
        self.calibrate.clicked.connect(self._calibrate)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test)
        test_row.addWidget(self.calibrate)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.addButton("Print", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form = QFormLayout(self)
        form.setFieldGrowthPolicy(FIELDS_GROW)
        form.addRow("Printer:", printer_row)
        form.addRow("Copies:", self.copies)
        form.addRow("", self.direct)
        form.addRow("Darkness:", self.density)
        form.addRow("Quality:", self.quality)
        form.addRow("Move right:", self.right)
        form.addRow("Move down:", self.down)
        form.addRow("", test_row)
        form.addRow("Paper:", self.info)
        form.addRow(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setAutoDefault(False)
        self.ok.setDefault(True)  # only works once the button is in the window
        self.setMinimumWidth(420)
        self.printer.currentTextChanged.connect(self._printer_chosen)
        self.direct.toggled.connect(self._show_paper)
        self.right.valueChanged.connect(self._show_paper)
        self.down.valueChanged.connect(self._show_paper)
        self._printer_chosen()
        self.copies.setFocus()
        self.copies.selectAll()

    def _search_network(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            names = QPrinterInfo.availablePrinterNames()
        finally:
            QApplication.restoreOverrideCursor()
        self.printer.addItems([name for name in names if self.printer.findText(name) < 0])
        return names

    def _load_shift(self):
        saved = tuple(float(self.settings.value(f"{self.size_key}/{side}", 0))
                      for side in ("right", "down"))
        for spin, value in zip((self.right, self.down), self._other_way_up(saved, False)):
            spin.setValue(value)

    def _save_shift(self):
        for side, value in zip(("right", "down"), self._other_way_up(self.shift(), True)):
            self.settings.setValue(f"{self.size_key}/{side}", value)

    def _other_way_up(self, shift, saving):
        """Positions are saved for the wide way up; convert if the label stands upright."""
        width, height = self.view.width_mm, self.view.height_mm
        if width >= height:
            return shift
        media = dymo450.media(self.code, width, height)
        return printing.rotated_shift(shift, clockwise=(media.width > media.height) != saving)

    def shift(self):
        return self.right.value(), self.down.value()

    def _printer_chosen(self):
        text = printing.description(self.printer.currentText())
        plain = dymo450.is_plain_queue(text)
        possible = dymo450.can_drive(text)
        with QSignalBlocker(self.direct):
            self.direct.setEnabled(possible and not plain)
            # A queue without a driver can only print directly.
            self.direct.setChecked(plain or (
                possible and self.settings.value("dymo450/direct", False, type=bool)))
        self._show_paper()

    def _show_paper(self):
        direct = self.direct.isChecked()
        for widget in (self.density, self.quality, self.right, self.down, self.test,
                       self.calibrate):
            widget.setEnabled(direct)
        name = self.printer.currentText()
        self.ok.setEnabled(bool(name))
        if not name:
            self.info.setText("No printers are set up.")
            return
        size = (self.code, self.view.width_mm, self.view.height_mm)
        if direct:
            media, clipped_with = dymo450.media(*size), self.shift()
            unknown = "The blank edges of this label are not known. Try one and adjust the position."
        else:
            if name not in self.media:
                self.media[name] = printing.media_for(name, *size)
            media, clipped_with = self.media[name], (0.0, 0.0)
            unknown = "This printer's driver does not list this label size."
        self.current = media
        text = media.name
        if not media.exact:
            text += f"\n⚠ {unknown}"
        if printing.is_clipped(self.view, media, clipped_with):
            text += "\n⚠ Some text is on the edge this printer cannot print. Increase the margins."
        if media.exact:
            smallest = printing.smallest_margins(self.view, media, clipped_with)
            text += f"\nSmallest margins: {_describe(smallest)}"
        self.info.setText(text)

    def print(self) -> str:
        """Print with the chosen settings; returns a message for the user."""
        name, copies = self.printer.currentText(), self.copies.value()
        self.settings.setValue("printer", name)
        if self.direct.isEnabled():
            self.settings.setValue("dymo450/direct", self.direct.isChecked())
        if not self.direct.isChecked():
            return printing.print_label(self.view, name, self.current, copies)
        self._send_direct(self.view, copies)
        return "1 label" if copies == 1 else f"{copies} labels"

    def _send_direct(self, content, copies):
        density, quality = self.density.currentText(), self.quality.currentText()
        self.settings.setValue("dymo450/density", density)
        self.settings.setValue("dymo450/quality", quality)
        self._save_shift()
        dymo450.send(self.printer.currentText(), dymo450.encode(
            content, self.current, copies, density, quality, self.shift()))

    def frame(self) -> Margins:
        """Where the test pattern draws its frame: 3 mm in, or further if that cannot print."""
        limits = printing.smallest_margins(self.view, self.current, self.shift())
        return Margins(*(max(FRAME_MM, math.ceil(limit + 0.5)) for limit in limits))

    def pattern(self) -> TestPattern:
        width, height = self.view.width_mm, self.view.height_mm
        lines = [f"{self.code or 'Custom'} · {width:g} × {height:g} mm",
                 f"{self.density.currentText()} · {self.quality.currentText()}",
                 "Right {:+.1f} · Down {:+.1f} mm".format(*self.shift())]
        return TestPattern(width, height, lines, self.frame())

    def print_pattern(self) -> bool:
        """Print the pattern with the current settings; the window stays open."""
        try:
            self._send_direct(self.pattern(), 1)
        except OSError as error:
            QMessageBox.critical(self, "Cannot print", str(error))
            return False
        return True

    def _print_test(self):
        if self.print_pattern():
            self.info.setText(
                f"Test pattern sent. The frame should be {_describe(self.frame())} from the edges. "
                "Ruler marks are 1 mm apart; marks that are missing cannot be printed.")

    def _calibrate(self):
        dialog = CalibrateDialog(self)
        if not dialog.exec():
            return
        self.right.setValue(dialog.result_shift[0])
        self.down.setValue(dialog.result_shift[1])
        self._save_shift()
        if dialog.result_margins:
            width, height = self.view.width_mm, self.view.height_mm
            save_margins(width, height, dialog.result_margins)
            self.calibrated.emit(dialog.result_margins)
        self._show_paper()


class CalibrateDialog(FittingDialog):
    """Turns four gaps, measured on a printed test pattern, into position and margins."""

    SPARE_MM = 0.3  # labels never stop at exactly the same place

    def __init__(self, print_dialog):
        super().__init__(print_dialog)
        self.setWindowTitle("Calibrate")
        self.print_dialog = print_dialog
        self.shift, self.frame = print_dialog.shift(), print_dialog.frame()

        intro = QLabel(wordWrap=True, text=(
            "<p><b>1.</b> Print the test pattern. If you just printed one, check that it says "
            "<b>Right {:+.1f} · Down {:+.1f} mm</b>.</p>"
            "<p><b>2.</b> Lay the label flat. Take a photo from straight above, or measure with a "
            "ruler from each side of the frame to the nearest edge of the label.</p>"
        ).format(*self.shift))
        test = QPushButton("Print test pattern")
        test.setAutoDefault(False)
        test.clicked.connect(print_dialog.print_pattern)

        form = QFormLayout(self)
        form.setFieldGrowthPolicy(FIELDS_GROW)
        form.addRow(intro)
        self.photo = QPushButton("Measure from a photo…")
        self.photo.setAutoDefault(False)
        self.photo.clicked.connect(self._choose_photo)
        self.photo.setEnabled(bool(print_dialog.pattern().targets()))
        if not self.photo.isEnabled():
            self.photo.setToolTip("This label is too small for the targets a photo needs")
        row = QHBoxLayout()
        row.addWidget(test)
        row.addWidget(self.photo)
        form.addRow("", row)
        self.gaps = []
        for side, inset in self.frame._asdict().items():
            spin = QDoubleSpinBox(minimum=0, maximum=20, singleStep=0.1, decimals=1)
            spin.setSuffix(" mm")
            spin.setValue(inset)
            spin.valueChanged.connect(self._calculate)
            self.gaps.append(spin)
            form.addRow(f"{side.capitalize()} gap (ideal {inset:g}):", spin)
        self.use_margins = QCheckBox("Set the margins to the whole printable area")
        self.use_margins.setChecked(print_dialog.current.exact)
        self.use_margins.setEnabled(print_dialog.current.exact)  # otherwise it is not known
        self.use_margins.toggled.connect(self._calculate)
        form.addRow("", self.use_margins)
        self.outcome = QLabel(wordWrap=True)
        form.addRow("Result:", self.outcome)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        apply = buttons.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setAutoDefault(False)
        apply.setDefault(True)
        self.setMinimumWidth(440)
        self.gaps[0].setFocus()
        self._calculate()

    def _choose_photo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Photo of the test pattern", "", photo_filter())
        if not path:
            return
        try:
            photo = load_photo(path)
        except OSError as error:
            QMessageBox.critical(self, "Cannot open the photo", str(error))
            return
        dialog = PhotoDialog(self, photo, self.print_dialog.pattern())
        if dialog.exec():
            for spin, gap in zip(self.gaps, dialog.gaps()):
                spin.setValue(gap)

    def _calculate(self):
        # How much wider each gap is than it should be. Half the difference between
        # opposite sides is the offset; a wrong label size or scale cancels out.
        left, top, right, bottom = (
            spin.value() - inset for spin, inset in zip(self.gaps, self.frame))
        self.result_shift = (round(self.shift[0] + (right - left) / 2, 1),
                             round(self.shift[1] + (bottom - top) / 2, 1))
        text = "Move right {:+.1f} mm, move down {:+.1f} mm".format(*self.result_shift)
        self.result_margins = None
        if self.use_margins.isChecked():
            smallest = printing.smallest_margins(self.print_dialog.view, self.print_dialog.current,
                                                 self.result_shift)
            self.result_margins = Margins(*(round(mm + self.SPARE_MM, 1) for mm in smallest))
            text += (f"\nMargins: {_describe(self.result_margins)}, "
                     f"with {self.SPARE_MM:g} mm to spare")
        for sides, error, total in (("left and right", left + right, self.frame.left + self.frame.right),
                                    ("top and bottom", top + bottom, self.frame.top + self.frame.bottom)):
            if abs(error) > 1:
                text += (f"\n⚠ The {sides} gaps should add up to about {total:g} mm. "
                         "Please measure them again.")
        self.outcome.setText(text)


def _shift_spin() -> QDoubleSpinBox:
    spin = QDoubleSpinBox(minimum=-10, maximum=10, singleStep=0.5, decimals=1)
    spin.setSuffix(" mm")
    return spin


def _describe(margins: Margins) -> str:
    if len(set(margins)) == 1:
        return f"{margins.left:g} mm"
    return ", ".join(f"{side} {mm:g}" for side, mm in margins._asdict().items()) + " mm"
